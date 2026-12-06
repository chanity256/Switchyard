"""``scripts/benchmark_judge_blind.py`` 单元测试（SB4 后置 D4 盲审，§3.6 / D4）。

纯离线：verdict 解析（严格 JSON / 围栏 / null / 畸形）、去盲合并
（label → group、answerable 过滤）、人工抽检分层抽样（固定 seed、
≥15% 下限）。真实 LLM 调用走 ``RAG_BENCHMARK_LIVE`` 门控，不在单测内。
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
