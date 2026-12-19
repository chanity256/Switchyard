"""LMR 本地多 Agent 并行 Review 编排脚本（LOCAL_MULTI_AGENT_REVIEW_SPEC）。

LMR1 交付归因引擎与 ``plan`` 子命令：从 commit 范围按 ``[<任务ID>]`` 标签把
代码类 commit（feat/fix/refactor/perf/test）聚合到规格任务表中「已完成」的
任务，形成审查单位；dry-run 清单供人工确认后才进入编排（花 token 前的拦截门）。
``run`` / ``worker`` 子命令（编排层与执行层）属 LMR2，在同一文件追加。
LMR3 交付 ``report`` 子命令（验证遍 + 报告聚合器，§3.4–§3.7）。

归因为纯规则（D5：LLM 不拥有归因决定权）：可复现、可审计、零 token。
git 调用全部经 :data:`GitRunner` 注入；单测以真实 git 在临时仓库运行
（零网络、零真实模型），CI 编排单测以 fake runner 注入。

注意：本模块刻意不使用 ``from __future__ import annotations``——单元测试经
importlib 按路径加载本模块（未注册 sys.modules），与 sidecar_manager.py 同一约束。
"""

import argparse
import concurrent.futures
import hashlib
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
# LMR3：验证遍 + 报告聚合器（§3.4 验证 prompt / §3.5 报告与裁决流 / §3.7 失败处理）
# ---------------------------------------------------------------------------

FINDINGS_FENCE = "lmr-findings"
VALIDATION_FENCE = "lmr-validation"
SEVERITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
P01_SEVERITIES = frozenset({"P0", "P1"})
MAX_P3_PER_UNIT = 5  # REVIEW.md 口径：单次 review 最多 5 条 P3
MAX_CONCURRENT_VALIDATION = 4  # D6：pass 1 与验证实例共用槽位上限
DEFAULT_VALIDATE_TIMEOUT = 1200

# 单位状态（§3.5 总览表口径；失败类状态必须出现在总览表，不静默缺失）。
UNIT_LGTM = "LGTM"
UNIT_NEEDS_FIX = "需修复"
UNIT_FAILED = "失败"
UNIT_TIMEOUT = "超时"
UNIT_PARSE_FAILED = "解析失败"
UNIT_LAUNCH_FAILED = "启动失败"

# 验证状态（§3.5：已确认 / 已降级 / 未验证；验证实例失败 → 验证失败；rejected 进附录）。
VAL_CONFIRMED = "已确认"
VAL_DOWNGRADED = "已降级"
VAL_UNVERIFIED = "未验证"
VAL_FAILED = "验证失败"
VAL_REJECTED = "rejected"

# 脱敏模式（§3.5 写盘前最后防线）：命中即替换为 *** 并在报告头告警。
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9][A-Za-z0-9_\-]*"),
    re.compile(r"Bearer\s+\S+"),
    re.compile(r"apiKey"),
)
SECRET_FIELD_NAMES = ("title", "file", "commit", "description", "rule_source", "suggested_fix")
FINDING_FIELD_NAMES = SECRET_FIELD_NAMES + ("line",)


class FindingsParseError(RuntimeError):
    """raw.jsonl / validate-raw.jsonl 的结构化块缺失或 JSON 非法（§3.7：记解析失败）。"""


def _fenced_blocks(text: str, tag: str) -> list[str]:
    """提取全部 ```<tag> 围栏块；末尾缺闭合围栏时容忍到文本结束。"""
    return re.findall(r"```" + tag + r"[ \t]*\r?\n(.*?)(?:```|\Z)", text, re.DOTALL)


def extract_final_text(event: object) -> "str | None":
    """从单行 stream-json 事件取 completion.finalText（宽容兼容顶层与嵌套落点）。"""
    if not isinstance(event, dict):
        return None
    kind = event.get("type") or event.get("event")
    if str(kind or "") != "completion":
        return None
    for holder in (event, event.get("completion")):
        if isinstance(holder, dict) and isinstance(holder.get("finalText"), str):
            return holder["finalText"]
    return None


def extract_usage(event: object) -> "dict | None":
    if not isinstance(event, dict):
        return None
    for holder in (event, event.get("completion")):
        if isinstance(holder, dict) and isinstance(holder.get("usage"), dict):
            return holder["usage"]
    return None


def extract_findings(final_text: str) -> list[dict]:
    """取**最后一个** ```lmr-findings 围栏 JSON 数组（D11）；无块或非法 → 解析失败。"""
    blocks = _fenced_blocks(final_text, FINDINGS_FENCE)
    if not blocks:
        raise FindingsParseError("最终回复中无 lmr-findings 结构化块")
    try:
        data = json.loads(blocks[-1])
    except ValueError as exc:
        raise FindingsParseError(f"lmr-findings JSON 非法：{exc}") from exc
    if not isinstance(data, list):
        raise FindingsParseError("lmr-findings 块不是 JSON 数组")
    findings: list[dict] = []
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise FindingsParseError(f"第 {i} 个元素不是对象")
        severity = str(item.get("severity") or "").upper()
        if severity not in SEVERITY_ORDER:
            raise FindingsParseError(f"第 {i} 个元素 severity 非法：{severity!r}")
        line = item.get("line")
        findings.append({
            "severity": severity,
            "title": str(item.get("title") or ""),
            "file": str(item.get("file") or ""),
            "line": line if isinstance(line, int) else None,
            "commit": str(item.get("commit") or ""),
            "description": str(item.get("description") or ""),
            "rule_source": str(item.get("rule_source") or ""),
            "suggested_fix": str(item.get("suggested_fix") or ""),
        })
    return findings


def extract_validation(final_text: str) -> list[dict]:
    """解析 ```lmr-validation 围栏 JSON 数组（D9）；无块或非法 → 解析失败。"""
    blocks = _fenced_blocks(final_text, VALIDATION_FENCE)
    if not blocks:
        raise FindingsParseError("验证实例最终回复中无 lmr-validation 结构化块")
    try:
        data = json.loads(blocks[-1])
    except ValueError as exc:
        raise FindingsParseError(f"lmr-validation JSON 非法：{exc}") from exc
    if not isinstance(data, list):
        raise FindingsParseError("lmr-validation 块不是 JSON 数组")
    verdicts: list[dict] = []
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise FindingsParseError(f"第 {i} 个元素不是对象")
        verdict = str(item.get("verdict") or "").lower()
        if verdict not in {"confirmed", "rejected", "downgraded"}:
            raise FindingsParseError(f"第 {i} 个元素 verdict 非法：{verdict!r}")
        new_severity = str(item.get("new_severity") or "").upper()
        verdicts.append({
            "candidate_index": item.get("candidate_index"),
            "verdict": verdict,
            "new_severity": new_severity if new_severity in SEVERITY_ORDER else None,
            "reason": str(item.get("reason") or ""),
        })
    return verdicts


def _normalize_path(path: object) -> str:
    s = str(path or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    return s.lstrip("/")


def _normalize_title(title: object) -> str:
    return re.sub(r"\s+", " ", str(title or "")).strip()


def fingerprint_of(task_id: str, file: str, title: str) -> str:
    """fingerprint = sha1(任务ID + 规范化文件路径 + 规范化标题) 前 8 位（§3.5 机器层）。"""
    payload = f"{task_id}|{_normalize_path(file)}|{_normalize_title(title)}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:8]


def redact_text(text: str) -> "tuple[str, int]":
    """脱敏扫描：sk- 前缀 / Bearer <token> / apiKey 命中替换为 ***，返回 (文本, 命中数)。"""
    total = 0
    for pattern in SECRET_PATTERNS:
        text, count = pattern.subn("***", text)
        total += count
    return text, total


def redact_finding(finding: dict) -> int:
    count = 0
    for key in SECRET_FIELD_NAMES:
        value = finding.get(key)
        if isinstance(value, str) and value:
            finding[key], hits = redact_text(value)
            count += hits
    return count


# ---------------------------------------------------------------------------
# LMR3：单位解析（raw.jsonl → findings / 状态，§3.7）
# ---------------------------------------------------------------------------

def _read_json_file(path: Path) -> "dict | None":
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _last_completion(raw_text: str) -> "tuple[str | None, dict | None]":
    final_text: "str | None" = None
    usage: "dict | None" = None
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        text = extract_final_text(event)
        if text is not None:
            final_text = text  # 取最后一个 completion 事件
        found_usage = extract_usage(event)
        if found_usage is not None:
            usage = found_usage
    return final_text, usage


def parse_unit_raw(run_dir: Path, unit_id: str) -> dict:
    """解析单单位产物，产出初始状态与 pass 1 发现（失败类判定见 §3.7）。

    status 为 None 表示「待定」——需等验证合并后按 P0/P1 内容最终定级
    （LGTM / 需修复）；失败类状态（失败/超时/解析失败/启动失败）在此定死。
    """
    unit_dir = run_dir / "units" / unit_id
    exit_info = _read_json_file(unit_dir / "exit.json")
    raw_text = _read_text_file(unit_dir / "raw.jsonl")
    state: dict = {
        "unit_id": unit_id,
        "exit": exit_info,
        "raw_present": bool(raw_text.strip()),
        "findings": [],
        "candidates": [],
        "rejected": [],
        "parse_error": "",
        "usage": None,
        "p3_truncated": 0,
        "status": None,
    }
    if exit_info is None and not state["raw_present"]:
        state["status"] = UNIT_LAUNCH_FAILED
        return state
    failure_status = None
    if exit_info is not None:
        if exit_info.get("timed_out"):
            failure_status = UNIT_TIMEOUT
        elif exit_info.get("exit_code") not in (0, None):
            failure_status = UNIT_FAILED
    if state["raw_present"]:
        final_text, usage = _last_completion(raw_text)
        state["usage"] = usage
        if final_text is None:
            state["parse_error"] = "raw.jsonl 中无 completion.finalText"
        else:
            try:
                state["findings"] = extract_findings(final_text)
            except FindingsParseError as exc:
                state["parse_error"] = str(exc)
    if failure_status is not None:
        state["status"] = failure_status
    elif state["parse_error"]:
        state["status"] = UNIT_PARSE_FAILED
    return state


# ---------------------------------------------------------------------------
# LMR3：验证遍（D9，§3.4 验证 prompt / §3.5 合并规则）
# ---------------------------------------------------------------------------

def build_validate_prompt(state: dict) -> str:
    """§3.4 验证 prompt：输入 = pass 1 的 P0/P1 候选 JSON + 同一 commit 列表。"""
    lines: list[str] = [f"# 验证遍：任务 {state['task_id']}（P0/P1 候选二次验证）", ""]
    lines.append("## 审查对象")
    spec_note = f"（规格 `{state['spec_path']}`）" if state.get("spec_path") else ""
    lines.append(f"任务 `{state['task_id']}`{spec_note}。")
    if state.get("commits"):
        lines.append("commit 列表（以 `git show <sha>` 为 diff 来源；快照中其他代码仅作上下文，不对未列出的 commit 提发现）：")
        for commit in state["commits"]:
            lines.append(f"- `{commit.get('sha', '')} {commit.get('subject', '')}`")
    lines.append("")
    lines.append("## 待验证候选（pass 1 的 P0/P1）")
    lines.append("```json")
    lines.append(json.dumps(
        [{k: cand.get(k) for k in FINDING_FIELD_NAMES + ("candidate_index",)} for cand in state["candidates"]],
        ensure_ascii=False, indent=2,
    ))
    lines.append("```")
    lines.append("")
    lines.append("## 方法")
    lines.append("逐条复现论证：在快照中核对候选对应 commit 的 diff 与相关代码，判定：")
    lines.append("- `confirmed`：问题真实存在，维持级别；")
    lines.append("- `rejected`：问题不存在或为误报；")
    lines.append("- `downgraded`：问题存在但级别应下调（给出 `new_severity`）。")
    lines.append("")
    lines.append("## 边界")
    lines.append("不读 `.env*`、`~` 下任何文件、`data/`、`logs/`；不修改文件；不在输出中复述任何密钥或令牌。")
    lines.append("")
    lines.append("## 输出")
    lines.append("最终回复末尾一个 ```lmr-validation 围栏 JSON 数组，元素字段：")
    lines.append('`{"candidate_index": <候选下标>, "verdict": "confirmed|rejected|downgraded", '
                 '"new_severity": "P0|P1|P2|P3（仅 downgraded 需要）", "reason": "<中文理由>"}`；')
    lines.append("无候选可验证时输出 `[]`。")
    return "\n".join(lines) + "\n"


def subprocess_validation_worker(run_dir: Path, unit_id: str, timeout: int) -> int:
    """共享契约：Python subprocess 直接调 worker --phase validate（不经过 rex 槽位）。"""
    cmd = [
        sys.executable, str(Path(__file__).resolve()), "worker",
        "--run-dir", str(run_dir), "--unit", unit_id,
        "--phase", "validate", "--timeout", str(timeout),
    ]
    return subprocess.call(cmd)


def launch_validation_workers(
    run_dir: Path,
    unit_ids: list[str],
    timeout: int,
    runner: "Callable[[Path, str, int], int] | None" = None,
    max_concurrent: int = MAX_CONCURRENT_VALIDATION,
) -> dict[str, int]:
    """并发启动验证实例（≤4 槽位，D6）；runner 可注入（单测以 fake 替换）。"""
    runner = runner or subprocess_validation_worker
    results: dict[str, int] = {}
    workers = max(1, min(max_concurrent, len(unit_ids)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(runner, run_dir, unit_id, timeout): unit_id for unit_id in unit_ids}
        for future, unit_id in futures.items():
            try:
                results[unit_id] = future.result()
            except Exception as exc:  # noqa: BLE001 — runner 异常按实例失败处理，不中断聚合
                print(f"警告：验证实例 {unit_id} 启动异常：{exc}", file=sys.stderr)
                results[unit_id] = -1
    return results


def merge_validation(state: dict, run_dir: Path, launched: bool, worker_code: "int | None" = None) -> None:
    """解析 validate-raw.jsonl 的 lmr-validation 块并合并结论（§3.5）。

    - 实例失败（非零退出 / 超时 / 块缺失或非法）→ 全部候选保留原级别标「验证失败」。
    - confirmed 保留 / rejected 进附录 / downgraded 按新级别入正文。
    - 纯解析模式下无 validate-raw.jsonl → 「未验证」。
    """
    unit_dir = run_dir / "units" / state["unit_id"]
    raw_text = _read_text_file(unit_dir / "validate-raw.jsonl")
    verdicts: list[dict] = []
    parse_ok = False
    parse_error = ""
    if raw_text.strip():
        final_text, _ = _last_completion(raw_text)
        if final_text is None:
            parse_error = "validate-raw.jsonl 中无 completion.finalText"
        else:
            try:
                verdicts = extract_validation(final_text)
                parse_ok = True
            except FindingsParseError as exc:
                parse_error = str(exc)
    instance_status = "未运行"
    if launched:
        ok = worker_code == 0
        exit_info = _read_json_file(unit_dir / "exit.json")
        if exit_info is not None:
            if exit_info.get("timed_out"):
                ok = False
            elif exit_info.get("exit_code") not in (0, None):
                ok = False
        if not ok or not parse_ok:
            instance_status = "失败"
        else:
            instance_status = "成功"
    elif raw_text.strip():
        instance_status = "成功" if parse_ok else "失败"
    state["validation"] = {"instance_status": instance_status, "verdicts": verdicts,
                           "parse_error": parse_error}
    if not state["candidates"]:
        return
    if instance_status == "未运行":
        for cand in state["candidates"]:
            cand["validation_status"] = VAL_UNVERIFIED
        return
    if not (parse_ok and instance_status == "成功"):
        for cand in state["candidates"]:
            cand["validation_status"] = VAL_FAILED
        return
    by_index: dict[int, dict] = {}
    for verdict in verdicts:
        index = verdict.get("candidate_index")
        if isinstance(index, int) and index not in by_index:
            by_index[index] = verdict
    for cand in state["candidates"]:
        verdict = by_index.get(cand.get("candidate_index"))
        if verdict is None:
            cand["validation_status"] = VAL_UNVERIFIED
            continue
        cand["validation_reason"] = verdict["reason"]
        if verdict["verdict"] == "confirmed":
            cand["validation_status"] = VAL_CONFIRMED
        elif verdict["verdict"] == "rejected":
            cand["validation_status"] = VAL_REJECTED
        elif verdict["verdict"] == "downgraded" and verdict["new_severity"]:
            cand["severity"] = verdict["new_severity"]
            cand["validation_status"] = VAL_DOWNGRADED
        else:
            cand["validation_status"] = VAL_FAILED
    kept: list[dict] = []
    for finding in state["findings"]:
        if finding.get("validation_status") == VAL_REJECTED:
            state["rejected"].append(finding)  # 附录：保留原级别与理由
        else:
            kept.append(finding)
    state["findings"] = kept


def truncate_p3(state: dict) -> None:
    """P3 按单位截断至 5 条（REVIEW.md 口径），超出数在总览表备注（§3.5）。"""
    p3 = [f for f in state["findings"] if f["severity"] == "P3"]
    if len(p3) <= MAX_P3_PER_UNIT:
        return
    keep_ids = {id(f) for f in p3[:MAX_P3_PER_UNIT]}
    state["findings"] = [f for f in state["findings"] if f["severity"] != "P3" or id(f) in keep_ids]
    state["p3_truncated"] = len(p3) - MAX_P3_PER_UNIT


# ---------------------------------------------------------------------------
# LMR3：去重、稳定 ID 与 report.md（§3.5）
# ---------------------------------------------------------------------------

def dedup_findings(states: list[dict]) -> list[dict]:
    """跨单位去重：同指纹，或同文件且行号相距 ≤3 且同级别 → 合并保留最高级别。"""
    merged: list[dict] = []
    for state in states:
        for finding in state["findings"]:
            norm_file = _normalize_path(finding["file"])
            target = None
            for entry in merged:
                if finding["fingerprint"] in entry["members"]:
                    target = entry
                    break
                if (
                    norm_file
                    and entry["norm_file"] == norm_file
                    and isinstance(entry["line"], int)
                    and isinstance(finding["line"], int)
                    and abs(entry["line"] - finding["line"]) <= 3
                    and entry["severity"] == finding["severity"]
                ):
                    target = entry
                    break
            if target is None:
                merged.append({
                    "severity": finding["severity"], "title": finding["title"],
                    "file": finding["file"], "line": finding["line"],
                    "commit": finding["commit"], "description": finding["description"],
                    "rule_source": finding["rule_source"], "suggested_fix": finding["suggested_fix"],
                    "fingerprint": finding["fingerprint"], "norm_file": norm_file,
                    "validation_status": finding.get("validation_status", VAL_UNVERIFIED),
                    "validation_reason": finding.get("validation_reason", ""),
                    "sources": [state["unit_id"]], "primary_unit": state["unit_id"],
                    "members": [finding["fingerprint"]], "id": "",
                })
                continue
            if state["unit_id"] not in target["sources"]:
                target["sources"].append(state["unit_id"])
            target["members"].append(finding["fingerprint"])
            if SEVERITY_ORDER[finding["severity"]] < SEVERITY_ORDER[target["severity"]]:
                # 更高级别的成员成为代表（其指纹与验证状态随之代表本组）
                for key in ("severity", "title", "file", "line", "commit", "description",
                            "rule_source", "suggested_fix", "fingerprint", "norm_file",
                            "validation_status", "validation_reason"):
                    target[key] = finding[key]
                target["primary_unit"] = state["unit_id"]
    return merged


def load_prior_id_map(prior_dir: Path, current_run: Path) -> "tuple[dict[str, str], dict[str, int]]":
    """扫既往运行的 findings.json，得 (指纹→稳定 ID, 各任务已用最大编号)。"""
    id_map: dict[str, str] = {}
    max_nn: dict[str, int] = {}
    if not prior_dir.is_dir():
        return id_map, max_nn
    for path in sorted(prior_dir.glob("*/units/*/findings.json")):
        # parents: [单位目录, units, 运行目录, prior_dir, ...]；当前运行自己的产物不是「既往」
        if len(path.parents) > 3 and path.parents[2] == current_run:
            continue
        data = _read_json_file(path)
        if data is None:
            continue
        for finding in data.get("findings") or []:
            if not isinstance(finding, dict):
                continue
            fp, fid = finding.get("fingerprint"), finding.get("id")
            if isinstance(fp, str) and isinstance(fid, str) and fp and fid:
                id_map.setdefault(fp, fid)
                match = re.match(r"^R-(.+)-(\d+)$", fid)
                if match:
                    task_key = match.group(1)
                    max_nn[task_key] = max(max_nn.get(task_key, 0), int(match.group(2)))
    return id_map, max_nn


def assign_stable_ids(merged: list[dict], id_map: dict[str, str], max_nn: dict[str, int]) -> None:
    """稳定 ID `R-<任务ID>-NN`：同指纹沿用既往 ID，新指纹在该任务下顺延（§3.5）。"""
    for entry in merged:
        reused = next((id_map[fp] for fp in entry["members"] if fp in id_map), None)
        if reused is not None:
            entry["id"] = reused
            continue
        task = entry["primary_unit"]
        nn = max_nn.get(task, 0) + 1
        max_nn[task] = nn
        entry["id"] = f"R-{task}-{nn:02d}"
        for fp in entry["members"]:
            id_map.setdefault(fp, entry["id"])


def _manifest_value(manifest: dict, plan: dict, keys: tuple[str, ...], default: str = "未知") -> str:
    for source in (manifest, plan):
        for key in keys:
            value = source.get(key)
            if value not in (None, ""):
                return str(value)
    return default


def _finding_line_text(finding: dict) -> str:
    return f"`{finding['file']}:{finding['line']}`" if finding["line"] is not None else f"`{finding['file']}`"


VAL_LABELS = {VAL_CONFIRMED: "已确认", VAL_DOWNGRADED: "已降级", VAL_UNVERIFIED: "未验证",
              VAL_FAILED: "验证失败", VAL_REJECTED: "rejected"}


def _val_label(status: str) -> str:
    return VAL_LABELS.get(status, status)


def render_report(
    run_dir: Path,
    manifest: dict,
    plan: dict,
    states: list[dict],
    merged: list[dict],
) -> str:
    """§3.5 人读层：运行信息 / 总览表 / 发现正文 / 附录；语言中文（D7）。

    脱敏告警由调用方在全文扫描定数后插入（避免告警行自身被模式命中）。
    """
    run_id = str(manifest.get("run_id") or run_dir.name)
    rng = _manifest_value(manifest, plan, ("range",))
    base_sha = _manifest_value(manifest, plan, ("base_sha",))
    head_sha = _manifest_value(manifest, plan, ("head_sha",))
    model = _manifest_value(manifest, plan, ("model", "model_id"))
    effort = _manifest_value(manifest, plan, ("effort", "-r", "reasoning_effort"))
    droid_version = _manifest_value(manifest, plan, ("droid_version", "droid"))
    rex_version = _manifest_value(manifest, plan, ("rex_version", "rex"))
    prompt_sha = _manifest_value(manifest, plan, ("prompt_sha256", "prompt_template_sha256"))

    lines: list[str] = [f"# 本地多 Agent Review 报告（{run_id}）", ""]
    lines.append("## 运行信息")
    lines.append("")
    lines.append("| 项 | 值 |")
    lines.append("|----|----|")
    lines.append(f"| run_id | {run_id} |")
    lines.append(f"| 范围 | `{rng}`（base `{base_sha}` → head `{head_sha}`） |")
    lines.append(f"| 模型 | {model}（-r {effort}） |")
    lines.append(f"| droid 版本 | {droid_version} |")
    lines.append(f"| rex 版本 | {rex_version} |")
    lines.append(f"| prompt 模板 sha256 | `{prompt_sha}` |")
    lines.append("")

    lines.append("## 总览表")
    lines.append("")
    lines.append("| 单位 | commit 数 | P0 | P1 | P2 | P3 | 状态 | 原始输出 | 备注 |")
    lines.append("|------|-----------|----|----|----|----|------|----------|------|")
    for state in states:
        counts = {s: 0 for s in SEVERITY_ORDER}
        for finding in state["findings"]:
            counts[finding["severity"]] += 1
        raw_rel = f"units/{state['unit_id']}/raw.jsonl"
        raw_cell = f"`{raw_rel}`" if state["raw_present"] else "—"
        notes = []
        if state.get("p3_truncated"):
            notes.append(f"P3 截断 {state['p3_truncated']} 条")
        if state.get("parse_error"):
            notes.append(state["parse_error"])
        if state.get("validation", {}).get("instance_status") == "失败":
            notes.append("验证实例失败")
        lines.append(
            f"| {state['unit_id']} | {len(state.get('commits') or [])} "
            f"| {counts['P0']} | {counts['P1']} | {counts['P2']} | {counts['P3']} "
            f"| {state['status']} | {raw_cell} | {'；'.join(notes)} |"
        )
    lines.append("")

    lines.append("## 发现正文")
    lines.append("")
    if merged:
        lines.append("| 稳定 ID | 级别 | 标题 | 位置 | 来源单位 | rule_source | 验证状态 | 裁决 |")
        lines.append("|---------|------|------|------|----------|-------------|----------|------|")
        for entry in merged:
            sources = "、".join(entry["sources"])
            lines.append(
                f"| {entry['id']} | {entry['severity']} | {entry['title']} "
                f"| {_finding_line_text(entry)} | {sources} | {entry['rule_source']} "
                f"| {_val_label(entry['validation_status'])} | |"
            )
        lines.append("")
        for entry in merged:
            lines.append(f"#### {entry['id']} 详情")
            lines.append("")
            if entry["commit"]:
                lines.append(f"- commit：`{entry['commit']}`")
            lines.append(f"- 描述：{entry['description']}")
            if entry["suggested_fix"]:
                lines.append(f"- 建议修复：{entry['suggested_fix']}")
            if entry.get("validation_reason"):
                lines.append(f"- 验证理由：{entry['validation_reason']}")
            lines.append("- 裁决：（待人工填写：fix-now / fix-later / won't-fix(理由)）")
            lines.append("")
    else:
        lines.append("（无发现）")
        lines.append("")

    lines.append("## 附录")
    lines.append("")
    lines.append("### 验证 rejected 候选")
    lines.append("")
    rejected_rows = [
        (state["unit_id"], finding)
        for state in states
        for finding in state["rejected"]
    ]
    if rejected_rows:
        lines.append("| 单位 | 级别 | 标题 | 理由 |")
        lines.append("|------|------|------|------|")
        for unit_id, finding in rejected_rows:
            lines.append(f"| {unit_id} | {finding['severity']} | {finding['title']} "
                         f"| {finding.get('validation_reason', '')} |")
    else:
        lines.append("（无）")
    lines.append("")
    lines.append("### 未归属 commit")
    lines.append("")
    unattributed = plan.get("unattributed") if isinstance(plan.get("unattributed"), list) else []
    if unattributed:
        for item in unattributed:
            if isinstance(item, dict):
                lines.append(f"- `{item.get('sha', '')}` {item.get('subject', '')}（{item.get('note', '')}）")
    else:
        lines.append("（无）")
    lines.append("")
    lines.append("### 待指派（系列级标签）")
    lines.append("")
    series = plan.get("series_pending") if isinstance(plan.get("series_pending"), list) else []
    if series:
        for item in series:
            if isinstance(item, dict):
                lines.append(f"- `{item.get('sha', '')}` [{item.get('tag', '')}] {item.get('subject', '')}")
    else:
        lines.append("（无）")
    lines.append("")
    return "\n".join(lines)


def resolve_unit_sources(run_dir: Path, manifest: dict, plan: dict) -> list[dict]:
    """单位清单：manifest.plan 的 units 为准；缺失时回退扫 units/ 目录。"""
    for source in (plan, manifest):
        units = source.get("units")
        if isinstance(units, list) and units:
            result = []
            for unit in units:
                if isinstance(unit, dict) and unit.get("unit_id"):
                    result.append(unit)
            if result:
                return result
    units_dir = run_dir / "units"
    if not units_dir.is_dir():
        return []
    return [
        {"unit_id": path.name, "task_id": path.name, "commits": []}
        for path in sorted(units_dir.iterdir()) if path.is_dir()
    ]


def write_unit_machine_layer(run_dir: Path, state: dict) -> None:
    """机器层落盘：findings.json（含 fingerprint / 稳定 ID / 验证状态）与 validation.json。"""
    unit_dir = run_dir / "units" / state["unit_id"]
    unit_dir.mkdir(parents=True, exist_ok=True)
    findings_payload = {
        "task_id": state["task_id"],
        "unit_id": state["unit_id"],
        "status": state["status"],
        "parse_error": state["parse_error"],
        "findings": [
            {k: f.get(k) for k in FINDING_FIELD_NAMES + ("fingerprint", "id", "candidate_index",
                                                         "validation_status", "validation_reason")}
            for f in state["findings"]
        ],
        "rejected": [
            {k: f.get(k) for k in FINDING_FIELD_NAMES + ("fingerprint", "candidate_index",
                                                         "validation_status", "validation_reason")}
            for f in state["rejected"]
        ],
    }
    (unit_dir / "findings.json").write_text(
        json.dumps(findings_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if "validation" in state or state["candidates"] or state["rejected"]:
        validation_payload = {
            "task_id": state["task_id"],
            "instance_status": state.get("validation", {}).get("instance_status", "未运行"),
            "verdicts": state.get("validation", {}).get("verdicts", []),
        }
        for verdict in validation_payload["verdicts"]:
            verdict["reason"], _hits = redact_text(str(verdict.get("reason") or ""))
        (unit_dir / "validation.json").write_text(
            json.dumps(validation_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def cmd_report(args: argparse.Namespace, worker_runner=None) -> int:
    run_dir = Path(args.run_dir).resolve()
    if not run_dir.is_dir():
        print(f"错误：run 目录不存在：{run_dir}", file=sys.stderr)
        return 1
    manifest = _read_json_file(run_dir / "manifest.json") or {}
    plan_raw = manifest.get("plan")
    plan = plan_raw if isinstance(plan_raw, dict) else {}

    redaction_count = 0
    states: list[dict] = []
    for source in resolve_unit_sources(run_dir, manifest, plan):
        unit_id = str(source["unit_id"])
        state = parse_unit_raw(run_dir, unit_id)
        state["task_id"] = str(source.get("task_id") or unit_id)
        state["commits"] = source.get("commits") if isinstance(source.get("commits"), list) else []
        state["spec_path"] = str(source.get("spec_path") or "")
        for finding in state["findings"]:
            finding["fingerprint"] = fingerprint_of(state["task_id"], finding["file"], finding["title"])
            redaction_count += redact_finding(finding)
        state["candidates"] = [f for f in state["findings"] if f["severity"] in P01_SEVERITIES]
        for index, cand in enumerate(state["candidates"]):
            cand["candidate_index"] = index
        states.append(state)

    # 验证遍（D9）：仅有 P0/P1 候选的单位；先写 validate-prompt.md，--write-validation 才实跑。
    validation_units = [s for s in states if s["candidates"]]
    for state in validation_units:
        prompt_path = run_dir / "units" / state["unit_id"] / "validate-prompt.md"
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_path.write_text(build_validate_prompt(state), encoding="utf-8")
    worker_codes: dict[str, int] = {}
    if args.write_validation and validation_units:
        worker_codes = launch_validation_workers(
            run_dir, [s["unit_id"] for s in validation_units], args.timeout, worker_runner,
        )
    for state in validation_units:
        merge_validation(state, run_dir, launched=bool(worker_codes),
                         worker_code=worker_codes.get(state["unit_id"]))
        for finding in state["rejected"]:
            redaction_count += redact_finding(finding)

    for state in states:
        truncate_p3(state)

    merged = dedup_findings(states)
    # 发现正文全局按 P0→P3 排序（§3.5）；同级内按来源单位顺序与指纹保持确定性
    unit_order = {s["unit_id"]: i for i, s in enumerate(states)}
    merged.sort(key=lambda e: (
        SEVERITY_ORDER[e["severity"]],
        unit_order.get(e["sources"][0], len(unit_order)),
        e["fingerprint"],
    ))
    prior_dir = Path(args.prior_dir).resolve() if args.prior_dir else run_dir.parent
    id_map, max_nn = load_prior_id_map(prior_dir, run_dir)
    assign_stable_ids(merged, id_map, max_nn)

    # 状态终判：失败类已定死；其余按验证合并后是否仍有 P0/P1 定 LGTM / 需修复。
    for state in states:
        if state["status"] is None:
            has_p01 = any(f["severity"] in P01_SEVERITIES for f in state["findings"])
            state["status"] = UNIT_NEEDS_FIX if has_p01 else UNIT_LGTM
        write_unit_machine_layer(run_dir, state)

    body = render_report(run_dir, manifest, plan, states, merged)
    body, extra_hits = redact_text(body)
    total_hits = redaction_count + extra_hits
    if total_hits > 0:
        head, _, rest = body.partition("\n")
        warning = (
            f"> ⚠ 脱敏告警：检测到 {total_hits} 处疑似密钥内容"
            "（`sk-` 前缀令牌 / `Bearer` 令牌 / `apiKey` 字段），已替换为 `***`。"
        )
        body = f"{head}\n\n{warning}\n{rest}"
    (run_dir / "report.md").write_text(body, encoding="utf-8")

    summary = "、".join(f"{s['unit_id']}={s['status']}" for s in states) or "（无单位）"
    print(f"报告已生成：{run_dir / 'report.md'}")
    print(f"单位状态：{summary}")
    return 0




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

    report = sub.add_parser("report", help="LMR3：验证遍 + 报告聚合器（单一 report.md）")
    report.add_argument("--run-dir", dest="run_dir", required=True, help="运行目录 logs/reviews/<run_id>")
    report.add_argument("--prior-dir", dest="prior_dir", default=None,
                        help="既往运行根目录（默认 run-dir 父目录；扫 findings.json 沿用稳定 ID）")
    report.add_argument("--write-validation", dest="write_validation", action="store_true",
                        help="实际启动验证实例（subprocess 调 worker --phase validate，≤4 并发）；缺省纯解析模式")
    report.add_argument("--timeout", type=int, default=DEFAULT_VALIDATE_TIMEOUT,
                        help=f"验证实例超时秒数（默认 {DEFAULT_VALIDATE_TIMEOUT}）")
    return parser


def main(argv: "list[str] | None" = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "plan":
        return cmd_plan(args)
    if args.command == "report":
        return cmd_report(args)
    parser.error(f"未知子命令：{args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
