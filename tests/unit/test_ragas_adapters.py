"""Ragas Judge 桥接适配层单测（EV1，EVALUATION_RAGAS_SPEC）。

离线确定性：零网络、零真实模型；主 venv 未安装 ragas，测试通过
``sys.modules`` 注入最小 stub 基类来驱动适配器工厂，验证：
- 未安装 ragas 时模块可导入、工厂调用抛带安装提示的 ``ImportError``；
- ``build_ragas_llm`` 经 stub ``BaseRagasLLM`` 桥接 ``BaseLLM.chat()``
  （PromptValue 取纯文本、``n`` 次诚实生成、``is_finished`` 恒 True）；
- ``build_ragas_embeddings`` 经 stub ``BaseRagasEmbeddings`` 桥接
  ``embed_documents`` / ``embed_query`` 与对应 ``aembed_*``；
- 参数类型校验（非 BaseLLM / BaseEmbedding 抛 ``TypeError``）。
"""

from __future__ import annotations

import asyncio
import importlib
import sys
import types
from abc import ABC, abstractmethod

import pytest

from libs.embedding.base_embedding import BaseEmbedding
from libs.llm.base_llm import ChatMessage, ChatResponse
from observability.evaluation import ragas_adapters
from observability.evaluation.ragas_adapters import (
    RAGAS_INSTALL_HINT,
    build_ragas_embeddings,
    build_ragas_llm,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# fakes：项目侧后端
# ---------------------------------------------------------------------------


class FakeLLM:
    """记录调用并返回固定内容的假 LLM（鸭子类型满足适配器所需面）。"""

    def __init__(self, content: str = "fake answer") -> None:
        self.content = content
        self.calls: list[tuple[list[ChatMessage], dict]] = []

    def chat(self, messages, *, trace=None, **kwargs):
        self.calls.append((list(messages), kwargs))
        return ChatResponse(content=self.content, model="fake")


class FakeEmbedding:
    """记录调用并返回确定性向量的假 Embedding。"""

    def __init__(self) -> None:
        self.batch_calls: list[list[str]] = []
        self.single_calls: list[str] = []

    def embed(self, texts, *, trace=None, **kwargs):
        texts = list(texts)
        self.batch_calls.append(texts)
        return [[float(len(t)), 1.0] for t in texts]

    def embed_one(self, text, *, trace=None, **kwargs):
        self.single_calls.append(text)
        return [float(len(text)), 1.0]


# ---------------------------------------------------------------------------
# ragas stub：模拟未安装 ragas 时的最小基类面
# ---------------------------------------------------------------------------


def _install_ragas_stubs(monkeypatch: pytest.MonkeyPatch) -> tuple[type, type]:
    """向 ``sys.modules`` 注入最小 ``ragas.llms.base`` / ``ragas.embeddings.base``。"""

    class StubBaseRagasLLM(ABC):
        @abstractmethod
        def generate_text(self, prompt, n=1, temperature=0.01, stop=None, callbacks=None): ...

        @abstractmethod
        async def agenerate_text(self, prompt, n=1, temperature=0.01, stop=None, callbacks=None): ...

        @abstractmethod
        def is_finished(self, response) -> bool: ...

    class StubBaseRagasEmbeddings(ABC):
        @abstractmethod
        def embed_documents(self, texts): ...

        @abstractmethod
        def embed_query(self, text): ...

        @abstractmethod
        async def aembed_documents(self, texts): ...

        @abstractmethod
        async def aembed_query(self, text): ...

    llms_base = types.ModuleType("ragas.llms.base")
    llms_base.BaseRagasLLM = StubBaseRagasLLM
    embeddings_base = types.ModuleType("ragas.embeddings.base")
    embeddings_base.BaseRagasEmbeddings = StubBaseRagasEmbeddings
    llms_mod = types.ModuleType("ragas.llms")
    llms_mod.base = llms_base
    embeddings_mod = types.ModuleType("ragas.embeddings")
    embeddings_mod.base = embeddings_base
    ragas_mod = types.ModuleType("ragas")
    ragas_mod.llms = llms_mod
    ragas_mod.embeddings = embeddings_mod

    monkeypatch.setitem(sys.modules, "ragas", ragas_mod)
    monkeypatch.setitem(sys.modules, "ragas.llms", llms_mod)
    monkeypatch.setitem(sys.modules, "ragas.llms.base", llms_base)
    monkeypatch.setitem(sys.modules, "ragas.embeddings", embeddings_mod)
    monkeypatch.setitem(sys.modules, "ragas.embeddings.base", embeddings_base)
    return StubBaseRagasLLM, StubBaseRagasEmbeddings


class FakePromptValue:
    """最小 ``PromptValue`` 替身：仅提供 ``to_string()``。"""

    def __init__(self, text: str) -> None:
        self._text = text

    def to_string(self) -> str:
        return self._text


# ---------------------------------------------------------------------------
# 未安装 ragas 的优雅降级
# ---------------------------------------------------------------------------


def test_module_importable_without_ragas() -> None:
    """主 venv 未装 ragas：模块可导入，顶层零 ragas 导入。"""
    module = importlib.import_module("observability.evaluation.ragas_adapters")
    assert module.RAGAS_INSTALL_HINT == RAGAS_INSTALL_HINT
    assert "ragas" not in sys.modules


def test_build_llm_raises_import_error_without_ragas(monkeypatch: pytest.MonkeyPatch) -> None:
    """未安装 ragas 时工厂抛带安装提示的 ImportError，且提示不含密钥类信息。"""
    monkeypatch.setitem(sys.modules, "ragas", None)
    monkeypatch.setitem(sys.modules, "ragas.llms", None)
    monkeypatch.setitem(sys.modules, "ragas.llms.base", None)
    monkeypatch.setitem(sys.modules, "ragas.embeddings", None)
    monkeypatch.setitem(sys.modules, "ragas.embeddings.base", None)
    with pytest.raises(ImportError, match="ragas is not installed"):
        build_ragas_llm(FakeLLM())  # type: ignore[arg-type]


def test_install_hint_mentions_eval_extra() -> None:
    """安装提示指向 `[eval]` 可选依赖组（D2 终裁口径）。"""
    assert "[eval]" in RAGAS_INSTALL_HINT


# ---------------------------------------------------------------------------
# build_ragas_llm
# ---------------------------------------------------------------------------


def test_build_llm_wraps_chat_and_returns_llm_result(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_base, _ = _install_ragas_stubs(monkeypatch)
    fake = FakeLLM(content="rrf answer")
    adapter = build_ragas_llm(fake)  # type: ignore[arg-type]
    assert isinstance(adapter, stub_base)

    from langchain_core.language_models.llms import LLMResult  # noqa: PLC0415

    result = adapter.generate_text(FakePromptValue(prompt_text := "how does rrf work?"), n=1)
    assert isinstance(result, LLMResult)
    assert result.generations[0][0].text == "rrf answer"
    assert len(fake.calls) == 1
    messages, kwargs = fake.calls[0]
    assert messages[0].role == "user" and messages[0].content == prompt_text
    assert kwargs.get("temperature") == 0.01
    assert adapter.is_finished(result) is True
    assert adapter._llm is fake


def test_build_llm_honest_n_generations(monkeypatch: pytest.MonkeyPatch) -> None:
    """``n>1`` 时按 n 次真实调用生成（不复制同一响应占位）。"""
    _install_ragas_stubs(monkeypatch)
    fake = FakeLLM()
    adapter = build_ragas_llm(fake)  # type: ignore[arg-type]
    result = adapter.generate_text(FakePromptValue("q"), n=3)
    assert len(result.generations[0]) == 3
    assert len(fake.calls) == 3


def test_build_llm_async_bridge(monkeypatch: pytest.MonkeyPatch) -> None:
    """``agenerate_text`` 经线程池包装同步路径，返回与同步一致的结果。"""
    _install_ragas_stubs(monkeypatch)
    fake = FakeLLM(content="async answer")
    adapter = build_ragas_llm(fake)  # type: ignore[arg-type]
    result = asyncio.run(adapter.agenerate_text(FakePromptValue("q"), n=2))
    assert result.generations[0][0].text == "async answer"
    assert len(fake.calls) == 2


def test_build_llm_rejects_non_base_llm() -> None:
    """非 ``BaseLLM`` 实例直接 ``TypeError``，不触发 ragas 导入。"""
    with pytest.raises(TypeError, match="BaseLLM"):
        build_ragas_llm(object())  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# build_ragas_embeddings
# ---------------------------------------------------------------------------


def test_build_embeddings_wraps_batch_and_single(monkeypatch: pytest.MonkeyPatch) -> None:
    _, stub_base = _install_ragas_stubs(monkeypatch)
    fake = FakeEmbedding()
    adapter = build_ragas_embeddings(fake)  # type: ignore[arg-type]
    assert isinstance(adapter, stub_base)

    assert adapter.embed_documents(["a", "bb"]) == [[1.0, 1.0], [2.0, 1.0]]
    assert fake.batch_calls == [["a", "bb"]]
    assert adapter.embed_query("ccc") == [3.0, 1.0]
    assert fake.single_calls == ["ccc"]
    assert adapter._embedding is fake


def test_build_embeddings_async_bridge(monkeypatch: pytest.MonkeyPatch) -> None:
    """``aembed_documents`` / ``aembed_query`` 与同步结果一致。"""
    _install_ragas_stubs(monkeypatch)
    fake = FakeEmbedding()
    adapter = build_ragas_embeddings(fake)  # type: ignore[arg-type]
    assert asyncio.run(adapter.aembed_documents(["x"])) == [[1.0, 1.0]]
    assert asyncio.run(adapter.aembed_query("yy")) == [2.0, 1.0]


def test_build_embeddings_rejects_non_base_embedding() -> None:
    """非 ``BaseEmbedding`` 实例直接 ``TypeError``，不触发 ragas 导入。"""
    with pytest.raises(TypeError, match="BaseEmbedding"):
        build_ragas_embeddings(object())  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# TUS4（TOKEN_USAGE_STATS_SPEC）：可选 UsageAccumulator（G4，D6 缺失语义）
# ---------------------------------------------------------------------------


class _UsageLLM:
    """每次 chat 返回带归一形态 usage 的假 LLM。"""

    def __init__(self, usage: dict | None = None) -> None:
        self.usage = usage
        self.calls = 0

    def chat(self, messages, *, trace=None, **kwargs):
        self.calls += 1
        return ChatResponse(content="judge answer", model="fake", usage=dict(self.usage) if self.usage else None)


class _UsageEmbedding(BaseEmbedding):
    """覆盖 ``embed_with_usage`` 的假 Embedding（模拟 TUS1 后的真实 provider）。"""

    def __init__(self, usage: dict | None = None) -> None:
        self.usage = usage
        self.ewu_calls: list[list[str]] = []

    def embed(self, texts, *, trace=None, **kwargs):
        return [[float(len(t)), 1.0] for t in texts]

    def embed_with_usage(self, texts, *, trace=None, **kwargs):
        from libs.embedding.base_embedding import EmbeddingResult  # noqa: PLC0415

        texts = list(texts)
        self.ewu_calls.append(texts)
        return EmbeddingResult(
            vectors=[[float(len(t)), 1.0] for t in texts],
            usage=dict(self.usage) if self.usage else None,
        )


def _llm_usage(usage: dict | None):
    return _UsageLLM(usage)


def test_build_llm_accumulator_accumulates_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_ragas_stubs(monkeypatch)
    from core.trace.token_usage import UsageAccumulator

    acc = UsageAccumulator()
    fake = _llm_usage({"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12})
    adapter = build_ragas_llm(fake, acc)  # type: ignore[arg-type]
    adapter.generate_text(FakePromptValue("q"), n=3)
    assert acc.to_details() == {
        "calls": 3,
        "calls_with_usage": 3,
        "prompt_tokens": 30,
        "completion_tokens": 6,
        "total_tokens": 36,
    }


def test_build_llm_accumulator_none_matches_baseline(monkeypatch: pytest.MonkeyPatch) -> None:
    """缺省 None：调用行为与基线逐字节一致（响应内容与调用次数不变）。"""
    _install_ragas_stubs(monkeypatch)
    fake = _llm_usage({"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12})
    adapter = build_ragas_llm(fake)  # type: ignore[arg-type]
    result = adapter.generate_text(FakePromptValue("q"), n=2)
    assert [g.text for g in result.generations[0]] == ["judge answer", "judge answer"]
    assert fake.calls == 2


def test_build_llm_counts_calls_without_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    """provider 未返回 usage：calls 照计、无 token 键（D6）。"""
    _install_ragas_stubs(monkeypatch)
    from core.trace.token_usage import UsageAccumulator

    acc = UsageAccumulator()
    adapter = build_ragas_llm(_llm_usage(None), acc)  # type: ignore[arg-type]
    adapter.generate_text(FakePromptValue("q"), n=2)
    assert acc.to_details() == {"calls": 2, "calls_with_usage": 0}


def test_build_llm_concurrent_accumulation_deterministic(monkeypatch: pytest.MonkeyPatch) -> None:
    """并发（asyncio.to_thread 路径）下累加结果确定：20 任务 × 每任务 n=5。"""
    _install_ragas_stubs(monkeypatch)
    from core.trace.token_usage import UsageAccumulator

    acc = UsageAccumulator()
    adapter = build_ragas_llm(
        _llm_usage({"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3}), acc
    )  # type: ignore[arg-type]

    async def drive() -> None:
        import asyncio

        await asyncio.gather(*(adapter.agenerate_text(FakePromptValue(f"q{i}"), n=5) for i in range(20)))

    asyncio.run(drive())
    assert acc.to_details() == {
        "calls": 100,
        "calls_with_usage": 100,
        "prompt_tokens": 200,
        "completion_tokens": 100,
        "total_tokens": 300,
    }


def test_build_llm_set_usage_accumulator_swaps(monkeypatch: pytest.MonkeyPatch) -> None:
    """``set_usage_accumulator`` 每题换新累加器并复位为 None（RagasEvaluator 挂载协议）。"""
    _install_ragas_stubs(monkeypatch)
    from core.trace.token_usage import UsageAccumulator

    acc_a, acc_b = UsageAccumulator(), UsageAccumulator()
    adapter = build_ragas_llm(_llm_usage({"prompt_tokens": 1, "total_tokens": 1}))  # type: ignore[arg-type]
    adapter.set_usage_accumulator(acc_a)
    adapter.generate_text(FakePromptValue("q"))
    adapter.set_usage_accumulator(acc_b)
    adapter.generate_text(FakePromptValue("q"))
    assert acc_a.to_details() == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 1,
        "total_tokens": 1,
    }
    assert acc_b.to_details() == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 1,
        "total_tokens": 1,
    }
    adapter.set_usage_accumulator(None)
    adapter.generate_text(FakePromptValue("q"))
    assert acc_b.to_details()["calls"] == 1  # 卸载后不再累加


def test_build_embeddings_accumulator_uses_embed_with_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """真实路径（embed_with_usage）：usage 归一累加，batch 与 query 两入口都计。"""
    _install_ragas_stubs(monkeypatch)
    from core.trace.token_usage import UsageAccumulator

    acc = UsageAccumulator()
    fake = _UsageEmbedding(usage={"prompt_tokens": 4, "total_tokens": 4})
    adapter = build_ragas_embeddings(fake, acc)  # type: ignore[arg-type]
    assert adapter.embed_documents(["a", "bb"]) == [[1.0, 1.0], [2.0, 1.0]]
    assert adapter.embed_query("ccc") == [3.0, 1.0]
    assert fake.ewu_calls == [["a", "bb"], ["ccc"]]  # 走 TUS1 取值路径
    assert acc.to_details() == {
        "calls": 2,
        "calls_with_usage": 2,
        "prompt_tokens": 8,
        "total_tokens": 8,
    }


def test_build_embeddings_fallback_counts_calls_without_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """鸭子类型替身（无 embed_with_usage）：沿用 embed / embed_one，调用照计、无用量。"""
    _install_ragas_stubs(monkeypatch)
    from core.trace.token_usage import UsageAccumulator

    acc = UsageAccumulator()
    fake = FakeEmbedding()
    adapter = build_ragas_embeddings(fake, acc)  # type: ignore[arg-type]
    adapter.embed_documents(["a"])
    adapter.embed_query("bb")
    assert fake.batch_calls == [["a"]]  # 既有调用路径不变
    assert fake.single_calls == ["bb"]
    assert acc.to_details() == {"calls": 2, "calls_with_usage": 0}


def test_build_embeddings_concurrent_accumulation_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """aembed_* 并发（asyncio.to_thread）下累加结果确定。"""
    _install_ragas_stubs(monkeypatch)
    from core.trace.token_usage import UsageAccumulator

    acc = UsageAccumulator()
    adapter = build_ragas_embeddings(
        _UsageEmbedding(usage={"total_tokens": 2}), acc
    )  # type: ignore[arg-type]

    async def drive() -> None:
        import asyncio

        await asyncio.gather(
            *(adapter.aembed_documents(["x", "y"]) for _ in range(10)),
            *(adapter.aembed_query("z") for _ in range(10)),
        )

    asyncio.run(drive())
    assert acc.to_details() == {
        "calls": 20,
        "calls_with_usage": 20,
        "total_tokens": 40,
    }
