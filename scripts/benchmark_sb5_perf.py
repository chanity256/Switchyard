#!/usr/bin/env python3
"""SB5 Suite D performance runner (SIRCHMUNK_HYBRID_BENCHMARK_SPEC §3.4 D / SB5).

Three sub-suites over the scaled SB5 corpora (``sb5-{text,docx}-{10,50,200}``):

- **latency**: cold / hot end-to-end latency P50/P95/P99 for Hybrid-Prod and
  Sirchmunk-FAST per corpus; scaling slope fitted over P50 vs file count;
- **concurrency**: client-side parallelism c ∈ {1,2,4} - Hybrid via the
  retrieval-only path (zero LLM; generation is not thread-safe), Sirchmunk-FAST
  via HTTP against the single-process sidecar (server-side queueing is exactly
  the measured object, §3.1 red line: the sidecar is never changed);
  reports per-request percentiles, throughput and queueing inflation;
- **timeout_gradient**: Sirchmunk-DEEP with ``timeout_s`` ∈ {30,60,90} on the
  200-file docx corpus - timeout rate, success latency, tokens (DocQA
  zero-token rounds flagged per R3).

Isolation and red lines are inherited from SB2/SB4: ``RAG_PROJECT_ROOT``
anchored at the snapshot store, dedicated sidecar instance, production
``data/db`` never written; live runs gated by ``RAG_BENCHMARK_LIVE=1``
(without it the run is forced ``--dry-run`` with fully fake backends, zero
network). Probe questions are latency instruments only - no accuracy claims
(see plan .agents/plans/SB5.md).

Usage:
    python scripts/benchmark_sb5_perf.py --dry-run                    # offline
    RAG_BENCHMARK_LIVE=1 python scripts/benchmark_sb5_perf.py
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

SB_ROOT = REPO_ROOT / "cache" / "benchmarks" / "sb"
OUTPUT_ROOT = SB_ROOT / "sb5-perf"
DEFAULT_CORPORA = (
    "sb5-text-10", "sb5-text-50", "sb5-text-200",
    "sb5-docx-10", "sb5-docx-50", "sb5-docx-200",
)
DEFAULT_PROBE_FILES = {"text": "sb5_probes_text.jsonl", "docx": "sb5_probes_docx.jsonl"}
DEFAULT_TIMEOUTS = (30, 60, 90)
DEFAULT_CONCURRENCY = (1, 2, 4)
#: 墙钟与 perf_counter 差值超过该阈值标记「睡眠疑似」（compare.py 先例）。
SLEEP_SKEW_MS = 2_000.0


def _load_runner_module():
    spec = importlib.util.spec_from_file_location(
        "benchmark_sirchmunk_vs_hybrid",
        REPO_ROOT / "scripts" / "benchmark_sirchmunk_vs_hybrid.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("benchmark_sirchmunk_vs_hybrid", module)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# 纯函数：分位 / 斜率 / 膨胀比（离线单测直接覆盖）。
# ---------------------------------------------------------------------------

def percentile(values: Sequence[float], p: float) -> float:
    """最近秩分位（与 SB runner 聚合口径一致：ceil(p/100*n)-1）。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(p / 100 * len(ordered)) - 1))
    return ordered[index]


def linear_slope(points: Sequence[tuple[float, float]]) -> float:
    """最小二乘斜率；x=文件数，y=延迟 ms；点数 <2 或 x 全相等返回 0。"""
    n = len(points)
    if n < 2:
        return 0.0
    mean_x = sum(x for x, _ in points) / n
    mean_y = sum(y for _, y in points) / n
    denom = sum((x - mean_x) ** 2 for x, _ in points)
    if denom == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / denom


def queueing_inflation(p50_by_c: dict[int, float]) -> float:
    """并发膨胀比：最大 c 的 P50 相对 c=1 的倍数（c=1 缺失或为 0 返回 0）。"""
    base = p50_by_c.get(1)
    worst = p50_by_c.get(max(p50_by_c)) if p50_by_c else None
    if not base or worst is None:
        return 0.0
    return worst / base


# ---------------------------------------------------------------------------
# 后端抽象：延迟套件的被测对象。dry-run 用 fake；live 用 SB3 runner 同源装配。
# ---------------------------------------------------------------------------

class DryRunBackend:
    """假后端：延迟 = base + per_file*文件数 + 抖动*调用序号（确定性，零网络）。"""

    def __init__(self, side: str, files: int, *, base_ms: float = 40.0, per_file_ms: float = 0.3):
        self.side = side
        self.files = files
        self.base_ms = base_ms
        self.per_file_ms = per_file_ms
        self.calls = 0
        if side == "Sirchmunk-DEEP":
            self.base_ms += 30.0

    def query(self, question: str) -> dict[str, Any]:
        self.calls += 1
        latency = self.base_ms + self.per_file_ms * self.files + (self.calls % 7) * 2.0
        time.sleep(latency / 1000.0)
        return {
            "latency_ms": latency,
            "tokens": 0,
            "timed_out": False,
            "sources": ["core/core_text_01_ferry_log.md"],
            "zero_llm_path": False,
        }


class HybridPerfBackend:
    """Hybrid 端到端（生成含内）；并发套件用 ``retrieval_only=True``（零 LLM）。"""

    def __init__(self, runner: Any, settings: Any, *, collection: str, retrieval_only: bool = False):
        self.runner = runner
        self.retrieval_only = retrieval_only
        self._components = runner.build_components(settings, "Hybrid-Prod", collection=collection)
        self._collection = collection

    def query(self, question: str) -> dict[str, Any]:
        started = time.perf_counter()
        if self.retrieval_only:
            retriever = self._components["retriever"]
            results = retriever.retrieve(question, collection=self._collection or None).results
            return {
                "latency_ms": (time.perf_counter() - started) * 1000.0,
                "tokens": 0,
                "timed_out": False,
                "sources": self.runner.hybrid_sources(results),
                "zero_llm_path": True,
            }
        try:
            outcome = self.runner.run_hybrid(
                self._components["retriever"], self._components["generator"],
                question, collection=self._collection,
            )
        except Exception as exc:  # noqa: BLE001 429/网络抖动记 error 剔除，不炸套件（SB4 同款隔离）
            return {
                "latency_ms": None, "tokens": None, "timed_out": False,
                "sources": [], "zero_llm_path": False, "error": str(exc),
            }
        return {
            "latency_ms": outcome["elapsed_ms"],
            "tokens": None,
            "timed_out": False,
            "sources": outcome["sources"],
            "zero_llm_path": False,
        }


class SirchmunkPerfBackend:
    """Sirchmunk 组：SB3 runner 同源装配（AgenticSearchTool，FAST/DEEP + timeout 覆盖）。"""

    def __init__(
        self, runner: Any, settings: Any, *, mode: str, collection: str, timeout_s: int | None = None
    ):
        group = "Sirchmunk-FAST" if mode == "FAST" else "Sirchmunk-DEEP"
        components = runner.build_components(settings, group, collection=collection)
        if timeout_s is not None:
            settings.agentic_search.timeout_s = timeout_s
        self.runner = runner
        self.tool = components["tool"]
        self.mode = mode
        self.collection = collection
        from libs.agentic_search.base_agentic_search import AgenticSearchTimeoutError

        self._timeout_error = AgenticSearchTimeoutError

    def query(self, question: str) -> dict[str, Any]:
        try:
            outcome = self.runner.run_sirchmunk(
                self.tool, question, mode=self.mode, collection=self.collection
            )
        except self._timeout_error:
            return {"latency_ms": None, "tokens": None, "timed_out": True,
                    "sources": [], "zero_llm_path": False}
        except Exception as exc:  # noqa: BLE001 单元失败不毁批次（SB4 同款隔离）
            return {"latency_ms": None, "tokens": None, "timed_out": False,
                    "sources": [], "zero_llm_path": False, "error": str(exc)}
        telemetry = outcome.get("telemetry") or {}
        return {
            "latency_ms": outcome["elapsed_ms"],
            "tokens": outcome.get("total_llm_tokens"),
            "timed_out": False,
            "sources": outcome.get("sources_a1") or [],
            "zero_llm_path": bool(outcome.get("zero_llm_path")),
        }


def build_backend(
    side: str, *, snapshot_id: str, dry_run: bool, retrieval_only: bool = False, timeout_s: int | None = None
) -> Any:
    files = int(snapshot_id.rsplit("-", 1)[-1])
    if dry_run:
        return DryRunBackend(side, files)
    # 每快照独立 store 根（SB2 同款）：BM25 / 摄取历史 / Chroma persist 都按
    # 项目根落盘，六个根互不覆盖；load_settings 与 resolve_project_root 均在
    # 调用期读 env，切根后逐 backend 全新装配。
    os.environ["RAG_PROJECT_ROOT"] = str(SB_ROOT / "stores" / snapshot_id)
    runner = _load_runner_module()
    from core.settings import load_settings

    settings = load_settings()
    collection = f"sb_{snapshot_id}"
    if side == "Hybrid-Prod":
        return HybridPerfBackend(runner, settings, collection=collection, retrieval_only=retrieval_only)
    if side == "Hybrid-Retrieval":
        # 并发套件专用：零 LLM 纯检索（密集+BM25+精排），不含生成。
        return HybridPerfBackend(runner, settings, collection=collection, retrieval_only=True)
    if side == "Sirchmunk-FAST":
        return SirchmunkPerfBackend(runner, settings, mode="FAST", collection=collection)
    if side == "Sirchmunk-DEEP":
        return SirchmunkPerfBackend(
            runner, settings, mode="DEEP", collection=collection, timeout_s=timeout_s
        )
    raise ValueError(f"unknown side: {side!r}")


# ---------------------------------------------------------------------------
# 子套件编排（backend 工厂可注入 → 离线测试全 fake）。
# ---------------------------------------------------------------------------

def _timed_query(backend: Any, question: str) -> dict[str, Any]:
    wall_before = time.time()
    result = dict(backend.query(question))
    latency = result.get("latency_ms") or 0.0
    result["sleep_skew"] = abs(time.time() - wall_before) * 1000.0 - latency
    result["sleep_suspect"] = result["sleep_skew"] > SLEEP_SKEW_MS
    return result


def _usable(result: dict[str, Any]) -> bool:
    return not result.get("timed_out") and "error" not in result and result.get("latency_ms") is not None


def run_latency(
    *,
    corpora: Sequence[dict[str, Any]],
    sides: Sequence[str],
    probes: Sequence[dict],
    hot_reps: int,
    backend_factory: Callable[..., Any],
    cold_hook: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """冷热延迟套件：每个 (corpus, side) 一个全新 backend（cold=每个探针首轮）。"""
    cells = []
    for corpus in corpora:
        for side in sides:
            if cold_hook is not None:
                cold_hook(corpus["snapshot_id"])
            backend = backend_factory(side, snapshot_id=corpus["snapshot_id"])
            cold_samples: list[float] = []
            hot_samples: list[float] = []
            for probe in probes:
                cold = _timed_query(backend, probe["question"])
                if _usable(cold):
                    cold_samples.append(cold["latency_ms"])
                for _ in range(hot_reps):
                    hot = _timed_query(backend, probe["question"])
                    if _usable(hot):
                        hot_samples.append(hot["latency_ms"])
            cell = {
                "snapshot_id": corpus["snapshot_id"],
                "group": corpus["group"],
                "scale": corpus["scale"],
                "side": side,
                "cold": _stats(cold_samples),
                "hot": _stats(hot_samples),
                "errors": len(probes) * (hot_reps + 1) - len(cold_samples) - len(hot_samples),
            }
            cells.append(cell)
            print(
                f"latency {corpus['snapshot_id']:14s} {side:16s} "
                f"cold p50={cell['cold']['p50']:.0f}ms hot p50={cell['hot']['p50']:.0f}ms"
            )
    slopes: dict[str, Any] = {}
    for group in sorted({c["group"] for c in cells}):
        for side in sides:
            points = [
                (c["scale"], c["hot"]["p50"])
                for c in cells
                if c["group"] == group and c["side"] == side and c["hot"]["p50"] > 0
            ]
            slopes[f"{group}/{side}"] = {"ms_per_file": round(linear_slope(points), 4), "points": points}
    return {"cells": cells, "slopes": slopes}


def run_concurrency(
    *,
    corpora: Sequence[dict[str, Any]],
    sides: Sequence[str],
    probes: Sequence[dict],
    reps: int,
    levels: Sequence[int],
    backend_factory: Callable[..., Any],
) -> dict[str, Any]:
    """并发套件：Hybrid 走检索-only；Sirchmunk 走 HTTP（sidecar 单进程排队即被测对象）。"""
    cells = []
    for corpus in corpora:
        for side in sides:
            for level in levels:
                backend = backend_factory(side, snapshot_id=corpus["snapshot_id"], retrieval_only=True)
                tasks = [p["question"] for p in probes for _ in range(reps)]
                latencies: list[float] = []
                errors = 0
                wall_started = time.perf_counter()
                if level <= 1:
                    for question in tasks:
                        result = _timed_query(backend, question)
                        if _usable(result):
                            latencies.append(result["latency_ms"])
                        else:
                            errors += 1
                else:
                    with ThreadPoolExecutor(max_workers=level) as pool:
                        for result in pool.map(lambda q: _timed_query(backend, q), tasks):
                            if _usable(result):
                                latencies.append(result["latency_ms"])
                            else:
                                errors += 1
                wall_s = time.perf_counter() - wall_started
                cell = {
                    "snapshot_id": corpus["snapshot_id"],
                    "group": corpus["group"],
                    "scale": corpus["scale"],
                    "side": side,
                    "concurrency": level,
                    "requests": len(tasks),
                    "completed": len(latencies),
                    "errors": errors,
                    "wall_s": round(wall_s, 3),
                    "throughput_rps": round(len(latencies) / wall_s, 4) if wall_s > 0 else 0.0,
                    "latency_ms": _stats(latencies),
                }
                cells.append(cell)
                print(
                    f"conc {corpus['snapshot_id']:14s} {side:16s} c={level} "
                    f"p50={cell['latency_ms']['p50']:.0f}ms rps={cell['throughput_rps']}"
                )
    summary: dict[str, Any] = {}
    for side in sides:
        for corpus in corpora:
            p50s = {
                c["concurrency"]: c["latency_ms"]["p50"]
                for c in cells
                if c["side"] == side and c["snapshot_id"] == corpus["snapshot_id"]
            }
            if p50s:
                summary[f"{side}@{corpus['snapshot_id']}"] = {
                    "p50_by_c": p50s,
                    "inflation_c_max": round(queueing_inflation(p50s), 3),
                }
    return {"cells": cells, "inflation": summary}


def run_timeout_gradient(
    *,
    corpus: dict[str, Any],
    probes: Sequence[dict],
    reps: int,
    timeouts: Sequence[int],
    backend_factory: Callable[..., Any],
) -> dict[str, Any]:
    """DEEP 超时梯度：超时计失败并单列；DocQA 0-token 轮单列（R3 下界口径）。"""
    cells = []
    for timeout_s in timeouts:
        backend = backend_factory(
            "Sirchmunk-DEEP", snapshot_id=corpus["snapshot_id"], timeout_s=timeout_s
        )
        latencies: list[float] = []
        tokens: list[int] = []
        timeouts_hit = 0
        zero_llm = 0
        errors = 0
        for probe in probes:
            for _ in range(reps):
                result = _timed_query(backend, probe["question"])
                if result.get("timed_out"):
                    timeouts_hit += 1
                elif not _usable(result):
                    errors += 1
                else:
                    latencies.append(result["latency_ms"])
                    if result.get("tokens") is not None:
                        tokens.append(result["tokens"])
                    if result.get("zero_llm_path"):
                        zero_llm += 1
        total = len(probes) * reps
        cells.append({
            "snapshot_id": corpus["snapshot_id"],
            "timeout_s": timeout_s,
            "requests": total,
            "timeouts": timeouts_hit,
            "timeout_rate": round(timeouts_hit / total, 4) if total else 0.0,
            "errors": errors,
            "latency_ms": _stats(latencies),
            "tokens": {
                "mean": round(sum(tokens) / len(tokens), 1) if tokens else 0.0,
                "sum": sum(tokens),
                "zero_llm_path_rounds": zero_llm,
            },
        })
        print(
            f"timeout {corpus['snapshot_id']:14s} t={timeout_s}s "
            f"rate={cells[-1]['timeout_rate']:.2%} tok_mean={cells[-1]['tokens']['mean']}"
        )
    return {"cells": cells}


def _stats(values: Sequence[float]) -> dict[str, float]:
    return {
        "n": len(values),
        "mean": round(sum(values) / len(values), 2) if values else 0.0,
        "p50": round(percentile(values, 50), 2),
        "p95": round(percentile(values, 95), 2),
        "p99": round(percentile(values, 99), 2),
    }


# ---------------------------------------------------------------------------
# 装配与报告。
# ---------------------------------------------------------------------------

def load_corpus_specs(snapshot_ids: Sequence[str]) -> list[dict[str, Any]]:
    specs = []
    for snapshot_id in snapshot_ids:
        manifest_path = SB_ROOT / "stores" / snapshot_id / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"missing SB5 snapshot manifest: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        specs.append({
            "snapshot_id": snapshot_id,
            "group": manifest["group"],
            "scale": manifest["scale"],
            "files": manifest["total_files"],
        })
    return specs


def load_probes(group: str) -> list[dict[str, Any]]:
    path = SB_ROOT / "questions" / DEFAULT_PROBE_FILES[group]
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def production_hash_snapshot() -> str:
    """生产 data/db 聚合指纹（SB2 先例：文件数 + 路径与头部内容摘要），只读。"""
    db_root = REPO_ROOT / "data" / "db"
    if not db_root.exists():
        return "missing"
    h = hashlib.sha256()
    count = 0
    for path in sorted(db_root.rglob("*")):
        if path.is_file():
            count += 1
            h.update(str(path.relative_to(db_root)).encode())
            h.update(path.read_bytes()[:1 << 16])
    return f"{count} files / {h.hexdigest()[:16]}"


def write_summary(out_dir: Path, report: dict[str, Any]) -> None:
    lines = ["# SB5 Suite D 性能报告", ""]
    if "latency" in report:
        lines += ["## 冷热延迟", "", "| corpus | side | hot P50 | hot P95 | hot P99 | cold P50 | errors |",
                  "|---|---|---|---|---|---|---|"]
        for cell in report["latency"]["cells"]:
            lines.append(
                f"| {cell['snapshot_id']} | {cell['side']} | {cell['hot']['p50']} | "
                f"{cell['hot']['p95']} | {cell['hot']['p99']} | {cell['cold']['p50']} | {cell['errors']} |"
            )
        lines += ["", "## 规模斜率（hot P50，ms/文件）", ""]
        for key, slope in report["latency"]["slopes"].items():
            lines.append(f"- {key}: {slope['ms_per_file']}")
    if "concurrency" in report:
        lines += ["", "## 并发膨胀（最大 c 的 P50 / c=1 P50）", ""]
        for key, item in report["concurrency"]["inflation"].items():
            lines.append(f"- {key}: {item['inflation_c_max']} ({item['p50_by_c']})")
    if "timeout_gradient" in report:
        lines += ["", "## DEEP 超时梯度", "",
                  "| timeout_s | timeout_rate | latency P50 | tokens mean | zero_llm 轮 |",
                  "|---|---|---|---|---|"]
        for cell in report["timeout_gradient"]["cells"]:
            lines.append(
                f"| {cell['timeout_s']} | {cell['timeout_rate']:.2%} | "
                f"{cell['latency_ms']['p50']} | {cell['tokens']['mean']} | "
                f"{cell['tokens']['zero_llm_path_rounds']} |"
            )
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SB5 Suite D performance runner")
    parser.add_argument("--mode", default="all", choices=["latency", "concurrency", "timeout", "all"])
    parser.add_argument("--corpora", default=",".join(DEFAULT_CORPORA))
    parser.add_argument("--hot-reps", type=int, default=3)
    parser.add_argument("--conc-reps", type=int, default=2)
    parser.add_argument("--concurrency", default=",".join(str(c) for c in DEFAULT_CONCURRENCY))
    parser.add_argument("--timeouts", default=",".join(str(t) for t in DEFAULT_TIMEOUTS))
    parser.add_argument("--conc-corpora", default="sb5-text-200,sb5-docx-200")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--dry-run", action="store_true", help="显式 fake 模式；未设 RAG_BENCHMARK_LIVE=1 时强制")
    parser.add_argument(
        "--cold-hook", default=None,
        help="每个 corpus 的 sidecar 冷启动 shell 命令（清 knowledge 缓存并重启）；空则 cold=新进程首查",
    )
    args = parser.parse_args(argv)
    dry_run = args.dry_run or os.environ.get("RAG_BENCHMARK_LIVE") != "1"

    corpus_specs = load_corpus_specs([s.strip() for s in args.corpora.split(",") if s.strip()])
    levels = [int(c) for c in args.concurrency.split(",") if c.strip()]
    timeouts = [int(t) for t in args.timeouts.split(",") if t.strip()]
    run_id = args.run_id or time.strftime("sb5-%Y%m%d-%H%M%S")
    out_dir = OUTPUT_ROOT / run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    cold_hook: Callable[[str], None] | None = None
    if args.cold_hook:
        cold_hook = lambda sid: subprocess.run(  # noqa: E731 计划内的 shell 冷启动钩子
            args.cold_hook.format(snapshot_id=sid), shell=True, check=True, timeout=600
        )

    def factory(side: str, *, snapshot_id: str, retrieval_only: bool = False, timeout_s: int | None = None):
        return build_backend(
            side, snapshot_id=snapshot_id, dry_run=dry_run,
            retrieval_only=retrieval_only, timeout_s=timeout_s,
        )

    report: dict[str, Any] = {
        "run_id": run_id,
        "mode": args.mode,
        "dry_run": dry_run,
        "production_hash_before": production_hash_snapshot(),
        "git_head": subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip(),
    }
    if args.mode in ("latency", "all"):
        probes_by_group: dict[str, list] = {}
        for corpus in corpus_specs:
            probes_by_group.setdefault(corpus["group"], load_probes(corpus["group"]))
        latency_report: dict[str, Any] = {"cells": [], "slopes": {}}
        for group in sorted(probes_by_group):
            group_corpora = [c for c in corpus_specs if c["group"] == group]
            sub = run_latency(
                corpora=group_corpora,
                sides=["Hybrid-Prod", "Sirchmunk-FAST"],
                probes=probes_by_group[group],
                hot_reps=args.hot_reps,
                backend_factory=factory,
                cold_hook=cold_hook,
            )
            latency_report["cells"] += sub["cells"]
            latency_report["slopes"].update(sub["slopes"])
        report["latency"] = latency_report
    if args.mode in ("concurrency", "all"):
        conc_ids = [s.strip() for s in args.conc_corpora.split(",") if s.strip()]
        conc_report: dict[str, Any] = {"cells": [], "inflation": {}}
        for corpus in load_corpus_specs(conc_ids):
            sub = run_concurrency(
                corpora=[corpus],
                sides=["Hybrid-Retrieval", "Sirchmunk-FAST"],
                probes=load_probes(corpus["group"]),
                reps=args.conc_reps,
                levels=levels,
                backend_factory=factory,
            )
            conc_report["cells"] += sub["cells"]
            conc_report["inflation"].update(sub["inflation"])
        report["concurrency"] = conc_report
    if args.mode in ("timeout", "all"):
        docx_corpora = [c for c in corpus_specs if c["group"] == "docx"]
        if not docx_corpora:
            print("timeout gradient requires a docx-group corpus in --corpora", file=sys.stderr)
            return 2
        docx_heavy = max(docx_corpora, key=lambda c: c["scale"])
        if docx_heavy["scale"] != 200:
            print(f"note: 200-file docx corpus not in --corpora; using {docx_heavy['snapshot_id']}")
        report["timeout_gradient"] = run_timeout_gradient(
            corpus=docx_heavy,
            probes=load_probes("docx"),
            reps=args.hot_reps,
            timeouts=timeouts,
            backend_factory=factory,
        )
    report["production_hash_after"] = production_hash_snapshot()
    report["production_unchanged"] = (
        report["production_hash_before"] == report["production_hash_after"]
        or "missing" in (report["production_hash_before"], report["production_hash_after"])
    )

    for name in ("latency", "concurrency", "timeout_gradient"):
        if name in report:
            (out_dir / f"{name}.json").write_text(
                json.dumps(report[name], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_summary(out_dir, report)
    # 高错误率告警：限流（429）/断网期间跑出的分位不可信，提醒改期补跑。
    for name in ("latency", "concurrency", "timeout_gradient"):
        for cell in report.get(name, {}).get("cells", []):
            if "hot" in cell:
                requests = cell["hot"]["n"] + cell["cold"]["n"] + cell["errors"]
            else:
                requests = cell.get("requests") or cell.get("completed", 0) + cell.get("errors", 0) + cell.get("timeouts", 0)
            if requests and cell.get("errors", 0) / requests >= 0.2:
                print(
                    f"WARNING: high error rate in {name} ({cell.get('snapshot_id', '')}"
                    f" {cell.get('side', '')} t={cell.get('timeout_s', '')}): "
                    f"{cell['errors']}/{requests} - 限流/断网期间的分位不可信，建议改期补跑",
                    file=sys.stderr,
                )
    print(f"SB5 Suite D done: {out_dir} (production_unchanged={report['production_unchanged']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
