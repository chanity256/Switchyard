"""仓库工作区写污染守卫（TWI4，TEST_WORKSPACE_ISOLATION_SPEC §3.2）。

纯只读检测：对 ``<repo_root>/data`` 与 ``<repo_root>/cache`` 做「会话前 / 会话后」
（或逐用例前 / 逐用例后）文件系统快照并比较差集，零新增 / 变更即放行。本模块
只采集相对路径、文件大小与 mtime_ns，不读文件内容、不删任何文件、不上报。

启用机制（D2 方案 A）：CLI 选项 ``--forbid-repo-writes`` 或环境变量
``RAG_FORBID_REPO_WRITES=1``（会话级）；``RAG_FORBID_REPO_WRITES=per-test``
为逐用例诊断模式（违规归因到 nodeid）。两者都未设置时守卫完全关闭、零开销。

与 LG1 的 ``RAG_LOG_ROOT``（``tests/conftest.py::isolated_log_root``）形成
两层互补：``logs/`` 由 LG1 隔离，``data/`` 与 ``cache/`` 由本守卫把关。

快照表示：``dict[rel_posix_path, (entry_type, size, mtime_ns)]``；目录只记
``("dir", 0, 0)`` 避免目录 mtime 抖动噪声，文件记 ``("file", size, mtime_ns)``。
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

WATCHED_DIRS: tuple[str, ...] = ("data", "cache")
GUARD_ENV = "RAG_FORBID_REPO_WRITES"
PER_TEST_MODE = "per-test"
SESSION_MODE = "session"

#: 相对 repo_root 的 POSIX 路径 -> (entry_type, size, mtime_ns)
Snapshot = dict[str, tuple[str, int, int]]

_BEFORE_KEY: pytest.StashKey[Snapshot] = pytest.StashKey()


def snapshot_roots(
    repo_root: Path | str, watched_dirs: tuple[str, ...] = WATCHED_DIRS
) -> Snapshot:
    """对 ``repo_root`` 下的监控目录做只读快照。

    目录只记 ``("dir", 0, 0)``（目录 mtime 会因内部文件增删抖动，不作为判据）；
    监控目录自身存在时也记入（目录从无到有属于新增违规）。缺失的监控目录不出现在
    快照中。IO 异常（如竞态删除）的条目静默跳过。
    """
    root = Path(repo_root)
    result: Snapshot = {}
    for name in watched_dirs:
        watched = root / name
        if not watched.is_dir():
            continue
        result[name] = ("dir", 0, 0)
        for dirpath, dirnames, filenames in os.walk(watched):
            for dirname in dirnames:
                path = Path(dirpath) / dirname
                result[path.relative_to(root).as_posix()] = ("dir", 0, 0)
            for filename in filenames:
                path = Path(dirpath) / filename
                try:
                    st = path.lstat()
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    entry: tuple[str, int, int] = ("dir", 0, 0)
                else:
                    entry = ("file", st.st_size, st.st_mtime_ns)
                result[path.relative_to(root).as_posix()] = entry
    return result


class WorkspaceDiff(NamedTuple):
    """两次快照的差集：``added`` 新出现的目录 / 文件，``modified`` size 或 mtime
    变化的既有文件。删除一律忽略（避免误伤外部清理）。"""

    added: list[str]
    modified: list[str]

    @property
    def clean(self) -> bool:
        return not self.added and not self.modified


def diff_snapshots(before: Snapshot, after: Snapshot) -> WorkspaceDiff:
    """比较两次快照，返回新增与修改两类违规清单（均按路径排序保证输出稳定）。"""
    added = sorted(key for key in after if key not in before)
    modified = sorted(
        key
        for key, entry in after.items()
        if key in before and before[key] != entry and entry[0] == "file"
    )
    return WorkspaceDiff(added=added, modified=modified)


def format_diff(diff: WorkspaceDiff, indent: str = "  ") -> str:
    """把差集渲染成多行文本，逐条列出违规路径。"""
    lines: list[str] = []
    if diff.added:
        lines.append(f"{indent}added:")
        lines.extend(f"{indent}  {path}" for path in diff.added)
    if diff.modified:
        lines.append(f"{indent}modified (size or mtime changed):")
        lines.extend(f"{indent}  {path}" for path in diff.modified)
    return "\n".join(lines)


def resolve_mode(config: object) -> str | None:
    """解析守卫模式：环境变量优先级高于 CLI 选项，均未设置返回 ``None``。

    ``config.getoption`` 在选项未注册时（如 conftest 非初始加载场景）会抛
    ``ValueError``，此时静默降级为仅环境变量机制——D2 原文即「CLI 选项或环境
    变量」二选一，两者均合规。
    """
    env = (os.environ.get(GUARD_ENV) or "").strip().lower()
    if env == PER_TEST_MODE:
        return PER_TEST_MODE
    cli_flag = False
    try:
        cli_flag = bool(config.getoption("forbid_repo_writes"))  # type: ignore[attr-defined]
    except (AttributeError, ValueError, KeyError):
        cli_flag = False
    if env == "1" or cli_flag:
        return SESSION_MODE
    return None


class WorkspaceGuard:
    """写污染守卫状态机，由 ``tests/conftest.py`` 委托挂载 pytest hook。

    仓库根从 conftest 位置推导（测试树所在仓库即被监控仓库），不读
    ``RAG_PROJECT_ROOT``——守卫监控的是「仓库物理目录」而非运行数据锚点。
    """

    def __init__(self, repo_root: Path | str) -> None:
        self.repo_root = Path(repo_root)
        self.mode: str | None = None
        self._before: Snapshot | None = None
        self.per_test_violations: list[tuple[str, WorkspaceDiff]] = []

    @staticmethod
    def addoption(parser: pytest.Parser) -> None:
        parser.addoption(
            "--forbid-repo-writes",
            action="store_true",
            default=False,
            dest="forbid_repo_writes",
            help="启用仓库 data/ 与 cache/ 写污染守卫（会话级快照对比，"
            "等价于环境变量 RAG_FORBID_REPO_WRITES=1）",
        )

    def sessionstart(self, config: object) -> None:
        self.mode = resolve_mode(config)
        self._before = snapshot_roots(self.repo_root) if self.mode else None

    def sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if self.mode is None:
            return
        violations: list[tuple[str | None, WorkspaceDiff]] = []
        if self.mode == SESSION_MODE and self._before is not None:
            diff = diff_snapshots(self._before, snapshot_roots(self.repo_root))
            if not diff.clean:
                violations.append((None, diff))
        violations.extend(self.per_test_violations)
        if not violations:
            return
        self._report(session.config, violations)
        session.exitstatus = int(pytest.ExitCode.TESTS_FAILED)

    def runtest_setup(self, item: pytest.Item) -> None:
        if self.mode != PER_TEST_MODE:
            return
        item.stash[_BEFORE_KEY] = snapshot_roots(self.repo_root)

    def runtest_teardown(self, item: pytest.Item) -> None:
        if self.mode != PER_TEST_MODE:
            return
        before = item.stash.get(_BEFORE_KEY, None)
        if before is None:
            return
        diff = diff_snapshots(before, snapshot_roots(self.repo_root))
        if not diff.clean:
            self.per_test_violations.append((item.nodeid, diff))

    def _report(
        self, config: object, violations: list[tuple[str | None, WorkspaceDiff]]
    ) -> None:
        lines = [
            f"repo workspace write guard: {len(violations)} violation(s) "
            f"under {', '.join(WATCHED_DIRS)} (repo root: {self.repo_root})",
        ]
        for nodeid, diff in violations:
            if nodeid is not None:
                lines.append(f"  [per-test] {nodeid}")
            lines.append(format_diff(diff, indent="    "))
        reporter = None
        pluginmanager = getattr(config, "pluginmanager", None)
        if pluginmanager is not None:
            reporter = pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_sep("=", "repo workspace write guard violations", red=True)
            for line in lines:
                reporter.write_line(line)
        else:
            print("\n".join(lines), file=sys.stderr)
