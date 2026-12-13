"""``scripts/benchmark_sirchmunk_vs_hybrid.py`` 单元测试（SB3，SIRCHMUNK_HYBRID_BENCHMARK_SPEC §4）。

纯离线：来源归一与去重、L1 全指标（含 Sirchmunk A1/A2 双口径与 PDF 空 A1 情形）、
L2 规范化匹配与拒答判定、三轮多数二值化、bootstrap CI（固定 seed）、精确 McNemar
+ Holm + Cohen's h、题集 schema 与 fixtures 零重叠、语料三方一致性断言、对照组
编排（fake 检索器 / 生成器 / ``AgenticSearchTool``）、盲审导出去标识、配置快照
白名单（密钥不落盘）、CLI 门控（未设 ``RAG_BENCHMARK_LIVE`` 且无 ``--dry-run``
拒绝运行）。零网络、零真实模型。
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = REPO_ROOT / "scripts" / "benchmark_sirchmunk_vs_hybrid.py"
_spec = importlib.util.spec_from_file_location("benchmark_sirchmunk_vs_hybrid", _SCRIPT)
sb = importlib.util.module_from_spec(_spec)
sys.modules["benchmark_sirchmunk_vs_hybrid"] = sb
_spec.loader.exec_module(sb)

from core.types import RetrievalResult  # noqa: E402


def _question(qid: str = "q1", **overrides):
    base = {
        "id": qid,
        "bucket": "exact_identifier",
        "lang": "zh",
        "question": "这份文档里定义的默认精排模型叫什么名字？",
        "expected_sources": ["a.md"],
        "evidence_anchors": ["bge-reranker-v2-m3"],
        "reference_answer": "bge-reranker-v2-m3",
        "answerable": True,
        "source_format": "md",
    }
    base.update(overrides)
    return base


def _res(rid: str, source: str, text: str = "chunk text", score: float = 1.0) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=rid, score=score, text=text, metadata={"source_path": source}
    )


class _FakeRetriever:
    def __init__(self, results):
        self.results = results

    def retrieve(self, query, *, collection=None, **kwargs):
        return SimpleNamespace(results=list(self.results))


class _FakeLLM:
    def __init__(self, answer="fake answer [1]"):
        self.answer = answer
        self.calls = 0

    def chat_stream(self, messages, *, trace=None, **kwargs):
        self.calls += 1
        yield self.answer


class _FakeAgenticTool:
    """零网络 fake ``AgenticSearchTool``：citations + evidence_files 双口径。"""

    def __init__(self, citations, evidence_files, *, answer="sidecar answer", tokens=128, error=None):
        self.citations = citations
        self.evidence_files = evidence_files
        self.answer = answer
        self.tokens = tokens
        self.error = error
        self.calls = []

    def run(self, arguments, trace=None):
        self.calls.append(dict(arguments))
        if self.error is not None:
            return {
                "isError": True,
                "structuredContent": {"error_type": self.error},
            }
        return {
            "structuredContent": {
                "citations": self.citations,
                "agentic": {
                    "mode": arguments.get("mode", "FAST"),
                    "agentic_answer": self.answer,
                    "llm_call_count": 1,
                    "total_llm_tokens": self.tokens,
                    "elapsed_ms": 1.0,
                    "evidence_files": self.evidence_files,
                },
            }
        }


# ---------------------------------------------------------------------------
# 来源归一与 L1 指标
# ---------------------------------------------------------------------------


class TestSourceNormalization:
    def test_normalize_source_strips_prefix_and_posix(self):
        assert sb.normalize_source("./docs/a.md") == "docs/a.md"
        assert sb.normalize_source(".\\docs\\a.md") == "docs/a.md"
        assert sb.normalize_source("docs//a.md") == "docs//a.md"

    def test_dedupe_preserves_first_occurrence(self):
        assert sb.dedupe_sources(["b.md", "./a.md", "a.md", "b.md", ""]) == ["b.md", "a.md"]

    def test_hybrid_sources_orders_and_dedupes(self):
        results = [_res("c1", "a.md"), _res("c2", "./b.md"), _res("c3", "a.md"), _res("c4", "c.md")]
        assert sb.hybrid_sources(results) == ["a.md", "b.md", "c.md"]

    def test_sirchmunk_a1_from_citations(self):
        citations = [{"source": "x.md"}, {"source": "./y.md"}, {"source": "x.md"}]
        assert sb.sirchmunk_sources_a1(citations) == ["x.md", "y.md"]

    def test_a2_appends_unseen_evidence_files(self):
        citations = [{"source": "x.md", "text": "evidence"}]
        assert sb.sirchmunk_sources_a2(citations, ["y.md", "x.md"]) == ["x.md", "y.md"]

    def test_pdf_empty_a1_case(self):
        # DEEP 对 PDF snippet 恒空（§1.3 #9）：A1 为空，A2 仍可定位文件。
        assert sb.sirchmunk_sources_a1([]) == []
        assert sb.sirchmunk_sources_a2([], ["doc.pdf"]) == ["doc.pdf"]


class TestL1Metrics:
    gold = {"a.md", "b.md"}

    def test_precision_fixed_denominator(self):
        # 分母固定为 K（§3.5）：命中 1 条、K=3 → 1/3。
        assert sb.doc_precision_at_k(["a.md", "x.md", "y.md"], self.gold, 3) == pytest.approx(1 / 3)

    def test_precision_empty_ranked(self):
        assert sb.doc_precision_at_k([], self.gold, 3) == 0.0

    def test_recall(self):
        assert sb.doc_recall_at_k(["b.md", "x.md"], self.gold, 2) == pytest.approx(0.5)
        assert sb.doc_recall_at_k(["a.md", "b.md"], self.gold, 2) == 1.0

    def test_mrr_positions(self):
        assert sb.mrr(["x.md", "a.md"], self.gold) == pytest.approx(0.5)
        assert sb.mrr(["x.md", "y.md"], self.gold) == 0.0

    def test_ndcg_known_values(self):
        assert sb.ndcg_at_k(["a.md"], {"a.md"}, 5) == pytest.approx(1.0)
        assert sb.ndcg_at_k(["x.md", "a.md"], {"a.md"}, 5) == pytest.approx(1 / math.log2(3))

    def test_all_supporting_requires_full_set(self):
        ranked = ["a.md", "x.md", "b.md"]
        assert sb.all_supporting_recall_at_k(ranked, self.gold, 3) == 1.0
        assert sb.all_supporting_recall_at_k(ranked, self.gold, 2) == 0.0

    def test_anchor_coverage(self):
        assert sb.anchor_coverage(["Alpha beats Beta"], ["alpha", "gamma"]) == pytest.approx(0.5)
        assert sb.anchor_coverage([], ["alpha"]) == 0.0
        assert sb.anchor_coverage(["x"], []) == 0.0


# ---------------------------------------------------------------------------
# L2 指标
# ---------------------------------------------------------------------------


class TestL2Metrics:
    def test_exact_match_ignores_case_and_punct(self):
        assert sb.exact_match("Hello, World!", "hello world")
        assert not sb.exact_match("hello", "hello world")
        assert not sb.exact_match("", "hello")

    def test_token_f1(self):
        assert sb.token_f1("a b", "a b") == pytest.approx(1.0)
        assert sb.token_f1("a b", "b c") == pytest.approx(0.5)
        assert sb.token_f1("a", "c") == 0.0
        assert sb.token_f1("", "a") == 0.0

    def test_is_refusal_markers(self):
        assert sb.is_refusal("抱歉，我无法回答这个问题。")
        assert sb.is_refusal("I don't know the answer.")
        assert sb.is_refusal("")
        assert not sb.is_refusal("默认模型是 bge-reranker-v2-m3。")

    def test_grounded_requires_both(self):
        assert sb.grounded(True, ["contains anchor-42"], ["anchor-42"])
        assert not sb.grounded(False, ["contains anchor-42"], ["anchor-42"])
        assert not sb.grounded(True, ["nothing"], ["anchor-42"])


# ---------------------------------------------------------------------------
# 统计
# ---------------------------------------------------------------------------


class TestStats:
    def test_majority_binary_two_thirds(self):
        assert sb.majority_binary([True, True, False])
        assert not sb.majority_binary([True, False, False])
        assert not sb.majority_binary([])

    def test_bootstrap_ci_deterministic_and_bounded(self):
        values = [0.0, 1.0, 1.0, 0.5, 1.0]
        first = sb.bootstrap_ci(values)
        assert first == sb.bootstrap_ci(values)  # 固定 seed 可复现
        lo, hi = first
        assert 0.0 <= lo <= hi <= 1.0
        assert sb.bootstrap_ci([0.7]) == (0.7, 0.7)
        assert sb.bootstrap_ci([]) == (0.0, 0.0)

    def test_mcnemar_exact_known_values(self):
        assert sb.mcnemar_exact_p(0, 0) == 1.0
        # (1, 3)：2 * P(X<=1), X~Bin(4, 0.5) = 2 * (1+4)/16 = 0.625
        assert sb.mcnemar_exact_p(1, 3) == pytest.approx(0.625)
        # (5, 0)：2 * 1/32 = 0.0625
        assert sb.mcnemar_exact_p(5, 0) == pytest.approx(0.0625)
        with pytest.raises(ValueError):
            sb.mcnemar_exact_p(-1, 0)

    def test_holm_adjust_step_down(self):
        adjusted = sb.holm_adjust({"a": 0.01, "b": 0.02, "c": 0.04})
        assert adjusted == {"a": 0.03, "b": 0.04, "c": 0.04}

    def test_holm_monotonic_cap(self):
        adjusted = sb.holm_adjust({"a": 0.9, "b": 0.95})
        assert adjusted["a"] == 1.0 and adjusted["b"] == 1.0

    def test_cohens_h(self):
        assert sb.cohens_h(0.5, 0.5) == 0.0
        assert sb.cohens_h(0.8, 0.2) > 0
        assert sb.cohens_h(0.2, 0.8) < 0


# ---------------------------------------------------------------------------
# 题集 schema 与语料一致性
# ---------------------------------------------------------------------------


class TestQuestionSchema:
    def test_valid_question_passes(self):
        assert sb.validate_question(_question()) == []

    def test_missing_required_key(self):
        question = _question()
        del question["reference_answer"]
        errors = sb.validate_question(question)
        assert any("reference_answer" in e for e in errors)

    def test_unknown_bucket_and_lang(self):
        errors = sb.validate_question(_question(bucket="nope", lang="fr"))
        assert any("bucket" in e for e in errors)
        assert any("lang" in e for e in errors)

    def test_short_question_rejected(self):
        errors = sb.validate_question(_question(question="hi?"))
        assert any(">= 8" in e for e in errors)

    def test_unanswerable_bucket_rules(self):
        errors = sb.validate_question(_question(bucket="unanswerable_negative", answerable=True))
        assert errors
        errors = sb.validate_question(_question(answerable=False))
        assert any("unanswerable_negative" in e for e in errors)

    def test_duplicate_ids_and_fixture_overlap(self):
        questions = [_question("q1"), _question("q1")]
        errors = sb.validate_question_set(questions)
        assert any("duplicate" in e for e in errors)
        overlap = sb.validate_question_set(
            [_question("q2", question="这份文档里定义的默认精排模型叫什么名字？")],
            fixture_questions=["这份文档里定义的默认精排模型叫什么名字"],
        )
        assert any("overlaps" in e for e in overlap)

    def test_load_fixture_questions_real_repo(self):
        texts = sb.load_fixture_questions()
        assert isinstance(texts, list)
        assert all(isinstance(t, str) and t.strip() for t in texts)


class TestCorpusConsistency:
    def test_consistent_sets_pass(self):
        assert sb.assert_corpus_consistency({"a.md", "b.md"}, {"a.md", "b.md"}, {"b.md", "a.md"}) == []

    def test_hybrid_extra_and_scoped_drift(self):
        mismatches = sb.assert_corpus_consistency(
            {"a.md", "extra.md"}, {"a.md", "other.md"}, {"a.md"}
        )
        assert any("extra.md" in m for m in mismatches)
        assert any("scoped" in m for m in mismatches)


# ---------------------------------------------------------------------------
# 对照组执行（fake 注入）
# ---------------------------------------------------------------------------


class TestRunners:
    def test_run_closed_book(self):
        llm = _FakeLLM("从记忆回答")
        outcome = sb.run_closed_book(llm, "问题内容是什么？")
        assert outcome["answer"] == "从记忆回答"
        assert outcome["sources"] == []
        assert llm.calls == 1

    def test_run_hybrid_via_answer_generator(self):
        from core.chat.answer_generator import AnswerGenerator

        results = [_res("c1", "a.md", "alpha text"), _res("c2", "b.md", "beta text")]
        retriever = _FakeRetriever(results)
        generator = AnswerGenerator(_FakeLLM(), prompt_template="Context:\n{context}")
        outcome = sb.run_hybrid(retriever, generator, "问题？", collection="sb_x")
        assert outcome["sources"] == ["a.md", "b.md"]
        assert "alpha text" in outcome["evidence_texts"][0]
        assert outcome["stages"]["retrieval_ms"] >= 0.0

    def test_run_sirchmunk_parses_a1_a2_and_telemetry(self):
        tool = _FakeAgenticTool(
            citations=[{"source": "a.md", "text": "evidence text"}],
            evidence_files=["b.md", "a.md"],
        )
        outcome = sb.run_sirchmunk(tool, "问题？", mode="FAST", collection="sb_x")
        assert outcome["sources_a1"] == ["a.md"]
        assert outcome["sources_a2"] == ["a.md", "b.md"]
        assert outcome["answer"] == "sidecar answer"
        assert outcome["total_llm_tokens"] == 128
        assert outcome["zero_llm_path"] is False
        # collection 透传（AC3 定界语义）
        assert tool.calls[0]["collection"] == "sb_x"
        assert tool.calls[0]["mode"] == "FAST"

    def test_run_sirchmunk_zero_llm_path_flag(self):
        tool = _FakeAgenticTool(citations=[], evidence_files=["doc.pdf"], tokens=0)
        outcome = sb.run_sirchmunk(tool, "总结这份文档", mode="DEEP", collection="sb_x")
        assert outcome["zero_llm_path"] is True
        assert outcome["sources_a1"] == []
        assert outcome["sources_a2"] == ["doc.pdf"]

    def test_run_sirchmunk_error_mapping(self):
        tool = _FakeAgenticTool(citations=[], evidence_files=[], error="backend unreachable")
        with pytest.raises(ValueError, match="backend unreachable"):
            sb.run_sirchmunk(tool, "问题？", mode="FAST", collection="sb_x")
        tool_deep = _FakeAgenticTool(citations=[], evidence_files=[], error="allow_deep is false")
        from observability.dashboard.services.chat_retrievers import DeepDisabledError

        with pytest.raises(DeepDisabledError):
            sb.run_sirchmunk(tool_deep, "问题？", mode="DEEP", collection="sb_x")


class TestEvidencePairsRelativization:
    """SPE4：evidence_pairs 来源必须与 A1/A2 同一坐标系（相对项目根）。

    修复前 evidence_pairs 写入 sidecar 返回的绝对路径，而 gold_sources 按
    相对路径查 ``anchor_hit_norm`` 的 ``by_source``，Sirchmunk 两组
    ``anchor_hit_norm`` 结构性恒 0（SPE 规格 §1.2.3 #④）。
    """

    def test_run_sirchmunk_relativizes_evidence_pair_sources(
        self, monkeypatch, tmp_path,
    ):
        monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))
        doc = tmp_path / "tenk" / "annual.pdf"
        tool = _FakeAgenticTool(
            citations=[{"source": str(doc), "text": "Total net sales 391,035"}],
            evidence_files=[],
        )

        outcome = sb.run_sirchmunk(tool, "问题？", mode="DEEP", collection="sb_x")

        assert outcome["evidence_pairs"] == [
            ("tenk/annual.pdf", "Total net sales 391,035"),
        ]
        # 与 sources_a1 同一坐标系（同一函数归一）
        assert outcome["sources_a1"] == ["tenk/annual.pdf"]

    def test_anchor_hit_norm_hits_after_relativization(self, monkeypatch, tmp_path):
        monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))
        doc = tmp_path / "tenk" / "annual.pdf"
        snippet = "Total net sales for the fiscal year were 391,035 million dollars"
        tool = _FakeAgenticTool(
            citations=[{"source": str(doc), "text": snippet}],
            evidence_files=[],
        )
        outcome = sb.run_sirchmunk(tool, "问题？", mode="DEEP", collection="sb_x")

        # 修复前：绝对路径查相对 gold_sources，结构性恒 0.0
        assert sb.anchor_hit_norm(
            outcome["evidence_pairs"], {"tenk/annual.pdf"},
            ["Total net sales for the fiscal year were 391,035"],
        ) == 1.0

    def test_evidence_pair_text_untouched(self, monkeypatch, tmp_path):
        monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))
        doc = tmp_path / "docs" / "notes.md"
        text = "  原文 摘录 with spacing  "
        tool = _FakeAgenticTool(citations=[{"source": str(doc), "text": text}], evidence_files=[])

        outcome = sb.run_sirchmunk(tool, "问题？", mode="FAST", collection="sb_x")

        # 只归一来源，文本逐字透传（与 Hybrid 侧口径一致）
        assert outcome["evidence_pairs"] == [("docs/notes.md", text)]

    def test_external_absolute_path_preserved(self, monkeypatch, tmp_path):
        monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))
        external = "/opt/external-corpus/other.md"
        tool = _FakeAgenticTool(
            citations=[{"source": external, "text": "text"}], evidence_files=[],
        )

        outcome = sb.run_sirchmunk(tool, "问题？", mode="FAST", collection="sb_x")

        # 项目根外的绝对路径原样保留（relativize 既有语义）
        assert outcome["evidence_pairs"] == [(external, "text")]

    def test_run_question_with_judge_and_a1(self):
        components = {
            "tool": _FakeAgenticTool(
                citations=[{"source": "a.md", "text": "bge-reranker-v2-m3 is the model"}],
                evidence_files=["a.md"],
            ),
            "mode": "FAST",
        }
        verdicts = iter([{"correct": True}, None, False])
        record = sb.run_question(
            sb.GROUP_SIRCHMUNK_FAST,
            _question(),
            components,
            collection="sb_x",
            runs=3,
            judge_fn=lambda q, a, r: next(verdicts),
        )
        assert len(record["rounds"]) == 3
        assert [rr["judge_correct"] for rr in record["rounds"]] == [True, None, False]
        assert [rr["judge_indeterminate"] for rr in record["rounds"]] == [False, True, False]
        assert record["rounds"][0]["a1_recall@5"] == 1.0
        assert record["rounds"][0]["recall@5"] == 1.0
        assert record["rounds"][0]["anchor_coverage"] == 1.0

    def test_run_question_unknown_group(self):
        with pytest.raises(ValueError, match="unknown group"):
            sb.run_question("Bogus", _question(), {}, collection="sb_x", runs=1)

    def test_run_benchmark_serial_over_questions_and_groups(self):
        components = sb.dry_run_components(
            list(sb.MANDATORY_GROUPS), collection="sb_x", manifest=["a.md", "b.md"]
        )
        records = sb.run_benchmark(
            [_question("q1"), _question("q2")],
            components,
            groups=list(sb.MANDATORY_GROUPS),
            collection="sb_x",
            runs=1,
        )
        assert len(records) == 2 * len(sb.MANDATORY_GROUPS)
        groups_seen = {r["group"] for r in records}
        assert groups_seen == set(sb.MANDATORY_GROUPS)

    def test_run_benchmark_error_isolated_and_retried(self, monkeypatch):
        """单题单组失败：重试 1 次后记 error 记录并继续，不中断批次。"""
        components = sb.dry_run_components(
            ["Closed-Book"], collection="sb_x", manifest=["a.md"]
        )
        calls: dict[str, int] = {"n": 0}

        def flaky_run_closed_book(llm, question):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient SSL EOF")
            return {"answer": "ok", "sources": [], "evidence_texts": [], "elapsed_ms": 1.0, "llm_tokens": None}

        monkeypatch.setattr(sb, "run_closed_book", flaky_run_closed_book)

        def always_fails(llm, question):
            raise ValueError("permanent backend down")

        records = sb.run_benchmark(
            [_question("q1"), _question("q2")], components, groups=["Closed-Book"], collection="sb_x", runs=1
        )
        assert len(records) == 2  # 批次未中断
        assert all(r["status"] == "ok" and r["rounds"] for r in records)
        assert calls["n"] == 3  # q1：失败 + 重试成功；q2：首试成功

        monkeypatch.setattr(sb, "run_closed_book", always_fails)
        records = sb.run_benchmark(
            [_question("q3")], components, groups=["Closed-Book"], collection="sb_x", runs=1
        )
        assert len(records) == 1
        assert records[0]["status"] == "error"
        assert "permanent backend down" in records[0]["error"]
        assert records[0]["rounds"] == []

    def test_run_benchmark_resume_skips_recorded_pairs(self):
        components = sb.dry_run_components(
            ["Closed-Book"], collection="sb_x", manifest=["a.md"]
        )
        sink: list = []
        sb.run_benchmark(
            [_question("q1")],
            components,
            groups=["Closed-Book"],
            collection="sb_x",
            runs=1,
            on_record=sink.append,
        )
        assert len(sink) == 1
        records = sb.run_benchmark(
            [_question("q1"), _question("q2")],
            components,
            groups=["Closed-Book"],
            collection="sb_x",
            runs=1,
            on_record=sink.append,
            resume_keys={(sink[0]["question_id"], "Closed-Book")},
        )
        assert [r["question_id"] for r in records] == ["q2"]

    def test_main_resume_reruns_error_records(self, tmp_path, monkeypatch):
        """断网补救路径：--resume 只跳过成功记录，error 单元重新执行。"""
        out_dir = tmp_path / "nightly"
        out_dir.mkdir()
        records_path = out_dir / "records.jsonl"
        error_record = {
            "question_id": "q1",
            "bucket": "exact_identifier",
            "group": "Closed-Book",
            "rounds": [],
            "status": "error",
            "error": "network gone",
        }
        records_path.write_text(json.dumps(error_record) + "\n", encoding="utf-8")
        questions_path = tmp_path / "qs.json"
        questions_path.write_text(
            json.dumps([_question("q1")], ensure_ascii=False), encoding="utf-8"
        )
        components = sb.dry_run_components(["Closed-Book"], collection="sb_x", manifest=["a.md"])
        captured: dict = {}

        def fake_run_benchmark(questions, comps, **kwargs):
            captured["resume_keys"] = kwargs.get("resume_keys")
            # 补跑 q1 成功：磁盘上同名 pair 的老 error 记录必须被 last-wins 去重。
            return [
                {
                    "question_id": "q1",
                    "bucket": "exact_identifier",
                    "group": "Closed-Book",
                    "rounds": [_round()],
                    "status": "ok",
                }
            ]

        monkeypatch.setattr(sb, "run_benchmark", fake_run_benchmark)
        monkeypatch.setattr(sb, "validate_question_set", lambda *a, **k: [])
        monkeypatch.setattr(sb, "load_fixture_questions", lambda *a, **k: [])
        exit_code = sb.main(
            [
                "--dry-run",
                "--questions",
                str(questions_path),
                "--run-id",
                "nightly",
                "--output-dir",
                str(tmp_path),
                "--resume",
            ]
        )
        assert exit_code == 0
        assert captured["resume_keys"] == set()  # error 单元不在跳过集合里
        summary = json.loads((tmp_path / "nightly" / "summary.json").read_text(encoding="utf-8"))
        assert summary["groups"][0]["questions"] == 1  # 去重后不虚增
        assert summary["groups"][0]["errored"] == 0  # 老 error 已被成功记录覆盖

    def test_aggregate_excludes_error_records(self):
        good = _record("q1", sb.GROUP_CLOSED_BOOK, [_round()])
        bad = {"question_id": "q2", "bucket": "multihop_cross_doc", "group": sb.GROUP_CLOSED_BOOK, "rounds": [], "status": "error", "error": "boom"}
        summary = sb.aggregate([good, bad], group=sb.GROUP_CLOSED_BOOK)
        assert summary["questions"] == 1
        assert summary["errored"] == 1
        # 空轮次错误记录若混入会 ZeroDivision / KeyError，这里确保只按 good 计算。
        assert summary["metrics"]["token_f1"]["mean"] == 1.0

    def test_binary_series_skips_error_records(self):
        good = _record("q1", sb.GROUP_CLOSED_BOOK, [_round()])
        bad = {"question_id": "q2", "bucket": "multihop_cross_doc", "group": sb.GROUP_CLOSED_BOOK, "rounds": [], "status": "error", "error": "boom"}
        series = sb._binary_series([good, bad], sb.GROUP_CLOSED_BOOK, "all_supporting_recall@5")
        assert series == {"q1": True}

    def test_apply_judge_scores_and_l2_metrics(self, tmp_path):
        """后置 D4 盲判回填：patch 后 aggregate 出 L2，McNemar judge_accuracy 有数。"""
        def _pair(qid: str, group: str, correct: bool) -> dict:
            rounds = []
            for index in range(3):
                rr = _round()
                rr["judge_correct"] = None
                rr["answer"] = "答案"
                rounds.append(rr)
            return {
                "question_id": qid,
                "bucket": "exact_identifier",
                "group": group,
                "rounds": rounds,
                "status": "ok",
            }

        records = []
        for index in range(8):
            records.append(_pair(f"q{index}", "Hybrid-Prod", True))
            records.append(_pair(f"q{index}", "Sirchmunk-FAST", False))
        scores_path = tmp_path / "judge_scores.jsonl"
        rows = []
        for record in records:
            for index in range(3):
                correct = record["group"] == "Hybrid-Prod"
                rows.append(
                    {
                        "question_id": record["question_id"],
                        "group": record["group"],
                        "round": index,
                        "judge_correct": correct,
                    }
                )
        scores_path.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
        )
        patched = sb.apply_judge_scores(records, scores_path)
        assert patched == 48
        hybrid = sb.aggregate(records, group="Hybrid-Prod")
        fast = sb.aggregate(records, group="Sirchmunk-FAST")
        assert hybrid["judge_majority_rate"] == 1.0
        assert fast["judge_majority_rate"] == 0.0
        tests = sb.preregistered_tests(records)
        judge_tests = [t for t in tests if t["metric"] == "judge_accuracy"]
        assert judge_tests and judge_tests[0]["n"] == 8
        assert judge_tests[0]["p_mcnemar"] < 0.05

    def test_relativize_to_project_root(self, monkeypatch, tmp_path):
        """SB4 冒烟发现：sidecar 引用是绝对路径，必须剥掉快照根前缀再进 L1。"""
        store = tmp_path / "store"
        (store / "samples" / "zh").mkdir(parents=True)
        monkeypatch.setattr(
            "core.project_root.resolve_project_root", lambda: str(store)
        )
        absolute = str(store / "samples" / "zh" / "q4_meeting_notes.md")
        assert sb.relativize_to_project_root(absolute) == "samples/zh/q4_meeting_notes.md"
        assert sb.relativize_to_project_root("./samples/a.md") == "samples/a.md"
        # 项目根之外的绝对路径保留原样（一致性断言兜底）。
        assert sb.relativize_to_project_root("/elsewhere/a.md") == "/elsewhere/a.md"

    def test_sirchmunk_sources_relativized(self, monkeypatch, tmp_path):
        store = tmp_path / "store"
        store.mkdir()
        monkeypatch.setattr(
            "core.project_root.resolve_project_root", lambda: str(store)
        )
        citations = [{"source": str(store / "repo" / "AGENTS.md"), "text": "t"}]
        assert sb.sirchmunk_sources_a1(citations) == ["repo/AGENTS.md"]
        assert sb.sirchmunk_sources_a2(citations, [str(store / "repo" / "README.md")]) == [
            "repo/AGENTS.md",
            "repo/README.md",
        ]


# ---------------------------------------------------------------------------
# 汇总与预注册检验
# ---------------------------------------------------------------------------


def _record(qid, group, rounds):
    return {"question_id": qid, "bucket": "multihop_cross_doc", "group": group, "rounds": rounds}


def _round(**overrides):
    base = {
        "answer": "ans",
        "sources": ["a.md"],
        "em": True,
        "token_f1": 1.0,
        "judge_correct": True,
        "judge_indeterminate": False,
        "refusal": False,
        "precision@1": 1.0,
        "precision@3": 1.0,
        "precision@5": 1.0,
        "recall@3": 1.0,
        "recall@5": 1.0,
        "recall@10": 1.0,
        "mrr": 1.0,
        "ndcg@5": 1.0,
        "all_supporting_recall@5": 1.0,
        "anchor_coverage": 1.0,
        "elapsed_ms": 10.0,
        "outcome": {},
    }
    base.update(overrides)
    return base


class TestAggregate:
    def test_metrics_refusal_and_judge(self):
        q2_round = _round(em=False, token_f1=0.0, judge_correct=False)
        for key in (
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
        ):
            q2_round[key] = 0.0
        records = [
            _record("q1", sb.GROUP_HYBRID_PROD, [_round(), _round(), _round(judge_correct=None, judge_indeterminate=True)]),
            _record("q2", sb.GROUP_HYBRID_PROD, [q2_round, q2_round, q2_round]),
        ]
        summary = sb.aggregate(records, group=sb.GROUP_HYBRID_PROD)
        assert summary["questions"] == 2
        assert summary["metrics"]["recall@5"]["majority_rate"] == pytest.approx(0.5)
        assert summary["em_majority_rate"] == pytest.approx(0.5)
        assert summary["refusal_rate"] == 0.0
        assert summary["judge_indeterminate_rounds"] == 1
        assert summary["judge_majority_rate"] == pytest.approx(0.5)
        assert summary["latency_ms"]["p50"] <= summary["latency_ms"]["p95"]
        assert summary["round_consistency"] == 1.0

    def test_empty_group_and_bucket_filter(self):
        assert sb.aggregate([], group=sb.GROUP_HYBRID_PROD)["questions"] == 0
        records = [_record("q1", sb.GROUP_HYBRID_PROD, [_round()])]
        other_bucket = _record(
            "q2", sb.GROUP_HYBRID_PROD, [_round()], 
        )
        other_bucket["bucket"] = "exact_identifier"
        summary = sb.aggregate(records + [other_bucket], group=sb.GROUP_HYBRID_PROD, bucket="multihop_cross_doc")
        assert summary["questions"] == 1

    def test_sirchmunk_a1_metrics_aggregated(self):
        records = [_record("q1", sb.GROUP_SIRCHMUNK_FAST, [_round(sources=["a.md"])])]
        # 直接构造带 a1 键的轮次（run_question 才会生成；此处验证汇总路径）
        records[0]["rounds"][0].update(
            {
                "a1_precision@5": 1.0,
                "a1_recall@5": 0.0,
                "a1_mrr": 0.0,
                "a1_ndcg@5": 0.0,
                "a1_all_supporting_recall@5": 0.0,
            }
        )
        summary = sb.aggregate(records, group=sb.GROUP_SIRCHMUNK_FAST)
        assert summary["metrics"]["a1_recall@5"]["mean"] == 0.0
        assert summary["metrics"]["recall@5"]["mean"] == 1.0


class TestPreregistered:
    def test_six_comparisons_with_holm(self):
        records = []
        for qid in ("q1", "q2"):
            records.append(_record(qid, sb.GROUP_HYBRID_PROD, [_round()] * 3))
            records.append(_record(qid, sb.GROUP_SIRCHMUNK_FAST, [_round()] * 3))
            records.append(_record(qid, sb.GROUP_SIRCHMUNK_DEEP, [_round()] * 3))
        # FAST 组在本场景恒错（全零指标 + judge 判错），构造与 Prod 的差异
        for record in records:
            if record["group"] == sb.GROUP_SIRCHMUNK_FAST:
                for round_record in record["rounds"]:
                    round_record["all_supporting_recall@5"] = 0.0
                    round_record["judge_correct"] = False
        results = sb.preregistered_tests(records)
        assert len(results) == len(sb.PREREGISTERED_COMPARISONS) == 6
        by_key = {(r["group_a"], r["group_b"], r["metric"]): r for r in results}
        prod_vs_fast = by_key[(sb.GROUP_HYBRID_PROD, sb.GROUP_SIRCHMUNK_FAST, "judge_accuracy")]
        assert prod_vs_fast["a_only"] == 2 and prod_vs_fast["b_only"] == 0
        assert prod_vs_fast["p_mcnemar"] == pytest.approx(0.5)
        assert 0.0 <= prod_vs_fast["p_holm"] <= 1.0
        # Holm 校正后 p >= 原始 p
        assert all(r["p_holm"] >= r["p_mcnemar"] for r in results)

    def test_indeterminate_only_questions_excluded(self):
        records = [
            _record("q1", sb.GROUP_HYBRID_PROD, [_round(judge_correct=None, judge_indeterminate=True)] * 3),
            _record("q1", sb.GROUP_SIRCHMUNK_FAST, [_round(judge_correct=True)] * 3),
        ]
        results = sb.preregistered_tests(records)
        target = next(
            r
            for r in results
            if r["group_a"] == sb.GROUP_HYBRID_PROD
            and r["group_b"] == sb.GROUP_SIRCHMUNK_FAST
            and r["metric"] == "judge_accuracy"
        )
        assert target["n"] == 0 and target["p_mcnemar"] == 1.0


# ---------------------------------------------------------------------------
# 盲审导出与配置快照
# ---------------------------------------------------------------------------


class TestBlindExport:
    def test_export_deidentifies_and_reversible(self, tmp_path):
        components = sb.dry_run_components(
            list(sb.MANDATORY_GROUPS), collection="sb_x", manifest=["a.md", "b.md"]
        )
        questions = [_question("q1"), _question("q2")]
        records = sb.run_benchmark(questions, components, groups=list(sb.MANDATORY_GROUPS), collection="sb_x", runs=1)
        stats = sb.export_blind_review(records, questions, tmp_path)
        blind_text = (tmp_path / "blind_review.jsonl").read_text(encoding="utf-8")
        key = json.loads((tmp_path / "blind_key.json").read_text(encoding="utf-8"))
        assert stats["answers"] == len(records)
        # 盲审文件不含组名
        for group in sb.MANDATORY_GROUPS:
            assert group not in blind_text
        # 标签可还原组名，且每题标签一致
        assert set(key.values()) == set(sb.MANDATORY_GROUPS)
        lines = [json.loads(line) for line in blind_text.strip().splitlines()]
        per_question_labels = {}
        for line in lines:
            per_question_labels.setdefault(line["question_id"], set()).add(line["label"])
            assert line["answer"]
        assert all(len(labels) == len(sb.MANDATORY_GROUPS) for labels in per_question_labels.values())


class TestConfigSnapshot:
    def test_whitelist_only_no_secrets(self):
        settings = SimpleNamespace(
            llm=SimpleNamespace(model="deepseek-v4.1-flash", provider="opencode", api_key="sk-secret"),
            embedding=SimpleNamespace(model="qwen3-embedding-8b"),
            rerank=SimpleNamespace(model="BAAI/bge-reranker-v2-m3", top_m=10),
            retrieval=SimpleNamespace(top_k_dense=20, top_k_sparse=20, top_k_final=10),
            chat=SimpleNamespace(max_context_chunks=8),
            agentic_search=SimpleNamespace(mode="FAST", api_key="should-not-leak"),
        )
        snapshot = sb.build_config_snapshot(
            settings,
            collection="sb_x",
            groups=list(sb.MANDATORY_GROUPS),
            questions_sha256="abc",
        )
        assert snapshot["settings"]["llm.model"] == "deepseek-v4.1-flash"
        assert snapshot["settings"]["rerank.top_m"] == 10
        flat = json.dumps(snapshot)
        assert "sk-secret" not in flat
        assert "should-not-leak" not in flat
        assert snapshot["runs_per_question"] == 3

    def test_none_settings_tolerated(self):
        snapshot = sb.build_config_snapshot(None, collection="c", groups=[], questions_sha256="x")
        assert "settings" not in snapshot


# ---------------------------------------------------------------------------
# CLI 门控与 dry-run 端到端
# ---------------------------------------------------------------------------


class TestCli:
    def test_refuses_without_gate_or_dry_run(self, monkeypatch, capsys):
        monkeypatch.delenv("RAG_BENCHMARK_LIVE", raising=False)
        assert sb.main([]) == 2
        assert "RAG_BENCHMARK_LIVE" in capsys.readouterr().err

    def test_rejects_unknown_groups(self, monkeypatch):
        monkeypatch.delenv("RAG_BENCHMARK_LIVE", raising=False)
        assert sb.main(["--dry-run", "--groups", "Bogus"]) == 2

    def test_live_requires_questions_file(self, monkeypatch):
        monkeypatch.setenv("RAG_BENCHMARK_LIVE", "1")
        assert sb.main([]) == 2

    def test_invalid_question_set_rejected(self, monkeypatch, tmp_path):
        monkeypatch.delenv("RAG_BENCHMARK_LIVE", raising=False)
        bad = tmp_path / "questions.json"
        bad.write_text(json.dumps([_question("q1", question="short")]), encoding="utf-8")
        assert sb.main(["--dry-run", "--questions", str(bad), "--output-dir", str(tmp_path / "out")]) == 2

    def test_dry_run_end_to_end(self, monkeypatch, tmp_path):
        monkeypatch.delenv("RAG_BENCHMARK_LIVE", raising=False)
        questions_path = tmp_path / "questions.json"
        questions_path.write_text(
            json.dumps([_question("q1"), _question("q2", bucket="unanswerable_negative", answerable=False)], ensure_ascii=False),
            encoding="utf-8",
        )
        out_root = tmp_path / "out"
        code = sb.main(
            [
                "--dry-run",
                "--questions",
                str(questions_path),
                "--output-dir",
                str(out_root),
                "--runs",
                "1",
            ]
        )
        assert code == 0
        run_dirs = list(out_root.iterdir())
        assert len(run_dirs) == 1
        out_dir = run_dirs[0]
        records = [json.loads(line) for line in (out_dir / "records.jsonl").read_text(encoding="utf-8").strip().splitlines()]
        assert {r["group"] for r in records} == set(sb.MANDATORY_GROUPS)
        summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
        assert len(summary["preregistered_tests"]) == 6
        snapshot = json.loads((out_dir / "config_snapshot.json").read_text(encoding="utf-8"))
        assert snapshot["mode"] == "dry-run"
        assert snapshot["questions_sha256"]
        assert (out_dir / "blind_review.jsonl").exists()
        assert (out_dir / "blind_key.json").exists()
