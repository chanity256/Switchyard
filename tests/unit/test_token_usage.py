"""``core.trace.token_usage`` 单测（TUS1，TOKEN_USAGE_STATS_SPEC §3.2 / §4）。

覆盖：
- ``normalize_usage``：OpenAI 兼容 / system-one / Ollama 各形态、非法值丢弃、
  ``total`` 原值优先与缺失时求和、无任何可识别键返回 ``None``。
- ``UsageAccumulator``：无调用返回 ``None``、全缺失只出计数键、部分缺失只出
  累加到的键、混合缺失、多线程并发累加结果确定。
- ``BaseEmbedding.embed_with_usage`` 缺省实现：fake 只实现 ``embed`` 零改动
  兼容，返回 ``usage=None``。
"""

from __future__ import annotations

import threading

from core.trace.token_usage import (
    EXTENSION_TOKEN_KEYS,
    TOKEN_KEYS,
    UsageAccumulator,
    normalize_usage,
)
from libs.embedding.base_embedding import BaseEmbedding, EmbeddingResult


class _FakeEmbedding(BaseEmbedding):
    """只实现 ``embed`` 的 fake：应走缺省 ``embed_with_usage`` 实现。"""

    def embed(self, texts, *, trace=None, **kwargs):  # noqa: ANN001, ANN003
        return [[float(len(t)), 1.0] for t in texts]


# ---------------------------------------------------------------------------
# normalize_usage：各 provider 形态
# ---------------------------------------------------------------------------


def test_normalize_openai_chat_form_full():
    raw = {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}
    assert normalize_usage(raw) == {
        "prompt_tokens": 3,
        "completion_tokens": 4,
        "total_tokens": 7,
    }


def test_normalize_openai_embedding_form_no_completion():
    raw = {"prompt_tokens": 5, "total_tokens": 5}
    assert normalize_usage(raw) == {"prompt_tokens": 5, "total_tokens": 5}


def test_normalize_system_one_form_aliases():
    assert normalize_usage({"input_tokens": 10, "output_tokens": 2}) == {
        "prompt_tokens": 10,
        "completion_tokens": 2,
        "total_tokens": 12,
    }


def test_normalize_ollama_form_aliases():
    assert normalize_usage({"prompt_eval_count": 100, "eval_count": 20}) == {
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "total_tokens": 120,
    }


def test_normalize_total_keeps_provider_value_over_sum():
    raw = {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 99}
    assert normalize_usage(raw)["total_tokens"] == 99


def test_normalize_total_computed_only_when_both_sides_present():
    assert normalize_usage({"prompt_tokens": 5}) == {"prompt_tokens": 5}
    assert normalize_usage({"completion_tokens": 2}) == {"completion_tokens": 2}


# ---------------------------------------------------------------------------
# normalize_usage：非法值丢弃
# ---------------------------------------------------------------------------


def test_normalize_invalid_value_dropped_falls_back_to_alias():
    assert normalize_usage({"prompt_tokens": "5", "input_tokens": 7}) == {"prompt_tokens": 7}
    assert normalize_usage({"prompt_tokens": None, "input_tokens": 7}) == {"prompt_tokens": 7}


def test_normalize_bool_values_dropped():
    assert normalize_usage({"prompt_tokens": True, "input_tokens": 8}) == {"prompt_tokens": 8}
    assert normalize_usage({"prompt_tokens": 3, "completion_tokens": False}) == {"prompt_tokens": 3}


def test_normalize_float_values_dropped():
    assert normalize_usage({"prompt_tokens": 1.5}) is None


def test_normalize_no_recognized_keys_returns_none():
    assert normalize_usage({"foo": 1, "bar": 2}) is None
    assert normalize_usage({}) is None


def test_normalize_none_and_non_mapping_return_none():
    for raw in (None, "5", 5, [1, 2], ("a",)):
        assert normalize_usage(raw) is None


# ---------------------------------------------------------------------------
# normalize_usage：扩展口径（TUF2，D3：两个可选键，不计入 total）
# ---------------------------------------------------------------------------


def test_normalize_openai_nested_extension_keys():
    """OpenAI 兼容嵌套形态：prompt_tokens_details / completion_tokens_details。"""
    raw = {
        "prompt_tokens": 6617,
        "completion_tokens": 3000,
        "total_tokens": 9617,
        "prompt_tokens_details": {"cached_tokens": 6400},
        "completion_tokens_details": {"reasoning_tokens": 1597},
    }
    usage = normalize_usage(raw)
    assert usage == {
        "prompt_tokens": 6617,
        "completion_tokens": 3000,
        "total_tokens": 9617,
        "cached_prompt_tokens": 6400,
        "reasoning_tokens": 1597,
    }


def test_normalize_deepseek_native_cached_alias():
    """DeepSeek 原生顶层别名 prompt_cache_hit_tokens；未映射的旁键不进结果。"""
    usage = normalize_usage({
        "prompt_tokens": 100,
        "completion_tokens": 10,
        "total_tokens": 110,
        "prompt_cache_hit_tokens": 64,
        "prompt_cache_miss_tokens": 36,
    })
    assert usage["cached_prompt_tokens"] == 64
    assert set(usage) == {
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "cached_prompt_tokens",
    }


def test_normalize_nested_cached_priority_over_native_alias():
    """嵌套形态优先于顶层原生别名（D3 别名优先级）。"""
    raw = {
        "prompt_tokens": 5,
        "prompt_cache_hit_tokens": 1,
        "prompt_tokens_details": {"cached_tokens": 4},
    }
    assert normalize_usage(raw)["cached_prompt_tokens"] == 4


def test_normalize_extension_invalid_values_dropped():
    """扩展键值非法（bool / 字符串 / None）一律丢弃，沿别名链取合法值。"""
    raw = {
        "prompt_tokens": 5,
        "prompt_tokens_details": {"cached_tokens": True},
        "prompt_cache_hit_tokens": "x",
        "completion_tokens_details": {"reasoning_tokens": None},
    }
    assert normalize_usage(raw) == {"prompt_tokens": 5}


def test_normalize_extension_non_mapping_containers_ignored():
    """嵌套容器形态不符（字符串 / 列表）视为缺失，不影响既有三键。"""
    raw = {"prompt_tokens": 5, "prompt_tokens_details": "oops", "completion_tokens_details": [1]}
    assert normalize_usage(raw) == {"prompt_tokens": 5}


def test_normalize_extension_only_returns_none():
    """只有扩展键、没有任何三项键时不构成用量（返回 None）。"""
    assert normalize_usage({
        "prompt_tokens_details": {"cached_tokens": 6400},
        "completion_tokens_details": {"reasoning_tokens": 1597},
    }) is None
    assert normalize_usage({"prompt_cache_hit_tokens": 64, "reasoning_tokens": 2}) is None


def test_normalize_extension_keys_not_counted_into_total():
    """cached / reasoning 是子集：total 不变，也不参与缺失求和。"""
    raw = {
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "prompt_tokens_details": {"cached_tokens": 8},
        "completion_tokens_details": {"reasoning_tokens": 3},
    }
    usage = normalize_usage(raw)
    assert usage["total_tokens"] == 15
    assert usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"]


def test_normalize_without_extension_keys_output_identical_to_baseline():
    """provider 不回传扩展键时归一输出与基线逐字节一致（键集与键序）。"""
    usage = normalize_usage({"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7})
    assert usage == {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}
    assert list(usage) == ["prompt_tokens", "completion_tokens", "total_tokens"]


def test_normalize_extension_idempotent_for_normalized_input():
    """已归一输入（含扩展键）再归一结果不变。"""
    usage = normalize_usage({
        "prompt_tokens": 3,
        "completion_tokens": 4,
        "total_tokens": 7,
        "prompt_tokens_details": {"cached_tokens": 2},
        "completion_tokens_details": {"reasoning_tokens": 1},
    })
    assert normalize_usage(usage) == usage


def test_token_keys_contract_unchanged_and_extension_keys_exported():
    """TUR8 契约不变（TOKEN_KEYS 三项）+ 扩展键元组公开导出。"""
    from core.trace import token_usage

    assert TOKEN_KEYS == ("prompt_tokens", "completion_tokens", "total_tokens")
    assert EXTENSION_TOKEN_KEYS == ("cached_prompt_tokens", "reasoning_tokens")
    assert token_usage.EXTENSION_TOKEN_KEYS is EXTENSION_TOKEN_KEYS
    assert "EXTENSION_TOKEN_KEYS" in token_usage.__all__


# ---------------------------------------------------------------------------
# UsageAccumulator
# ---------------------------------------------------------------------------


def test_accumulator_no_calls_returns_none():
    assert UsageAccumulator().to_details() is None


def test_accumulator_all_calls_without_usage_only_counts():
    acc = UsageAccumulator()
    acc.add(None)
    acc.add({})
    details = acc.to_details()
    assert details == {"calls": 2, "calls_with_usage": 0}
    assert list(details) == ["calls", "calls_with_usage"]


def test_accumulator_accumulates_normalized_usages():
    acc = UsageAccumulator()
    acc.add(normalize_usage({"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}))
    acc.add(normalize_usage({"input_tokens": 10, "output_tokens": 2}))
    acc.add(normalize_usage({"prompt_eval_count": 7, "eval_count": 3}))
    details = acc.to_details()
    assert details == {
        "calls": 3,
        "calls_with_usage": 3,
        "prompt_tokens": 117,
        "completion_tokens": 25,
        "total_tokens": 142,
    }
    assert list(details) == [
        "calls",
        "calls_with_usage",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
    ]


def test_accumulator_partial_keys_only_present_ones():
    """embedding 形态没有 completion_tokens：details 只出现累加到的键。"""
    acc = UsageAccumulator()
    acc.add(normalize_usage({"prompt_tokens": 5, "total_tokens": 5}))
    details = acc.to_details()
    assert details == {"calls": 1, "calls_with_usage": 1, "prompt_tokens": 5, "total_tokens": 5}
    assert "completion_tokens" not in details


def test_accumulator_mixed_none_and_usage():
    acc = UsageAccumulator()
    acc.add(None)
    acc.add(normalize_usage({"prompt_tokens": 4, "total_tokens": 4}))
    assert acc.to_details() == {
        "calls": 2,
        "calls_with_usage": 1,
        "prompt_tokens": 4,
        "total_tokens": 4,
    }


def test_accumulator_multithreaded_accumulation_deterministic():
    acc = UsageAccumulator()
    usage = {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}
    threads = 8
    per_thread = 50
    barrier = threading.Barrier(threads)

    def worker():
        barrier.wait()
        for _ in range(per_thread):
            acc.add(usage)

    runners = [threading.Thread(target=worker) for _ in range(threads)]
    for t in runners:
        t.start()
    for t in runners:
        t.join()
    assert acc.to_details() == {
        "calls": threads * per_thread,
        "calls_with_usage": threads * per_thread,
        "prompt_tokens": threads * per_thread,
        "completion_tokens": threads * per_thread * 2,
        "total_tokens": threads * per_thread * 3,
    }


# ---------------------------------------------------------------------------
# UsageAccumulator.add 的输入归一（TUS-INT 缺陷 3）
# ---------------------------------------------------------------------------


def test_accumulator_add_normalizes_alias_forms():
    """provider 原始别名形态直接 add：token 不再丢失（调用点无需先归一）。"""
    acc = UsageAccumulator()
    acc.add({"input_tokens": 200, "output_tokens": 30, "total_tokens": 230})
    acc.add({"prompt_eval_count": 7, "eval_count": 3})
    assert acc.to_details() == {
        "calls": 2,
        "calls_with_usage": 2,
        "prompt_tokens": 207,
        "completion_tokens": 33,
        "total_tokens": 240,
    }


def test_accumulator_add_normalization_idempotent_for_normalized_input():
    """已归一输入再归一结果不变；total 缺失且只有单侧时不派生 total。"""
    acc = UsageAccumulator()
    acc.add({"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
    acc.add({"prompt_tokens": 5})
    assert acc.to_details() == {
        "calls": 2,
        "calls_with_usage": 2,
        "prompt_tokens": 105,
        "completion_tokens": 20,
        "total_tokens": 120,
    }


def test_accumulator_add_unrecognized_keys_not_counted_as_usage():
    """有 usage 包但无可识别键：计调用、不计 calls_with_usage、不累加。"""
    acc = UsageAccumulator()
    acc.add({"foo": 5, "reasoning_tokens": 2})
    acc.add({"input_tokens": "many", "output_tokens": None})
    assert acc.to_details() == {"calls": 2, "calls_with_usage": 0}
    assert list(acc.to_details()) == ["calls", "calls_with_usage"]


def test_accumulator_add_alias_invalid_falls_back_to_canonical():
    """别名值非法时沿优先级回退到规范键取值。"""
    acc = UsageAccumulator()
    acc.add({"input_tokens": "10", "prompt_tokens": 4})
    assert acc.to_details() == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 4,
    }


# ---------------------------------------------------------------------------
# UsageAccumulator：扩展口径累加（TUF2，D3）
# ---------------------------------------------------------------------------


def test_accumulator_accumulates_extension_keys_with_fixed_order():
    """扩展键与三项同样逐键累加；to_details 顺序为三项在前、扩展键在后。"""
    acc = UsageAccumulator()
    acc.add({
        "prompt_tokens": 6617,
        "completion_tokens": 3000,
        "prompt_tokens_details": {"cached_tokens": 6400},
        "completion_tokens_details": {"reasoning_tokens": 1597},
    })
    acc.add({"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "prompt_cache_hit_tokens": 4})
    details = acc.to_details()
    assert details == {
        "calls": 2,
        "calls_with_usage": 2,
        "prompt_tokens": 6627,
        "completion_tokens": 3005,
        "total_tokens": 9632,
        "cached_prompt_tokens": 6404,
        "reasoning_tokens": 1597,
    }
    assert list(details) == [
        "calls",
        "calls_with_usage",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "cached_prompt_tokens",
        "reasoning_tokens",
    ]


def test_accumulator_extension_only_input_not_counted_as_usage():
    """只有扩展键的输入归一为 None：计调用、不计 calls_with_usage、不累加。"""
    acc = UsageAccumulator()
    acc.add({"prompt_tokens_details": {"cached_tokens": 5}})
    acc.add({"completion_tokens_details": {"reasoning_tokens": 2}})
    assert acc.to_details() == {"calls": 2, "calls_with_usage": 0}
    assert list(acc.to_details()) == ["calls", "calls_with_usage"]


def test_accumulator_extension_keys_not_counted_into_total():
    """扩展键累加进自己的键，不混入 total_tokens。"""
    acc = UsageAccumulator()
    acc.add({
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "total_tokens": 150,
        "prompt_tokens_details": {"cached_tokens": 90},
        "completion_tokens_details": {"reasoning_tokens": 40},
    })
    details = acc.to_details()
    assert details["total_tokens"] == 150
    assert details["cached_prompt_tokens"] == 90
    assert details["reasoning_tokens"] == 40


def test_accumulator_extension_keys_multithreaded_deterministic():
    acc = UsageAccumulator()
    usage = {
        "prompt_tokens": 1,
        "completion_tokens": 2,
        "total_tokens": 3,
        "prompt_tokens_details": {"cached_tokens": 1},
        "completion_tokens_details": {"reasoning_tokens": 1},
    }
    threads = 8
    per_thread = 50
    barrier = threading.Barrier(threads)

    def worker():
        barrier.wait()
        for _ in range(per_thread):
            acc.add(usage)

    runners = [threading.Thread(target=worker) for _ in range(threads)]
    for t in runners:
        t.start()
    for t in runners:
        t.join()
    assert acc.to_details() == {
        "calls": threads * per_thread,
        "calls_with_usage": threads * per_thread,
        "prompt_tokens": threads * per_thread,
        "completion_tokens": threads * per_thread * 2,
        "total_tokens": threads * per_thread * 3,
        "cached_prompt_tokens": threads * per_thread,
        "reasoning_tokens": threads * per_thread,
    }


# ---------------------------------------------------------------------------
# BaseEmbedding.embed_with_usage 缺省实现（fake 零改动兼容）
# ---------------------------------------------------------------------------


def test_fake_embedding_default_embed_with_usage_returns_none_usage():
    emb = _FakeEmbedding()
    result = emb.embed_with_usage(["hi", "there"])
    assert isinstance(result, EmbeddingResult)
    assert result.vectors == [[2.0, 1.0], [5.0, 1.0]]
    assert result.usage is None
    # 既有便捷方法不受影响
    assert emb.embed_one("hi") == [2.0, 1.0]
