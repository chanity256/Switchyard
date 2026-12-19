"""LMR 本地多 Agent 并行 Review 编排脚本（LOCAL_MULTI_AGENT_REVIEW_SPEC）。

LMR1 交付归因引擎与 ``plan`` 子命令：从 commit 范围按 ``[<任务ID>]`` 标签把
代码类 commit（feat/fix/refactor/perf/test）聚合到规格任务表中「已完成」的
任务，形成审查单位；dry-run 清单供人工确认后才进入编排（花 token 前的拦截门）。
``run`` / ``worker`` 子命令（编排层与执行层）属 LMR2/LMR3，在同一文件追加。

归因为纯规则（D5：LLM 不拥有归因决定权）：可复现、可审计、零 token。
git 调用全部经 :data:`GitRunner` 注入；单测以真实 git 在临时仓库运行
（零网络、零真实模型），CI 编排单测以 fake runner 注入。

注意：本模块刻意不使用 ``from __future__ import annotations``——单元测试经
importlib 按路径加载本模块（未注册 sys.modules），与 sidecar_manager.py 同一约束。
"""

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_RANGE = "fork/main..HEAD"
DEFAULT_MODEL = "oc-deepseek-v4.1-flash"
DEFAULT_MAX_UNITS = 8
REPO_ROOT = Path(__file__).resolve().parents[1]

# D4：进入审查单位的代码类 commit 类型；其余类型（docs/chore/ci/style 等）列「已排除」。
CODE_TYPES = frozenset({"feat", "fix", "refactor", "perf", "test"})
# 状态归一化（§3.2 第 4 条）：完成集合 + 常见未完成词；两者之外的值在 dry-run 告警。
# startswith 匹配以兼容「已完成收口」「不启动：…」等真实任务表写法（仓库实测）。
COMPLETED_STATUSES = frozenset({"已完成", "已交付"})
KNOWN_INCOMPLETE_STATUSES = frozenset(
    {
        "待开始", "未开始", "进行中", "已排期", "规划中", "暂缓", "搁置", "取消", "已取消",
        "不做", "后置", "不启动", "未触发", "门控未触发", "待定",
    }
)
# LMR2 manifest 中视为成功、可据以增量跳过的单位状态。
PRIOR_SUCCESS_STATUSES = frozenset({"LGTM", "需修复"})

TASK_ID_RE = re.compile(r"^[A-Z]{1,4}\d+(?:\.\d+)*[a-z]?$")
RANGE_TAG_RE = re.compile(r"^([A-Z]+)(\d+)-\1?(\d+)$")
SERIES_TAG_RE = re.compile(r"^[A-Z]{2,4}$")
CONVENTIONAL_PREFIX_RE = re.compile(r"^(?P<type>[a-zA-Z]+)(?:\([^)]*\))?(?:!)?:\s*")
SUB_NUMBER_RE = re.compile(r"^(?P<base>[A-Z]{1,4}\d+(?:\.\d+)*)(?P<suffix>[a-z])$")

# 状态告警分区里不再展开的单位数上限（防御异常 registry 把输出撑爆）。
MAX_DETAIL_ROWS = 200


# ---------------------------------------------------------------------------
# git 注入层
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GitResult:
    code: int
    stdout: str
    stderr: str


GitRunner = Callable[[Sequence[str], "Path | None"], GitResult]


def subprocess_git(args: Sequence[str], cwd: "Path | None" = None) -> GitResult:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return GitResult(proc.returncode, proc.stdout, proc.stderr)


# ---------------------------------------------------------------------------
# 标签解析（§3.2 第 3 条）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TagElements:
    """单个 ``[…]`` 块按 ``/``、`,` 拆分后的逐元素归类结果。"""

    task_ids: tuple[str, ...]   # 任务 ID 与范围展开后的同级连续编号
    series_tags: tuple[str, ...]
    other_tags: tuple[str, ...]


def parse_subject(subject: str) -> tuple["str | None", TagElements]:
    """返回 (conventional 类型或 None, 标签归类)。类型小写；无前缀为 None。"""
    match = CONVENTIONAL_PREFIX_RE.match(subject)
    type_ = match.group("type").lower() if match else None
    rest = subject[match.end():] if match else subject
    bracket = re.search(r"\[([^\]]*)\]", rest)
    task_ids: list[str] = []
    series: list[str] = []
    other: list[str] = []
    if bracket:
        for element in re.split(r"[/,]", bracket.group(1)):
            element = element.strip()
            if not element:
                continue
            kind, value = classify_tag(element)
            if kind == "task":
                if isinstance(value, list):
                    task_ids.extend(value)
                else:
                    task_ids.append(value)
            elif kind == "series":
                series.append(value)
            else:
                other.append(value)
    return type_, TagElements(tuple(task_ids), tuple(series), tuple(other))


def classify_tag(element: str) -> tuple[str, "str | list[str]"]:
    """逐元素归类：任务 ID / 范围展开 / 系列级 / 非任务标签。"""
    if TASK_ID_RE.match(element):
        return "task", element
    range_match = RANGE_TAG_RE.match(element)
    if range_match:
        prefix, lo, hi = range_match.group(1), int(range_match.group(2)), int(range_match.group(3))
        if lo <= hi and hi - lo < 100:
            return "task", [f"{prefix}{n}" for n in range(lo, hi + 1)]
        return "other", element
    if SERIES_TAG_RE.match(element):
        return "series", element
    return "other", element


# ---------------------------------------------------------------------------
# 状态归一化（§3.2 第 4 条）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StatusInfo:
    text: str
    completed: bool
    recognized: bool  # False → dry-run 状态告警


def normalize_status(raw: str) -> StatusInfo:
    """标记优先于文字：✅/[x] → 完成；[ ]/[~]/[-]/⬜/🔶/(进行中) → 未完成。"""
    text = raw.strip()
    completed_marker = False
    incomplete_marker = False
    if re.match(r"^[✅✔☑]", text):
        completed_marker = True
        text = re.sub(r"^[✅✔☑]\s*", "", text)
    checkbox = re.match(r"^\[( |x|X|-|~)\]", text)
    if checkbox:
        if checkbox.group(1).lower() == "x":
            completed_marker = True
        else:
            incomplete_marker = True
        text = text[checkbox.end():]
    for pattern in (r"^[⬜🔶]\s*", r"^[（(]进行中[)）]\s*"):
        if re.match(pattern, text):
            incomplete_marker = True
            text = re.sub(pattern, "", text)
    cut = len(text)
    for paren in "(（":
        pos = text.find(paren)
        if pos != -1:
            cut = min(cut, pos)
    text = text[:cut].strip()
    if completed_marker:
        return StatusInfo(text or "✅", True, True)
    if incomplete_marker:
        return StatusInfo(text or "未完成", False, True)
    if any(text.startswith(word) for word in COMPLETED_STATUSES):
        return StatusInfo(text, True, True)
    if any(text.startswith(word) for word in KNOWN_INCOMPLETE_STATUSES):
        return StatusInfo(text, False, True)
    if not text:
        return StatusInfo("", False, False)
    return StatusInfo(text, False, False)


# ---------------------------------------------------------------------------
# 任务表解析（§3.2 第 2 条）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RegistryEntry:
    task_id: str
    status_raw: str
    spec_path: str      # 相对仓库根
    frozen: bool
    line_no: int
    line_text: str      # 行原文（prompt 引用用）

    @property
    def status(self) -> StatusInfo:
        # 状态单元格可能带 **加粗** / `行内代码` 标记（如 PF 规格实测「**已完成**（…）」）
        return normalize_status(_clean_cell(self.status_raw))


def split_table_row(line: str) -> list[str]:
    """按 ``|`` 切分表格行；跳过反引号行内代码内的 ``|`` 与转义 ``\\|``。"""
    s = line.strip()
    cells: list[str] = []
    buf: list[str] = []
    in_code = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    if cells and cells[0] == "":
        cells.pop(0)
    if cells and cells[-1] == "":
        cells.pop()
    return cells


def _is_separator_row(line: str) -> bool:
    cells = split_table_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)


def _clean_cell(cell: str) -> str:
    return re.sub(r"[*`]", "", cell).strip()


def _find_task_table_columns(header_cells: list[str]) -> "tuple[int, int] | None":
    # 决策表（表头含「决策」类列：决策 / 决策项 / 决策点，如各规格前置决策 D1–Dn）
    # 不是任务表，其编号同样是 D<数字> 形态，仅靠「编号+状态」双条件无法区分（LMR1 实测）。
    if any(_clean_cell(cell).startswith("决策") for cell in header_cells):
        return None
    id_idx: "int | None" = None
    for i, cell in enumerate(header_cells):
        if _clean_cell(cell) in {"编号", "任务", "ID"}:
            id_idx = i  # 取第一个命中列；「编号」通常在「任务」之前
            break
    status_idx = next(
        (i for i, cell in enumerate(header_cells) if _clean_cell(cell) == "状态"), None
    )
    if id_idx is None or status_idx is None:
        return None
    return id_idx, status_idx


def extract_task_rows(text: str, spec_path: str, frozen: bool) -> list[RegistryEntry]:
    """从单个规格文件提取任务表行；非任务表（表头不满足双条件）不误识别。"""
    lines = text.splitlines()
    entries: list[RegistryEntry] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.lstrip().startswith("|"):
            i += 1
            continue
        if i + 1 < len(lines) and _is_separator_row(lines[i + 1]):
            header_cells = split_table_row(line)
            cols = _find_task_table_columns(header_cells)
            if cols is not None:
                id_idx, status_idx = cols
                j = i + 2
                while j < len(lines) and lines[j].lstrip().startswith("|"):
                    cells = split_table_row(lines[j])
                    if len(cells) > max(id_idx, status_idx):
                        task_id = _clean_cell(cells[id_idx])
                        if task_id:
                            entries.append(RegistryEntry(
                                task_id=task_id,
                                status_raw=cells[status_idx],
                                spec_path=spec_path,
                                frozen=frozen,
                                line_no=j + 1,
                                line_text=lines[j].strip(),
                            ))
                    j += 1
                i = j
                continue
        i += 1
    return entries


def build_registry(docs_dir: Path) -> tuple[dict[str, list[RegistryEntry]], list[str]]:
    """扫 ``docs/specs/*.md`` 与 ``docs/frozen/*_frozen.md`` 建任务注册表。

    返回 (注册表 {任务ID: 条目列表}, 警告)。同一任务 ID 多于一个条目即注册冲突，
    该任务不自动成单位，列入 dry-run 待人工裁决。
    """
    registry: dict[str, list[RegistryEntry]] = {}
    warnings: list[str] = []
    # docs-governance 谱系存档（*_backlog_frozen.md）保留的是提案原文里的历史任务表，
    # 不是权威任务表（权威版本在对应编号冻结规格中）；入册只会制造注册冲突假象。
    patterns = [(docs_dir / "specs", "*.md", False), (docs_dir / "frozen", "*_frozen.md", True)]
    for subdir, glob, frozen in patterns:
        if not subdir.is_dir():
            continue
        for path in sorted(subdir.glob(glob)):
            if path.name.endswith("_backlog_frozen.md"):
                continue
            rel = path.relative_to(docs_dir.parent).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as exc:
                warnings.append(f"读取失败 {rel}: {exc}")
                continue
            for entry in extract_task_rows(text, rel, frozen):
                registry.setdefault(entry.task_id, []).append(entry)
    for task_id, entries in sorted(registry.items()):
        if len(entries) > 1:
            files = ", ".join(f"{e.spec_path}:{e.line_no}" for e in entries)
            warnings.append(f"注册冲突：任务 {task_id} 出现于 {files}")
    return registry, warnings


# ---------------------------------------------------------------------------
# 归因与单位成形（§3.2 第 5、6 条）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    type_: str | None  # None = 无 conventional 前缀；不可写字符串注解（importlib 加载约束，见模块 docstring）

    @property
    def is_code(self) -> bool:
        return self.type_ in CODE_TYPES


@dataclass
class Attribution:
    """单个 commit 的归因结果（dry-run 各分区的来源）。"""

    commit: Commit
    task_hits: list[tuple[str, str]] = field(default_factory=list)  # (任务ID, 依据)
    series_tags: list[str] = field(default_factory=list)
    unresolved_tags: list[str] = field(default_factory=list)
    other_tags: list[str] = field(default_factory=list)  # 非任务标签（如小写 [eval]）


def resolve_task(tag: str, registry: dict[str, list[RegistryEntry]]) -> "tuple[str, str] | None":
    """注册表查找：直接命中；否则子编号回退父任务（去字母后缀 / 去末级编号）。"""
    if tag in registry:
        return tag, "直接匹配"
    sub = SUB_NUMBER_RE.match(tag)
    if sub and sub.group("base") in registry:
        parent = sub.group("base")
        return parent, f"父任务匹配（{tag}→{parent}，去字母后缀）"
    parts = tag.split(".")
    while len(parts) > 1:
        parts.pop()
        parent = ".".join(parts)
        if parent in registry:
            return parent, f"父任务匹配（{tag}→{parent}）"
    return None


def attribute_commit(commit: Commit, registry: dict[str, list[RegistryEntry]]) -> Attribution:
    type_, elements = parse_subject(commit.subject)
    attr = Attribution(commit=commit)
    attr.series_tags = list(elements.series_tags)
    attr.other_tags = list(elements.other_tags)
    for tag in elements.task_ids:
        resolved = resolve_task(tag, registry)
        if resolved is None:
            attr.unresolved_tags.append(tag)
            continue
        task_id, basis = resolved
        attr.task_hits.append((task_id, basis))
    return attr


@dataclass
class ReviewUnit:
    unit_id: str
    task_id: str
    commits: list[Commit] = field(default_factory=list)
    snapshot_sha: str = ""
    spec_path: str = ""
    spec_frozen: bool = False
    model: str = DEFAULT_MODEL
    diff_lines: int = 0
    attribution: list[str] = field(default_factory=list)
    shared_shas: set[str] = field(default_factory=set)

    def plan_entry(self) -> dict:
        return {
            "unit_id": self.unit_id,
            "task_id": self.task_id,
            "commits": [{"sha": c.sha, "type": c.type_, "subject": c.subject} for c in self.commits],
            "snapshot_sha": self.snapshot_sha,
            "spec_path": self.spec_path,
            "spec_frozen": self.spec_frozen,
            "model": self.model,
            "diff_lines": self.diff_lines,
            "attribution": self.attribution,
            "shared_shas": sorted(self.shared_shas),
        }


def form_units(
    commits: list[Commit],
    registry: dict[str, list[RegistryEntry]],
    topo_index: dict[str, int],
    model: str,
) -> tuple[list[ReviewUnit], dict[str, Attribution]]:
    """类型过滤 + 逐任务聚合。返回 (审查单位列表, 全部 commit 的归因结果)。"""
    attributions = {c.sha: attribute_commit(c, registry) for c in commits}
    by_task: dict[str, list[Commit]] = {}
    basis_by_task: dict[str, list[str]] = {}
    shared: dict[str, set[str]] = {}
    for commit in commits:
        if not commit.is_code:
            continue
        attr = attributions[commit.sha]
        seen: set[str] = set()
        for task_id, basis in attr.task_hits:
            if task_id in seen:
                continue
            seen.add(task_id)
            by_task.setdefault(task_id, []).append(commit)
            basis_by_task.setdefault(task_id, [])
            if basis not in basis_by_task[task_id]:
                basis_by_task[task_id].append(basis)
        if len(seen) > 1:
            for task_id in seen:
                shared.setdefault(task_id, set()).add(commit.sha)
    units: list[ReviewUnit] = []
    for task_id in sorted(by_task):
        entries = registry.get(task_id)
        if not entries or len(entries) > 1:
            continue  # 注册冲突（build_registry 已产出警告）
        entry = entries[0]
        if not entry.status.completed:
            continue  # 未完成任务不成单位；去向见 collect_dry_run 分区
        unit_commits = sorted(by_task[task_id], key=lambda c: topo_index[c.sha])
        unit = ReviewUnit(
            unit_id=task_id,
            task_id=task_id,
            commits=unit_commits,
            snapshot_sha=unit_commits[-1].sha,
            spec_path=entry.spec_path,
            spec_frozen=entry.frozen,
            model=model,
            attribution=list(basis_by_task[task_id]),
            shared_shas=shared.get(task_id, set()),
        )
        units.append(unit)
    units.sort(key=lambda u: topo_index[u.snapshot_sha])
    return units, attributions


# ---------------------------------------------------------------------------
# 增量（§3.2 第 7 条）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PriorResult:
    run_id: str
    model: str
    task_id: str
    shas: tuple[str, ...]
    status: str


def load_prior_results(logs_dir: Path) -> list[PriorResult]:
    """读既往 ``logs/reviews/*/manifest.json``（宽容解析，坏文件跳过）。"""
    results: list[PriorResult] = []
    if not logs_dir.is_dir():
        return results
    for path in sorted(logs_dir.glob("*/manifest.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        run_id = str(data.get("run_id") or path.parent.name)
        model = str(data.get("model") or "")
        units = data.get("units")
        if not isinstance(units, list):
            continue
        for unit in units:
            if not isinstance(unit, dict):
                continue
            task_id = str(unit.get("task_id") or "")
            status = str(unit.get("status") or "")
            shas: list[str] = []
            commits = unit.get("commits")
            if isinstance(commits, list):
                shas = [str(c.get("sha")) for c in commits if isinstance(c, dict) and c.get("sha")]
            elif isinstance(unit.get("commit_shas"), list):
                shas = [str(s) for s in unit["commit_shas"]]
            if task_id and shas and status in PRIOR_SUCCESS_STATUSES:
                results.append(PriorResult(run_id, model, task_id, tuple(shas), status))
    return results


def match_prior(
    unit: ReviewUnit, prior_results: list[PriorResult]
) -> "PriorResult | None":
    ordered = tuple(c.sha for c in unit.commits)
    for prior in prior_results:
        if prior.task_id == unit.task_id and prior.shas == ordered and prior.model == unit.model:
            return prior
    return None


# ---------------------------------------------------------------------------
# plan 子命令（dry-run）
# ---------------------------------------------------------------------------

def list_range_commits(git: GitRunner, repo: Path, rng: str) -> tuple[list[Commit], dict[str, int]]:
    result = git(["log", "--topo-order", "--reverse", "--format=%H%x1f%s", rng], cwd=repo)
    if result.code != 0:
        raise RuntimeError(f"git log 失败：{result.stderr.strip()}")
    commits: list[Commit] = []
    topo_index: dict[str, int] = {}
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        sha, _, subject = line.partition("\x1f")
        topo_index[sha] = len(commits)
        type_, _ = parse_subject(subject)
        commits.append(Commit(sha=sha, subject=subject, type_=type_))
    return commits, topo_index


def commit_diff_lines(git: GitRunner, repo: Path, sha: str) -> int:
    result = git(["show", sha, "--numstat", "--format="], cwd=repo)
    if result.code != 0:
        return 0
    total = 0
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            for token in parts[:2]:
                if token.isdigit():
                    total += int(token)
    return total


def resolve_range_shas(git: GitRunner, repo: Path, rng: str) -> tuple[str, str]:
    base, _, head = rng.partition("..")
    if not head:
        raise RuntimeError(f"--range 需为 <base>..<head> 形式：{rng}")
    shas: list[str] = []
    for ref in (base, head):
        result = git(["rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=repo)
        if result.code != 0:
            raise RuntimeError(f"基线/终点 ref 不存在：{ref}（{result.stderr.strip()}）")
        shas.append(result.stdout.strip())
    return shas[0], shas[1]


def build_plan(
    git: GitRunner,
    repo: Path,
    rng: str,
    model: str,
    force: bool,
    logs_dir: Path,
) -> dict:
    # 基线 ref 校验先行（§3.2 第 1 条：基线缺失 fail-fast，在解析任务表之前）
    base_sha, head_sha = resolve_range_shas(git, repo, rng)
    registry, registry_warnings = build_registry(repo / "docs")
    commits, topo_index = list_range_commits(git, repo, rng)
    units, attributions = form_units(commits, registry, topo_index, model)
    for unit in units:
        unit.diff_lines = sum(commit_diff_lines(git, repo, c.sha) for c in unit.commits)

    prior = [] if force else load_prior_results(logs_dir)
    already: list[dict] = []
    runnable: list[ReviewUnit] = []
    for unit in units:
        hit = match_prior(unit, prior)
        if hit is None:
            runnable.append(unit)
        else:
            already.append({
                "task_id": unit.task_id,
                "run_id": hit.run_id,
                "commits": [c.sha for c in unit.commits],
            })

    excluded: list[dict] = []
    unattributed: list[dict] = []
    series_pending: list[dict] = []
    conflict_notes: list[str] = []
    incomplete_task_notes: list[str] = []
    for commit in commits:
        attr = attributions[commit.sha]
        if commit.is_code:
            if attr.task_hits:
                # 归属到未完成任务 / 注册冲突任务的代码 commit：不静默丢弃
                for task_id, _ in attr.task_hits:
                    entries = registry.get(task_id)
                    if not entries:
                        continue
                    if len(entries) > 1:
                        conflict_notes.append(
                            f"{commit.sha[:8]} 归属任务 {task_id}（注册冲突），未成单位"
                        )
                    elif not entries[0].status.completed:
                        status_text = entries[0].status.text or entries[0].status_raw
                        incomplete_task_notes.append(
                            f"{commit.sha[:8]} 归属任务 {task_id}（状态：{status_text}）未完成，未成单位"
                        )
            if not attr.task_hits:
                if attr.unresolved_tags:
                    note = "标签不可解析"
                elif attr.series_tags:
                    note = "仅系列级标签"
                elif attr.other_tags:
                    note = f"非任务标签 [{attr.other_tags[0]}]"
                else:
                    note = "无任务标签"
                unattributed.append({
                    "sha": commit.sha, "subject": commit.subject, "note": note,
                })
            for tag in attr.series_tags:
                series_pending.append({"sha": commit.sha, "tag": tag, "subject": commit.subject})
        else:
            reason = "无 conventional 前缀" if commit.type_ is None else f"类型 {commit.type_} 非代码类"
            excluded.append({
                "sha": commit.sha, "type": commit.type_, "subject": commit.subject, "reason": reason,
            })

    unknown_statuses = [
        f"{e.spec_path}:{e.line_no} 任务 {e.task_id} 状态值无法识别：「{e.status_raw.strip()}」"
        for entries in registry.values() for e in entries
        if not e.status.recognized
    ]

    return {
        "range": rng,
        "base_sha": base_sha,
        "head_sha": head_sha,
        "model": model,
        "units": [u.plan_entry() for u in runnable],
        "already_reviewed": already,
        "excluded": excluded,
        "unattributed": unattributed,
        "series_pending": series_pending,
        "conflicts": [w for w in registry_warnings if w.startswith("注册冲突")] + conflict_notes,
        "status_warnings": unknown_statuses + incomplete_task_notes,
        "registry_warnings": [w for w in registry_warnings if not w.startswith("注册冲突")],
    }


def render_dry_run(plan: dict) -> str:
    lines: list[str] = []
    lines.append(f"范围：{plan['range']}  base={plan['base_sha'][:10]} head={plan['head_sha'][:10]}")
    lines.append(f"模型：{plan['model']}")
    lines.append("")
    lines.append(f"== 审查单位（{len(plan['units'])}）==")
    for unit in plan["units"]:
        commits = "、".join(f"{c['sha'][:8]}({c['type']})" for c in unit["commits"])
        shared = "；含共享 commit" if unit.get("shared_shas") else ""
        lines.append(
            f"- {unit['task_id']} [{unit['spec_path']}{'，已冻结' if unit['spec_frozen'] else ''}]"
            f" 依据：{'；'.join(unit['attribution']) or '—'}{shared}"
        )
        lines.append(f"  commits: {commits}")
        lines.append(
            f"  快照: {unit['snapshot_sha'][:10]}  diff 行数: {unit['diff_lines']}"
            f"{shared}"
        )
    if plan["already_reviewed"]:
        lines.append("")
        lines.append(f"== 已审过（{len(plan['already_reviewed'])}，默认跳过，--force 重审）==")
        for item in plan["already_reviewed"]:
            lines.append(f"- {item['task_id']}（run {item['run_id']}，{len(item['commits'])} commit）")
    if plan["unattributed"]:
        lines.append("")
        lines.append(f"== 未归属（{len(plan['unattributed'])}）==")
        for item in plan["unattributed"][:MAX_DETAIL_ROWS]:
            lines.append(f"- {item['sha'][:8]} {item['subject'][:70]}（{item['note']}）")
    if plan["series_pending"]:
        lines.append("")
        lines.append(f"== 待指派·系列级标签（{len(plan['series_pending'])}）==")
        for item in plan["series_pending"][:MAX_DETAIL_ROWS]:
            lines.append(f"- {item['sha'][:8]} [{item['tag']}] {item['subject'][:60]}")
    if plan["conflicts"]:
        lines.append("")
        lines.append(f"== 注册冲突（{len(plan['conflicts'])}）==")
        for item in plan["conflicts"]:
            lines.append(f"- {item}")
    if plan["excluded"]:
        lines.append("")
        lines.append(f"== 已排除（{len(plan['excluded'])}）==")
        for item in plan["excluded"][:MAX_DETAIL_ROWS]:
            lines.append(f"- {item['sha'][:8]} ({item['type']}) {item['subject'][:70]}｜{item['reason']}")
    if plan["status_warnings"]:
        lines.append("")
        lines.append(f"== 状态告警（{len(plan['status_warnings'])}）==")
        for item in plan["status_warnings"][:MAX_DETAIL_ROWS]:
            lines.append(f"- {item}")
    runnable_count = len(plan["units"])
    lines.append("")
    lines.append(
        f"实例数估计：pass 1 = {runnable_count}；含 P0/P1 时验证实例上限 = {runnable_count}（合计上限 {runnable_count * 2}）"
    )
    return "\n".join(lines)


def cmd_plan(args: argparse.Namespace, git: GitRunner = subprocess_git) -> int:
    repo = Path(args.repo).resolve()
    if not (repo / "docs").is_dir():
        print(f"错误：{repo} 下无 docs/ 目录", file=sys.stderr)
        return 1
    if not args.no_fetch:
        result = git(["fetch", "fork"], cwd=repo)
        if result.code != 0:
            print(f"错误：git fetch fork 失败：{result.stderr.strip()}（可用 --no-fetch 跳过）", file=sys.stderr)
            return 1
    rng = args.range or DEFAULT_RANGE
    try:
        plan = build_plan(git, repo, rng, args.model, args.force, repo / "logs" / "reviews")
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    print(render_dry_run(plan))
    runnable_count = len(plan["units"])
    if runnable_count > args.max_units and not args.yes_many:
        print(
            f"错误：审查单位 {runnable_count} 个超出 --max-units {args.max_units}；"
            f"确认无误后加 --yes-many 重跑",
            file=sys.stderr,
        )
        return 1
    return 0


# ---------------------------------------------------------------------------
# CLI 入口（run / worker 子命令由 LMR2 追加）
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="review_commits.py",
        description="LMR 本地多 Agent 并行 Review 编排脚本",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="归因引擎 dry-run：产出审查单位清单供人工确认")
    plan.add_argument("--range", dest="range", default=None, help="commit 范围 <base>..<head>（默认 fork/main..HEAD）")
    plan.add_argument("--no-fetch", action="store_true", help="跳过 git fetch fork（离线 / 测试用）")
    plan.add_argument("--force", action="store_true", help="忽略增量，重审已审过的单位")
    plan.add_argument("--max-units", type=int, default=DEFAULT_MAX_UNITS, help=f"单次运行单位数上限（默认 {DEFAULT_MAX_UNITS}）")
    plan.add_argument("--yes-many", action="store_true", help="确认超限运行（配合 --max-units）")
    plan.add_argument("--model", default=DEFAULT_MODEL, help=f"review 模型 displayName（默认 {DEFAULT_MODEL}）")
    plan.add_argument("--json", action="store_true", help="只输出审查计划 JSON（替代 dry-run 文本）")
    plan.add_argument("--repo", default=".", help="仓库根（默认当前目录）")
    return parser


def main(argv: "list[str] | None" = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "plan":
        return cmd_plan(args)
    parser.error(f"未知子命令：{args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
