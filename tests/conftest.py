"""全局测试夹具。

日志隔离（LOGGING_SPEC LG1）：大量用例用不含 ``observability`` 段的临时配置，
默认相对日志路径会相对 cwd（仓库根）解析而写进真实 ``logs/``。会话级把
``RAG_LOG_ROOT`` 指向临时目录，相对日志路径一律落在这里；子进程继承该环境变量。
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from observability.log_files import LOG_ROOT_ENV
from observability.logger import DailyFileHandler
from tests import _workspace_guard as _workspace_guard_module


@pytest.fixture(scope="session", autouse=True)
def isolated_log_root(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    root = tmp_path_factory.mktemp("log_root")
    previous = os.environ.get(LOG_ROOT_ENV)
    os.environ[LOG_ROOT_ENV] = str(root)
    try:
        yield root
    finally:
        if previous is None:
            os.environ.pop(LOG_ROOT_ENV, None)
        else:
            os.environ[LOG_ROOT_ENV] = previous


@pytest.fixture(autouse=True)
def restore_root_logger() -> Iterator[None]:
    """入口用例会调用 ``setup_app_logging``（改 root 级别、挂文件 handler），用例结束复原。

    只移除本项目的 ``DailyFileHandler``：pytest 自己的捕获 handler 由其插件管理。
    """
    root = logging.getLogger()
    level = root.level
    before = set(root.handlers)
    yield
    for handler in list(root.handlers):
        if isinstance(handler, DailyFileHandler) and handler not in before:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)


# ---------------------------------------------------------------------------
# 仓库工作区写污染守卫（TWI4，TEST_WORKSPACE_ISOLATION_SPEC §3.2，D2 方案 A）
#
# 默认关闭、零行为变化；由 ``--forbid-repo-writes`` 或
# ``RAG_FORBID_REPO_WRITES=1`` 启用会话级快照守卫，
# ``RAG_FORBID_REPO_WRITES=per-test`` 启用逐用例归因诊断。
# 检测逻辑全部在 ``tests/_workspace_guard.py``（纯只读快照 + 差集）。
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent.parent
_guard = _workspace_guard_module.WorkspaceGuard(_REPO_ROOT)


def pytest_addoption(parser: pytest.Parser) -> None:
    """注册 ``--forbid-repo-writes``（CI 侧亦可只用 ``RAG_FORBID_REPO_WRITES=1``）。"""
    _workspace_guard_module.WorkspaceGuard.addoption(parser)


def pytest_sessionstart(session: pytest.Session) -> None:
    _guard.sessionstart(session.config)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    _guard.sessionfinish(session, exitstatus)


def pytest_runtest_setup(item: pytest.Item) -> None:
    _guard.runtest_setup(item)


def pytest_runtest_teardown(item: pytest.Item) -> None:
    _guard.runtest_teardown(item)
