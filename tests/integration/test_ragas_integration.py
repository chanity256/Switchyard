"""RagasEvaluator 真实 LLM/Embedding 集成测试（EVALUATION_RAGAS_SPEC EV7）。

⚠️ 本文件会产生真实 API 调用与费用（复用 ``settings.llm`` / ``settings.embedding``
配置的供应商，经 ``ragas_adapters`` 桥接为 RAGAS Judge）。为避免意外计费，
默认跳过；设置 ``RAG_LLM_INTEGRATION=1`` 且安装 ``pip install -e ".[eval]"``
（``is_ragas_available()`` 为真）后启用（spec §4 门控双条件）。

覆盖验收（spec §4）：
- 真实 Judge 下三指标（含参考答案）与两指标（无参考）返回非空**有限**浮点
  （EV2 修掉的 ``NaN`` 泄漏在真实链路上不复现）；
- 数值范围在 ``[0.0, 1.0]``；
- 固定小样本（自包含短文本），不触发检索、不依赖本地索引状态。
"""

from __future__ import annotations

import math
import os

import pytest

from core.settings import load_settings

_INTEGRATION_ENABLED = os.environ.get("RAG_LLM_INTEGRATION") == "1"

_CONTEXT = [
    "BM25（Best Matching 25）是经典的概率检索模型，基于词频（TF）和逆文档频率（IDF）"
    "计算文档与查询的相关性，对精确关键词匹配非常有效。",
    "向量检索（Dense Retrieval）将文本编码为高维稠密向量，利用余弦相似度计算语义相似性。",
]

_ANSWER = "BM25 是基于词频（TF）和逆文档频率（IDF）的概率检索模型，擅长精确关键词匹配。[1]"
_REFERENCE = "BM25 是经典的概率检索模型，基于 TF 和 IDF 计算文档与查询相关性，对精确关键词匹配有效。"


def _evaluator():
    """装配真实 Judge 的 RagasEvaluator（经 assembly，与生产同源）。"""
    from observability.evaluation.assembly import build_ragas_judge
    from observability.evaluation.ragas_evaluator import RagasEvaluator

    settings = load_settings("config/settings.yaml")
    judge_llm, judge_embeddings = build_ragas_judge(settings)
    return RagasEvaluator(llm=judge_llm, embeddings=judge_embeddings)


def _assert_finite_scores(metrics: dict[str, float], expected_names: set[str]) -> None:
    assert set(metrics.keys()) == expected_names, metrics
    for name, value in metrics.items():
        assert isinstance(value, float) and math.isfinite(value), (name, value)
        assert 0.0 <= value <= 1.0, (name, value)


@pytest.mark.integration
@pytest.mark.skipif(
    not _INTEGRATION_ENABLED,
    reason="需真实 API 费用：设置 RAG_LLM_INTEGRATION=1 且 pip install -e \".[eval]\" 启用",
)
def test_real_ragas_with_reference_three_metrics():
    evaluator = _evaluator()
    metrics = evaluator.evaluate(
        query="What is BM25?",
        retrieved_ids=["doc_0000_aaaa1111", "doc_0000_bbbb2222"],
        golden_ids=["doc_0000_aaaa1111"],
        answer=_ANSWER,
        contexts=_CONTEXT,
        expected_answer=_REFERENCE,
        top_k=2,
    )
    _assert_finite_scores(metrics, {"faithfulness", "answer_relevancy", "context_precision"})


@pytest.mark.integration
@pytest.mark.skipif(
    not _INTEGRATION_ENABLED,
    reason="需真实 API 费用：设置 RAG_LLM_INTEGRATION=1 且 pip install -e \".[eval]\" 启用",
)
def test_real_ragas_without_reference_two_metrics():
    evaluator = _evaluator()
    metrics = evaluator.evaluate(
        query="What is BM25?",
        retrieved_ids=["doc_0000_aaaa1111", "doc_0000_bbbb2222"],
        golden_ids=["doc_0000_aaaa1111"],
        answer=_ANSWER,
        contexts=_CONTEXT,
        top_k=2,
    )
    # D4：无参考路径 = faithfulness + answer_relevancy + ContextPrecisionWithoutReference。
    _assert_finite_scores(
        metrics, {"faithfulness", "answer_relevancy", "llm_context_precision_without_reference"}
    )
