"""``tests/_workspace_guard.py`` 的单元测试（TWI4，TEST_WORKSPACE_ISOLATION_SPEC §3.2 / §4.1）。

覆盖（全离线，``tmp_path`` 构造假仓库根）：
- 快照 / 差集纯函数：零新增放行、新增 ``data/`` 目录或文件、新增 ``cache/`` 文件、
  修改既有文件 size 或 mtime、仅目录存在且无变化、删除忽略、未监控目录忽略。
- 开关解析：``--forbid-repo-writes``、``RAG_FORBID_REPO_WRITES=1`` / ``per-test``、
  未设置、选项未注册时仅靠环境变量的降级路径。
- ``WorkspaceGuard`` 会话级判定：违规 → ``exitstatus`` 置非零并输出违规路径；
  干净 → 放行；未启用 → 不拍快照、不改退出码；per-test 模式归因到 nodeid。
- 子进程实证：真实 pytest 会话中启用开关时污染导致非零退出码，默认关时行为不变。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests._workspace_guard import (
    GUARD_ENV,
    PER_TEST_MODE,
    SESSION_MODE,
    WorkspaceGuard,
    diff_snapshots,
    resolve_mode,
    snapshot_roots,
)

TESTS_DIR = Path(__file__).resolve().parents[1]


def _touch(path: Path, size: int = 3) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


# ---------------------------------------------------------------------------
# 快照与差集纯函数
# ---------------------------------------------------------------------------


def test_clean_repo_yields_no_violations(tmp_path: Path) -> None:
    """零新增 → 放行（同一仓库根前后两次快照一致）。"""
    _touch(tmp_path / "data" / "db" / "existing.db")
    _touch(tmp_path / "cache" / "existing.bin")
    diff = diff_snapshots(snapshot_roots(tmp_path), snapshot_roots(tmp_path))
    assert diff.added == []
    assert diff.modified == []
    assert diff.clean


def test_new_data_dir_and_file_detected(tmp_path: Path) -> None:
    """新增 ``data/`` 目录或文件 → added 列出全部路径。"""
    before = snapshot_roots(tmp_path)
    _touch(tmp_path / "data" / "db" / "ingestion_history.db")
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert diff.added == ["data", "data/db", "data/db/ingestion_history.db"]
    assert diff.modified == []
    assert not diff.clean


def test_new_cache_file_detected(tmp_path: Path) -> None:
    """新增 ``cache/`` 文件 → added 列出路径。"""
    before = snapshot_roots(tmp_path)
    _touch(tmp_path / "cache" / "benchmarks" / "run1" / "report.json")
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert "cache/benchmarks/run1/report.json" in diff.added
    assert "cache/benchmarks/run1" in diff.added


def test_modified_file_size_detected(tmp_path: Path) -> None:
    """修改既有文件 size → modified 列出路径，不算新增。"""
    target = _touch(tmp_path / "data" / "x.bin")
    before = snapshot_roots(tmp_path)
    target.write_bytes(b"y" * 99)
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert diff.added == []
    assert diff.modified == ["data/x.bin"]


def test_modified_file_mtime_only_detected(tmp_path: Path) -> None:
    """修改既有文件 mtime（size 不变）→ modified 列出路径。"""
    target = _touch(tmp_path / "data" / "x.bin")
    before = snapshot_roots(tmp_path)
    assert before["data/x.bin"] == ("file", 3, target.stat().st_mtime_ns)
    old = target.stat().st_mtime_ns
    os.utime(target, ns=(old, old + 1_000_000))
    assert target.stat().st_mtime_ns != old
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert diff.added == []
    assert diff.modified == ["data/x.bin"]


def test_directory_mtime_noise_ignored(tmp_path: Path) -> None:
    """目录只记 ("dir", 0, 0)：目录 mtime 变化不产生 modified 误报。"""
    (tmp_path / "data" / "db").mkdir(parents=True)
    watched = tmp_path / "data" / "db"
    before = snapshot_roots(tmp_path)
    assert before["data/db"] == ("dir", 0, 0)
    os.utime(watched, ns=(12345, 12345))
    assert watched.stat().st_mtime_ns == 12345
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert diff.clean


def test_dirs_only_no_change_passes(tmp_path: Path) -> None:
    """仅目录存在且无变化 → 放行（含监控目录自身的恒定记录）。"""
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "uploads").mkdir()
    (tmp_path / "cache").mkdir()
    before = snapshot_roots(tmp_path)
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert diff.clean
    assert set(before) == {"data", "data/uploads", "cache"}


def test_deletion_ignored(tmp_path: Path) -> None:
    """删除一律忽略（避免误伤外部清理），不产生任何违规。"""
    target = _touch(tmp_path / "data" / "x.bin")
    before = snapshot_roots(tmp_path)
    target.unlink()
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert diff.clean


def test_unwatched_paths_ignored(tmp_path: Path) -> None:
    """监控范围仅 data/ 与 cache/：其他目录（如 logs/、frontend/）不进快照。"""
    before = snapshot_roots(tmp_path)
    _touch(tmp_path / "logs" / "app" / "api.log")
    _touch(tmp_path / "frontend" / "out" / "index.html")
    diff = diff_snapshots(before, snapshot_roots(tmp_path))
    assert diff.clean
    assert snapshot_roots(tmp_path) == {}


def test_snapshot_skips_missing_watched_dirs(tmp_path: Path) -> None:
    """缺失的监控目录不出现在快照中（从无到有属于新增违规）。"""
    assert snapshot_roots(tmp_path) == {}
    (tmp_path / "data").mkdir()
    assert snapshot_roots(tmp_path) == {"data": ("dir", 0, 0)}


# ---------------------------------------------------------------------------
# 开关解析（resolve_mode）
# ---------------------------------------------------------------------------


class _OptionConfig:
    """getoption 可用的假 config（CLI 选项已注册）。"""

    def __init__(self, forbid: bool) -> None:
        self._forbid = forbid

    def getoption(self, name: str, default: Any = None) -> Any:
        assert name == "forbid_repo_writes"
        return self._forbid


class _UnregisteredConfig:
    """getoption 抛 ValueError 的假 config（模拟选项未注册的降级场景）。"""

    def getoption(self, name: str, default: Any = None) -> Any:
        raise ValueError(f"option {name!r} not registered")


def test_mode_unset_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """开关与环境变量均未设置 → None（零行为变化）。"""
    monkeypatch.delenv(GUARD_ENV, raising=False)
    assert resolve_mode(_UnregisteredConfig()) is None
    assert resolve_mode(_OptionConfig(False)) is None


def test_mode_env_1_enables_session_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """``RAG_FORBID_REPO_WRITES=1`` 单独生效（CLI 选项未注册时也能启用）。"""
    monkeypatch.setenv(GUARD_ENV, " 1 ")
    assert resolve_mode(_UnregisteredConfig()) == SESSION_MODE


def test_mode_cli_flag_enables_session_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--forbid-repo-writes`` 单独生效。"""
    monkeypatch.delenv(GUARD_ENV, raising=False)
    assert resolve_mode(_OptionConfig(True)) == SESSION_MODE


def test_mode_env_per_test_takes_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    """``RAG_FORBID_REPO_WRITES=per-test`` 为逐用例诊断模式（优先于 CLI 选项）。"""
    monkeypatch.setenv(GUARD_ENV, "per-test")
    assert resolve_mode(_UnregisteredConfig()) == PER_TEST_MODE
    assert resolve_mode(_OptionConfig(True)) == PER_TEST_MODE


def test_mode_env_other_values_not_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """环境变量取 ``0`` 等非 ``1`` / ``per-test`` 值时不启用。"""
    monkeypatch.setenv(GUARD_ENV, "0")
    assert resolve_mode(_UnregisteredConfig()) is None


# ---------------------------------------------------------------------------
# WorkspaceGuard 会话级 / 逐用例判定（无 terminalreporter，走 stderr 兜底）
# ---------------------------------------------------------------------------


class _FakePluginManager:
    def get_plugin(self, name: str) -> None:
        return None


class _FakeSession:
    def __init__(self, config: Any) -> None:
        self.config = config
        self.exitstatus = 0


def _make_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    env: str | None = None,
    forbid: bool = False,
) -> tuple[WorkspaceGuard, _FakeSession]:
    monkeypatch.delenv(GUARD_ENV, raising=False)
    if env is not None:
        monkeypatch.setenv(GUARD_ENV, env)
    guard = WorkspaceGuard(tmp_path)
    session = _FakeSession(_OptionConfig(forbid))
    guard.sessionstart(session.config)
    return guard, session


def test_guard_clean_session_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """启用开关 + 无新增 / 变更 → 放行，退出码不变。"""
    _touch(tmp_path / "data" / "existing.db")
    guard, session = _make_session(tmp_path, monkeypatch, forbid=True)
    assert guard.mode == SESSION_MODE
    guard.sessionfinish(session, 0)
    assert session.exitstatus == 0


def test_guard_flags_new_data_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """启用开关 + 会话中新增 ``data/`` 文件 → 非零退出码并列出违规路径。"""
    guard, session = _make_session(tmp_path, monkeypatch, forbid=True)
    _touch(tmp_path / "data" / "db" / "ingestion_history.db")
    guard.sessionfinish(session, 0)
    assert session.exitstatus == int(pytest.ExitCode.TESTS_FAILED)
    # 假 config 无 terminalreporter，走 stderr 兜底输出
    captured = capsys.readouterr()
    assert "data/db/ingestion_history.db" in captured.err


def test_guard_disabled_by_default_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未启用开关 → 不拍快照、不产生输出、不改变退出码。"""
    guard, session = _make_session(tmp_path, monkeypatch)
    assert guard.mode is None
    assert guard._before is None
    _touch(tmp_path / "data" / "whatever.db")
    guard.sessionfinish(session, 0)
    assert session.exitstatus == 0


def test_per_test_mode_attributes_nodeid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """per-test 模式：违规归因到具体 nodeid 并使会话退出码非零。"""
    guard, session = _make_session(tmp_path, monkeypatch, env="per-test")
    assert guard.mode == PER_TEST_MODE

    class _Item:
        nodeid = "tests/unit/test_pollutes.py::test_write"
        stash = pytest.Stash()

    item = _Item()
    guard.runtest_setup(item)
    _touch(tmp_path / "cache" / "benchmarks" / "r1" / "out.json")
    guard.runtest_teardown(item)
    guard.sessionfinish(session, 0)
    assert session.exitstatus == int(pytest.ExitCode.TESTS_FAILED)
    assert len(guard.per_test_violations) == 1
    nodeid, diff = guard.per_test_violations[0]
    assert nodeid == "tests/unit/test_pollutes.py::test_write"
    assert diff.added == ["cache", "cache/benchmarks", "cache/benchmarks/r1", "cache/benchmarks/r1/out.json"]


def test_per_test_mode_clean_test_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """per-test 模式：干净用例不产生违规记录。"""
    guard, session = _make_session(tmp_path, monkeypatch, env="per-test")

    class _Item:
        nodeid = "tests/unit/test_clean.py::test_noop"
        stash = pytest.Stash()

    item = _Item()
    guard.runtest_setup(item)
    guard.runtest_teardown(item)
    guard.sessionfinish(session, 0)
    assert session.exitstatus == 0
    assert guard.per_test_violations == []


# ---------------------------------------------------------------------------
# 子进程实证：真实 pytest 会话中的开关行为
# ---------------------------------------------------------------------------

_CONFTEST_TEMPLATE = '''\
"""最小 conftest：把写污染守卫挂到临时 fake 仓库根（仅供守卫子进程实证）。"""
import sys
from pathlib import Path

sys.path.insert(0, {tests_dir!r})

import _workspace_guard

_guard = _workspace_guard.WorkspaceGuard(Path({repo_root!r}))


def pytest_addoption(parser):
    _workspace_guard.WorkspaceGuard.addoption(parser)


def pytest_sessionstart(session):
    _guard.sessionstart(session.config)


def pytest_sessionfinish(session, exitstatus):
    _guard.sessionfinish(session, exitstatus)
'''

_TEST_POLLUTES = '''\
def test_pollutes_repo():
    from pathlib import Path

    root = Path({repo_root!r})
    target = root / "data" / "db"
    target.mkdir(parents=True, exist_ok=True)
    (target / "ingestion_history.db").write_bytes(b"pollution")
'''

_TEST_CLEAN = '''\
def test_clean():
    assert True
'''


def _run_subprocess(
    tmp_path: Path,
    test_source: str,
    extra_args: tuple[str, ...] = (),
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """在临时项目里跑一次真实 pytest：conftest 把守卫挂到 ``tmp_path/repo``。"""
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    project = tmp_path / "proj"
    project.mkdir()
    (project / "conftest.py").write_text(
        _CONFTEST_TEMPLATE.format(tests_dir=str(TESTS_DIR), repo_root=str(repo_root))
    )
    (project / "test_case.py").write_text(test_source.format(repo_root=str(repo_root)))
    env = dict(os.environ)
    env.pop(GUARD_ENV, None)
    if env_extra:
        env.update(env_extra)
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "test_case.py",
        "-q",
        "-p",
        "no:cacheprovider",
        *extra_args,
    ]
    return subprocess.run(
        cmd,
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_subprocess_cli_flag_fails_on_pollution(tmp_path: Path) -> None:
    """启用 ``--forbid-repo-writes`` 时，向仓库 data/ 写文件 → 非零退出码 + 路径清单。"""
    proc = _run_subprocess(tmp_path, _TEST_POLLUTES, ("--forbid-repo-writes",))
    assert proc.returncode == int(pytest.ExitCode.TESTS_FAILED), proc.stdout + proc.stderr
    output = proc.stdout + proc.stderr
    assert "repo workspace write guard violations" in output
    assert "data/db/ingestion_history.db" in output


def test_subprocess_env_var_fails_on_pollution(tmp_path: Path) -> None:
    """仅用 ``RAG_FORBID_REPO_WRITES=1``（不带 CLI 选项）同样非零退出。"""
    proc = _run_subprocess(tmp_path, _TEST_POLLUTES, env_extra={GUARD_ENV: "1"})
    assert proc.returncode == int(pytest.ExitCode.TESTS_FAILED), proc.stdout + proc.stderr
    assert "data/db/ingestion_history.db" in proc.stdout + proc.stderr


def test_subprocess_default_off_unchanged(tmp_path: Path) -> None:
    """默认关：同样的污染用例不触发守卫，退出码与既有行为一致（0）。"""
    proc = _run_subprocess(tmp_path, _TEST_POLLUTES)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "repo workspace write guard" not in proc.stdout + proc.stderr


def test_subprocess_flag_clean_run_passes(tmp_path: Path) -> None:
    """启用开关 + 干净用例 → 正常放行，退出码 0。"""
    proc = _run_subprocess(tmp_path, _TEST_CLEAN, ("--forbid-repo-writes",))
    assert proc.returncode == 0, proc.stdout + proc.stderr
