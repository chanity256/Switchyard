"""TUR8：token helper 单一事实源防漂移测试。

``trace_service`` 与 ``ragas_evaluator`` 的 token 键元组 / 取值函数必须直接
引用 ``core.trace.token_usage`` 导出的共享符号（TOKEN_KEYS / token_int），
不得再持有本地副本。
"""

from core.trace import token_usage
from core.trace.token_usage import TOKEN_KEYS, token_int
from observability.dashboard.services import trace_service
from observability.evaluation import ragas_evaluator


def test_token_keys_single_source() -> None:
    """三处引用同一键元组对象，防漂移。"""
    assert trace_service.TOKEN_KEYS is token_usage.TOKEN_KEYS
    assert ragas_evaluator.TOKEN_KEYS is token_usage.TOKEN_KEYS


def test_token_int_single_source() -> None:
    """取值函数为同一函数对象（trace_service 不再持有逐字副本）。"""
    assert trace_service.token_int is token_usage.token_int
    assert token_int(3) == 3
    assert token_int(True) is None
    assert token_int("12") is None


def test_token_int_is_in_all() -> None:
    """共享符号经公开名导出（对齐模块既有 ``__all__`` 风格）。"""
    assert "TOKEN_KEYS" in token_usage.__all__
    assert "token_int" in token_usage.__all__
