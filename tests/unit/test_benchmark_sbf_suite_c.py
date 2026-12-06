"""``scripts/benchmark_sbf_suite_c.py`` + 运行器 SBF 参数的单元测试（SBF1 Suite C）。

纯离线：TCO / $Q^*$ 纯函数（有解 / 无解 / n_u / 输入校验）、prepare 只复制
manifest 文件且新根无 data/db、编排 dry-run 零网络、live argv 构造（fake
runner / ingest 注入）、运行器 ``--sirchmunk-paths`` 透传与组标签改写。
零网络、零真实模型、零外部语料。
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


sbf = _load("benchmark_sbf_suite_c")
runner = _load("benchmark_sirchmunk_vs_hybrid")


# ---------------------------------------------------------------------------
# TCO 纯函数（§3.3）
# ---------------------------------------------------------------------------


class TestTcoPureFunctions:
    def test_break_even_solvable(self):
        # B_H=100, q_h=1, q_s=3 → 每查询省 2 → 50 次摊平
        assert sbf.break_even_q(100, 10, 1.0, 3.0, n_u=0) == pytest.approx(50.0)

    def test_break_even_n_u_shifts(self):
        # n_u=1 追加 U_H=10 → (100+10)/2 = 55
        assert sbf.break_even_q(100, 10, 1.0, 3.0, n_u=1) == pytest.approx(55.0)

    def test_break_even_unsolvable_when_sirchmunk_not_slower(self):
        # q_s <= q_h（时间维度 SB4 实测方向：Hybrid 慢于 FAST）→ Q* 不存在
        assert sbf.break_even_q(100, 10, 3.0, 3.0) is None
        assert sbf.break_even_q(100, 10, 5.0, 3.0) is None

    def test_curve_values_linear(self):
        curve = sbf.tco_curve(100, 0, 1.0, 3.0, n_u=0, q_grid=(1, 10))
        assert curve[0] == {"q": 1.0, "hybrid": 101.0, "sirchmunk": 3.0}
        assert curve[1] == {"q": 10.0, "hybrid": 110.0, "sirchmunk": 30.0}

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"b_h": -1, "u_h": 0, "q_h": 1, "q_s": 2},
            {"b_h": 0, "u_h": -1, "q_h": 1, "q_s": 2},
            {"b_h": 0, "u_h": 0, "q_h": 0, "q_s": 2},  # 单查询成本零拒绝
            {"b_h": 0, "u_h": 0, "q_h": 1, "q_s": 0},
            {"b_h": 0, "u_h": 0, "q_h": -1, "q_s": 2},
            {"b_h": 0, "u_h": 0, "q_h": 1, "q_s": 2, "n_u": -1},
            {"b_h": 0, "u_h": 0, "q_h": 1, "q_s": 2, "n_u": 1.5},
        ],
    )
    def test_invalid_inputs_rejected(self, kwargs):
        with pytest.raises(ValueError):
            sbf.break_even_q(**kwargs)
        with pytest.raises(ValueError):
            sbf.tco_curve(**kwargs)


# ---------------------------------------------------------------------------
# prepare（离线复制 + SHA256 验证 + R6 防御）
# ---------------------------------------------------------------------------


def _make_source_store(tmp: Path) -> Path:
    src = tmp / "src-store"
    files = {
        "repo/a.md": "alpha 内容\n",
        "samples/b.md": "beta content\n",
        "d1_delta/new/c.md": "delta 内容\n",
        "data/db/ignored.bin": "should never be copied",
    }
    entries = []
    for rel, text in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        entries.append(
            {
                "path": rel,
                "bytes": len(text.encode("utf-8")),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
        )
    # data/ 不进 manifest（真实 SB1 快照 manifest 只含语料文件）
    entries = [e for e in entries if not e["path"].startswith("data/")]
    (src / "manifest.json").write_text(
        json.dumps({"snapshot_id": "src", "files": entries}, ensure_ascii=False), encoding="utf-8"
    )
    return src


class TestPrepareStore:
    def test_copies_manifest_files_including_delta(self, tmp_path):
        src = _make_source_store(tmp_path)
        dst = tmp_path / "dst-store"
        result = sbf.prepare_store(src, dst)
        assert result["files"] == 3
        assert (dst / "repo" / "a.md").read_text(encoding="utf-8") == "alpha 内容\n"
        assert (dst / "d1_delta" / "new" / "c.md").exists()
        assert (dst / "manifest.json").exists()
        # R6：data/ 绝不随拷贝进入新根
        assert not (dst / "data").exists()

    def test_sha_mismatch_rejected(self, tmp_path):
        src = _make_source_store(tmp_path)
        (src / "repo" / "a.md").write_text("tampered\n", encoding="utf-8")
        with pytest.raises(ValueError, match="SHA256 mismatch"):
            sbf.prepare_store(src, tmp_path / "dst2")

    def test_existing_target_rejected(self, tmp_path):
        src = _make_source_store(tmp_path)
        dst = tmp_path / "dst3"
        dst.mkdir()
        with pytest.raises(FileExistsError):
            sbf.prepare_store(src, dst)

    def test_missing_manifest_rejected(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            sbf.prepare_store(tmp_path / "nope", tmp_path / "dst4")


# ---------------------------------------------------------------------------
# 编排：dry-run 零网络 / live argv 构造 / tco 落盘
# ---------------------------------------------------------------------------


@pytest.fixture()
def prepared_store(tmp_path, monkeypatch):
    """临时 SBF store：manifest + config 副本，满足编排阶段的前置检查。"""
    stores = tmp_path / "sbf-stores"
    store = stores / "sbf-c-test"
    (store / "config").mkdir(parents=True)
    (store / "manifest.json").write_text(
        json.dumps({"files": [{"path": "repo/a.md", "bytes": 3, "sha256": "x"}]}), encoding="utf-8"
    )
    (store / "config" / "settings.yaml").write_text("vector_store: {}\n", encoding="utf-8")
    monkeypatch.setenv("RAG_PROJECT_ROOT", str(store))
    return store


@pytest.fixture()
def questions_file(tmp_path):
    q = tmp_path / "dq.jsonl"
    q.write_text(
        json.dumps(
            {
                "id": "sbf-t-001",
                "bucket": "exact_identifier",
                "lang": "zh",
                "question": "SBF 离线冒烟题：灯塔高度在哪份文件定义？",
                "expected_sources": ["d1_delta/new/c.md"],
                "evidence_anchors": ["灯塔"],
                "reference_answer": "c.md",
                "answerable": True,
                "source_format": "md",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return q


class TestOrchestration:
    def test_dry_run_zero_network(self, tmp_path, monkeypatch, prepared_store, questions_file):
        monkeypatch.delenv("RAG_BENCHMARK_LIVE", raising=False)
        calls: list[list[str]] = []

        import benchmark_ingest_sb_corpus as ingest_mod

        monkeypatch.setattr(ingest_mod, "main", lambda argv: calls.append(list(argv)) or 0)

        # ingest 阶段：未设 RAG_BENCHMARK_LIVE → 只打印计划，不调用 ingest.main
        assert sbf.main(["build-d0", "--store-id", "sbf-c-test", "--stores-root",
                         str(prepared_store.parent)]) == 0
        assert sbf.main(["ingest-d1", "--store-id", "sbf-c-test", "--stores-root",
                         str(prepared_store.parent)]) == 0
        assert calls == []

    def test_live_query_fresh_argv(self, tmp_path, monkeypatch, prepared_store, questions_file):
        monkeypatch.setenv("RAG_BENCHMARK_LIVE", "1")
        monkeypatch.setattr(os_chdir_module(), "chdir", lambda p: None)
        captured: list[list[str]] = []

        import benchmark_sirchmunk_vs_hybrid as runner_mod

        def fake_main(argv):
            captured.append(list(argv))
            return 0

        monkeypatch.setattr(runner_mod, "main", fake_main)
        rc = sbf.main(
            [
                "query-fresh", "--store-id", "sbf-c-test",
                "--stores-root", str(prepared_store.parent),
                "--questions", str(questions_file), "--runs", "3",
            ]
        )
        assert rc == 0
        assert len(captured) == 2

        hybrid_argv = captured[0]
        assert "--group-labels" in hybrid_argv
        assert "Hybrid-Prod=Hybrid-Reindexed" in hybrid_argv
        assert "--sirchmunk-paths" not in hybrid_argv
        assert "--resume" in hybrid_argv
        assert "--output-dir" in hybrid_argv

        agentic_argv = captured[1]
        assert "--sirchmunk-paths" in agentic_argv
        assert agentic_argv[agentic_argv.index("--sirchmunk-paths") + 1] == str(prepared_store)
        labels = agentic_argv[agentic_argv.index("--group-labels") + 1]
        assert "Sirchmunk-FAST=FAST@paths" in labels
        assert "Sirchmunk-DEEP=DEEP@paths" in labels

    def test_live_query_stale_argv(self, tmp_path, monkeypatch, prepared_store, questions_file):
        monkeypatch.setenv("RAG_BENCHMARK_LIVE", "1")
        monkeypatch.setattr(os_chdir_module(), "chdir", lambda p: None)
        captured: list[list[str]] = []

        import benchmark_sirchmunk_vs_hybrid as runner_mod

        monkeypatch.setattr(runner_mod, "main", lambda argv: captured.append(list(argv)) or 0)
        rc = sbf.main(
            [
                "query-stale", "--store-id", "sbf-c-test",
                "--stores-root", str(prepared_store.parent),
                "--questions", str(questions_file),
            ]
        )
        assert rc == 0
        argv = captured[0]
        labels = argv[argv.index("--group-labels") + 1]
        assert "Hybrid-Prod=Hybrid-Stale" in labels
        assert "Sirchmunk-FAST=FAST@collection" in labels
        groups = argv[argv.index("--groups") + 1]
        assert groups == "Hybrid-Prod,Sirchmunk-FAST"

    def test_tco_writes_json(self, tmp_path, prepared_store):
        runs_root = tmp_path / "runs"
        rc = sbf.main(
            [
                "tco", "--store-id", "sbf-c-test",
                "--q-h-time-ms", "6900", "--q-s-time-ms", "3300",
                "--q-h-tokens", "6000", "--q-s-tokens", "19500",
                "--b-h-s", "384", "--u-h-s", "12", "--b-h-tokens", "350000",
                "--runs-root", str(runs_root),
            ]
        )
        assert rc == 0
        payload = json.loads((runs_root / "sbf-c-test" / "tco.json").read_text(encoding="utf-8"))
        # 时间维度：q_s < q_h → Q* 不存在；token 维度：(350000) / (19500-6000) ≈ 26.15
        assert payload["time_ms"]["q_star"] is None
        assert payload["time_ms"]["q_star_note"] is not None
        assert payload["tokens"]["q_star"] == pytest.approx(350000 / 13500)
        assert [pt["q"] for pt in payload["tokens"]["curve"]] == [1.0, 10.0, 50.0, 100.0, 500.0, 1000.0]


def os_chdir_module():
    import os

    return os


# ---------------------------------------------------------------------------
# 运行器 SBF 参数：paths 透传 + 组标签改写
# ---------------------------------------------------------------------------


class RecordingTool:
    def __init__(self) -> None:
        self.arguments: dict | None = None

    def run(self, arguments, trace=None):
        self.arguments = dict(arguments)
        return {
            "structuredContent": {
                "citations": [],
                "agentic": {
                    "agentic_answer": "答案",
                    "llm_call_count": 1,
                    "total_llm_tokens": 5,
                    "elapsed_ms": 1.0,
                    "evidence_files": [],
                },
            }
        }


class TestRunnerSuiteCParams:
    def test_sirchmunk_paths_vs_collection_exclusive_on_wire(self):
        tool = RecordingTool()
        runner.run_sirchmunk(tool, "q", mode="FAST", collection="c1", top_k=5)
        assert tool.arguments["collection"] == "c1"
        assert "paths" not in tool.arguments

        tool2 = RecordingTool()
        runner.run_sirchmunk(tool2, "q", mode="FAST", collection="c1", paths=["/store/root"])
        assert tool2.arguments["paths"] == ["/store/root"]
        assert "collection" not in tool2.arguments  # AC D5：互斥，paths 优先

    def test_group_label_renames_record(self, tmp_path, questions_file):
        out = tmp_path / "runner-out"
        rc = runner.main(
            [
                "--dry-run",
                "--questions", str(questions_file),
                "--groups", "Sirchmunk-FAST",
                "--group-labels", "Sirchmunk-FAST=FAST@paths",
                "--sirchmunk-paths", str(tmp_path / "store"),
                "--output-dir", str(out),
                "--run-id", "lbl",
                "--runs", "1",
            ]
        )
        assert rc == 0
        records = [
            json.loads(line)
            for line in (out / "lbl" / "records.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert records and records[0]["group"] == "FAST@paths"

    def test_invalid_group_labels_rejected(self, questions_file, capsys):
        assert (
            runner.main(
                [
                    "--dry-run",
                    "--questions", str(questions_file),
                    "--groups", "Sirchmunk-FAST",
                    "--group-labels", "no-equals-sign",
                ]
            )
            == 2
        )
        assert (
            runner.main(
                [
                    "--dry-run",
                    "--questions", str(questions_file),
                    "--groups", "Sirchmunk-FAST",
                    "--group-labels", "Hybrid-Prod=X",
                ]
            )
            == 2
        )
