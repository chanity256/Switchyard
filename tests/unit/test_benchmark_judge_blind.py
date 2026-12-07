"""``scripts/benchmark_judge_blind.py`` 单元测试（SB4 后置 D4 盲审，§3.6 / D4）。

纯离线：verdict 解析（严格 JSON / 围栏 / null / 畸形）、去盲合并
（label → group、answerable 过滤）、人工抽检分层抽样（固定 seed、
≥15% 下限）。真实 LLM 调用走 ``RAG_BENCHMARK_LIVE`` 门控，不在单测内。

RCB3 新增（SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC §3.6 / §1.3 #12）：
合法 ``{"correct": null}`` → ``judge_correct: null``、计 indeterminate、
不算失败、不重试；网络错误与非法 JSON 仍记失败；``merge_scores`` 原样
传递 null。既有用例不改（null 在 ``_parse_verdict`` 仍为 ``None``）。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "benchmark_judge_blind.py"
_spec = importlib.util.spec_from_file_location("benchmark_judge_blind", _SCRIPT)
jb = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("benchmark_judge_blind", jb)
_spec.loader.exec_module(jb)


def _question(qid: str, *, answerable: bool = True) -> dict:
    return {
        "id": qid,
        "bucket": "exact_identifier" if answerable else "unanswerable_negative",
        "lang": "zh",
        "question": f"问题 {qid}？",
        "expected_sources": ["repo/a.md"],
        "evidence_anchors": ["锚点"],
        "reference_answer": "60",
        "answerable": answerable,
        "source_format": ".md",
    }


class TestParseVerdict:
    def test_strict_json(self):
        assert jb._parse_verdict('{"correct": true}') is True
        assert jb._parse_verdict('{"correct": false}') is False

    def test_fenced_json_with_prose(self):
        assert jb._parse_verdict('判定如下：\n```json\n{"correct": true}\n```') is True

    def test_null_and_malformed(self):
        assert jb._parse_verdict('{"correct": null}') is None
        assert jb._parse_verdict("正确") is None
        assert jb._parse_verdict('{"verdict": true}') is None


class TestMergeScores:
    def test_merge_deblinds_and_filters_unanswerable(self, tmp_path):
        run_dir = tmp_path / "run"
        run_dir.mkdir()
        (run_dir / "blind_key.json").write_text(
            json.dumps({"Response-A": "Sirchmunk-FAST", "Response-E": "Closed-Book"}),
            encoding="utf-8",
        )
        (run_dir / "judge_verdicts.jsonl").write_text(
            "\n".join(
                [
                    json.dumps({"label": "Response-A", "question_id": "q1", "round": 0, "judge_correct": True}),
                    json.dumps({"label": "Response-E", "question_id": "q1", "round": 0, "judge_correct": False}),
                    json.dumps({"label": "Response-E", "question_id": "q2", "round": 1, "judge_correct": False}),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        questions = {
            "q1": _question("q1"),
            "q2": _question("q2", answerable=False),  # 不可答题：judge 语义不覆盖
        }
        scores_path = jb.merge_scores(run_dir, questions)
        rows = [json.loads(line) for line in scores_path.read_text(encoding="utf-8").splitlines()]
        assert rows == [
            {"question_id": "q1", "group": "Sirchmunk-FAST", "round": 0, "judge_correct": True},
            {"question_id": "q1", "group": "Closed-Book", "round": 0, "judge_correct": False},
        ]


class TestSpotCheck:
    def test_resume_key_is_per_question(self, tmp_path):
        """回归：(label, round) 会在不同题间碰撞，续跑判重必须含 question_id。"""
        from libs.llm.base_llm import ChatMessage

        class FakeLLM:
            def __init__(self):
                self.calls = 0

            def chat_stream(self, messages: list[ChatMessage]):
                self.calls += 1
                yield '{"correct": true}'

        entries = [
            {"label": "Response-A", "question_id": f"q{i}", "question": f"问题 {i}？", "round": 0, "answer": "60"}
            for i in range(3)
        ]
        questions = {f"q{i}": _question(f"q{i}") for i in range(3)}
        verdicts_path = tmp_path / "verdicts.jsonl"
        # 第一轮只判了 q0
        verdicts_path.write_text(
            json.dumps({"label": "Response-A", "question_id": "q0", "round": 0, "judge_correct": True}) + "\n",
            encoding="utf-8",
        )
        llm = FakeLLM()
        counts = jb.run_judging(llm, entries, questions, verdicts_path, concurrency=1)
        assert counts == {"total": 3, "already": 1, "judged": 2, "failed": 0}
        assert llm.calls == 2  # q1/q2 不被 (label, round) 误判为已判

    def test_stratified_seeded_sample_respects_minimum(self, tmp_path):
        run_dir = tmp_path / "run"
        run_dir.mkdir()
        entries = []
        for index in range(100):
            entries.append(
                {
                    "label": f"Response-{chr(ord('A') + index % 2)}",
                    "question_id": f"q{index}",
                    "question": f"问题 {index}？",
                    "round": index % 3,
                    "answer": "答案",
                }
            )
        (run_dir / "blind_review.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8"
        )
        verdicts = [
            {"label": e["label"], "question_id": e["question_id"], "round": e["round"], "judge_correct": True}
            for e in entries
        ]
        (run_dir / "judge_verdicts.jsonl").write_text(
            "".join(json.dumps(v, ensure_ascii=False) + "\n" for v in verdicts), encoding="utf-8"
        )
        sample_path, ids_path = jb.export_spot_check(run_dir, 10)
        sample = [json.loads(line) for line in sample_path.read_text(encoding="utf-8").splitlines()]
        ids = json.loads(ids_path.read_text(encoding="utf-8"))
        # 只从已判定条目抽样；固定 seed 可复现
        assert len(sample) == 10
        assert len(ids) == 10
        keys = {(e["label"], e["question_id"], e["round"]) for e in sample}
        assert keys == {(label, qid, rnd) for label, qid, rnd in ids}
        again_path, _ = jb.export_spot_check(run_dir, 10)
        assert again_path.read_text(encoding="utf-8") == sample_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# RCB3：合法 null → indeterminate（不算失败、不重试；网络/非法 JSON 仍失败）
# ---------------------------------------------------------------------------


class TestIndeterminateNull:
    @staticmethod
    def _entry(qid: str = "q1") -> dict:
        return {
            "label": "Response-A",
            "question_id": qid,
            "question": f"问题 {qid}？",
            "round": 0,
            "answer": "答案",
        }

    def test_parse_verdict_ex_distinguishes_null_from_malformed(self):
        assert jb._parse_verdict_ex('{"correct": null}') == (None, True)
        assert jb._parse_verdict_ex('{"correct": true}') == (True, False)
        assert jb._parse_verdict_ex('{"correct": false}') == (False, False)
        assert jb._parse_verdict_ex("垃圾") == (None, False)
        assert jb._parse_verdict_ex('{"other": 1}') == (None, False)
        assert jb._parse_verdict_ex('{"correct": "yes"}') == (None, False)
        # 既有 _parse_verdict 口径不变（null 仍为 None，既有用例不改）
        assert jb._parse_verdict('{"correct": null}') is None
        assert jb._parse_verdict('{"correct": true}') is True

    def test_judge_one_returns_sentinel_for_legal_null(self):
        class NullLLM:
            def chat_stream(self, messages, *, trace=None, **kwargs):
                yield '{"correct": null}'

        assert jb.judge_one(NullLLM(), "问题？", "参考", "候选") == jb.VERDICT_NULL

    def test_run_judging_writes_null_counts_judged_not_failed(self, tmp_path):
        class NullLLM:
            def chat_stream(self, messages, *, trace=None, **kwargs):
                yield '{"correct": null}'

        verdicts_path = tmp_path / "verdicts.jsonl"
        counts = jb.run_judging(
            NullLLM(), [self._entry()], {"q1": _question("q1")}, verdicts_path, concurrency=1
        )
        assert counts["judged"] == 1
        assert counts["failed"] == 0
        row = json.loads(verdicts_path.read_text(encoding="utf-8").strip())
        assert row["judge_correct"] is None

    def test_run_judging_legal_null_not_retried(self, tmp_path):
        class NullLLM:
            def __init__(self):
                self.calls = 0

            def chat_stream(self, messages, *, trace=None, **kwargs):
                self.calls += 1
                yield '{"correct": null}'

        llm = NullLLM()
        counts = jb.run_judging(
            llm, [self._entry()], {"q1": _question("q1")}, tmp_path / "v.jsonl", concurrency=1
        )
        assert llm.calls == 1  # 合法 null 是有效判定，不重试
        assert counts["judged"] == 1 and counts["failed"] == 0

    def test_run_judging_malformed_json_still_fails(self, tmp_path):
        class BadLLM:
            def chat_stream(self, messages, *, trace=None, **kwargs):
                yield "完全不是 JSON"

        verdicts_path = tmp_path / "v.jsonl"
        counts = jb.run_judging(
            BadLLM(), [self._entry()], {"q1": _question("q1")}, verdicts_path, concurrency=1
        )
        assert counts["judged"] == 0 and counts["failed"] == 1
        assert verdicts_path.read_text(encoding="utf-8") == ""

    def test_run_judging_network_error_still_fails(self, tmp_path, monkeypatch):
        monkeypatch.setattr(jb.time, "sleep", lambda seconds: None)

        class BoomLLM:
            def chat_stream(self, messages, *, trace=None, **kwargs):
                raise RuntimeError("TLS handshake failed")
                yield  # pragma: no cover

        counts = jb.run_judging(
            BoomLLM(), [self._entry()], {"q1": _question("q1")}, tmp_path / "v.jsonl", concurrency=1
        )
        assert counts["judged"] == 0 and counts["failed"] == 1

    def test_merge_scores_preserves_null(self, tmp_path):
        run_dir = tmp_path / "run"
        run_dir.mkdir()
        (run_dir / "blind_key.json").write_text(
            json.dumps({"Response-A": "Sirchmunk-FAST"}), encoding="utf-8"
        )
        (run_dir / "judge_verdicts.jsonl").write_text(
            "\n".join(
                [
                    json.dumps({"label": "Response-A", "question_id": "q1", "round": 0, "judge_correct": None}),
                    json.dumps({"label": "Response-A", "question_id": "q1", "round": 1, "judge_correct": True}),
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        scores_path = jb.merge_scores(run_dir, {"q1": _question("q1")})
        rows = [json.loads(line) for line in scores_path.read_text(encoding="utf-8").splitlines()]
        assert rows == [
            {"question_id": "q1", "group": "Sirchmunk-FAST", "round": 0, "judge_correct": None},
            {"question_id": "q1", "group": "Sirchmunk-FAST", "round": 1, "judge_correct": True},
        ]
