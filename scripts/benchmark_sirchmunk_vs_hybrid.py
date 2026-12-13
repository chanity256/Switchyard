"""Sirchmunk（FAST / DEEP）与生产 Hybrid 对比评测运行器（SIRCHMUNK_HYBRID_BENCHMARK_SPEC §3，SB3）。

只读旁路：各对照组经 Chat 同源入口装配——Hybrid 走
``HybridChatRetriever(QueryService)`` + ``AnswerGenerator``；Sirchmunk 走与
``build_chat_retrievers`` 完全同参构造的 ``AgenticSearchTool``（PathGuard、
collection 定界、DEEP 门控语义一致）。唯一偏差：Sirchmunk 组直接解析工具的
完整 ``structuredContent``（而非 ``AgenticChatRetriever._to_result`` 的投影），
因为 Chat 层投影会丢弃 A2 口径所需的 ``agentic.evidence_files``；不改 ``src/``。

不改 ``config/settings.yaml`` 默认值、不碰 ``EvalRunner`` / ``evaluate.py`` /
``EvaluationService``（D7）。

门控：默认零网络；只有 ``RAG_BENCHMARK_LIVE=1`` 才允许真实运行，
否则必须 ``--dry-run``（fake 组件，零网络零真实模型）。

指标（§3.5）：L1 = Doc Precision@K(1/3/5) / MRR / NDCG@5 / Recall@K(3/5/10) /
All-Supporting Recall@K / Evidence Anchor Coverage；Sirchmunk 双口径
A1 = ``citations``（evidences）、A2 = A1 ∪ ``evidence_files``（追加在后）；
L2 = Normalized EM / Token-F1 / Judge Accuracy / ΔAcc vs Closed-Book /
Grounded Accuracy / 拒答准确率 / 误引用率，``indeterminate`` 单列不计 0 分。

统计（§3.6）：三轮多数（≥2/3）二值化 + 逐轮均值 ± sd + 一致率；
bootstrap 95% CI（1000 次，固定 seed）；6 个预注册比较的精确 McNemar
+ Holm 校正；Cohen's h。

RCB 扩展（SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC §3.5 / RCB3）：题集
带 ``stratum`` 时 records 追加 ``stratum`` / ``answerable``，逐轮追加
``anchor_hit_norm``（D10 字母数字规范化 + 多跳逐文件命中）与 ``grounded``
（Grounded Accuracy，接入 :func:`grounded`），summary 追加按层 / 层 × 桶
聚合与 ``--snapshot-manifest`` 哈希；**题集无 ``stratum`` 时输出与 SB 口径
逐字一致**（新增字段一概不出现）。

产物：``cache/benchmarks/sb/<run_id>/``（records.jsonl + summary.json +
config_snapshot.json，密钥不落盘）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(REPO_ROOT / "src"), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

__all__ = [
    "GROUP_CLOSED_BOOK",
    "GROUP_HYBRID_NORERANK",
    "GROUP_HYBRID_PROD",
    "GROUP_SIRCHMUNK_FAST",
    "GROUP_SIRCHMUNK_DEEP",
    "GROUP_RG_BASELINE",
    "MANDATORY_GROUPS",
    "QUESTION_BUCKETS",
    "PREREGISTERED_COMPARISONS",
    "BOOTSTRAP_ROUNDS",
    "BOOTSTRAP_SEED",
    "RUNS_PER_QUESTION",
    "normalize_source",
    "dedupe_sources",
    "doc_precision_at_k",
    "doc_recall_at_k",
    "mrr",
    "ndcg_at_k",
    "all_supporting_recall_at_k",
    "anchor_coverage",
    "sirchmunk_sources_a1",
    "sirchmunk_sources_a2",
    "hybrid_sources",
    "normalized_text",
    "exact_match",
    "token_f1",
    "is_refusal",
    "grounded",
    "normalize_alnum",
    "anchor_hit_norm",
    "majority_binary",
    "bootstrap_ci",
    "mcnemar_exact_p",
    "holm_adjust",
    "cohens_h",
    "validate_question",
    "validate_question_set",
    "load_fixture_questions",
    "assert_corpus_consistency",
    "build_components",
    "run_closed_book",
    "run_hybrid",
    "run_sirchmunk",
    "run_question",
    "run_benchmark",
    "aggregate",
    "preregistered_tests",
    "build_config_snapshot",
    "main",
]

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

GROUP_CLOSED_BOOK = "Closed-Book"
GROUP_HYBRID_NORERANK = "Hybrid-NoRerank"
GROUP_HYBRID_PROD = "Hybrid-Prod"
GROUP_SIRCHMUNK_FAST = "Sirchmunk-FAST"
GROUP_SIRCHMUNK_DEEP = "Sirchmunk-DEEP"
GROUP_RG_BASELINE = "rg-baseline"

#: SB4 必跑组（§2.1 / §3.2）；rg-baseline 为可选对照组，由调用方注入。
MANDATORY_GROUPS = (
    GROUP_CLOSED_BOOK,
    GROUP_HYBRID_NORERANK,
    GROUP_HYBRID_PROD,
    GROUP_SIRCHMUNK_FAST,
    GROUP_SIRCHMUNK_DEEP,
)

QUESTION_BUCKETS = (
    "exact_identifier",
    "semantic_paraphrase",
    "cross_lingual",
    "multihop_cross_doc",
    "long_doc_table_locate",
    "unanswerable_negative",
    # SBF Suite B（HotpotQA）：官方题型直接作 bucket（SBF 规格 §3.4）；追加不改既有桶。
    "bridge",
    "comparison",
)

L1_PRECISION_K = (1, 3, 5)
L1_RECALL_K = (3, 5, 10)

RUNS_PER_QUESTION = 3
BOOTSTRAP_ROUNDS = 1000
BOOTSTRAP_SEED = 20261205

#: 预注册比较（§3.6）：{Prod vs FAST, Prod vs DEEP, FAST vs DEEP} ×
#: {L1 All-Supporting Recall@5, L2 Judge Accuracy}。Holm 校正在
#: :func:`preregistered_tests` 内完成。
_PREREG_PAIRS = (
    (GROUP_HYBRID_PROD, GROUP_SIRCHMUNK_FAST),
    (GROUP_HYBRID_PROD, GROUP_SIRCHMUNK_DEEP),
    (GROUP_SIRCHMUNK_FAST, GROUP_SIRCHMUNK_DEEP),
)
PREREGISTERED_COMPARISONS = tuple(
    (a, b, metric) for a, b in _PREREG_PAIRS for metric in ("all_supporting_recall@5", "judge_accuracy")
)

#: 题面最短长度（§3.3 #7：Sirchmunk 对问候类极短输入会短路）。
MIN_QUESTION_CHARS = 8

#: 规范化锚点的最短字母数字长度（RCB D10：更短的锚点不计分）。
ANCHOR_NORM_MIN_CHARS = 20

_REFUSAL_MARKERS = (
    "无法回答",
    "无法确定",
    "不知道",
    "未命中",
    "无法从",
    "i don't know",
    "cannot answer",
    "not enough information",
    "no relevant",
)


# ---------------------------------------------------------------------------
# L1：来源归一与检索指标（纯函数，§3.5）
# ---------------------------------------------------------------------------


def normalize_source(path: Any) -> str:
    """来源统一为相对快照根的 POSIX 路径（§3.3 #5）：去 ``./`` 前缀、正斜杠。

    绝对路径原样规范（归一由调用方保证先转相对）；非字符串转字符串。
    """
    text = str(path).strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def dedupe_sources(sources: Iterable[Any]) -> list[str]:
    """按首次出现顺序去重（Hybrid 按 chunk 排序后首现去重；Sirchmunk 按 citations 顺序）。"""
    seen: set[str] = set()
    out: list[str] = []
    for s in sources:
        normalized = normalize_source(s)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        out.append(normalized)
    return out


def doc_precision_at_k(ranked: Sequence[str], gold: set[str], k: int) -> float:
    """Precision@K：分母固定为 K（§3.5），另由调用方报实际返回条数。"""
    if k <= 0:
        raise ValueError(f"k must be positive, got {k}")
    if not ranked:
        return 0.0
    hits = sum(1 for s in ranked[:k] if s in gold)
    return hits / k


def doc_recall_at_k(ranked: Sequence[str], gold: set[str], k: int) -> float:
    if not gold:
        return 0.0
    return len(gold & set(ranked[:k])) / len(gold)


def mrr(ranked: Sequence[str], gold: set[str]) -> float:
    for i, s in enumerate(ranked, start=1):
        if s in gold:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: Sequence[str], gold: set[str], k: int = 5) -> float:
    """二元增益 NDCG@K。"""
    if not gold or k <= 0:
        return 0.0
    dcg = sum(1.0 / math.log2(i + 2) for i, s in enumerate(ranked[:k]) if s in gold)
    ideal_hits = min(len(gold), k)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(ideal_hits))
    return dcg / idcg if idcg else 0.0


def all_supporting_recall_at_k(ranked: Sequence[str], gold: set[str], k: int) -> float:
    """All-Supporting：多跳题全部目标文档同时进入前 K 才记 1（§3.5）。"""
    if not gold:
        return 0.0
    return 1.0 if gold <= set(ranked[:k]) else 0.0


def anchor_coverage(evidence_texts: Sequence[str], anchors: Sequence[str]) -> float:
    """Evidence Anchor Coverage：返回片段包含锚点（大小写不敏感子串）的比例。"""
    anchors = [a for a in (str(a).strip() for a in anchors) if a]
    if not anchors:
        return 0.0
    haystack = "\n".join(evidence_texts).lower()
    hits = sum(1 for a in anchors if a.lower() in haystack)
    return hits / len(anchors)


def relativize_to_project_root(path: Any) -> str:
    """来源统一为相对项目根（= 快照根）的 POSIX 路径（§3.3 #5）。

    sidecar 引用与 ``evidence_files`` 是绝对路径（rg 实测），Hybrid 的
    chunk metadata 是摄取时的相对路径——两侧必须同一坐标系，否则 L1
    永远 0（SB4 冒烟发现）。绝对路径按 ``resolve_project_root()`` 剥前缀，
    已相对的按 :func:`normalize_source` 规范。
    """
    text = normalize_source(path)
    if os.path.isabs(text):
        try:
            from core.project_root import resolve_project_root

            root = str(Path(resolve_project_root()).resolve())
            if text.startswith(root):
                text = text[len(root):].lstrip("/")
        except Exception:  # noqa: BLE001 归一失败时保留原值（caller 侧一致性断言兜底）
            pass
    return text


def sirchmunk_sources_a1(citations: Sequence[Mapping[str, Any]]) -> list[str]:
    """A1 口径：citations（evidences）的来源序列，按引用顺序去重。"""
    out = []
    for c in citations:
        src = c.get("source") or c.get("source_path") or ""
        if src:
            out.append(relativize_to_project_root(src))
    return dedupe_sources(out)


def sirchmunk_sources_a2(
    citations: Sequence[Mapping[str, Any]], evidence_files: Sequence[Any]
) -> list[str]:
    """A2 口径：A1 序列后追加 ``source_files`` 中未出现过的来源（§3.5）。

    PDF 题 DEEP snippet 恒空（§1.3 #9）时 A1 可能为空，A2 仍可定位文件。
    """
    a1 = sirchmunk_sources_a1(citations)
    seen = set(a1)
    out = list(a1)
    for f in evidence_files:
        normalized = relativize_to_project_root(f)
        if normalized and normalized not in seen:
            seen.add(normalized)
            out.append(normalized)
    return out


def hybrid_sources(results: Sequence[Any]) -> list[str]:
    """Hybrid 口径：``RetrievalResult.metadata["source_path"]`` 按排名去重。"""
    out = []
    for r in results:
        meta = getattr(r, "metadata", None)
        src = meta.get("source_path") if isinstance(meta, Mapping) else None
        if src:
            out.append(src)
    return dedupe_sources(out)


# ---------------------------------------------------------------------------
# L2：问答层指标（纯函数，§3.5）
# ---------------------------------------------------------------------------


def normalized_text(text: str) -> str:
    """规范化：小写、去标点与多余空白（EM / F1 共用）。"""
    out = []
    for ch in str(text).lower():
        if ch.isalnum() or ch.isspace():
            out.append(ch)
    return " ".join("".join(out).split())


def exact_match(prediction: str, reference: str) -> bool:
    return bool(prediction.strip()) and normalized_text(prediction) == normalized_text(reference)


def token_f1(prediction: str, reference: str) -> float:
    pred_tokens = normalized_text(prediction).split()
    ref_tokens = normalized_text(reference).split()
    if not pred_tokens or not ref_tokens:
        return 0.0
    common = set(pred_tokens) & set(ref_tokens)
    if not common:
        return 0.0
    precision = len(common) / len(pred_tokens)
    recall = len(common) / len(ref_tokens)
    return 2 * precision * recall / (precision + recall)


def is_refusal(answer: Any) -> bool:
    """拒答判定：命中固定「未命中」文案或通用拒答标记（§3.5 拒答准确率）。"""
    if not isinstance(answer, str) or not answer.strip():
        return True
    lowered = answer.lower()
    return any(marker in lowered for marker in _REFUSAL_MARKERS)


def grounded(answer_correct: bool, evidence_texts: Sequence[str], anchors: Sequence[str]) -> bool:
    """Grounded = 答对且引用中至少一条含锚点（§3.5）。"""
    return bool(answer_correct) and anchor_coverage(evidence_texts, anchors) > 0.0


def normalize_alnum(text: str) -> str:
    """D10 规范化：只保留字母数字并转小写（与 RCB 校验器同口径）。

    跨行丢空格（``andrestructuring``）、标点与空白差异均不影响命中。
    """
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


def anchor_hit_norm(
    evidence_pairs: Sequence[tuple[str, str]],
    gold_sources: set[str],
    anchors: Sequence[str],
    *,
    multihop: bool = False,
) -> float | None:
    """规范化锚点命中（RCB D10 / §3.5）：证据按来源文件归组后逐文件判定。

    - 锚点与证据文本都经 :func:`normalize_alnum` 后做子串匹配；
    - 规范化后不足 ``ANCHOR_NORM_MIN_CHARS`` 的锚点不计分；
    - 单文件题：该文件的证据命中至少一条合格锚点记 1；
    - 多跳题（``multihop=True``，即 ``expected_sources`` 多于一份文件）：每个
      金标文件的证据中各命中至少一条才记 1，否则 0（D10）；
    - 无合格锚点或金标为空 → ``None``（不计分，聚合与统计跳过）；
    - 金标文件没有任何证据文本（如 DEEP 对 PDF 的 snippet 恒空）→ 该文件未命中。

    ``evidence_pairs`` 为 (来源文件, 证据文本) 序列：Hybrid 取引用的
    ``source`` / ``text``，Sirchmunk 取 citations 的 ``source`` / ``text``。
    """
    eligible = [a for a in (normalize_alnum(x) for x in anchors) if len(a) >= ANCHOR_NORM_MIN_CHARS]
    if not eligible or not gold_sources:
        return None
    by_source: dict[str, str] = {}
    for source, text in evidence_pairs:
        key = normalize_source(source)
        if key:
            by_source[key] = by_source.get(key, "") + normalize_alnum(text)

    def _file_hit(source: str) -> bool:
        haystack = by_source.get(normalize_source(source), "")
        return any(anchor in haystack for anchor in eligible)

    if multihop:
        return 1.0 if all(_file_hit(s) for s in gold_sources) else 0.0
    return 1.0 if any(_file_hit(s) for s in gold_sources) else 0.0


# ---------------------------------------------------------------------------
# 统计（§3.6，纯函数）
# ---------------------------------------------------------------------------


def majority_binary(round_flags: Sequence[bool]) -> bool:
    """三轮多数二值化：≥ 2/3 记正确（§3.6）。"""
    if not round_flags:
        return False
    return sum(1 for f in round_flags if f) * 3 >= 2 * len(round_flags)


def bootstrap_ci(
    values: Sequence[float],
    *,
    statistic: Callable[[Sequence[float]], float] = statistics.mean,
    rounds: int = BOOTSTRAP_ROUNDS,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float]:
    """按题重采样的 bootstrap 95% CI（固定 seed，§3.6）。空输入返回 (0, 0)。"""
    if not values:
        return (0.0, 0.0)
    import random

    rng = random.Random(seed)
    n = len(values)
    stats = sorted(statistic([values[rng.randrange(n)] for _ in range(n)]) for _ in range(rounds))
    lo_index = max(0, int(0.025 * rounds) - 1)
    hi_index = min(rounds - 1, int(0.975 * rounds))
    return (stats[lo_index], stats[hi_index])


def mcnemar_exact_p(b: int, c: int) -> float:
    """精确 McNemar：不一致对 (b, c)，双侧二项检验 X ~ Bin(b+c, 0.5)。"""
    if b < 0 or c < 0:
        raise ValueError("b and c must be non-negative")
    total = b + c
    if total == 0:
        return 1.0
    tail = sum(math.comb(total, i) for i in range(min(b, c) + 1))
    return min(1.0, 2.0 * tail / 2**total)


def holm_adjust(pvalues: Mapping[str, float]) -> dict[str, float]:
    """Holm step-down 校正（§3.6）：按 p 升序乘 (m - rank)，单调封顶。"""
    ordered = sorted(pvalues.items(), key=lambda kv: kv[1])
    m = len(ordered)
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for rank, (key, p) in enumerate(ordered):
        value = (m - rank) * p
        running_max = max(running_max, value)
        adjusted[key] = min(1.0, running_max)
    return adjusted


def cohens_h(p1: float, p2: float) -> float:
    """两比例差效应量 Cohen's h。"""
    return 2 * math.asin(math.sqrt(min(1.0, max(0.0, p1)))) - 2 * math.asin(
        math.sqrt(min(1.0, max(0.0, p2)))
    )


# ---------------------------------------------------------------------------
# 题集 schema 与语料一致性（§3.3 / §3.4）
# ---------------------------------------------------------------------------

_REQUIRED_KEYS = (
    "id",
    "bucket",
    "lang",
    "question",
    "expected_sources",
    "evidence_anchors",
    "reference_answer",
    "answerable",
    "source_format",
)


def validate_question(question: Mapping[str, Any]) -> list[str]:
    """单题 schema 校验（§3.4），返回错误列表（空 = 通过）。"""
    errors: list[str] = []
    qid = question.get("id", "<missing>")
    for key in _REQUIRED_KEYS:
        if key not in question:
            errors.append(f"{qid}: missing required key {key!r}")
    if list(question.keys()) and not all(k in question for k in _REQUIRED_KEYS):
        return errors
    if question["bucket"] not in QUESTION_BUCKETS:
        errors.append(f"{qid}: unknown bucket {question['bucket']!r}")
    if question["lang"] not in ("zh", "en"):
        errors.append(f"{qid}: lang must be 'zh' or 'en', got {question['lang']!r}")
    text = question["question"]
    if not isinstance(text, str) or len(text.strip()) < MIN_QUESTION_CHARS:
        errors.append(
            f"{qid}: question must be a non-trivial string (>= {MIN_QUESTION_CHARS} chars, §3.3 #7)"
        )
    for key in ("expected_sources", "evidence_anchors"):
        value = question[key]
        if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
            errors.append(f"{qid}: {key} must be a list of non-empty strings")
    if not isinstance(question["answerable"], bool):
        errors.append(f"{qid}: answerable must be a bool")
    if question["bucket"] == "unanswerable_negative" and question["answerable"]:
        errors.append(f"{qid}: unanswerable_negative bucket must have answerable=false")
    if question["bucket"] != "unanswerable_negative" and not question["answerable"]:
        errors.append(f"{qid}: only unanswerable_negative bucket may set answerable=false")
    if not isinstance(question["reference_answer"], str) or not question["reference_answer"].strip():
        errors.append(f"{qid}: reference_answer must be a non-empty string")
    return errors


def load_fixture_questions(repo_root: Path = REPO_ROOT) -> list[str]:
    """收集既有 fixtures 的题面文本（§2.2：不得用作题源或与之重叠）。

    递归收集 JSON 里所有 ``question`` 字符串值；文件缺失时跳过。
    """
    candidates = (
        repo_root / "tests" / "fixtures" / "agentic" / "golden_questions.json",
        repo_root / "tests" / "fixtures" / "agentic" / "golden_questions_docs.json",
        repo_root / "tests" / "fixtures" / "golden_test_set.json",
        repo_root / "tests" / "fixtures" / "mode_router" / "labeled_set.jsonl",
    )
    texts: list[str] = []

    def _walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key == "question" and isinstance(value, str) and value.strip():
                    texts.append(value.strip())
                else:
                    _walk(value)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    for path in candidates:
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8")
        if path.suffix == ".jsonl":
            for line in raw.splitlines():
                line = line.strip()
                if line:
                    try:
                        _walk(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        else:
            try:
                _walk(json.loads(raw))
            except json.JSONDecodeError:
                continue
    return texts


def validate_question_set(
    questions: Sequence[Mapping[str, Any]], *, fixture_questions: Sequence[str] = ()
) -> list[str]:
    """整卷校验：单题 schema + id 唯一 + 与既有 fixtures 题面零重叠（§2.2）。"""
    errors: list[str] = []
    seen_ids: set[str] = set()
    for question in questions:
        errors.extend(validate_question(question))
        qid = str(question.get("id", "<missing>"))
        if qid in seen_ids:
            errors.append(f"{qid}: duplicate question id")
        seen_ids.add(qid)
    fixture_norm = {normalized_text(t) for t in fixture_questions if t.strip()}
    for question in questions:
        text = str(question.get("question", ""))
        if text and normalized_text(text) in fixture_norm:
            errors.append(f"{question.get('id', '<missing>')}: question text overlaps existing fixtures (§2.2)")
    return errors


def assert_corpus_consistency(
    hybrid_source_set: set[str],
    scoped_paths: set[str],
    manifest: set[str],
) -> list[str]:
    """三方一致性断言（§3.3 #2）：Hybrid 文件集 = 定界 paths = 快照清单。

    返回差异列表（空 = 一致）；调用方在评测前发现非空即中止。
    """
    mismatches: list[str] = []
    hybrid_norm = {normalize_source(s) for s in hybrid_source_set}
    scoped_norm = {normalize_source(s) for s in scoped_paths}
    manifest_norm = {normalize_source(s) for s in manifest}
    only_hybrid = sorted(hybrid_norm - manifest_norm)
    only_manifest = sorted(manifest_norm - hybrid_norm)
    if only_hybrid:
        mismatches.append(f"sources ingested by Hybrid but absent from manifest: {only_hybrid}")
    if only_manifest:
        mismatches.append(f"manifest entries missing from Hybrid stores: {only_manifest}")
    if scoped_norm != manifest_norm:
        mismatches.append(
            f"scoped paths differ from manifest: only_scoped={sorted(scoped_norm - manifest_norm)} "
            f"only_manifest={sorted(manifest_norm - scoped_norm)}"
        )
    return mismatches


# ---------------------------------------------------------------------------
# 对照组装配（Chat 同源，§3.2）
# ---------------------------------------------------------------------------


def build_components(settings: Any, group: str, *, collection: str) -> dict[str, Any]:
    """装配一个对照组（D2 口径 settings；离线测试可整体替换为 fake）。"""
    if group == GROUP_CLOSED_BOOK:
        from libs.llm.llm_factory import LLMFactory

        return {"llm": LLMFactory.create(settings)}
    if group in (GROUP_HYBRID_PROD, GROUP_HYBRID_NORERANK):
        from core.chat.answer_generator import AnswerGenerator
        from libs.llm.llm_factory import LLMFactory
        from observability.dashboard.services.chat_retrievers import HybridChatRetriever
        from observability.dashboard.services.query_service import QueryService

        service = QueryService(settings, rerank_enabled=group == GROUP_HYBRID_PROD)
        return {
            "retriever": HybridChatRetriever(service),
            "generator": AnswerGenerator(
                LLMFactory.create(settings),
                max_context_chunks=settings.chat.max_context_chunks,
            ),
        }
    if group in (GROUP_SIRCHMUNK_FAST, GROUP_SIRCHMUNK_DEEP):
        # 与 build_chat_retrievers 同参构造（Chat 同源）：PathGuard、collection
        # 定界与 DEEP 门控语义一致；解析层取完整 structuredContent（A2 口径）。
        from mcp_server.tools.agentic_search import AgenticSearchTool

        return {"tool": AgenticSearchTool(settings=settings), "mode": group.rsplit("-", 1)[-1]}
    raise ValueError(f"unknown group: {group!r}")


# ---------------------------------------------------------------------------
# 单组执行
# ---------------------------------------------------------------------------


def _collect_stream(stream: Iterable[str]) -> str:
    return "".join(stream)


def run_closed_book(llm: Any, question: str) -> dict[str, Any]:
    """Closed-Book：主 llm 直接回答，无检索（记忆底线，§3.2）。"""
    from libs.llm.base_llm import ChatMessage

    started = time.perf_counter()
    system = (
        "Answer the question using only your internal knowledge. "
        "Do not invent facts. If you are not sure, say that you cannot answer."
    )
    answer = _collect_stream(
        llm.chat_stream([ChatMessage("system", system), ChatMessage("user", question)])
    )
    return {
        "answer": answer,
        "sources": [],
        "evidence_texts": [],
        "evidence_pairs": [],
        "elapsed_ms": (time.perf_counter() - started) * 1000.0,
        "llm_tokens": None,
    }


def run_hybrid(
    retriever: Any, generator: Any, question: str, *, collection: str
) -> dict[str, Any]:
    """Hybrid 组：HybridChatRetriever 检索 → AnswerGenerator 生成（§3.2）。"""
    from core.types import RetrievalResult

    started = time.perf_counter()
    results: list[RetrievalResult] = retriever.retrieve(
        question, collection=collection or None
    ).results
    retrieval_ms = (time.perf_counter() - started) * 1000.0
    selected = generator.select(results)
    citations = generator.citations(results)
    if citations:
        evidence_pairs = [(str(c.source), str(c.text)) for c in citations]
    else:
        evidence_pairs = [
            (
                str(r.metadata.get("source_path", ""))
                if isinstance(getattr(r, "metadata", None), Mapping)
                else "",
                str(getattr(r, "text", "")),
            )
            for r in selected
        ]
    gen_started = time.perf_counter()
    answer = _collect_stream(generator.stream(question, results))
    generation_ms = (time.perf_counter() - gen_started) * 1000.0
    return {
        "answer": answer,
        "sources": hybrid_sources(results),
        "evidence_texts": [c.text for c in citations] or [r.text for r in selected],
        "evidence_pairs": evidence_pairs,
        "elapsed_ms": retrieval_ms + generation_ms,
        "stages": {"retrieval_ms": retrieval_ms, "generation_ms": generation_ms},
        "llm_tokens": None,
    }


def run_sirchmunk(
    tool: Any,
    question: str,
    *,
    mode: str,
    collection: str,
    top_k: int | None = None,
    paths: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Sirchmunk 组：同 Chat 的 ``AgenticSearchTool`` 调用 + 完整结构化解析（§3.2 / §3.5）。

    返回 A1 / A2 双口径来源、sidecar 答案（直通）、telemetry
    （``llm_call_count`` / ``total_llm_tokens`` / ``elapsed_ms``；DocQA
    ``zero_llm_path`` 由调用方按 token==0 且 answer 存在标记）。

    ``paths``（SBF Suite C，免索引新鲜度口径）：显式白名单定界；与
    ``collection`` 互斥（AC 规格 D5 fail-closed），给出时优先于 collection。
    """
    from observability.dashboard.services.chat_retrievers import DeepDisabledError

    arguments: dict[str, Any] = {"query": question, "mode": mode}
    if top_k is not None:
        arguments["top_k"] = top_k
    if paths:
        arguments["paths"] = [str(p) for p in paths]
    elif collection and collection.strip():
        arguments["collection"] = collection.strip()
    started = time.perf_counter()
    result = tool.run(arguments)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if not isinstance(result, Mapping):
        raise ValueError(f"unexpected tool result type: {type(result).__name__}")
    if result.get("isError"):
        structured = result.get("structuredContent") or {}
        error_text = str(structured.get("error_type") or "agentic search failed")
        if "allow_deep" in error_text:
            # 与 AgenticChatRetriever 同语义：DEEP 门控关闭。
            raise DeepDisabledError(error_text)
        raise ValueError(f"agentic search failed: {error_text}")
    structured = result.get("structuredContent") or {}
    agentic = structured.get("agentic") or {}
    citations = [dict(c) for c in (structured.get("citations") or []) if isinstance(c, Mapping)]
    answer = agentic.get("agentic_answer")
    if not (isinstance(answer, str) and answer.strip()):
        fallback = structured.get("answer")
        answer = fallback if citations and isinstance(fallback, str) and fallback.strip() else ""
    return {
        "answer": answer,
        "sources_a1": sirchmunk_sources_a1(citations),
        "sources_a2": sirchmunk_sources_a2(citations, agentic.get("evidence_files") or []),
        "evidence_texts": [str(c.get("text") or "") for c in citations],
        "evidence_pairs": [
            (
                relativize_to_project_root(str(c.get("source") or c.get("source_path") or "")),
                str(c.get("text") or ""),
            )
            for c in citations
        ],
        "elapsed_ms": elapsed_ms,
        "sidecar_elapsed_ms": agentic.get("elapsed_ms"),
        "llm_call_count": agentic.get("llm_call_count"),
        "total_llm_tokens": agentic.get("total_llm_tokens"),
        "mode": agentic.get("mode", mode),
        "zero_llm_path": bool(agentic.get("total_llm_tokens") == 0 and answer),
    }


def run_question(
    group: str,
    question: Mapping[str, Any],
    components: Mapping[str, Any],
    *,
    collection: str,
    runs: int = RUNS_PER_QUESTION,
    gold_sources: set[str] | None = None,
    judge_fn: Callable[[str, str, str], Any] | None = None,
    group_label: str | None = None,
) -> dict[str, Any]:
    """单题单组：跑 ``runs`` 轮，产出 L1 / L2 逐轮指标记录（§3.5 / §3.6）。

    ``judge_fn(question, answer, reference)`` 返回 ``bool`` 或
    ``{"correct": bool | None}``；``None`` 判定记 ``indeterminate``，不计 0 分、
    单列条数（D4）。Sirchmunk 组另记 A1 口径指标（``a1_*`` 前缀），主序列为
    A2（§3.5 双口径；PDF 题在 A2 下才有意义，§1.3 #9）。

    ``group_label``（SBF Suite C）：仅改写记录里的 ``group`` 标签（如
    ``Hybrid-Prod`` → ``Hybrid-Stale``），分发仍按 ``group`` 进行。

    RCB（题集带 ``stratum``，§3.5 / D10）：记录追加 ``stratum`` / ``answerable``；
    逐轮追加 ``anchor_hit_norm``（多跳 = ``expected_sources`` 多于一份）与
    ``grounded``（judge 判对且证据命中锚点，judge 未运行时为 ``None``）。
    题集无 ``stratum`` 时不加任何键（SB 口径逐字一致）。
    """
    text = str(question["question"])
    anchors = list(question.get("evidence_anchors", []))
    reference = str(question["reference_answer"])
    answerable = bool(question["answerable"])
    has_stratum = "stratum" in question
    gold = gold_sources if gold_sources is not None else set(
        normalize_source(s) for s in question.get("expected_sources", [])
    )
    rounds: list[dict[str, Any]] = []
    for _ in range(max(1, runs)):
        started = time.perf_counter()
        if group == GROUP_CLOSED_BOOK:
            outcome = run_closed_book(components["llm"], text)
            sources, evidence_texts, sources_a1 = [], [], []
        elif group in (GROUP_HYBRID_PROD, GROUP_HYBRID_NORERANK):
            outcome = run_hybrid(
                components["retriever"], components["generator"], text, collection=collection
            )
            sources, evidence_texts = outcome["sources"], outcome["evidence_texts"]
            sources_a1 = []
        elif group in (GROUP_SIRCHMUNK_FAST, GROUP_SIRCHMUNK_DEEP):
            outcome = run_sirchmunk(
                components["tool"],
                text,
                mode=components["mode"],
                collection=collection,
                paths=components.get("sirchmunk_paths"),
            )
            sources = outcome["sources_a2"]
            sources_a1 = outcome["sources_a1"]
            evidence_texts = outcome["evidence_texts"]
        else:
            raise ValueError(f"unknown group: {group!r}")
        wall_ms = (time.perf_counter() - started) * 1000.0
        if not has_stratum:
            # SB 口径 records 逐字不变（RCB3）：evidence_pairs 仅供 RCB 的
            # anchor_hit_norm 使用，不进旧题集的 outcome 输出。
            outcome.pop("evidence_pairs", None)
        judge_correct: bool | None = None
        if judge_fn is not None and answerable:
            verdict = judge_fn(text, outcome["answer"], reference)
            if verdict is None:
                judge_correct = None  # indeterminate：不计 0 分，单列（D4）
            elif isinstance(verdict, Mapping):
                judge_correct = verdict.get("correct")
            else:
                judge_correct = bool(verdict)
        round_record: dict[str, Any] = {
            "answer": outcome["answer"],
            "sources": sources,
            "em": exact_match(outcome["answer"], reference) if answerable else None,
            "token_f1": token_f1(outcome["answer"], reference) if answerable else None,
            "judge_correct": judge_correct,
            "judge_indeterminate": judge_fn is not None and answerable and judge_correct is None,
            "refusal": is_refusal(outcome["answer"]),
            "precision@1": doc_precision_at_k(sources, gold, 1),
            "precision@3": doc_precision_at_k(sources, gold, 3),
            "precision@5": doc_precision_at_k(sources, gold, 5),
            "recall@3": doc_recall_at_k(sources, gold, 3),
            "recall@5": doc_recall_at_k(sources, gold, 5),
            "recall@10": doc_recall_at_k(sources, gold, 10),
            "mrr": mrr(sources, gold),
            "ndcg@5": ndcg_at_k(sources, gold, 5),
            "all_supporting_recall@5": all_supporting_recall_at_k(sources, gold, 5),
            "anchor_coverage": anchor_coverage(evidence_texts, anchors),
            "elapsed_ms": wall_ms,
            "outcome": outcome,
        }
        if sources_a1 or group in (GROUP_SIRCHMUNK_FAST, GROUP_SIRCHMUNK_DEEP):
            round_record.update(
                {
                    "a1_precision@5": doc_precision_at_k(sources_a1, gold, 5),
                    "a1_recall@5": doc_recall_at_k(sources_a1, gold, 5),
                    "a1_mrr": mrr(sources_a1, gold),
                    "a1_ndcg@5": ndcg_at_k(sources_a1, gold, 5),
                    "a1_all_supporting_recall@5": all_supporting_recall_at_k(sources_a1, gold, 5),
                }
            )
        if has_stratum:
            # RCB（§3.5 / D10）：逐轮规范化锚点命中与 Grounded Accuracy。
            round_record["anchor_hit_norm"] = anchor_hit_norm(
                outcome.get("evidence_pairs") or [],
                gold,
                anchors,
                multihop=len(gold) > 1,
            )
            round_record["grounded"] = (
                grounded(judge_correct is True, evidence_texts, anchors)
                if judge_fn is not None and answerable
                else None
            )
        rounds.append(round_record)
    record: dict[str, Any] = {
        "question_id": question["id"],
        "bucket": question["bucket"],
        "group": group_label or group,
        "rounds": rounds,
    }
    if has_stratum:
        record["stratum"] = str(question["stratum"])
        record["answerable"] = answerable
    return record


# ---------------------------------------------------------------------------
# 汇总、统计检验与配置快照
# ---------------------------------------------------------------------------

#: 参与汇总的逐轮指标键（L1 + L2 确定性部分）。
#: ``anchor_hit_norm`` / ``grounded`` 仅 RCB 记录携带（SB 记录无该键 → 不出现在
#: metrics，SB 口径逐字一致）。
_AGGREGATED_METRICS = (
    "precision@1",
    "precision@3",
    "precision@5",
    "recall@3",
    "recall@5",
    "recall@10",
    "mrr",
    "ndcg@5",
    "all_supporting_recall@5",
    "anchor_coverage",
    "token_f1",
    "anchor_hit_norm",
    "grounded",
)

#: Sirchmunk A1 口径单列指标（§3.5 双口径；主序列为 A2）。
_A1_METRICS = (
    "a1_precision@5",
    "a1_recall@5",
    "a1_mrr",
    "a1_ndcg@5",
    "a1_all_supporting_recall@5",
)


def aggregate(
    records: Sequence[Mapping[str, Any]],
    *,
    group: str,
    bucket: str | None = None,
    stratum: str | None = None,
) -> dict[str, Any]:
    """单组汇总：逐指标三轮多数二值化率、逐轮均值、三轮一致率、延迟分位。

    ``bucket`` 供分桶描述性报告（§3.6：分桶不做显著性结论）；``None`` 汇总全部。
    ``stratum``（RCB §3.5）按层过滤；``None`` 不过滤（SB 口径不变，输出亦
    不含 ``stratum`` 键）。
    """

    def _match(record: Mapping[str, Any]) -> bool:
        if record["group"] != group:
            return False
        if bucket is not None and record["bucket"] != bucket:
            return False
        if stratum is not None and record.get("stratum") != stratum:
            return False
        return True

    own = [r for r in records if _match(r) and not r.get("error")]
    errored = sum(1 for r in records if _match(r) and r.get("error"))
    if not own:
        return {"group": group, "bucket": bucket, "questions": 0, "errored": errored}
    metric_keys = list(_AGGREGATED_METRICS)
    if any("a1_precision@5" in rr for rec in own for rr in rec["rounds"]):
        metric_keys += list(_A1_METRICS)
    metrics: dict[str, Any] = {}
    for key in metric_keys:
        # None 值（不可答题的 em / token_f1 等）不进统计（§3.5 indeterminate 口径）。
        per_question_rates: list[float] = []
        binaries: list[bool] = []
        round_values: list[float] = []
        for rec in own:
            values = [rr[key] for rr in rec["rounds"] if rr.get(key) is not None]
            if not values:
                continue
            per_question_rates.append(statistics.mean(values))
            binaries.append(majority_binary([bool(v) for v in values]))
            round_values.extend(values)
        if not round_values:
            continue
        metrics[key] = {
            "mean": statistics.mean(round_values),
            "ci95": list(bootstrap_ci(per_question_rates)),
            "majority_rate": sum(1 for b in binaries if b) / len(binaries) if binaries else 0.0,
        }
    em_flags = [
        [rr["em"] for rr in rec["rounds"]]
        for rec in own
        if all(rr["em"] is not None for rr in rec["rounds"])
    ]
    refusals = [majority_binary([rr["refusal"] for rr in rec["rounds"]]) for rec in own]
    latencies = sorted(rr["elapsed_ms"] for rec in own for rr in rec["rounds"])

    def _pct(p: float) -> float:
        if not latencies:
            return 0.0
        index = min(len(latencies) - 1, max(0, math.ceil(p / 100 * len(latencies)) - 1))
        return latencies[index]

    summary: dict[str, Any] = {
        "group": group,
        "bucket": bucket,
        "questions": len(own),
        "errored": errored,
        "metrics": metrics,
        "refusal_rate": sum(1 for r in refusals if r) / len(refusals) if refusals else 0.0,
        "em_majority_rate": (
            sum(1 for flags in em_flags if majority_binary([bool(f) for f in flags])) / len(em_flags)
            if em_flags
            else None
        ),
        "latency_ms": {"p50": _pct(50), "p95": _pct(95), "p99": _pct(99)},
        # 三轮一致率：来源序列在三轮间完全相同的题目占比（确定性信号）。
        "round_consistency": (
            sum(
                1
                for rec in own
                if len({json.dumps(rr["sources"], ensure_ascii=False) for rr in rec["rounds"]}) == 1
            )
            / len(own)
        ),
    }
    if stratum is not None:
        summary["stratum"] = stratum
    judge_records = [
        [rr.get("judge_correct") for rr in rec["rounds"]]
        for rec in own
        if any(rr.get("judge_correct") is not None for rr in rec["rounds"])
    ]
    if judge_records:
        determinate = [
            majority_binary([bool(f) for f in flags if f is not None])
            for flags in judge_records
            if any(f is not None for f in flags)
        ]
        summary["judge_majority_rate"] = (
            sum(1 for d in determinate if d) / len(determinate) if determinate else None
        )
        summary["judge_indeterminate_rounds"] = sum(
            1 for flags in judge_records for f in flags if f is None
        )
    tokens = [
        rr["outcome"].get("total_llm_tokens")
        for rec in own
        for rr in rec["rounds"]
        if isinstance(rr.get("outcome"), Mapping) and rr["outcome"].get("total_llm_tokens") is not None
    ]
    if tokens:
        summary["total_llm_tokens"] = {
            "mean": statistics.mean(tokens),
            "sum": sum(tokens),
            "zero_llm_path_rounds": sum(1 for t in tokens if t == 0),
        }
    return summary


def _binary_series(
    records: Sequence[Mapping[str, Any]],
    group: str,
    metric_key: str,
    *,
    stratum: str | None = None,
    answerable_only: bool = False,
) -> dict[str, bool]:
    """按题取某指标的三轮多数二值结果（McNemar 输入，§3.6）。

    ``judge_accuracy`` 的 ``indeterminate`` 轮不计入多数；全部轮均
    indeterminate 的题目整题排除（§3.5：不计 0 分，单列条数）。
    ``stratum`` / ``answerable_only``（RCB §3.6）：按层过滤、L1 / L2 检验
    只取可答题（§1.3 #11）；records 无对应字段时不过滤（SB 旧题集行为不变）。
    逐轮 ``None``（如 RCB ``anchor_hit_norm`` 无合格锚点）不进多数；全部为
    ``None`` 的题目整题排除。
    """
    series: dict[str, bool] = {}
    for record in records:
        if record.get("error"):
            continue
        if record["group"] != group:
            continue
        if stratum is not None and record.get("stratum") != stratum:
            continue
        if answerable_only and record.get("answerable") is False:
            continue
        if metric_key == "judge_accuracy":
            flags = [rr.get("judge_correct") for rr in record["rounds"]]
            usable = [bool(f) for f in flags if f is not None]
            if not usable:
                continue
            series[record["question_id"]] = majority_binary(usable)
            continue
        usable = [bool(v) for v in (rr.get(metric_key) for rr in record["rounds"]) if v is not None]
        if not usable:
            continue
        series[record["question_id"]] = majority_binary(usable)
    return series


def preregistered_tests(
    records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """6 个预注册比较：精确 McNemar + Holm 校正 + Cohen's h（§3.6）。"""
    raw: dict[str, dict[str, Any]] = {}
    for group_a, group_b, metric in PREREGISTERED_COMPARISONS:
        key = f"{group_a} vs {group_b} :: {metric}"
        series_a = _binary_series(records, group_a, metric)
        series_b = _binary_series(records, group_b, metric)
        shared = sorted(set(series_a) & set(series_b))
        only_a = sum(1 for qid in shared if series_a[qid] and not series_b[qid])
        only_b = sum(1 for qid in shared if series_b[qid] and not series_a[qid])
        raw[key] = {
            "group_a": group_a,
            "group_b": group_b,
            "metric": metric,
            "n": len(shared),
            "a_only": only_a,
            "b_only": only_b,
            "p_mcnemar": mcnemar_exact_p(only_a, only_b),
            "cohens_h": cohens_h(
                sum(series_a[qid] for qid in shared) / len(shared) if shared else 0.0,
                sum(series_b[qid] for qid in shared) / len(shared) if shared else 0.0,
            ),
        }
    adjusted = holm_adjust({key: value["p_mcnemar"] for key, value in raw.items()})
    results = []
    for key, value in raw.items():
        value["p_holm"] = adjusted[key]
        results.append(value)
    return results


_SNAPSHOT_SETTING_KEYS = (
    ("llm", "model"),
    ("llm", "provider"),
    ("embedding", "model"),
    ("rerank", "model"),
    ("retrieval", "top_k_dense"),
    ("retrieval", "top_k_sparse"),
    ("retrieval", "top_k_final"),
    ("rerank", "top_m"),
    ("chat", "max_context_chunks"),
    ("agentic_search", "mode"),
)


def build_config_snapshot(
    settings: Any,
    *,
    collection: str,
    groups: Sequence[str],
    questions_sha256: str,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """配置快照（§3.7）：白名单字段 + 版本信息，密钥不落盘。"""
    snapshot: dict[str, Any] = {
        "collection": collection,
        "groups": list(groups),
        "questions_sha256": questions_sha256,
        "runs_per_question": RUNS_PER_QUESTION,
        "bootstrap": {"rounds": BOOTSTRAP_ROUNDS, "seed": BOOTSTRAP_SEED},
        "git_head": _git_head(),
    }
    for section, key in _SNAPSHOT_SETTING_KEYS:
        node = getattr(settings, section, None)
        if node is None:
            continue
        value = getattr(node, key, None)
        if value is not None:
            snapshot.setdefault("settings", {})[f"{section}.{key}"] = value
    if extra:
        snapshot.update(extra)
    return snapshot


def _git_head() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def apply_judge_scores(
    records: list[dict[str, Any]], scores_path: Path
) -> int:
    """后置 D4 盲判回填：``judge_scores.jsonl``（benchmark_judge_blind.py --merge
    产物）按 ``(question_id, group, round)`` 回填 ``judge_correct``，再由调用方
    重新 aggregate / preregistered_tests（L2 指标补数，D4 终裁口径）。

    合法 ``null``（judge indeterminate，RCB §3.6）原样回填 ``None``：
    不计 0 分，由 ``_binary_series`` / ``aggregate`` 的 indeterminate 口径处理。
    """
    scores: dict[tuple[str, str, int], bool | None] = {}
    for line in scores_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        value = row.get("judge_correct")
        scores[(str(row["question_id"]), str(row["group"]), int(row["round"]))] = (
            None if value is None else bool(value)
        )
    patched = 0
    for record in records:
        for index, round_record in enumerate(record.get("rounds") or []):
            key = (str(record["question_id"]), str(record["group"]), index)
            if key in scores:
                round_record["judge_correct"] = scores[key]
                patched += 1
    return patched


def export_blind_review(
    records: Sequence[Mapping[str, Any]],
    questions: Sequence[Mapping[str, Any]],
    out_dir: Path,
    *,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """D4 盲审导出：组名去标识为中性标签（复用 LB ``blind_assign``），供人工抽检。

    落 ``blind_review.jsonl``（每行一条回答，不含组名）与 ``blind_key.json``
    （标签 → 组名映射，仅本地保留，评完回收还原）。
    """
    from benchmark_blind_judge import blind_assign

    groups = sorted({r["group"] for r in records})
    qmap = {q["id"]: q for q in questions}
    key: dict[str, str] = {}
    lines: list[str] = []
    for record in records:
        assignments = blind_assign(groups, record["question_id"], seed=seed)
        key.update(dict(assignments))
        group_to_label = {group: label for label, group in assignments}
        question = qmap.get(record["question_id"], {})
        for index, round_record in enumerate(record["rounds"]):
            lines.append(
                json.dumps(
                    {
                        "label": group_to_label[record["group"]],
                        "question_id": record["question_id"],
                        "question": question.get("question", ""),
                        "round": index,
                        "answer": round_record.get("answer", ""),
                    },
                    ensure_ascii=False,
                )
            )
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "blind_review.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "blind_key.json").write_text(
        json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"labels": len(key), "answers": len(lines)}


# ---------------------------------------------------------------------------
# dry-run fake 与端到端编排
# ---------------------------------------------------------------------------


class _DryRunLLM:
    """零网络 fake LLM（--dry-run 用）：引用第 1 个来源的固定回答。"""

    def chat_stream(self, messages: Sequence[Any], *, trace: Any = None, **kwargs: Any):
        yield "dry-run answer [1]"


class _DryRunHybridRetriever:
    """零网络 fake：按问题 id 确定性返回两条 RetrievalResult。"""

    def __init__(self, manifest: Sequence[str]) -> None:
        self._manifest = list(manifest)

    def retrieve(self, query: str, *, collection: str | None = None, **kwargs: Any):
        from core.types import RetrievalResult
        from observability.dashboard.services.chat_retrievers import ChatRetrievalResult

        results = [
            RetrievalResult(
                chunk_id=f"{self._manifest[i % max(1, len(self._manifest))] or 'doc'}::{i}",
                score=1.0 - 0.1 * i,
                text=f"dry-run evidence for: {query}",
                metadata={"source_path": self._manifest[i % max(1, len(self._manifest))] or "doc0.md"},
            )
            for i in range(2)
        ]
        return ChatRetrievalResult(results=results)


class _DryRunAgenticTool:
    """零网络 fake ``AgenticSearchTool``：A1 + evidence_files 双口径。"""

    def __init__(self, manifest: Sequence[str]) -> None:
        self._manifest = list(manifest)

    def run(self, arguments: Mapping[str, Any], trace: Any = None) -> dict[str, Any]:
        source = self._manifest[0] if self._manifest else "doc0.md"
        second = self._manifest[1] if len(self._manifest) > 1 else source
        query = str(arguments.get("query", ""))
        return {
            "structuredContent": {
                "citations": [{"source": source, "text": f"dry-run evidence for: {query}"}],
                "agentic": {
                    "mode": arguments.get("mode", "FAST"),
                    "agentic_answer": f"dry-run answer for: {query}",
                    "llm_call_count": 1,
                    "total_llm_tokens": 128,
                    "elapsed_ms": 1.0,
                    "evidence_files": [source, second],
                },
            }
        }


def dry_run_components(
    groups: Sequence[str], *, collection: str, manifest: Sequence[str]
) -> dict[str, dict[str, Any]]:
    """装配全部 dry-run fake 组件（离线冒烟，§4）。"""
    out: dict[str, dict[str, Any]] = {}
    for group in groups:
        if group == GROUP_CLOSED_BOOK:
            out[group] = {"llm": _DryRunLLM()}
        elif group in (GROUP_HYBRID_PROD, GROUP_HYBRID_NORERANK):
            from core.chat.answer_generator import AnswerGenerator

            out[group] = {
                "retriever": _DryRunHybridRetriever(manifest),
                "generator": AnswerGenerator(_DryRunLLM(), prompt_template="Answer:\n{context}"),
            }
        elif group in (GROUP_SIRCHMUNK_FAST, GROUP_SIRCHMUNK_DEEP):
            out[group] = {"tool": _DryRunAgenticTool(manifest), "mode": group.rsplit("-", 1)[-1]}
        else:
            raise ValueError(f"unknown group: {group!r}")
    return out


def run_benchmark(
    questions: Sequence[Mapping[str, Any]],
    components: Mapping[str, Mapping[str, Any]],
    *,
    groups: Sequence[str],
    collection: str,
    runs: int = RUNS_PER_QUESTION,
    on_record: Callable[[Mapping[str, Any]], None] | None = None,
    resume_keys: set[tuple[str, str]] | None = None,
    group_labels: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """端到端：逐题逐组执行（Suite A 查询严格串行，§3.1 红线）。

    长跑容错（LB 系列先例 d7e2b01 同语义）：单题单组失败重试 1 次后记为
    ``status="error"`` 记录并继续（错误不进汇总与统计，单列条数）；
    ``on_record`` 供增量落盘；``resume_keys`` 中的 ``(question_id, group)``
    跳过（``--resume`` 续跑）；``group_labels``（SBF Suite C）把组名映射为
    记录标签（如 ``Hybrid-Prod`` → ``Hybrid-Stale``），分发不受影响。
    """
    records: list[dict[str, Any]] = []
    resume_keys = resume_keys or set()
    labels = dict(group_labels or {})
    for question in questions:
        gold = {normalize_source(s) for s in question.get("expected_sources", [])}
        for group in groups:
            if group not in components:
                continue
            if (str(question["id"]), group) in resume_keys:
                continue
            record: dict[str, Any] | None = None
            last_error: BaseException | None = None
            for attempt in (1, 2):  # 瞬时错误（SSL 断连 / 超时）重试一次
                try:
                    record = run_question(
                        group,
                        question,
                        components[group],
                        collection=collection,
                        runs=runs,
                        gold_sources=gold,
                        group_label=labels.get(group),
                    )
                    last_error = None
                    break
                except Exception as exc:  # noqa: BLE001 单题失败不中断批次
                    last_error = exc
            if record is None:
                record = {
                    "question_id": question["id"],
                    "bucket": question["bucket"],
                    "group": labels.get(group, group),
                    "rounds": [],
                    "status": "error",
                    "error": str(last_error),
                }
                if "stratum" in question:
                    record["stratum"] = str(question["stratum"])
                    record["answerable"] = bool(question["answerable"])
            else:
                record["status"] = "ok"
            records.append(record)
            if on_record is not None:
                on_record(record)
    return records


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _load_questions(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8")
    try:
        data: Any = json.loads(raw)
    except json.JSONDecodeError:
        data = None  # 多行 JSONL：走逐行解析。
    if isinstance(data, Mapping) and "questions" in data:
        questions = data["questions"]
    elif isinstance(data, list):
        questions = data
    else:
        questions = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not isinstance(questions, list):
        raise ValueError(f"question file must contain a list of questions: {path}")
    return questions


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sirchmunk (FAST/DEEP) vs production Hybrid benchmark runner (SB series)."
    )
    parser.add_argument("--dry-run", action="store_true", help="offline fake run, zero network")
    parser.add_argument("--questions", type=Path, help="question set JSON path")
    parser.add_argument("--collection", default="sb_default", help="benchmark collection id")
    parser.add_argument("--groups", default=",".join(MANDATORY_GROUPS), help="comma-separated groups")
    parser.add_argument("--runs", type=int, default=RUNS_PER_QUESTION, help="rounds per question")
    parser.add_argument(
        "--output-dir", type=Path, default=REPO_ROOT / "cache" / "benchmarks" / "sb", help="output root"
    )
    parser.add_argument("--run-id", default=None, help="stable run id (default: timestamp); enables --resume")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="skip (question_id, group) pairs already in <output-dir>/<run-id>/records.jsonl",
    )
    parser.add_argument(
        "--judge-scores",
        type=Path,
        default=None,
        help="judge_scores.jsonl (benchmark_judge_blind.py --merge): backfill judge_correct "
        "into loaded records, then recompute summary (post-hoc D4 L2 metrics)",
    )
    parser.add_argument(
        "--sirchmunk-paths",
        default=None,
        help="SBF Suite C: comma-separated explicit whitelist paths for Sirchmunk groups "
        "(index-free freshness); mutually exclusive with per-call collection (AC D5)",
    )
    parser.add_argument(
        "--group-labels",
        default=None,
        help="SBF Suite C: comma-separated group=label pairs rewriting record group labels "
        "(e.g. Hybrid-Prod=Hybrid-Stale); dispatch unaffected",
    )
    parser.add_argument(
        "--snapshot-manifest",
        type=Path,
        default=None,
        help="RCB: record the snapshot manifest SHA256 into the config snapshot; "
        "rcb summarize requires it to be present and equal across the three layer runs",
    )
    args = parser.parse_args(argv)

    live = os.environ.get("RAG_BENCHMARK_LIVE") == "1"
    if not args.dry_run and not live:
        print(
            "refusing to run: set RAG_BENCHMARK_LIVE=1 for a live run, or pass --dry-run "
            "(zero-network fake mode)",
            file=sys.stderr,
        )
        return 2

    groups = [g.strip() for g in args.groups.split(",") if g.strip()]
    unknown = [g for g in groups if g not in MANDATORY_GROUPS and g != GROUP_RG_BASELINE]
    if unknown:
        print(f"unknown groups: {unknown}", file=sys.stderr)
        return 2

    if args.dry_run:
        manifest = ["doc0.md", "doc1.md"]
        questions = _load_questions(args.questions) if args.questions else [
            {
                "id": "q_dry_001",
                "bucket": "exact_identifier",
                "lang": "zh",
                "question": "dry-run 的问题是哪一份文档定义的？",
                "expected_sources": ["doc0.md"],
                "evidence_anchors": ["dry-run"],
                "reference_answer": "doc0",
                "answerable": True,
                "source_format": "md",
            }
        ]
        components = dry_run_components(groups, collection=args.collection, manifest=manifest)
        snapshot_extra: dict[str, Any] = {"mode": "dry-run"}
    else:
        if args.questions is None:
            print("--questions is required for live runs", file=sys.stderr)
            return 2
        from core.settings import load_settings

        settings = load_settings()
        questions = _load_questions(args.questions)
        components = {
            group: build_components(settings, group, collection=args.collection) for group in groups if group != GROUP_RG_BASELINE
        }
        snapshot_extra = {"mode": "live"}

    # SBF Suite C：显式 paths 定界（免索引新鲜度）与组标签改写（旧参数语义不变）。
    group_labels: dict[str, str] = {}
    if args.group_labels:
        for pair in args.group_labels.split(","):
            if "=" not in pair:
                print(f"invalid --group-labels pair (want old=new): {pair!r}", file=sys.stderr)
                return 2
            old, new = pair.split("=", 1)
            if old not in groups:
                print(f"--group-labels target not in --groups: {old!r}", file=sys.stderr)
                return 2
            group_labels[old] = new
    if args.sirchmunk_paths:
        path_list = [p.strip() for p in args.sirchmunk_paths.split(",") if p.strip()]
        for group in groups:
            component = components.get(group)
            if component is not None and group in (GROUP_SIRCHMUNK_FAST, GROUP_SIRCHMUNK_DEEP):
                component["sirchmunk_paths"] = path_list
        snapshot_extra["sirchmunk_paths"] = path_list
    if group_labels:
        snapshot_extra["group_labels"] = dict(group_labels)
    if args.snapshot_manifest is not None:
        if not args.snapshot_manifest.is_file():
            print(f"snapshot manifest missing: {args.snapshot_manifest}", file=sys.stderr)
            return 2
        snapshot_extra["snapshot_manifest_sha256"] = hashlib.sha256(
            args.snapshot_manifest.read_bytes()
        ).hexdigest()

    errors = validate_question_set(questions, fixture_questions=load_fixture_questions())
    if errors:
        for error in errors:
            print(f"question set invalid: {error}", file=sys.stderr)
        return 2

    questions_bytes = json.dumps(questions, ensure_ascii=False, sort_keys=True).encode("utf-8")
    questions_sha = hashlib.sha256(questions_bytes).hexdigest()
    started = time.perf_counter()

    run_id = args.run_id or time.strftime("%Y%m%d-%H%M%S")
    out_dir = args.output_dir / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    records_path = out_dir / "records.jsonl"
    records_loaded: list[dict[str, Any]] = []
    resume_keys: set[tuple[str, str]] = set()
    if args.resume and records_path.exists():
        for line in records_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            records_loaded.append(record)
            # 只跳过成功单元；error 记录（如夜间断网批次）在续跑时自动补跑。
            if record.get("status") != "error":
                resume_keys.add((str(record["question_id"]), str(record["group"])))
        print(f"resume: {len(records_loaded)} records loaded, skipping those pairs")
    snapshot = build_config_snapshot(
        None if args.dry_run else _snapshot_settings(components),
        collection=args.collection,
        groups=groups,
        questions_sha256=questions_sha,
        extra=snapshot_extra,
    )
    if not records_loaded:
        (out_dir / "config_snapshot.json").write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
    with records_path.open("a", encoding="utf-8") as records_fh:

        def _on_record(record: Mapping[str, Any]) -> None:
            records_fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            records_fh.flush()

        new_records = run_benchmark(
            questions,
            components,
            groups=groups,
            collection=args.collection,
            runs=args.runs,
            on_record=_on_record,
            resume_keys=resume_keys,
            group_labels=group_labels or None,
        )
    # 历史 records 可能含同一 (question, group) 的多条记录（error 后补跑成功）；
    # 合并新记录后按 pair last-wins 去重再进统计，防 questions/errored 计数虚增。
    deduped: dict[tuple[str, str], Mapping[str, Any]] = {}
    for record in [*records_loaded, *new_records]:
        deduped[(str(record["question_id"]), str(record["group"]))] = record
    records = list(deduped.values())
    if args.judge_scores is not None:
        patched = apply_judge_scores(records, args.judge_scores)
        print(f"judge scores: {patched} rounds patched from {args.judge_scores}")
    summaries = [aggregate(records, group=group) for group in groups if any(r["group"] == group for r in records)]
    tests = preregistered_tests(records)
    elapsed_s = time.perf_counter() - started

    # RCB（§3.5）：题集带 stratum 时追加按层 / 层 × 桶聚合；无 stratum 时不加键
    # （SB 口径 summary 逐字一致）。18 项统一检验由 benchmark_rcb.py summarize 出。
    strata = sorted({str(r["stratum"]) for r in records if r.get("stratum")})
    strata_section: dict[str, Any] | None = None
    if strata:
        strata_section = {}
        for stratum in strata:
            layer_records = [r for r in records if r.get("stratum") == stratum]
            buckets = sorted({str(r["bucket"]) for r in layer_records})
            strata_section[stratum] = {
                "groups": [
                    aggregate(records, group=group, stratum=stratum)
                    for group in groups
                    if any(r["group"] == group for r in layer_records)
                ],
                "buckets": {
                    b: [
                        aggregate(records, group=group, stratum=stratum, bucket=b)
                        for group in groups
                        if any(r["group"] == group and r["bucket"] == b for r in layer_records)
                    ]
                    for b in buckets
                },
            }

    summary_payload: dict[str, Any] = {
        "groups": summaries,
        "preregistered_tests": tests,
        "elapsed_s": elapsed_s,
        "questions": len(questions),
        "question_file": str(args.questions) if args.questions else None,
        "resume": {
            "resumed_records": len(records_loaded),
            "errored_records": sum(1 for r in records if r.get("error")),
        },
    }
    if strata_section is not None:
        summary_payload["strata"] = strata_section
    (out_dir / "summary.json").write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    blind_stats = export_blind_review(records, questions, out_dir)
    print(
        f"SB benchmark done: {out_dir} ({len(records)} records, {elapsed_s:.1f}s, "
        f"blind: {blind_stats['answers']} answers / {blind_stats['labels']} labels)"
    )
    return 0


def _snapshot_settings(components: Mapping[str, Mapping[str, Any]]) -> Any:
    """从装配产物里取 settings（Hybrid retriever 内部持有）。"""
    retriever = components.get(GROUP_HYBRID_PROD, {}).get("retriever")
    service = getattr(retriever, "_service", None) if retriever is not None else None
    return getattr(service, "_settings", None)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
