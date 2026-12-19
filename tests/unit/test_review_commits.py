"""``scripts/review_commits.py`` 归因引擎单测（LOCAL_MULTI_AGENT_REVIEW_SPEC §4）。

构造临时 git fixture（``git init`` + 受控 commit 序列 + 临时 specs/frozen 任务表），
零网络、零真实模型；CLI 用例以子进程跑真实脚本（离线）。
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "review_commits.py"
_spec = importlib.util.spec_from_file_location("review_commits_script", _SCRIPT)
review_commits = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(review_commits)


# ---------------------------------------------------------------------------
# git fixture
# ---------------------------------------------------------------------------

def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    )


OF_TABLE = """\
# OF 规格

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| OF1 | 分批进度 | 进度回调接线 | 已完成（2026-12-19，Fix-Rounds: 1） |
| OF2 | 跳过回填页 | skip_ocr_pages | ✅ 已完成 |
| OF3 | 降级汇总 | 单列字段 | [x] 已完成 |
| OF4 | 补跑降级 | retry-degraded | 已完成 |
| OF5 | 文档回写 | USAGE_GUIDE | 待开始 |
| OF6 | 门控冒烟 | e2e 用例 | 已交付 |
"""

PARENT_TABLE = """\
# 父任务与多标签 fixture

| 编号 | 任务 | 状态 |
|------|------|------|
| SD4 | 父任务 | 已完成 |
| WR1 | 范围展开一 | 已完成 |
| WR2 | 范围展开二 | 已完成 |
| WR3 | 范围展开三 | 已完成 |
| WR4 | 范围展开四 | 已完成 |
| MRI1 | 斜杠多标签一 | 已完成 |
| MRI5 | 斜杠多标签二 | 已完成 |
| WR9 | 未完成任务 | 待开始 |
| ZZ1 | 未知状态 | 莫名其妙 |
| INL1 | 处理 `a|b` 与 `x\\|y` 混排 | 已完成 |
"""

DECISION_TABLE = """\
# 前置决策（决策表，不是任务表）

| 编号 | 决策项 | 候选方案 | 状态 |
|------|--------|----------|------|
| D1 | 某决策 | 采用 A | ✅ 已终裁 |
| D2 | 另一决策 | 采用 B | 待裁决 |
"""

CONFlict_TABLE_A = """\
| 编号 | 任务 | 状态 |
|------|------|------|
| CC1 | 冲突任务 A 侧 | 已完成 |
"""

CONFlict_TABLE_B = """\
| 编号 | 任务 | 状态 |
|------|------|------|
| CC1 | 冲突任务 B 侧 | 已完成 |
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """受控 fixture 仓库：任务表 + 带标签的 commit 序列（全部空提交，除 diff 用例外）。"""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "fixture")
    _git(root, "config", "user.email", "fixture@example.com")
    _git(root, "commit", "-q", "--allow-empty", "-m", "chore: init")  # 根 commit（root..HEAD 之外）
    _write(root / "docs" / "specs" / "OF_SPEC.md", OF_TABLE)
    _write(root / "docs" / "specs" / "DECISION_SPEC.md", DECISION_TABLE)
    _write(root / "docs" / "specs" / "CONF_SPEC.md", CONFlict_TABLE_A)
    _write(root / "docs" / "frozen" / "10_PARENT_SPEC_frozen.md", PARENT_TABLE)
    _write(root / "docs" / "frozen" / "20_CONF_SPEC_frozen.md", CONFlict_TABLE_B)
    _write(root / "docs" / "frozen" / "30_ARCHIVE_backlog_frozen.md", CONFlict_TABLE_B)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "chore: fixture docs")

    subjects = [
        "feat: [OF1] feature one",
        "docs: [OF5] doc only",
        "feat: [OF2] feature two",
        "feat(ingestion): [OF3] feature three",
        "feat: [OF4] feature four",
        "docs: [OF] freeze docs",
        "test: [OF6] gating test",
        "feat: [CC1] conflicted task commit",
        "feat: no tag at all",
        "feat: [eval] lowercase non-task tag",
        "feat: [SD4.2] sub number falls back",
        "feat: [WR1-WR4] range expansion",
        "feat: [MRI1/MRI5] slash multi tags",
        "feat: [OF1,OF2] shared commit",
        "fix: [OF6] fix for gating (late)",
        "feat: [WR9] incomplete task commit",
    ]
    for subject in subjects:
        _git(root, "commit", "-q", "--allow-empty", "-m", subject)
    # 一个真实文件 commit（验 diff 行数统计）
    (root / "module.py").write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: [OF1] real diff commit")
    return root


def _full_range(repo: Path) -> str:
    """fixture 仓库没有 fork/main：全量范围 = 根 commit..HEAD（默认范围缺失基线时按规格 fail-fast）。"""
    proc = subprocess.run(
        ["git", "rev-list", "--max-parents=0", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    )
    return f"{proc.stdout.strip()}..HEAD"


def _run_cli(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(_SCRIPT), "plan", "--repo", str(repo), "--no-fetch", *args],
        capture_output=True,
        text=True,
    )


def _plan_json(repo: Path, *args: str) -> dict:
    if "--range" not in args:
        args = (*args, "--range", _full_range(repo))
    proc = _run_cli(repo, "--json", "--yes-many", *args)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# 标签解析（§4：单任务、子编号、字母后缀、范围、斜杠多标签、系列级、小写、无标签）
# ---------------------------------------------------------------------------

def test_parse_subject_single_task_and_scope():
    type_, tags = review_commits.parse_subject("feat(ingestion): [OF3] 降级汇总")
    assert type_ == "feat"
    assert tags.task_ids == ("OF3",)
    assert tags.series_tags == () and tags.other_tags == ()


def test_parse_subject_sub_number_and_letter_suffix():
    assert review_commits.parse_subject("feat: [SD4.2] x")[1].task_ids == ("SD4.2",)
    assert review_commits.parse_subject("feat: [PI0.4a] x")[1].task_ids == ("PI0.4a",)


def test_parse_subject_range_and_slash_and_comma():
    assert review_commits.parse_subject("feat: [WR1-WR4] x")[1].task_ids == ("WR1", "WR2", "WR3", "WR4")
    assert review_commits.parse_subject("feat: [SPE1-SPE2] x")[1].task_ids == ("SPE1", "SPE2")
    assert review_commits.parse_subject("feat: [MRI1/MRI5] x")[1].task_ids == ("MRI1", "MRI5")
    assert review_commits.parse_subject("feat: [OF1,OF2] x")[1].task_ids == ("OF1", "OF2")


def test_parse_subject_series_and_non_task_and_absent():
    parsed = review_commits.parse_subject("docs: [OF] freeze")
    assert parsed[1].series_tags == ("OF",)
    parsed = review_commits.parse_subject("feat: [eval] x")
    assert parsed[1].other_tags == ("eval",)
    parsed = review_commits.parse_subject("feat: no tag")
    assert parsed[1] == review_commits.TagElements((), (), ())


def test_parse_subject_reversed_range_is_not_expanded():
    tags = review_commits.parse_subject("feat: [WR4-WR1] x")[1]
    assert tags.other_tags == ("WR4-WR1",)


# ---------------------------------------------------------------------------
# 状态归一化（§4：括号后缀与 Fix-Rounds、✅、[x]/[ ]、未知值告警）
# ---------------------------------------------------------------------------

def test_status_with_paren_suffix_and_fix_rounds():
    info = review_commits.normalize_status("已完成（2026-12-19，Fix-Rounds: 1）")
    assert info.completed and info.recognized


def test_status_markers():
    assert review_commits.normalize_status("✅ 已完成").completed
    assert review_commits.normalize_status("[x] 已完成").completed
    assert review_commits.normalize_status("[x]").completed
    assert not review_commits.normalize_status("[ ]").completed
    assert review_commits.normalize_status("[ ]").recognized
    assert not review_commits.normalize_status("[ ] 收口方案 A（待定）").completed
    assert review_commits.normalize_status("[ ] 收口方案 A（待定）").recognized
    assert not review_commits.normalize_status("[~] 方案 a 定稿；本地探针（详见 §3.1）").completed
    assert review_commits.normalize_status("[~] 方案 a 定稿；本地探针（详见 §3.1）").recognized
    assert not review_commits.normalize_status("[-] 未触发（门控未达成）").completed
    assert review_commits.normalize_status("[-] 未触发（门控未达成）").recognized


def test_status_prefix_match_and_unknown_warns():
    assert review_commits.normalize_status("已完成收口（2026-12-19）").completed
    assert review_commits.normalize_status("不启动：ERD2 已改善").recognized
    assert not review_commits.normalize_status("不启动：ERD2 已改善").completed
    unknown = review_commits.normalize_status("莫名其妙")
    assert not unknown.completed and not unknown.recognized
    assert review_commits.normalize_status("").recognized is False


def test_registry_entry_status_strips_markdown_markers():
    entry = review_commits.RegistryEntry(
        task_id="PF0", status_raw="**已完成**（2026-12-18）", spec_path="x", frozen=True, line_no=1,
        line_text="",
    )
    assert entry.status.completed


# ---------------------------------------------------------------------------
# 任务表解析（§4：行内代码 `|`、转义 \|、非任务表不误识别、跨文件注册冲突）
# ---------------------------------------------------------------------------

def test_split_table_row_inline_code_and_escaped_pipe():
    cells = review_commits.split_table_row("| INL1 | 处理 `a|b` 与 `x\\|y` 混排 | 已完成 |")
    # 行内代码内的 | 不切分；转义 \| 还原为字面 |（GitHub 表格语义）
    assert cells == ["INL1", "处理 `a|b` 与 `x|y` 混排", "已完成"]


def test_extract_task_rows_skips_decision_table():
    assert review_commits.extract_task_rows(DECISION_TABLE, "docs/specs/DECISION_SPEC.md", False) == []


def test_extract_task_rows_captures_inline_code_row():
    entries = review_commits.extract_task_rows(PARENT_TABLE, "docs/frozen/10_PARENT_SPEC_frozen.md", True)
    inline = [e for e in entries if e.task_id == "INL1"]
    assert len(inline) == 1 and inline[0].status.completed


def test_registry_conflict_across_files_and_archive_excluded(tmp_path: Path):
    docs = tmp_path / "docs"
    _write(docs / "specs" / "A_SPEC.md", CONFlict_TABLE_A)
    _write(docs / "frozen" / "10_B_SPEC_frozen.md", CONFlict_TABLE_B)
    _write(docs / "frozen" / "20_C_backlog_frozen.md", CONFlict_TABLE_B)
    registry, warnings = review_commits.build_registry(docs)
    # 谱系存档（*_backlog_frozen.md）不入注册表：CC1 只剩两个条目（A_SPEC + 冻结规格）
    assert len(registry["CC1"]) == 2
    assert any("注册冲突" in w and "CC1" in w for w in warnings)


# ---------------------------------------------------------------------------
# 聚合（§4：多 commit 不连续、test 类型归入、docs 排除、共享 commit、父任务回退）
# ---------------------------------------------------------------------------

def test_fixture_plan_core_shape(repo: Path):
    plan = _plan_json(repo)
    units = {u["task_id"]: u for u in plan["units"]}
    # OF1–OF4、OF6 + 父任务回退 SD4 + 范围展开 WR1–WR4 + 斜杠多标签 MRI1/MRI5
    assert set(units) == {"OF1", "OF2", "OF3", "OF4", "OF6", "SD4", "WR1", "WR2", "WR3", "WR4", "MRI1", "MRI5"}
    # OF6 两个 commit（test + fix）都归入
    assert len(units["OF6"]["commits"]) == 2
    assert {c["type"] for c in units["OF6"]["commits"]} == {"test", "fix"}


def test_fixture_plan_shared_commit_marked(repo: Path):
    plan = _plan_json(repo)
    units = {u["task_id"]: u for u in plan["units"]}
    shared_of1 = units["OF1"]["shared_shas"]
    shared_of2 = units["OF2"]["shared_shas"]
    assert shared_of1 and shared_of1 == shared_of2
    subjects = {c["subject"] for c in units["OF1"]["commits"]}
    assert "feat: [OF1,OF2] shared commit" in subjects


def test_fixture_plan_parent_fallback(repo: Path):
    plan = _plan_json(repo)
    units = {u["task_id"]: u for u in plan["units"]}
    assert units["SD4"]["attribution"] == ["父任务匹配（SD4.2→SD4）"]


def test_fixture_plan_topo_snapshot(repo: Path):
    plan = _plan_json(repo)
    units = {u["task_id"]: u for u in plan["units"]}
    # OF6 的快照是拓扑序最后一个 commit（fix 在 test 之后）
    assert units["OF6"]["snapshot_sha"] == units["OF6"]["commits"][-1]["sha"]
    assert units["OF6"]["commits"][-1]["type"] == "fix"


def test_fixture_plan_exclusions_and_unattributed(repo: Path):
    plan = _plan_json(repo)
    excluded_subjects = {e["subject"] for e in plan["excluded"]}
    assert "docs: [OF5] doc only" in excluded_subjects
    assert "docs: [OF] freeze docs" in excluded_subjects
    assert "chore: fixture docs" in excluded_subjects
    notes = {u["subject"]: u["note"] for u in plan["unattributed"]}
    assert notes["feat: no tag at all"] == "无任务标签"
    assert notes["feat: [eval] lowercase non-task tag"] == "非任务标签 [eval]"
    assert plan["series_pending"] == []  # [OF] 系列标签只在 docs commit 上，已排除


def test_fixture_plan_status_warnings(repo: Path):
    plan = _plan_json(repo)
    warnings = "\n".join(plan["status_warnings"])
    assert "WR9" in warnings and "待开始" in warnings
    assert "ZZ1" in warnings and "无法识别" in warnings
    assert all("CC1" not in line for line in plan["status_warnings"])  # 冲突另有分区


def test_fixture_plan_conflict_not_a_unit(repo: Path):
    plan = _plan_json(repo)
    assert all(u["task_id"] != "CC1" for u in plan["units"])
    assert any("CC1" in w for w in plan["conflicts"])


def test_fixture_plan_diff_lines_counted(repo: Path):
    plan = _plan_json(repo)
    units = {u["task_id"]: u for u in plan["units"]}
    # 真实文件 commit（3 行）归入 OF1
    assert units["OF1"]["diff_lines"] >= 3


# ---------------------------------------------------------------------------
# 范围与 CLI（§4：--range 覆盖、基线缺失 fail-fast、增量跳过与 --force、门控）
# ---------------------------------------------------------------------------

def test_cli_missing_baseline_fails_fast(repo: Path):
    proc = _run_cli(repo, "--range", "no-such-ref..HEAD")
    assert proc.returncode == 1
    assert "ref 不存在" in proc.stderr


def test_cli_range_override(repo: Path):
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()
    plan = _plan_json(repo, "--range", f"{head}..{head}")
    assert plan["units"] == [] and plan["base_sha"] == head


def test_cli_incremental_skip_and_force(repo: Path):
    plan = _plan_json(repo)
    of1 = next(u for u in plan["units"] if u["task_id"] == "OF1")
    _write(
        repo / "logs" / "reviews" / "20260101-000000-test" / "manifest.json",
        json.dumps({
            "run_id": "20260101-000000-test",
            "model": of1["model"],
            "units": [{
                "task_id": "OF1",
                "commit_shas": [c["sha"] for c in of1["commits"]],
                "status": "LGTM",
            }],
        }),
    )
    plan2 = _plan_json(repo)
    assert [u["task_id"] for u in plan2["units"] if u["task_id"] == "OF1"] == []
    assert any(a["task_id"] == "OF1" for a in plan2["already_reviewed"])
    plan3 = _plan_json(repo, "--force")
    assert any(u["task_id"] == "OF1" for u in plan3["units"])
    # 模型不同不跳过
    plan4 = _plan_json(repo, "--model", "other-model")
    assert any(u["task_id"] == "OF1" for u in plan4["units"])


def test_cli_max_units_gate(repo: Path):
    proc = _run_cli(repo, "--range", _full_range(repo), "--max-units", "2")
    assert proc.returncode == 1
    assert "--yes-many" in proc.stderr
    ok = _run_cli(repo, "--range", _full_range(repo), "--max-units", "2", "--yes-many")
    assert ok.returncode == 0


def test_cli_dry_run_text_sections(repo: Path):
    proc = _run_cli(repo, "--range", _full_range(repo), "--yes-many")
    assert proc.returncode == 0
    for section in ("== 审查单位", "== 未归属", "== 注册冲突", "== 已排除", "== 状态告警", "实例数估计"):
        assert section in proc.stdout


def test_cli_bad_range_format_fails(repo: Path):
    proc = _run_cli(repo, "--range", "HEAD")
    assert proc.returncode == 1
