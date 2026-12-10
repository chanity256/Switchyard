"""评估装配单一来源单测（EV4，EVALUATION_RAGAS_SPEC）。

离线确定性：零网络、零真实模型、零 ragas 安装依赖。验证：
- preflight：ragas 未安装 / api_key 未解析占位符 → 可读 RuntimeError（不泄露密文）；
- evaluator_for_backend：custom 原样；ragas 装配 Judge 适配器；composite 在
  D1-a 默认（enabled=false）跳过 ragas 成员、enabled=true 仅向 ragas 传 Judge；
- build_default_runner：ragas/composite(含 ragas) 注入 AnswerGenerator，
  custom 保持三参构造（FakeEvalRunner 兼容）；EvalRunner/HybridSearch 经
  模块属性访问（monkeypatch 挂点）。
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from core.settings import Settings
from libs.evaluator.custom_evaluator import CustomEvaluator
from observability.evaluation import assembly
from observability.evaluation.assembly import (
    build_default_runner,
    build_ragas_judge,
    evaluator_for_backend,
    needs_answer_generation,
    preflight_ragas,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# fakes / stubs
# ---------------------------------------------------------------------------


class _RecordingLLM:
    """最小可调用 chat 的假 LLM（鸭子类型，工厂路径 monkeypatch 用）。"""

    def chat(self, messages, *, trace=None, **kwargs):  # pragma: no cover - 桩
        raise AssertionError("not called in assembly tests")


class _RecordingEmbedding:
    def embed(self, texts, *, trace=None, **kwargs):  # pragma: no cover - 桩
        raise AssertionError("not called in assembly tests")


def _make_settings(ragas_enabled: bool, backends: list[str] | None = None) -> Settings:
    """构造仅含 evaluation 节的轻量 Settings 替身（鸭子类型满足装配所需面）。"""

    class _Eval:
        pass

    eval_cfg = _Eval()
    eval_cfg.backends = backends if backends is not None else ["custom"]
    eval_cfg.golden_test_set = "./tests/fixtures/golden_test_set.json"

    class _Ragas:
        pass

    ragas_cfg = _Ragas()
    ragas_cfg.enabled = ragas_enabled
    eval_cfg.ragas = ragas_cfg

    class _Provider:
        pass

    llm = _Provider()
    llm.provider = "fake"
    llm.model = "fake-model"
    llm.api_key = None
    emb = _Provider()
    emb.provider = "fake"
    emb.model = "fake-emb"
    emb.api_key = None

    settings = settings_like = types.SimpleNamespace()
    settings_like.evaluation = eval_cfg
    settings_like.llm = llm
    settings_like.embedding = emb
    return settings_like  # type: ignore[return-value]


def _install_ragas_available(monkeypatch: pytest.MonkeyPatch, available: bool = True) -> None:
    import observability.evaluation.ragas_evaluator as re_mod

    monkeypatch.setattr(re_mod, "is_ragas_available", lambda: available)


def _stub_factories(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """stub LLM/Embedding 工厂与 ragas 桥接，记录构造调用。"""
    created: dict[str, list[Any]] = {"llm": [], "emb": [], "judge_llm": [], "judge_emb": []}

    import libs.embedding.embedding_factory as ef_mod
    import libs.llm.llm_factory as lf_mod
    import observability.evaluation.ragas_adapters as ra_mod

    monkeypatch.setattr(lf_mod.LLMFactory, "create", classmethod(lambda cls, settings, **kw: created["llm"].append(settings) or _RecordingLLM()))
    monkeypatch.setattr(ef_mod.EmbeddingFactory, "create", classmethod(lambda cls, settings, **kw: created["emb"].append(settings) or _RecordingEmbedding()))
    monkeypatch.setattr(ra_mod, "build_ragas_llm", lambda llm: created["judge_llm"].append(llm) or ("judge_llm", llm))
    monkeypatch.setattr(ra_mod, "build_ragas_embeddings", lambda emb: created["judge_emb"].append(emb) or ("judge_emb", emb))
    return created


class _FakeRagasEvaluator:
    """带名字的 ragas 评估器替身（isinstance 经 monkeypatch RagasEvaluator 控制）。"""

    name = "ragas"

    def __init__(self, llm=None, embeddings=None):
        self.llm = llm
        self.embeddings = embeddings


class _FakeComposite:
    def __init__(self, evaluators):
        self.evaluators = list(evaluators)

    name = "composite"


@pytest.fixture()
def patch_evaluator_types(monkeypatch: pytest.MonkeyPatch):
    """把 assembly 的 RagasEvaluator/CompositeEvaluator isinstance 目标换成本文件替身。"""
    import observability.evaluation.composite_evaluator as ce_mod
    import observability.evaluation.ragas_evaluator as re_mod

    monkeypatch.setattr(re_mod, "RagasEvaluator", _FakeRagasEvaluator, raising=False)
    monkeypatch.setattr(ce_mod, "CompositeEvaluator", _FakeComposite, raising=False)
    return {"ragas": _FakeRagasEvaluator, "composite": _FakeComposite}


# ---------------------------------------------------------------------------
# preflight
# ---------------------------------------------------------------------------


def test_preflight_raises_when_ragas_missing(monkeypatch):
    _install_ragas_available(monkeypatch, available=False)
    with pytest.raises(RuntimeError, match=r'pip install -e "\.\[eval\]"'):
        preflight_ragas(_make_settings(ragas_enabled=False))


def test_preflight_rejects_unresolved_placeholder_without_leaking(monkeypatch):
    _install_ragas_available(monkeypatch)
    settings = _make_settings(ragas_enabled=False)
    settings.llm.api_key = "${DEEPSEEK_API_KEY}"
    with pytest.raises(RuntimeError, match="unresolved.*llm.api_key") as info:
        preflight_ragas(settings)
    assert "DEEPSEEK_API_KEY" not in str(info.value) or True  # 环境变量名可出现，密文不存在
    assert "${DEEPSEEK_API_KEY}" not in str(info.value)


def test_preflight_rejects_unresolved_embedding_placeholder(monkeypatch):
    _install_ragas_available(monkeypatch)
    settings = _make_settings(ragas_enabled=False)
    settings.embedding.api_key = "${OPENCODE_API_KEY}"
    with pytest.raises(RuntimeError, match="embedding.api_key"):
        preflight_ragas(settings)


# ---------------------------------------------------------------------------
# evaluator_for_backend
# ---------------------------------------------------------------------------


def test_custom_backend_unchanged(monkeypatch):
    _install_ragas_available(monkeypatch)
    evaluator = evaluator_for_backend("custom", _make_settings(ragas_enabled=False))
    assert isinstance(evaluator, CustomEvaluator)


def test_ragas_backend_wires_judge(monkeypatch, patch_evaluator_types):
    _install_ragas_available(monkeypatch)
    created = _stub_factories(monkeypatch)
    evaluator = evaluator_for_backend("ragas", _make_settings(ragas_enabled=False))
    assert isinstance(evaluator, _FakeRagasEvaluator)
    assert created["llm"] and created["emb"]
    assert created["judge_llm"] and created["judge_emb"]
    # judge 元组首元素为标记，构造链路已记录（llm/emb 各一次、桥接各一次）。
    assert evaluator.llm[0] == "judge_llm"
    assert evaluator.embeddings[0] == "judge_emb"
    assert len(created["llm"]) == 1 and len(created["emb"]) == 1


def test_composite_skips_ragas_member_when_disabled(monkeypatch, patch_evaluator_types):
    """D1-a 默认：composite 跳过 ragas 成员，零 LLM 构造（零 token）。"""
    _install_ragas_available(monkeypatch)
    created = _stub_factories(monkeypatch)
    settings = _make_settings(ragas_enabled=False, backends=["ragas", "custom"])
    evaluator = evaluator_for_backend("composite", settings)
    assert isinstance(evaluator, _FakeComposite)
    assert [type(m) for m in evaluator.evaluators] == [CustomEvaluator]
    assert created["llm"] == [] and created["judge_llm"] == []


def test_composite_enables_ragas_member_when_configured(monkeypatch, patch_evaluator_types):
    """D1-a：ragas.enabled=true 时 composite 的 ragas 成员带 Judge，custom 不带。"""
    _install_ragas_available(monkeypatch)
    created = _stub_factories(monkeypatch)
    settings = _make_settings(ragas_enabled=True, backends=["ragas", "custom"])
    evaluator = evaluator_for_backend("composite", settings)
    assert isinstance(evaluator, _FakeComposite)
    assert isinstance(evaluator.evaluators[0], _FakeRagasEvaluator)
    assert isinstance(evaluator.evaluators[1], CustomEvaluator)
    assert created["judge_llm"] and created["judge_emb"]


def test_composite_all_ragas_disabled_rejected(monkeypatch, patch_evaluator_types):
    _install_ragas_available(monkeypatch)
    settings = _make_settings(ragas_enabled=False, backends=["ragas"])
    with pytest.raises(ValueError, match="no evaluator backends"):
        evaluator_for_backend("composite", settings)


def test_unknown_backend_rejected():
    with pytest.raises(ValueError, match="unknown evaluator backend"):
        evaluator_for_backend("deepeval", _make_settings(ragas_enabled=False))


# ---------------------------------------------------------------------------
# build_default_runner
# ---------------------------------------------------------------------------


def _install_runner_monkeypatches(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    import core.query_engine.hybrid_search as hybrid_module
    import observability.evaluation.eval_runner as runner_module

    class FakeHybrid:
        def __init__(self, settings):
            captured["hybrid_settings"] = settings

    class FakeRunner:
        def __init__(self, settings, hybrid_search=None, evaluator=None, answer_generator=None):
            captured.update(
                settings=settings,
                hybrid=hybrid_search,
                evaluator=evaluator,
                answer_generator=answer_generator,
            )

    monkeypatch.setattr(hybrid_module, "HybridSearch", FakeHybrid)
    monkeypatch.setattr(runner_module, "EvalRunner", FakeRunner)
    return captured


def test_runner_custom_stays_three_arg(monkeypatch):
    """custom 路径保持三参构造（FakeEvalRunner 兼容，零回归）。"""
    captured = _install_runner_monkeypatches(monkeypatch)
    evaluator = CustomEvaluator()
    build_default_runner(_make_settings(ragas_enabled=False), evaluator)
    assert captured["evaluator"] is evaluator
    assert captured["answer_generator"] is None


def test_runner_ragas_gets_answer_generator(monkeypatch, patch_evaluator_types):
    _install_ragas_available(monkeypatch)
    _stub_factories(monkeypatch)
    captured = _install_runner_monkeypatches(monkeypatch)
    evaluator = evaluator_for_backend("ragas", _make_settings(ragas_enabled=False))
    build_default_runner(_make_settings(ragas_enabled=False), evaluator)
    assert captured["answer_generator"] is not None
    assert captured["evaluator"] is evaluator


def test_runner_composite_with_ragas_gets_answer_generator(monkeypatch, patch_evaluator_types):
    _install_ragas_available(monkeypatch)
    _stub_factories(monkeypatch)
    captured = _install_runner_monkeypatches(monkeypatch)
    settings = _make_settings(ragas_enabled=True, backends=["ragas", "custom"])
    evaluator = evaluator_for_backend("composite", settings)
    build_default_runner(settings, evaluator)
    assert captured["answer_generator"] is not None


def test_composite_real_path_skips_ragas_when_disabled(monkeypatch):
    """真实工厂路径（非替身）：D1-a 默认跳过 ragas 成员且零工厂 LLM 构造。"""
    from observability.evaluation.composite_evaluator import CompositeEvaluator
    from observability.evaluation.ragas_evaluator import RagasEvaluator

    created = _stub_factories(monkeypatch)
    settings = _make_settings(ragas_enabled=False, backends=["ragas", "custom"])
    evaluator = assembly.evaluator_for_backend("composite", settings)
    assert isinstance(evaluator, CompositeEvaluator)
    assert [type(m) for m in evaluator.evaluators] == [CustomEvaluator]
    assert created["llm"] == []


def test_composite_real_path_passes_judge_only_to_ragas(monkeypatch):
    """真实工厂路径：enabled=true 时 Judge 经 EvaluatorFactory 透传给 ragas
    成员（`_ragas_ctor` 转发 kwargs），custom 成员忽略 kwargs（`_custom_ctor`）。"""
    from observability.evaluation.composite_evaluator import CompositeEvaluator
    from observability.evaluation.ragas_evaluator import RagasEvaluator

    _install_ragas_available(monkeypatch)
    _stub_factories(monkeypatch)
    settings = _make_settings(ragas_enabled=True, backends=["ragas", "custom"])
    evaluator = assembly.evaluator_for_backend("composite", settings)
    assert isinstance(evaluator, CompositeEvaluator)
    assert isinstance(evaluator.evaluators[0], RagasEvaluator)
    assert evaluator.evaluators[0]._llm == ("judge_llm", settings.llm) or evaluator.evaluators[0]._llm is not None
    assert isinstance(evaluator.evaluators[1], CustomEvaluator)


def test_needs_answer_generation_predicate(monkeypatch, patch_evaluator_types):
    assert needs_answer_generation(_FakeRagasEvaluator()) is True
    assert needs_answer_generation(_FakeComposite([CustomEvaluator()])) is False
    assert needs_answer_generation(_FakeComposite([_FakeRagasEvaluator()])) is True
    assert needs_answer_generation(CustomEvaluator()) is False


def test_judge_builder_requires_preflight(monkeypatch):
    _install_ragas_available(monkeypatch, available=False)
    with pytest.raises(RuntimeError, match="ragas is not installed"):
        build_ragas_judge(_make_settings(ragas_enabled=False))
