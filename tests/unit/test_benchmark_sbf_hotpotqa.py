"""``scripts/benchmark_sbf_hotpotqa.py`` 单元测试（SBF3 Suite B 设施）。

纯离线：内置 6 题 HotpotQA distractor 格式 fixture，覆盖官方口径 EM / F1
规范化、分层抽样确定性与补齐、slug 冲突稳定、池化语料 manifest SHA256、
题集转换过 SB 校验器、CLI 全流程。零网络、零外部数据。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO / "scripts"


def _load(name: str):
    path = _SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


hq = _load("benchmark_sbf_hotpotqa")
runner = _load("benchmark_sirchmunk_vs_hybrid")


# ---------------------------------------------------------------------------
# 内置 fixture（HotpotQA distractor 官方字段形态）
# ---------------------------------------------------------------------------


def _record(
    qid: str,
    qtype: str,
    level: str,
    question: str,
    answer: str,
    context: list[tuple[str, list[str]]],
    supporting: list[tuple[str, int]],
) -> dict:
    return {
        "_id": qid,
        "answer": answer,
        "question": question,
        "type": qtype,
        "level": level,
        "supporting_facts": {"title": [t for t, _ in supporting], "sent_id": [i for _, i in supporting]},
        "context": {
            "title": [t for t, _ in context],
            "sentences": [list(ss) for _, ss in context],
        },
    }


@pytest.fixture()
def dataset() -> list[dict]:
    return [
        _record(
            "h1", "bridge", "hard", "Where was the director of film X born?", "Boston",
            [
                ("Film X", ["Film X is a 1990 drama. ", "It was directed by Ann Lee. "]),
                ("Ann Lee", ["Ann Lee is an American director. ", "She was born in Boston. "]),
                ("Boston", ["Boston is a city in Massachusetts. "]),
            ],
            [("Ann Lee", 1), ("Film X", 1)],
        ),
        _record(
            "h2", "bridge", "medium", "What river runs through the city of film Y's premiere?", "Seine",
            [
                ("Film Y", ["Film Y premiered in Paris. ", "It is a comedy. "]),
                ("Paris", ["Paris is the capital of France. ", "The Seine flows through Paris. "]),
            ],
            [("Paris", 1)],
        ),
        _record(
            "h3", "bridge", "easy", "Who wrote the novel that inspired film Z?", "Emily Bronte",
            [
                ("Film Z", ["Film Z adapts a classic novel. ", "The novel is Wuthering Heights. "]),
                ("Wuthering Heights", ["Wuthering Heights was written by Emily Bronte. "]),
            ],
            [("Wuthering Heights", 0), ("Film Z", 1)],
        ),
        _record(
            "h4", "bridge", "hard", "Which award did the singer of hit S win first?", "Grammy",
            [
                ("Hit S", ["Hit S topped the charts. ", "It was performed by Jo Blue. "]),
                ("Jo Blue", ["Jo Blue is a singer. ", "Jo Blue won a Grammy in 2001. "]),
            ],
            [("Jo Blue", 1)],
        ),
        _record(
            "h5", "comparison", "medium", "Who is older, Ann Lee or Jo Blue?", "Ann Lee",
            [
                ("Ann Lee", ["Ann Lee was born in 1960. "]),
                ("Jo Blue", ["Jo Blue was born in 1975. "]),
                ("U.S. Route 1", ["U.S. Route 1 is a highway. "]),
                ("u.s. route 1 (film)", ["U.S. Route 1 is also a film title. "]),
            ],
            [("Ann Lee", 0), ("Jo Blue", 0)],
        ),
        _record(
            "h6", "comparison", "easy", "Which has more seats, hall A or hall B?", "hall A",
            [
                ("Hall A", ["Hall A seats 2,000 people. "]),
                ("Hall B", ["Hall B seats 1,500 people. "]),
            ],
            [("Hall A", 0), ("Hall B", 0)],
        ),
    ]


@pytest.fixture()
def dataset_file(tmp_path, dataset):
    path = tmp_path / "hotpot_dev_distractor_v1.json"
    path.write_text(json.dumps(dataset, ensure_ascii=False), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 官方口径 EM / F1（SQuAD 风格规范化）
# ---------------------------------------------------------------------------


class TestOfficialMetrics:
    def test_articles_removed(self):
        assert hq.hotpot_exact_match("the Beatles", "Beatles") is True

    def test_punctuation_removed(self):
        assert hq.hotpot_exact_match("U.S.", "US") is True

    def test_case_and_whitespace(self):
        assert hq.hotpot_exact_match("  Ann   Lee ", "ann lee") is True
        assert hq.hotpot_exact_match("Boston", "Cambridge") is False

    def test_token_f1_partial(self):
        # "the Beatles band" vs "Beatles"：冠词去除后 2 vs 1 token → P=1/2, R=1 → F1 = 2/3（官方口径）
        assert hq.hotpot_token_f1("the Beatles band", "Beatles") == pytest.approx(2 / 3)
        assert hq.hotpot_token_f1("", "Beatles") == 0.0
        assert hq.hotpot_token_f1("x", "y") == 0.0


# ---------------------------------------------------------------------------
# 分层抽样（D4：固定 seed，bridge/comparison 各半，不足补齐）
# ---------------------------------------------------------------------------


class TestSampling:
    def test_half_half_and_deterministic(self, dataset):
        first = hq.stratified_sample(dataset, n=4, seed=42)
        second = hq.stratified_sample(dataset, n=4, seed=42)
        ids = [r["_id"] for r in first]
        assert len(first) == 4
        assert sum(1 for r in first if r["type"] == "bridge") == 2
        assert sum(1 for r in first if r["type"] == "comparison") == 2
        assert [r["_id"] for r in second] == ids

    def test_backfill_from_other_pool(self, dataset):
        picked = hq.stratified_sample(dataset, n=6, seed=7)
        # bridge 4 + comparison 2：n=6 → bridge 3、comparison 2、bridge 回补 1 = 4+2
        assert {r["type"] for r in picked} == {"bridge", "comparison"}
        assert len(picked) == 6
        assert sum(1 for r in picked if r["type"] == "comparison") == 2

    def test_pool_smaller_than_n(self, dataset):
        picked = hq.stratified_sample(dataset, n=100, seed=1)
        assert len(picked) == 6

    def test_invalid_n(self, dataset):
        with pytest.raises(ValueError):
            hq.stratified_sample(dataset, n=0, seed=1)


# ---------------------------------------------------------------------------
# slug 稳定与语料池化
# ---------------------------------------------------------------------------


class TestCorpus:
    def test_slug_collision_stable(self):
        mapping = hq.unique_slugs(["U.S. Route 1", "u.s. route 1 (film)", "U.S. Route 1"])
        # 同标题恒同 slug（跨题一致，与语料文件一一对应）；不同标题 slug 冲突才加后缀
        assert mapping["U.S. Route 1"] == "u_s_route_1"
        assert mapping["u.s. route 1 (film)"] == "u_s_route_1_film"

    def test_build_corpus_dedupes_and_hashes(self, tmp_path, dataset):
        out = tmp_path / "corpus"
        manifest = hq.build_corpus(dataset, out)
        files = {f["path"]: f for f in manifest["files"]}
        # 标题去重："Ann Lee" 只落一份；slug 冲突的两个 Route 1 各落一份
        assert "ann_lee.md" in files
        assert "u_s_route_1.md" in files and "u_s_route_1_film.md" in files
        for rel, info in files.items():
            text = (out / rel).read_text(encoding="utf-8")
            assert text.startswith(f"# {info['title']}\n\n")
            assert hashlib.sha256(text.encode("utf-8")).hexdigest() == info["sha256"]
        assert (out / "manifest.json").exists()
        # 题集文件绝不进语料根（SB 冻结规格 §3.3 #6）
        assert not any(p.suffix == ".jsonl" for p in out.iterdir())


# ---------------------------------------------------------------------------
# 题集转换过 SB 校验器
# ---------------------------------------------------------------------------


class TestToQuestions:
    def test_converts_and_validates(self, dataset):
        questions = hq.to_questions(dataset)
        assert runner.validate_question_set(questions, fixture_questions=[]) == []
        by_id = {q["id"]: q for q in questions}
        q1 = by_id["sbf-B-h1"]
        assert q1["bucket"] == "bridge"
        assert q1["lang"] == "en" and q1["answerable"] is True
        assert q1["expected_sources"] == ["ann_lee.md", "film_x.md"]
        # 锚点 = supporting-fact 句子原文（sent_id 定位）
        assert q1["evidence_anchors"] == ["She was born in Boston.", "It was directed by Ann Lee."]
        assert q1["reference_answer"] == "Boston"

    def test_bucket_values_accepted_by_validator(self, dataset):
        questions = hq.to_questions(dataset)
        assert {q["bucket"] for q in questions} == {"bridge", "comparison"}


# ---------------------------------------------------------------------------
# CLI 全流程（sample → build-corpus → to-questions）
# ---------------------------------------------------------------------------


class TestCli:
    def test_end_to_end(self, tmp_path, dataset_file):
        out_ids = tmp_path / "sample_ids.json"
        out_corpus = tmp_path / "corpus"
        out_questions = tmp_path / "questions.jsonl"

        assert hq.main(["sample", "--dataset", str(dataset_file), "--n", "4",
                        "--seed", "42", "--out", str(out_ids)]) == 0
        payload = json.loads(out_ids.read_text(encoding="utf-8"))
        assert payload["sampled"] == 4
        assert payload["dataset_sha256"] == hashlib.sha256(dataset_file.read_bytes()).hexdigest()
        assert {s["type"] for s in payload["samples"]} == {"bridge", "comparison"}

        assert hq.main(["build-corpus", "--dataset", str(dataset_file),
                        "--sample-ids", str(out_ids), "--out", str(out_corpus)]) == 0

        assert hq.main(["to-questions", "--dataset", str(dataset_file),
                        "--sample-ids", str(out_ids), "--out", str(out_questions)]) == 0
        questions = [
            json.loads(line)
            for line in out_questions.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(questions) == 4
        # 逐题过 SB 校验器（含 fixtures 零重叠）
        assert runner.validate_question_set(
            questions, fixture_questions=runner.load_fixture_questions()
        ) == []

    def test_sample_id_mismatch_rejected(self, tmp_path, dataset_file):
        out_ids = tmp_path / "sample_ids.json"
        assert hq.main(["sample", "--dataset", str(dataset_file), "--n", "2",
                        "--seed", "42", "--out", str(out_ids)]) == 0
        payload = json.loads(out_ids.read_text(encoding="utf-8"))
        payload["samples"][0]["id"] = "missing-id"
        out_ids.write_text(json.dumps(payload), encoding="utf-8")
        assert hq.main(["build-corpus", "--dataset", str(dataset_file),
                        "--sample-ids", str(out_ids), "--out", str(tmp_path / "c")]) == 2
