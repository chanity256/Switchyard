"""``scripts/benchmark_sb5_perf.py`` 单元测试（SB5 Suite D）。

纯离线：分位/斜率/膨胀比纯函数、fake backend 下的三个子套件编排、
CLI 全流程（fake 快照 + 强制 dry-run）、生产哈希断言字段。零网络。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "benchmark_sb5_perf.py"
_spec = importlib.util.spec_from_file_location("benchmark_sb5_perf", _SCRIPT)
sp = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("benchmark_sb5_perf", sp)
_spec.loader.exec_module(sp)


class ScriptedBackend:
    """脚本化假后端：按调用序返回预设结果或抛错。"""

    def __init__(self, latencies: list[float] | None = None, *, timeout_on: set[str] | None = None,
                 zero_llm: bool = False, tokens: int = 100):
        self.latencies = list(latencies or [])
        self.timeout_on = timeout_on or set()
        self.zero_llm = zero_llm
        self.tokens = tokens
        self.calls: list[str] = []

    def query(self, question: str) -> dict:
        self.calls.append(question)
        if question in self.timeout_on:
            return {"latency_ms": None, "tokens": None, "timed_out": True, "sources": []}
        latency = self.latencies.pop(0) if self.latencies else 50.0
        return {
            "latency_ms": latency,
            "tokens": self.tokens,
            "timed_out": False,
            "sources": ["core/a.md"],
            "zero_llm_path": self.zero_llm,
        }


def _corpora(*scales: int) -> list[dict]:
    return [
        {"snapshot_id": f"sb5-text-{s}", "group": "text", "scale": s, "files": s}
        for s in scales
    ]


def _probes(n: int = 2) -> list[dict]:
    return [{"question": f"问题 {i}？", "id": f"p{i}"} for i in range(n)]


class TestPureFunctions:
    def test_percentile_nearest_rank(self):
        values = [10.0, 20.0, 30.0, 40.0, 50.0]
        assert sp.percentile(values, 50) == 30.0
        assert sp.percentile(values, 95) == 50.0
        assert sp.percentile(values, 100) == 50.0
        assert sp.percentile([], 50) == 0.0

    def test_linear_slope(self):
        assert sp.linear_slope([(0, 0), (10, 5), (20, 10)]) == pytest.approx(0.5)
        assert sp.linear_slope([(5, 100)]) == 0.0
        assert sp.linear_slope([(5, 1), (5, 2)]) == 0.0  # x 全相等

    def test_queueing_inflation(self):
        assert sp.queueing_inflation({1: 100.0, 4: 350.0}) == pytest.approx(3.5)
        assert sp.queueing_inflation({2: 100.0}) == 0.0
        assert sp.queueing_inflation({1: 0.0, 4: 10.0}) == 0.0


class TestLatencySuite:
    def test_cold_hot_split_and_slopes(self):
        # 每探针 1 cold + 2 hot；延迟随规模线性 → 斜率可断言
        def factory(side, *, snapshot_id, retrieval_only=False, timeout_s=None):
            scale = int(snapshot_id.rsplit("-", 1)[-1])
            return ScriptedBackend(latencies=[100.0 + scale * 2.0] * 50)

        report = sp.run_latency(
            corpora=_corpora(10, 50),
            sides=["Hybrid-Prod"],
            probes=_probes(2),
            hot_reps=2,
            backend_factory=factory,
        )
        assert len(report["cells"]) == 2
        cell = report["cells"][0]
        assert cell["cold"]["n"] == 2 and cell["hot"]["n"] == 4
        assert cell["errors"] == 0
        slope = report["slopes"]["text/Hybrid-Prod"]
        assert slope["ms_per_file"] == pytest.approx(2.0, abs=0.1)
        assert len(slope["points"]) == 2

    def test_error_and_timeout_excluded(self):
        def factory(side, *, snapshot_id, retrieval_only=False, timeout_s=None):
            return ScriptedBackend(timeout_on={"问题 0？"}, latencies=[10.0] * 20)

        report = sp.run_latency(
            corpora=_corpora(10), sides=["Sirchmunk-FAST"], probes=_probes(2),
            hot_reps=1, backend_factory=factory,
        )
        cell = report["cells"][0]
        assert cell["errors"] == 2  # 探针 0 的 cold+hot 各一次超时
        assert cell["cold"]["n"] == 1  # 只有探针 1

    def test_cold_hook_invoked_per_corpus(self):
        hooked: list[str] = []
        report = sp.run_latency(
            corpora=_corpora(10, 50), sides=["Sirchmunk-FAST"], probes=_probes(1),
            hot_reps=1,
            backend_factory=lambda side, *, snapshot_id, **kw: ScriptedBackend(),
            cold_hook=hooked.append,
        )
        assert hooked == ["sb5-text-10", "sb5-text-50"]


class TestConcurrencySuite:
    def test_levels_throughput_and_inflation(self):
        def factory(side, *, snapshot_id, retrieval_only=False, timeout_s=None):
            return ScriptedBackend(latencies=[100.0] * 64)

        report = sp.run_concurrency(
            corpora=_corpora(200), sides=["Sirchmunk-FAST"], probes=_probes(2),
            reps=2, levels=[1, 2], backend_factory=factory,
        )
        assert [c["concurrency"] for c in report["cells"]] == [1, 2]
        for cell in report["cells"]:
            assert cell["requests"] == 4 and cell["completed"] == 4 and cell["errors"] == 0
            assert cell["throughput_rps"] > 0
        summary = report["inflation"]["Sirchmunk-FAST@sb5-text-200"]
        assert set(summary["p50_by_c"]) == {1, 2}
        assert summary["inflation_c_max"] >= 1.0

    def test_errors_counted(self):
        def factory(side, *, snapshot_id, retrieval_only=False, timeout_s=None):
            return ScriptedBackend(timeout_on={"问题 1？"}, latencies=[10.0] * 64)

        report = sp.run_concurrency(
            corpora=_corpora(10), sides=["Hybrid-Retrieval"], probes=_probes(2),
            reps=1, levels=[1], backend_factory=factory,
        )
        cell = report["cells"][0]
        assert cell["completed"] == 1 and cell["errors"] == 1


class TestTimeoutGradient:
    def test_timeout_rate_and_zero_llm(self):
        def factory(side, *, snapshot_id, retrieval_only=False, timeout_s=None):
            # timeout=30 时半数题（2/5）超时 → 4/10 请求超时（rate 0.4）；60 全成功；90 全成功且 zero_llm
            timeouts = {"问题 0？", "问题 1？"} if timeout_s == 30 else set()
            return ScriptedBackend(timeout_on=timeouts, zero_llm=timeout_s == 90, tokens=1000)

        report = sp.run_timeout_gradient(
            corpus=_corpora(200)[0], probes=_probes(5), reps=2,
            timeouts=[30, 60, 90], backend_factory=factory,
        )
        by_t = {c["timeout_s"]: c for c in report["cells"]}
        assert by_t[30]["timeout_rate"] == 0.4
        assert by_t[60]["timeout_rate"] == 0.0
        assert by_t[90]["tokens"]["zero_llm_path_rounds"] == 10
        assert by_t[30]["tokens"]["zero_llm_path_rounds"] == 0
        assert by_t[90]["tokens"]["sum"] == 10_000


class TestCli:
    @pytest.fixture()
    def fake_env(self, monkeypatch, tmp_path):
        stores = tmp_path / "stores"
        questions = tmp_path / "questions"
        out_root = tmp_path / "perf"
        for group, scales in (("text", (10, 50)), ("docx", (10, 50))):
            for scale in scales:
                sid = f"sb5-{group}-{scale}"
                (stores / "sb5-store" / sid).mkdir(parents=True)
                (stores / "sb5-store" / sid / "manifest.json").write_text(
                    json.dumps({"snapshot_id": sid, "group": group, "scale": scale,
                                "total_files": scale}), encoding="utf-8"
                )
            questions.mkdir(parents=True, exist_ok=True)
            (questions / f"sb5_probes_{group}.jsonl").write_text(
                "\n".join(json.dumps({"question": f"问题 {i}？", "id": f"p{i}"}) for i in range(2)),
                encoding="utf-8",
            )
        monkeypatch.setattr(sp, "SB_ROOT", tmp_path)
        monkeypatch.setattr(sp, "OUTPUT_ROOT", out_root)
        monkeypatch.delenv("RAG_BENCHMARK_LIVE", raising=False)
        return out_root

    def test_dry_run_end_to_end_all_modes(self, fake_env):
        exit_code = sp.main([
            "--dry-run", "--mode", "all",
            "--corpora", "sb5-text-10,sb5-text-50,sb5-docx-10,sb5-docx-50",
            "--conc-corpora", "sb5-text-50,sb5-docx-50",
            "--hot-reps", "1", "--conc-reps", "1",
            "--concurrency", "1,2", "--timeouts", "30,60",
            "--run-id", "t1",
        ])
        assert exit_code == 0
        out = fake_env / "t1"
        for name in ("report.json", "latency.json", "concurrency.json", "timeout_gradient.json", "summary.md"):
            assert (out / name).exists(), name
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        assert report["dry_run"] is True
        assert report["production_unchanged"] is True
        assert len(report["latency"]["cells"]) == 8  # 4 corpora × 2 sides
        assert report["latency"]["slopes"]["text/Sirchmunk-FAST"]["points"]
        assert len(report["timeout_gradient"]["cells"]) == 2
        summary = (out / "summary.md").read_text(encoding="utf-8")
        assert "规模斜率" in summary and "超时梯度" in summary

    def test_forced_dry_run_without_gate(self, fake_env):
        """未设 RAG_BENCHMARK_LIVE 时即使没传 --dry-run 也强制 fake。"""
        exit_code = sp.main([
            "--mode", "latency", "--corpora", "sb5-text-10", "--run-id", "t2",
        ])
        assert exit_code == 0
        report = json.loads((fake_env / "t2" / "report.json").read_text(encoding="utf-8"))
        assert report["dry_run"] is True

    def test_missing_manifest_fails_fast(self, fake_env):
        with pytest.raises(FileNotFoundError):
            sp.main(["--dry-run", "--mode", "latency", "--corpora", "sb5-text-999"])
