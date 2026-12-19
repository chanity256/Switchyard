"""LMR 本地多 Agent 并行 Review 编排脚本（LOCAL_MULTI_AGENT_REVIEW_SPEC）。

LMR1 交付归因引擎与 ``plan`` 子命令：从 commit 范围按 ``[<任务ID>]`` 标签把
代码类 commit（feat/fix/refactor/perf/test）聚合到规格任务表中「已完成」的
任务，形成审查单位；dry-run 清单供人工确认后才进入编排（花 token 前的拦截门）。
LMR2 交付 ``worker``（调 droid exec 的唯一执行单元）与 ``run``（rex / subprocess 双
runner 编排：快照、槽位并发、以 exit.json 判定完成、超时与失败处理、清理快照）；
验证遍编排与报告聚合器（findings/report/validation）属 LMR3，在同一文件追加。

归因为纯规则（D5：LLM 不拥有归因决定权）：可复现、可审计、零 token。
git 调用全部经 :data:`GitRunner` 注入；单测以真实 git 在临时仓库运行
（零网络、零真实模型），CI 编排单测以 fake runner 注入。

注意：本模块刻意不使用 ``from __future__ import annotations``——单元测试经
importlib 按路径加载本模块（未注册 sys.modules），与 sidecar_manager.py 同一约束。
"""

import argparse
import hashlib
import json
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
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
    task_line: str = ""  # 规格任务表中该任务行原文（LMR2 pass 1 prompt 引用；纯增量字段）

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
            "task_line": self.task_line,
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
            task_line=entry.line_text,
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
# LMR2 常量（§3.3 / §3.4 / §3.6 / §3.7）
# ---------------------------------------------------------------------------

DEFAULT_ONLY_TOOLS = "Read,Grep,Glob,LS,Execute"  # §5.1 LMR0 实测白名单
DEFAULT_EFFORT = "high"
DEFAULT_TIMEOUT = 1200
DEFAULT_RUNNER = "rex"
RUNNERS = ("rex", "subprocess")
MAX_SLOTS = 4             # D6：同时运行 ≤4 实例（pass 1 与验证实例共用槽位）
STARTUP_WINDOW_S = 30.0   # §3.3：启动后 30s 内无 started 标记 → 启动失败
WATCHDOG_GRACE_S = 120.0  # worker 自身超时之外，编排器对无 exit.json 悬挂的兜底宽限
MODEL_PROBE_ID = "__lmr_invalid_model_probe__"  # 触发 droid 列出模型清单的非法 id（D2）

STATUS_PENDING = "待运行"
STATUS_FAILED = "失败"
STATUS_TIMEOUT = "超时"
STATUS_STARTUP_FAILED = "启动失败"
STATUS_PARSE_FAILED = "解析失败"  # 由 LMR3 report 阶段判定补写；重跑时同样视为失败类
STATUS_PASS1_DONE = "pass1完成"   # LMR3 report 阶段升级为 LGTM / 需修复 / 解析失败
STATUS_VALIDATE_DONE = "validate完成"
# LMR2 阶段能判定的失败类；--retry-failed 以此圈定重跑单位（§3.7）
FAILED_STATUSES = frozenset({STATUS_FAILED, STATUS_TIMEOUT, STATUS_STARTUP_FAILED, STATUS_PARSE_FAILED})


# ---------------------------------------------------------------------------
# 命令注入层（rex / droid 等 git 之外的命令，与 GitRunner 同形）
# ---------------------------------------------------------------------------

CommandRunner = Callable[[Sequence[str], "Path | None"], GitResult]


def subprocess_command(args: Sequence[str], cwd: "Path | None" = None) -> GitResult:
    proc = subprocess.run(list(args), cwd=cwd, capture_output=True, text=True)
    return GitResult(proc.returncode, proc.stdout, proc.stderr)


# ---------------------------------------------------------------------------
# 模型解析（§3.4 / D2：经 droid 报错输出取清单，不读 ~/.factory/settings.json）
# ---------------------------------------------------------------------------

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_MODEL_ENTRY_RE = re.compile(r"([^\s()]+)\s*\(([^()]+)\)")


def parse_model_list(text: str, display_name: str) -> str:
    """从 droid 报错输出的模型清单中解析目标模型 id。

    条目形如 ``custom:oc-deepseek-v4.1-flash-2 (oc-deepseek-v4.1-flash)``（§5.1）。
    display_name 为完整模型 id 时直接命中；否则按 displayName 精确匹配逐条比对
    （id 带 ``oc-`` 前缀，不能按 ``custom:<displayName>-<index>`` 拼装），
    找不到或多重匹配即 fail-fast。
    """
    cleaned = _ANSI_RE.sub("", text)
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line in cleaned.splitlines():
        for match in _MODEL_ENTRY_RE.finditer(line):
            model_id = match.group(1).strip()
            name = match.group(2).strip()
            if model_id not in seen:
                seen.add(model_id)
                entries.append((model_id, name))
    if not entries:
        raise RuntimeError(
            "无法从 droid 输出解析模型清单（未见任何 <id> (<displayName>) 条目）："
            + cleaned.strip()[:300]
        )
    if display_name in seen:
        return display_name
    matches = [mid for mid, name in entries if name == display_name]
    if not matches:
        listing = ", ".join(f"{name}→{mid}" for mid, name in entries[:20])
        raise RuntimeError(f"模型清单中找不到 displayName「{display_name}」；可用条目：{listing}")
    if len(matches) > 1:
        raise RuntimeError(f"displayName「{display_name}」多重匹配 {matches}，请改用完整模型 id")
    return matches[0]


def resolve_model(
    display_name: str, command: CommandRunner = subprocess_command, cwd: "Path | None" = None
) -> str:
    """调 ``droid exec -m <非法 id> --list-tools`` 从报错输出取清单并解析（D2）。"""
    probe = ["droid", "exec", "-m", MODEL_PROBE_ID, "--list-tools"]
    try:
        result = command(probe, cwd)
    except OSError as exc:
        raise RuntimeError(f"droid 调用失败：{exc}") from exc
    return parse_model_list(f"{result.stdout}\n{result.stderr}", display_name)


# ---------------------------------------------------------------------------
# 执行层：pass 1 prompt 模板与 droid 命令（§3.4）
# ---------------------------------------------------------------------------

PASS1_PROMPT_TEMPLATE = """\
# 代码审查任务：{task_id}

你是只读代码审查员，审查纪律见仓库根目录 REVIEW.md（三遍扫：bugs → security →
与 docs/frozen 规格的一致性；severity P0–P3，P3 每单位最多 5 条）。

## 审查对象
- 任务 `{task_id}`（规格 `{spec_path}` 任务表行原文：{task_line}）
- 需审查 commit（**只审下列 sha**，以 `git show <sha>` 为 diff 来源；快照中其他代码
  仅作上下文，不对未列出的 commit 提发现）：
{commit_list}

## 方法
- 每条发现必须有明确代码依据（文件 + 行），不评空泛风格问题。

## 边界
- 不读 `.env*`、`~` 下任何文件、`data/`、`logs/`。
- 不修改任何文件；不在输出中复述任何密钥或令牌。

## 输出
在最终回复末尾输出一个 ```lmr-findings 围栏的 JSON 数组，元素字段：
`severity`（P0–P3）、`title`、`file`、`line`（整数或 null）、`commit`、`description`、
`rule_source`（REVIEW.md 条目名或规格条款）、`suggested_fix`。描述类字段用中文；
无发现输出 `[]`。
"""


def prompt_template_sha256() -> str:
    return hashlib.sha256(PASS1_PROMPT_TEMPLATE.encode("utf-8")).hexdigest()


def build_pass1_prompt(unit: dict) -> str:
    commit_list = "\n".join(
        f"- `{c['sha']}` ({c.get('type') or '?'}) {c['subject']}" for c in unit.get("commits", [])
    )
    return PASS1_PROMPT_TEMPLATE.format(
        task_id=unit.get("task_id") or unit.get("unit_id", ""),
        spec_path=unit.get("spec_path", ""),
        task_line=unit.get("task_line", ""),
        commit_list=commit_list,
    )


def build_droid_command(
    model_id: str,
    effort: str,
    snapshot_dir: "Path | str",
    prompt_file: "Path | str",
    only_tools: str = DEFAULT_ONLY_TOOLS,
) -> list[str]:
    """§3.4 / §5.1 LMR0 实测命令形态：只读（无 --auto）+ 工具白名单 + stream-json。"""
    return [
        "droid", "exec",
        "-m", model_id,
        "-r", effort,
        "--cwd", str(snapshot_dir),
        "--no-cloud-sync",
        "--only-tools", only_tools,
        "-o", "stream-json",
        "-f", str(prompt_file),
    ]


@dataclass
class DroidOutcome:
    exit_code: int
    timed_out: bool
    duration_s: float


# (命令, stdout 逐行回调, stderr 落盘文件, 超时秒) -> 结果
DroidRunner = Callable[[Sequence[str], "Callable[[str], None]", "Path | None", float], DroidOutcome]


def spawn_droid(
    cmd: Sequence[str], on_line: "Callable[[str], None]", stderr_file: "Path | None", timeout: float
) -> DroidOutcome:
    """真实 droid exec 启动器：stdout 逐行回调、stderr 落盘、超时 kill（§3.3 worker 职责）。"""
    start = time.monotonic()
    with open(stderr_file, "wb") as errfh:
        proc = subprocess.Popen(list(cmd), stdout=subprocess.PIPE, stderr=errfh, text=True)
        lines: "queue.Queue[str | None]" = queue.Queue()

        def reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        timed_out = False
        deadline = start + timeout
        while True:
            if not timed_out and time.monotonic() > deadline:
                timed_out = True
                proc.kill()
            try:
                item = lines.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                break
            on_line(item.rstrip("\n"))
        proc.wait()
        thread.join(timeout=5)
    return DroidOutcome(proc.returncode, timed_out, time.monotonic() - start)


def extract_usage(raw_path: Path) -> "dict | None":
    """从 stream-json 原文提取最后一次 completion 的 usage（§3.4；缺失返回 None）。"""
    try:
        text = raw_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    usage = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        candidate = obj.get("completion") if isinstance(obj.get("completion"), dict) else None
        if candidate is None and obj.get("type") == "completion":
            candidate = obj
        if isinstance(candidate, dict) and isinstance(candidate.get("usage"), dict):
            usage = candidate["usage"]
    return usage


def _print_progress(unit_id: str, line: str) -> None:
    """pane 可视进度：事件类型优先，非 JSON 行截断原样打印（§3.3）。"""
    try:
        obj = json.loads(line)
    except ValueError:
        print(f"[{unit_id}] {line[:120]}", flush=True)
        return
    if not isinstance(obj, dict):
        print(f"[{unit_id}] {str(obj)[:120]}", flush=True)
        return
    completion = obj.get("completion")
    if isinstance(completion, dict) and isinstance(completion.get("finalText"), str):
        print(f"[{unit_id}] completion（finalText {len(completion['finalText'])} 字符）", flush=True)
        return
    etype = obj.get("type") or ("completion" if "completion" in obj else "event")
    detail = ""
    for key in ("tool", "tool_name", "name", "model"):
        value = obj.get(key)
        if isinstance(value, str):
            detail = value
            break
    print(f"[{unit_id}] {etype} {detail}".rstrip(), flush=True)


# ---------------------------------------------------------------------------
# worker 子命令（§3.3 / §3.4：唯一的执行单元，两种 runner 都只负责启动它）
# ---------------------------------------------------------------------------

def _load_manifest(run_dir: Path) -> dict:
    path = run_dir / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError(f"manifest 不存在：{path}（请先运行 run 子命令）")
    except OSError as exc:
        raise RuntimeError(f"manifest 读取失败：{path}（{exc}）")
    except ValueError as exc:
        raise RuntimeError(f"manifest JSON 非法：{path}（{exc}）")
    if not isinstance(data, dict):
        raise RuntimeError(f"manifest 结构非法：{path}")
    return data


def _find_unit_entries(manifest: dict, unit_id: str) -> "tuple[dict, dict]":
    """返回 (plan 中的单位信息（prompt 用）, run 级单位条目（snapshot_dir 等用）)。"""
    plan_units = (manifest.get("plan") or {}).get("units") or []
    plan_unit = next(
        (u for u in plan_units if isinstance(u, dict) and u.get("unit_id") == unit_id), None
    )
    if plan_unit is None:
        raise RuntimeError(f"manifest plan.units 中无单位 {unit_id}")
    run_units = manifest.get("units") or []
    run_unit = next((u for u in run_units if isinstance(u, dict) and u.get("unit_id") == unit_id), {})
    return plan_unit, run_unit


def cmd_worker(args: argparse.Namespace, droid: DroidRunner = spawn_droid) -> int:
    run_dir = Path(args.run_dir).resolve()
    unit_dir = run_dir / "units" / args.unit
    unit_dir.mkdir(parents=True, exist_ok=True)
    phase = args.phase
    try:
        manifest = _load_manifest(run_dir)
        plan_unit, run_unit = _find_unit_entries(manifest, args.unit)
        model_id = manifest.get("model_id")
        if not model_id:
            raise RuntimeError("manifest 缺 model_id（应由 run 子命令解析模型后写入）")
        snapshot_dir = run_unit.get("snapshot_dir")
        if not snapshot_dir:
            raise RuntimeError(f"manifest units 中单位 {args.unit} 缺 snapshot_dir")
        if not Path(snapshot_dir).is_dir():
            raise RuntimeError(
                f"快照目录不存在：{snapshot_dir}（运行已结束并清理？重跑请用 run --retry-failed）"
            )
        effort = manifest.get("effort") or DEFAULT_EFFORT
        only_tools = manifest.get("only_tools") or DEFAULT_ONLY_TOOLS
        if phase == "pass1":
            prompt_file = unit_dir / "prompt.md"
            prompt_file.write_text(build_pass1_prompt(plan_unit), encoding="utf-8")
            raw_path = unit_dir / "raw.jsonl"
        elif phase == "validate":
            prompt_file = unit_dir / "validate-prompt.md"
            if not prompt_file.is_file():
                raise RuntimeError(f"validate prompt 不存在（由 LMR3 生成）：{prompt_file}")
            raw_path = unit_dir / "validate-raw.jsonl"
        else:
            raise RuntimeError(f"未知 phase：{phase}（可选 pass1|validate）")
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    # 先写 started 标记（§3.3：编排器以此判定启动成功），再调 droid exec（只读，无 --auto）
    (unit_dir / "started").write_text(
        datetime.now().isoformat(timespec="seconds"), encoding="utf-8"
    )
    cmd = build_droid_command(model_id, effort, snapshot_dir, prompt_file, only_tools)
    print(
        f"[{args.unit}] {phase} 启动 droid exec：模型 {model_id} / -r {effort} / 超时 {args.timeout}s",
        flush=True,
    )
    with raw_path.open("w", encoding="utf-8") as rawfh:

        def on_line(line: str) -> None:
            rawfh.write(line + "\n")
            rawfh.flush()
            _print_progress(args.unit, line)

        outcome = droid(cmd, on_line, unit_dir / "stderr.log", float(args.timeout))

    usage = extract_usage(raw_path)
    exit_data = {
        "exit_code": outcome.exit_code,
        "timed_out": outcome.timed_out,
        "duration_s": round(outcome.duration_s, 2),
        "phase": phase,
    }
    if usage is not None:
        exit_data["usage"] = usage
    (unit_dir / "exit.json").write_text(
        json.dumps(exit_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"[{args.unit}] {phase} 结束：exit_code={outcome.exit_code} timed_out={outcome.timed_out} "
        f"duration={outcome.duration_s:.1f}s",
        flush=True,
    )
    return 0 if not outcome.timed_out and outcome.exit_code == 0 else 1


# ---------------------------------------------------------------------------
# 编排层：run 子命令（§3.3 / §3.6 / §3.7）
# ---------------------------------------------------------------------------

def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-") or "run"


def _branch_name(git: GitRunner, repo: Path) -> str:
    result = git(["rev-parse", "--abbrev-ref", "HEAD"], repo)
    if result.code == 0 and result.stdout.strip():
        return result.stdout.strip()
    return "HEAD"


def _probe_version(command: CommandRunner, argv: list[str], repo: Path) -> "str | None":
    try:
        result = command(argv, repo)
    except Exception:
        return None
    if result.code == 0 and result.stdout.strip():
        return result.stdout.strip().splitlines()[0][:80]
    return None


def _write_manifest(run_dir: Path, manifest: dict) -> None:
    # tmp + replace 原子写：防 Ctrl-C 落在写盘中途损坏 manifest（LMR3/重跑都要读它）
    tmp = run_dir / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(run_dir / "manifest.json")


def _set_unit_status(run_dir: Path, manifest: dict, unit_id: str, status: str) -> None:
    for unit in manifest.get("units", []):
        if isinstance(unit, dict) and unit.get("unit_id") == unit_id:
            unit["status"] = status
    _write_manifest(run_dir, manifest)


def _interpret_exit(exit_path: Path, phase: str) -> str:
    try:
        data = json.loads(exit_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return STATUS_FAILED  # exit.json 损坏按失败处理，不静默
    if not isinstance(data, dict):
        return STATUS_FAILED
    if data.get("timed_out"):
        return STATUS_TIMEOUT
    if data.get("exit_code") != 0:
        return STATUS_FAILED
    return STATUS_PASS1_DONE if phase == "pass1" else STATUS_VALIDATE_DONE


def parse_rex_session(text: str) -> str:
    """从 ``rex new --json`` 输出解析 session_id（Rex 指南：``.session_id``）。"""
    sid = None
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            sid = data.get("session_id")
    except ValueError:
        pass
    if not sid:
        match = re.search(r'"session_id"\s*:\s*"([^"]+)"', text)
        sid = match.group(1) if match else None
    if not sid:
        raise RuntimeError(f"无法从 rex new 输出解析 session_id：{text.strip()[:200]}")
    return str(sid)


@dataclass
class _ActiveUnit:
    unit_id: str
    phase: str
    unit_dir: Path
    launched_at: float
    startup_deadline: float
    # 字段注解不可加引号：单测经 importlib 按路径加载本模块（未注册 sys.modules），
    # 带引号的字段注解会触发 dataclasses._is_type 的 sys.modules 回查而崩溃。
    proc: object | None = None  # subprocess runner 的 worker 进程句柄（rex runner 无）
    started_at: float | None = None
    watchdog_deadline: float | None = None


# subprocess runner 的 worker 启动器：(命令, cwd) -> Popen 句柄
WorkerSpawner = Callable[[Sequence[str], Path], "object"]
# events 记录进程启动器（rex）：(命令, events.jsonl 路径) -> 进程句柄
EventsStarter = Callable[[Sequence[str], Path], "object"]


def subprocess_spawn_worker(cmd: Sequence[str], cwd: Path) -> "object":
    return subprocess.Popen(list(cmd), cwd=str(cwd))


def default_start_events(cmd: Sequence[str], events_file: Path) -> "object":
    fh = open(events_file, "ab")
    proc = subprocess.Popen(list(cmd), stdout=fh, stderr=subprocess.DEVNULL)
    proc.__lmr_events_fh = fh  # type: ignore[attr-defined]  # 随进程句柄一起回收
    return proc


def _stop_events(proc: "object | None") -> None:
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        pass
    fh = getattr(proc, "__lmr_events_fh", None)
    if fh is not None:
        try:
            fh.close()
        except Exception:
            pass


def _reap(proc: "object | None") -> None:
    if proc is None:
        return
    try:
        proc.wait(timeout=10)
    except Exception:
        pass


def _execute_run(
    repo: Path,
    run_dir: Path,
    manifest: dict,
    units: list[dict],
    runner: str,
    timeout: float,
    keep_worktrees: bool,
    git: GitRunner,
    command: CommandRunner,
    spawn_worker: WorkerSpawner,
    start_events: EventsStarter,
    poll_interval: float,
    startup_window: float,
    watchdog_grace: float,
    time_func: Callable[[], float],
    sleep_func: Callable[[float], None],
) -> int:
    """快照 → 启动 → 轮询 → 清理（fresh 与 --retry-failed 共用）。返回 0 / 130（中断）。"""
    snapshot_root = Path(manifest["snapshot_root"])
    created_dirs: list[Path] = []
    launchable: list[dict] = []
    for unit in units:
        unit_id = unit["unit_id"]
        unit["status"] = STATUS_PENDING
        snap = snapshot_root / unit_id
        if snap.exists():
            # 上次中断 / 崩溃残留：先强制移除再重建，避免 worktree add 撞目录
            git(["worktree", "remove", "--force", str(snap)], repo)
        result = git(["worktree", "add", "--detach", str(snap), unit["snapshot_sha"]], repo)
        if result.code != 0:
            print(f"[{unit_id}] 快照创建失败：{result.stderr.strip()}", file=sys.stderr)
            _set_unit_status(run_dir, manifest, unit_id, STATUS_STARTUP_FAILED)
            continue
        unit["snapshot_dir"] = str(snap)
        created_dirs.append(snap)
        launchable.append(unit)
    manifest["started_at"] = datetime.now().isoformat(timespec="seconds")
    _write_manifest(run_dir, manifest)

    session_id = None
    events_proc = None
    events_file = run_dir / "events.jsonl"
    script_path = str(REPO_ROOT / "scripts" / "review_commits.py")

    def worker_cmd(unit_id: str) -> list[str]:
        return [
            sys.executable, script_path, "worker",
            "--run-dir", str(run_dir),
            "--unit", unit_id,
            "--phase", "pass1",
            "--timeout", str(int(timeout)),
        ]

    def launch(unit: dict) -> "_ActiveUnit | None":
        unit_id = unit["unit_id"]
        unit_dir = run_dir / "units" / unit_id
        for stale in ("exit.json", "started"):
            path = unit_dir / stale
            if path.exists():
                path.unlink()
        now = time_func()
        if runner == "rex":
            cmd = [
                "rex", "run", "-s", session_id, "-c", str(repo),
                "--label", unit.get("task_id") or unit_id, "--focus=false", "--json",
                "--", *worker_cmd(unit_id),
            ]
            result = command(cmd, repo)
            if result.code != 0:
                print(f"[{unit_id}] rex run 启动失败：{result.stderr.strip()}", file=sys.stderr)
                _set_unit_status(run_dir, manifest, unit_id, STATUS_STARTUP_FAILED)
                return None
            return _ActiveUnit(unit_id, "pass1", unit_dir, now, now + startup_window)
        proc = spawn_worker(worker_cmd(unit_id), repo)
        return _ActiveUnit(unit_id, "pass1", unit_dir, now, now + startup_window, proc=proc)

    interrupted = False
    interrupted_units: list[str] = []
    pending = deque(launchable)
    active: dict[str, _ActiveUnit] = {}
    try:
        if runner == "rex":
            result = command(
                ["rex", "new", f"lmr-{manifest['run_id']}", "-c", str(repo), "--json"], repo
            )
            if result.code != 0:
                print(f"错误：rex new 失败：{result.stderr.strip()}", file=sys.stderr)
                return 1  # finally 统一清理快照
            session_id = parse_rex_session(result.stdout)
            try:
                # 事件记录必须早于第一个 tab（§3.3）；只作可视与留档，失败不影响主链路
                events_proc = start_events(["rex", "events", "-s", session_id, "--json"], events_file)
            except OSError as exc:
                print(f"警告：events 记录启动失败（仅影响可视与留档）：{exc}", file=sys.stderr)
                events_proc = None

        while pending or active:
            now = time_func()
            for unit_id, au in list(active.items()):
                started_path = au.unit_dir / "started"
                exit_path = au.unit_dir / "exit.json"
                if au.started_at is None and started_path.is_file():
                    au.started_at = now
                    au.watchdog_deadline = now + timeout + watchdog_grace
                if exit_path.is_file():
                    # §3.3：完成判定以 exit.json 为唯一真相，事件不作判定
                    _set_unit_status(run_dir, manifest, unit_id, _interpret_exit(exit_path, au.phase))
                    _reap(au.proc)
                    active.pop(unit_id)
                    continue
                started_seen = au.started_at is not None or started_path.is_file()
                proc_dead = au.proc is not None and au.proc.poll() is not None
                if proc_dead and au.proc.returncode != 0 and not started_seen:
                    _set_unit_status(run_dir, manifest, unit_id, STATUS_STARTUP_FAILED)
                    _reap(au.proc)
                    active.pop(unit_id)
                    continue
                if not started_seen and now > au.startup_deadline:
                    print(
                        f"[{unit_id}] {startup_window:.0f}s 内未见 started 标记，记启动失败",
                        file=sys.stderr,
                    )
                    if au.proc is not None:
                        au.proc.terminate()
                    _reap(au.proc)
                    _set_unit_status(run_dir, manifest, unit_id, STATUS_STARTUP_FAILED)
                    active.pop(unit_id)
                    continue
                if started_seen and au.watchdog_deadline is not None and now > au.watchdog_deadline:
                    print(
                        f"[{unit_id}] 超过 worker 超时 +{watchdog_grace:.0f}s 仍无 exit.json，记超时",
                        file=sys.stderr,
                    )
                    if au.proc is not None:
                        au.proc.terminate()
                    _reap(au.proc)
                    _set_unit_status(run_dir, manifest, unit_id, STATUS_TIMEOUT)
                    active.pop(unit_id)
                    continue
            while len(active) < MAX_SLOTS and pending:
                au = launch(pending.popleft())
                if au is not None:
                    active[au.unit_id] = au
            if pending or active:
                sleep_func(poll_interval)
    except KeyboardInterrupt:
        # §3.7：终止全部 worker、清理快照、manifest 记为中断
        interrupted = True
        for unit_id, au in list(active.items()):
            interrupted_units.append(unit_id)
            if au.proc is not None:
                try:
                    au.proc.terminate()
                except Exception:
                    pass
        if runner == "rex" and session_id:
            try:
                command(["rex", "kill", "-s", session_id], repo)
            except Exception as exc:
                print(f"警告：rex kill 失败：{exc}", file=sys.stderr)
        _stop_events(events_proc)
        events_proc = None
    finally:
        if events_proc is not None:
            _stop_events(events_proc)
        if not keep_worktrees:
            for d in created_dirs:
                git(["worktree", "remove", "--force", str(d)], repo)
            git(["worktree", "prune"], repo)
        if interrupted:
            manifest["interrupted_units"] = interrupted_units
        manifest["finished_at"] = datetime.now().isoformat(timespec="seconds")
        manifest["interrupted"] = interrupted
        _write_manifest(run_dir, manifest)
    if interrupted:
        print(
            f"运行 {manifest['run_id']} 被中断：worker 已终止、快照已清理、manifest 已记中断",
            file=sys.stderr,
        )
        return 130
    return 0


def _cmd_run_retry(
    args: argparse.Namespace,
    repo: Path,
    git: GitRunner,
    command: CommandRunner,
    spawn_worker: WorkerSpawner,
    start_events: EventsStarter,
    poll_interval: float,
    startup_window: float,
    watchdog_grace: float,
    time_func: Callable[[], float],
    sleep_func: Callable[[float], None],
) -> int:
    """--retry-failed：重跑该运行中失败类单位，结果并入同一 run 目录（§3.7）。"""
    run_dir = repo / "logs" / "reviews" / args.retry_failed
    if not (run_dir / "manifest.json").is_file():
        print(f"错误：找不到运行 {args.retry_failed} 的 manifest：{run_dir}", file=sys.stderr)
        return 1
    try:
        manifest = _load_manifest(run_dir)
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    failed = [
        u for u in manifest.get("units", [])
        if isinstance(u, dict) and u.get("status") in FAILED_STATUSES
    ]
    if not failed:
        print(f"运行 {manifest.get('run_id')} 无失败类单位，无需重跑")
        return 0
    model_id = manifest.get("model_id")
    if not model_id:
        print("错误：manifest 缺 model_id，无法重跑", file=sys.stderr)
        return 1
    runner = manifest.get("runner") or DEFAULT_RUNNER
    timeout = float(manifest.get("timeout") or DEFAULT_TIMEOUT)
    manifest.setdefault("snapshot_root", str(Path(tempfile.gettempdir()) / "lmr" / manifest["run_id"]))
    print(
        f"重跑运行 {manifest['run_id']} 的失败类单位（结果并入同一 run 目录）："
        + "、".join(u["unit_id"] for u in failed)
    )
    return _execute_run(
        repo, run_dir, manifest, failed, runner, timeout, args.keep_worktrees,
        git, command, spawn_worker, start_events,
        poll_interval, startup_window, watchdog_grace, time_func, sleep_func,
    )


def cmd_run(
    args: argparse.Namespace,
    git: GitRunner = subprocess_git,
    command: CommandRunner = subprocess_command,
    spawn_worker: WorkerSpawner = subprocess_spawn_worker,
    start_events: EventsStarter = default_start_events,
    poll_interval: float = 2.0,
    startup_window: float = STARTUP_WINDOW_S,
    watchdog_grace: float = WATCHDOG_GRACE_S,
    time_func: Callable[[], float] = time.monotonic,
    sleep_func: Callable[[float], None] = time.sleep,
) -> int:
    repo = Path(args.repo).resolve()
    if not (repo / "docs").is_dir():
        print(f"错误：{repo} 下无 docs/ 目录", file=sys.stderr)
        return 1
    if args.retry_failed:
        return _cmd_run_retry(
            args, repo, git, command, spawn_worker, start_events,
            poll_interval, startup_window, watchdog_grace, time_func, sleep_func,
        )

    if not args.no_fetch:
        result = git(["fetch", "fork"], repo)
        if result.code != 0:
            print(
                f"错误：git fetch fork 失败：{result.stderr.strip()}（可用 --no-fetch 跳过）",
                file=sys.stderr,
            )
            return 1
    rng = args.range or DEFAULT_RANGE
    try:
        plan = build_plan(git, repo, rng, args.model, force=False, logs_dir=repo / "logs" / "reviews")
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    if plan["already_reviewed"]:
        # §3.2 第 7 条：增量默认跳过（本命令不设 --force，重审走 --retry-failed 或改模型）
        skipped = "、".join(item["task_id"] for item in plan["already_reviewed"])
        print(f"提示：增量跳过已审过单位：{skipped}", file=sys.stderr)
    units_plan = plan["units"]
    if not units_plan:
        print("无待审单位：范围内无「已完成任务 + 代码类 commit」可成单位")
        return 0
    if len(units_plan) > args.max_units and not args.yes_many:
        print(
            f"错误：审查单位 {len(units_plan)} 个超出 --max-units {args.max_units}；"
            f"确认无误后加 --yes-many 重跑",
            file=sys.stderr,
        )
        return 1
    try:
        model_id = resolve_model(args.model, command, cwd=repo)
    except RuntimeError as exc:
        print(f"错误：模型解析失败：{exc}", file=sys.stderr)
        return 1

    logs_root = repo / "logs" / "reviews"
    logs_root.mkdir(parents=True, exist_ok=True)
    base = f"{datetime.now():%Y%m%d-%H%M%S}-{_slug(_branch_name(git, repo))}"
    run_id = base
    suffix = 2
    while (logs_root / run_id).exists():
        run_id = f"{base}-{suffix}"
        suffix += 1
    run_dir = logs_root / run_id
    (run_dir / "units").mkdir(parents=True)
    snapshot_root = Path(tempfile.gettempdir()) / "lmr" / run_id
    snapshot_root.mkdir(parents=True, exist_ok=True)

    manifest = {
        "run_id": run_id,
        "range": rng,
        "base_sha": plan["base_sha"],
        "head_sha": plan["head_sha"],
        "model": args.model,
        "model_id": model_id,
        "effort": DEFAULT_EFFORT,
        "only_tools": DEFAULT_ONLY_TOOLS,
        # §3.6：实际 droid 参数（完整命令由 worker 的 build_droid_command 按此拼装）
        "droid_exec": {"output": "stream-json", "prompt_flag": "-f", "cloud_sync": False, "auto": False},
        "runner": args.runner,
        "timeout": args.timeout,
        "prompt_template_sha256": prompt_template_sha256(),
        "snapshot_root": str(snapshot_root),
        "droid_version": _probe_version(command, ["droid", "--version"], repo),
        "rex_version": _probe_version(command, ["rex", "--version"], repo) if args.runner == "rex" else None,
        "plan": plan,
        # plan entry 富化：commit_shas / status / snapshot_dir（兼容 load_prior_results 字段名）
        "units": [
            dict(
                u,
                commit_shas=[c["sha"] for c in u["commits"]],
                status=STATUS_PENDING,
                snapshot_dir=None,
            )
            for u in units_plan
        ],
        "started_at": None,
        "finished_at": None,
        "interrupted": False,
    }
    _write_manifest(run_dir, manifest)
    print(
        f"run {run_id}：{len(manifest['units'])} 个单位，runner={args.runner}，"
        f"模型 {args.model} → {model_id}"
    )
    return _execute_run(
        repo, run_dir, manifest, manifest["units"], args.runner, float(args.timeout),
        args.keep_worktrees, git, command, spawn_worker, start_events,
        poll_interval, startup_window, watchdog_grace, time_func, sleep_func,
    )


# ---------------------------------------------------------------------------
# CLI 入口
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

    run = sub.add_parser("run", help="编排器：建快照、按槽位并发启动 worker、以 exit.json 判定完成")
    run.add_argument("--range", dest="range", default=None, help="commit 范围 <base>..<head>（默认 fork/main..HEAD；--retry-failed 时忽略）")
    run.add_argument("--runner", choices=RUNNERS, default=DEFAULT_RUNNER, help=f"运行后端（默认 {DEFAULT_RUNNER}；subprocess 为无 Rex 退路）")
    run.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help=f"单个 worker 超时秒数（默认 {DEFAULT_TIMEOUT}）")
    run.add_argument("--max-units", type=int, default=DEFAULT_MAX_UNITS, help=f"单次运行单位数上限（默认 {DEFAULT_MAX_UNITS}）")
    run.add_argument("--yes-many", action="store_true", help="确认超限运行（配合 --max-units）")
    run.add_argument("--model", default=DEFAULT_MODEL, help=f"review 模型 displayName（默认 {DEFAULT_MODEL}；--retry-failed 时忽略）")
    run.add_argument("--keep-worktrees", dest="keep_worktrees", action="store_true", help="排障：运行结束不清理快照 worktree")
    run.add_argument("--retry-failed", metavar="RUN_ID", default=None, help="重跑指定运行中失败类单位，结果并入同一 run 目录")
    run.add_argument("--no-fetch", action="store_true", help="跳过 git fetch fork（离线 / 测试用）")
    run.add_argument("--repo", default=".", help="仓库根（默认当前目录）")

    worker = sub.add_parser("worker", help="执行单个审查单位：调 droid exec、流落盘、超时终止、写 exit.json")
    worker.add_argument("--run-dir", dest="run_dir", required=True, help="run 目录（含 manifest.json）")
    worker.add_argument("--unit", required=True, help="审查单位 ID（unit_id）")
    worker.add_argument("--phase", choices=("pass1", "validate"), default="pass1", help="pass1 由本命令生成 prompt；validate 读已存在的 validate-prompt.md（LMR3 生成）")
    worker.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help=f"droid exec 超时秒数（默认 {DEFAULT_TIMEOUT}）")
    return parser


def main(argv: "list[str] | None" = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "plan":
        return cmd_plan(args)
    if args.command == "run":
        return cmd_run(args)
    if args.command == "worker":
        return cmd_worker(args)
    parser.error(f"未知子命令：{args.command}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
