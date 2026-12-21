"""Token 用量归一与累加工具（TUS1，TOKEN_USAGE_STATS_SPEC §3.2）。

为「调用方汇总」（D2：LLM 层不新增阶段，各调用方把 provider 返回的 usage
累加进自己既有的 trace 阶段 details）提供两个零依赖工具：

- ``normalize_usage``：把各 provider 的原始 usage 包归一为 :class:`TokenUsage`
  （D1：新增字段统一为归一结构 ``token_usage``，provider 原始 usage 包不逐次
  透传，避免多次调用无法合并）。识别的形态：
    - OpenAI 兼容：``prompt_tokens`` / ``completion_tokens`` / ``total_tokens``
    - system-one（模式路由）：``input_tokens`` / ``output_tokens``
    - Ollama：``prompt_eval_count`` / ``eval_count``
- ``UsageAccumulator``：线程安全的按调用计数累加器，产出写进阶段 details 的
  ``token_usage`` 字典，供 RAGAS 适配器在 ``asyncio.to_thread`` 并发等场景使用。

缺失语义（D6）：provider 未返回 usage 的调用不补 0、不记 ``null``——
``calls`` 照常计数、``calls_with_usage`` 不加、token 数只累加有 usage 的调用；
若一次调用都没有 usage，则只写 ``calls`` / ``calls_with_usage`` 两个键；
一次调用都没有发生时不写 ``token_usage``（``to_details()`` 返回 ``None``）。
不为统计改变任何请求行为。
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from typing import Any, TypedDict

__all__ = [
    "TOKEN_KEYS",
    "TokenUsage",
    "UsageAccumulator",
    "normalize_usage",
    "token_int",
]


class TokenUsage(TypedDict, total=False):
    """归一后的单次调用 token 用量；键按需出现（D1，只保留三项）。"""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


#: ``prompt_tokens`` 的候选来源键，按优先级排列。
_PROMPT_SOURCES = ("prompt_tokens", "input_tokens", "prompt_eval_count")
#: ``completion_tokens`` 的候选来源键，按优先级排列。
_COMPLETION_SOURCES = ("completion_tokens", "output_tokens", "eval_count")
#: 归一 token 键及固定顺序（``to_details`` 输出与消费方取值共用，对齐规格示例）。
TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")


def token_int(value: Any) -> int | None:
    """合法 token 计数取值：``int`` 且非 ``bool``；其余一律视为缺失。"""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _first_int(raw: Mapping[str, Any], keys: tuple[str, ...]) -> int | None:
    """沿别名优先级取第一个合法 int；非法值丢弃，继续看下一个别名。"""
    for key in keys:
        value = token_int(raw.get(key))
        if value is not None:
            return value
    return None


def normalize_usage(raw: Mapping[str, Any] | None) -> TokenUsage | None:
    """把 provider 原始 usage 包归一为 :class:`TokenUsage`。

    映射规则（D1）：
    - ``prompt_tokens`` ← ``prompt_tokens`` / ``input_tokens`` / ``prompt_eval_count``
    - ``completion_tokens`` ← ``completion_tokens`` / ``output_tokens`` / ``eval_count``
    - ``total_tokens`` ← 原值；缺失且 prompt / completion 都有值时取两者之和
      （原值优先，不覆盖 provider 给出的 total）
    - 非 ``int``（含 ``bool``）的值视为丢弃，沿别名顺序取第一个合法值
    - 没有任何可识别键（或值全部非法）时返回 ``None``；``raw`` 非 Mapping
      （如 ``None``、字符串、列表）同样返回 ``None``

    Args:
        raw: provider 响应中的原始 usage 包（或整个响应字典，见 Ollama 顶层
            ``prompt_eval_count`` / ``eval_count`` 形态）。

    Returns:
        :class:`TokenUsage` 子集，或 ``None``（无任何可识别用量）。
    """
    if not isinstance(raw, Mapping):
        return None
    prompt = _first_int(raw, _PROMPT_SOURCES)
    completion = _first_int(raw, _COMPLETION_SOURCES)
    total = token_int(raw.get("total_tokens"))
    usage: TokenUsage = {}
    if prompt is not None:
        usage["prompt_tokens"] = prompt
    if completion is not None:
        usage["completion_tokens"] = completion
    if total is not None:
        usage["total_tokens"] = total
    elif prompt is not None and completion is not None:
        usage["total_tokens"] = prompt + completion
    if not usage:
        return None
    return usage


class UsageAccumulator:
    """线程安全的 token 用量累加器（D6 缺失语义）。

    供调用方在同一阶段内多次调用 provider 后汇总：每次 ``add`` 计一次调用，
    ``usage`` 非空时逐键累加；``to_details()`` 产出写进阶段 details 的
    ``token_usage`` 字典。内部加锁，供 RAGAS 适配器在 ``asyncio.to_thread``
    并发调用下使用。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls = 0
        self._calls_with_usage = 0
        self._totals: dict[str, int] = {}

    def add(self, usage: TokenUsage | Mapping[str, Any] | None) -> None:
        """记录一次 provider 调用的用量。

        每次调用 ``calls`` 加一（无论是否拿到 usage）；``usage`` 非空时
        ``calls_with_usage`` 加一并逐键累加（D6：未返回 usage 的调用不补 0，
        token 数只累加有 usage 的调用）。

        输入先经 :func:`normalize_usage` 归一：provider 原始 usage 的别名形态
        （``input_tokens`` / ``output_tokens`` / ``prompt_eval_count`` /
        ``eval_count``）不再丢 token；对已归一的输入幂等；有 usage 包但无可识别
        键（归一后为 ``None``）不计 ``calls_with_usage``。
        """
        with self._lock:
            self._calls += 1
            normalized = normalize_usage(usage) if isinstance(usage, Mapping) else None
            if normalized is None:
                return
            self._calls_with_usage += 1
            for key in TOKEN_KEYS:
                value = normalized.get(key)
                if value is None:
                    continue
                self._totals[key] = self._totals.get(key, 0) + value

    def to_details(self) -> dict[str, int] | None:
        """产出阶段 details 的 ``token_usage`` 字典；未发生任何调用时 ``None``。

        形态（D6）：``calls`` 为 0 时返回 ``None``（阶段内没有调用则不写键）；
        ``calls_with_usage`` 为 0 时只含 ``calls`` / ``calls_with_usage`` 两键；
        token 键只出现实际累加到的（如 embedding 没有 ``completion_tokens``）。
        """
        with self._lock:
            if self._calls == 0:
                return None
            details: dict[str, int] = {
                "calls": self._calls,
                "calls_with_usage": self._calls_with_usage,
            }
            for key in TOKEN_KEYS:
                if key in self._totals:
                    details[key] = self._totals[key]
            return details
