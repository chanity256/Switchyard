"""评估装配单一来源（EV 系列 EVALUATION_RAGAS_SPEC EV4）。

`EvaluationService`（Web UI）与 `scripts/evaluate.py`（CLI）共用的装配逻辑，
消除双入口分裂（§1.2 ⑥）：

- :func:`preflight_ragas` —— 执行前可用性/凭据预检（fail-fast，绝不先生成
  答案再报 `ImportError`，杜绝白烧 LLM token，§3.2 选型 4）；
- :func:`build_ragas_judge` —— 经 `LLMFactory` / `EmbeddingFactory` 构造项目
  后端并经 `ragas_adapters` 桥接为 ragas Judge（D3-a 终裁）；
- :func:`evaluator_for_backend` —— `custom` / `ragas` / `composite` 评估器装配；
  `composite` 按 D1-a：`evaluation.ragas.enabled=false`（默认）时跳过 ragas
  成员（零 token、杜绝误连 ragas 默认 OpenAI judge），`true` 时仅向 ragas
  成员透传 Judge 参数（custom 构造器忽略额外 kwargs）；
- :func:`build_default_runner` —— 按 evaluator 是否需要生成答案装配
  `EvalRunner`；不需要时保持三参构造（H3 基线与既有单测契约零回归）。

本模块位于 `observability/evaluation/`（非 dashboard services 层），可惰性
导入核心组件；`EvalRunner` / `HybridSearch` 经模块属性访问，保持既有单测的
monkeypatch 挂点可用。
"""

from __future__ import annotations

import re
from typing import Any

from core.settings import Settings
from libs.evaluator.base_evaluator import BaseEvaluator
from libs.evaluator.custom_evaluator import CustomEvaluator

__all__ = [
    "build_default_runner",
    "build_ragas_judge",
    "evaluator_for_backend",
    "needs_answer_generation",
    "preflight_ragas",
]

#: 形如 ``${VAR_NAME}`` 的未解析环境变量占位符（与 settings._resolve_env 口径一致）。
_UNRESOLVED_ENV_RE = re.compile(r"^\$\{[A-Za-z_][A-Za-z0-9_]*\}$")


def _is_unresolved_placeholder(value: Any) -> bool:
    """值是否仍是未解析的 ``${VAR}`` 占位符（环境变量缺失时保留原值）。"""
    return isinstance(value, str) and bool(_UNRESOLVED_ENV_RE.match(value))


def _require_resolvable_credentials(settings: Settings) -> None:
    """校验 llm/embedding API Key 不残留未解析占位符（不泄露密文）。"""
    llm_key = getattr(settings.llm, "api_key", None)
    if _is_unresolved_placeholder(llm_key):
        raise RuntimeError(
            "evaluation LLM api_key is an unresolved ${...} placeholder; "
            "export the environment variable or fix config/settings.yaml llm.api_key"
        )
    emb_key = getattr(settings.embedding, "api_key", None)
    if _is_unresolved_placeholder(emb_key):
        raise RuntimeError(
            "evaluation embedding api_key is an unresolved ${...} placeholder; "
            "export the environment variable or fix config/settings.yaml embedding.api_key"
        )


def preflight_ragas(settings: Settings) -> None:
    """RAGAS 评估执行前预检：ragas 已安装 + 凭据无未解析占位符。

    Raises:
        RuntimeError: ragas 未安装（含安装提示）或凭据占位符未解析。
    """
    from observability.evaluation.ragas_evaluator import is_ragas_available

    if not is_ragas_available():
        from observability.evaluation.ragas_adapters import RAGAS_INSTALL_HINT

        raise RuntimeError(
            f"ragas is not installed. install it with `{RAGAS_INSTALL_HINT}` "
            "before running the ragas evaluator backend"
        )
    _require_resolvable_credentials(settings)


def build_ragas_judge(settings: Settings) -> tuple[Any, Any]:
    """构造 ragas Judge 对象 ``(judge_llm, judge_embeddings)``（D3-a）。

    复用项目 ``settings.llm`` / ``settings.embedding`` 配置（经各自工厂构造，
    保留 provider 特有 ``extra_headers`` / ``dimensions`` 等），经
    ``ragas_adapters`` 桥接；不建第二套 HTTP 配置。
    """
    preflight_ragas(settings)
    from libs.embedding.embedding_factory import EmbeddingFactory
    from libs.llm.llm_factory import LLMFactory
    from observability.evaluation.ragas_adapters import (
        build_ragas_embeddings,
        build_ragas_llm,
    )

    llm = LLMFactory.create(settings)
    embedding = EmbeddingFactory.create(settings)
    return build_ragas_llm(llm), build_ragas_embeddings(embedding)


def evaluator_for_backend(backend: str, settings: Settings) -> BaseEvaluator:
    """按后端名装配评估器（`EvaluationService` 与 CLI 共用）。

    - ``custom``：离线三项工程指标，零依赖（H3 基线）。
    - ``ragas``：预检 + Judge 装配的 ``RagasEvaluator``（D1-a：显式选择即启用）。
    - ``composite``：按 ``settings.evaluation.backends`` 组合；D1-a 默认
      （``ragas.enabled=false``）跳过 ragas 成员保持零 token；``enabled=true``
      时 ragas 成员带 Judge。

    Raises:
        ValueError: 未知后端名。
        RuntimeError: ragas 路径预检失败。
    """
    if backend == "custom":
        return CustomEvaluator()
    if backend == "ragas":
        from observability.evaluation.ragas_evaluator import RagasEvaluator

        judge_llm, judge_embeddings = build_ragas_judge(settings)
        return RagasEvaluator(llm=judge_llm, embeddings=judge_embeddings)
    if backend == "composite":
        from libs.evaluator.evaluator_factory import EvaluatorFactory
        from observability.evaluation.composite_evaluator import CompositeEvaluator

        names = list(settings.evaluation.backends)
        judge_kwargs: dict[str, Any] = {}
        if "ragas" in names:
            if not settings.evaluation.ragas.enabled:
                names = [n for n in names if n != "ragas"]  # D1-a：跳过，零 token。
            else:
                judge_llm, judge_embeddings = build_ragas_judge(settings)
                judge_kwargs = {"llm": judge_llm, "embeddings": judge_embeddings}
        if not names:
            raise ValueError(
                "no evaluator backends to compose: evaluation.ragas.enabled=false skips "
                "the ragas member; enable it or choose the custom backend"
            )
        evaluators = [EvaluatorFactory.create(name, **judge_kwargs) for name in names]
        return CompositeEvaluator(evaluators)
    raise ValueError(f"unknown evaluator backend: {backend!r}")


def needs_answer_generation(evaluator: BaseEvaluator) -> bool:
    """评估器是否需要生成答案（ragas 直接充当或作为 composite 成员）。"""
    from observability.evaluation.composite_evaluator import CompositeEvaluator
    from observability.evaluation.ragas_evaluator import RagasEvaluator

    if isinstance(evaluator, RagasEvaluator):
        return True
    if isinstance(evaluator, CompositeEvaluator):
        return any(isinstance(member, RagasEvaluator) for member in evaluator.evaluators)
    return False


def build_default_runner(settings: Settings, evaluator: BaseEvaluator) -> Any:
    """默认 runner 装配：按 evaluator 是否需要答案注入 ``AnswerGenerator``。

    不需要答案（custom / 关闭 ragas 的 composite）时保持 H3 三参构造，零回归；
    需要时共享同一 ``settings.llm``（D3-a）构造 ``AnswerGenerator``。

    ``EvalRunner`` / ``HybridSearch`` 经模块属性访问，保留既有单测 monkeypatch 挂点。
    """
    import core.query_engine.hybrid_search as hybrid_module
    import observability.evaluation.eval_runner as runner_module

    if needs_answer_generation(evaluator):
        from core.chat.answer_generator import AnswerGenerator
        from libs.llm.llm_factory import LLMFactory

        llm = LLMFactory.create(settings)
        return runner_module.EvalRunner(
            settings,
            hybrid_search=hybrid_module.HybridSearch(settings),
            evaluator=evaluator,
            answer_generator=AnswerGenerator(llm),
        )
    return runner_module.EvalRunner(
        settings,
        hybrid_search=hybrid_module.HybridSearch(settings),
        evaluator=evaluator,
    )
