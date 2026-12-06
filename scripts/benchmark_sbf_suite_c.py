#!/usr/bin/env python3
"""SBF Suite C orchestration: freshness & TCO (SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC §3).

Phases (subcommands), reusing the SB series assets:

- ``prepare``      copy the frozen SB1 snapshot corpus (manifest files only, incl.
                   ``d1_delta/``) into ``cache/benchmarks/sbf/stores/<store-id>/``
                   and verify per-file SHA256 (R6: never copies any ``data/``).
- ``build-d0``     full D0 ingestion via ``benchmark_ingest_sb_corpus.py``
                   (subset d0) → wall-clock ``B_H`` recorded in timings.json.
- ``query-stale``  ΔQ runner pass with the D0-only index: ``Hybrid-Stale`` and
                   ``FAST@collection`` (D2: collection scoping derives from the
                   ingestion history, expected stale too).
- ``ingest-d1``    incremental ``d1_delta/`` ingestion (subset delta) → ``U_H``.
- ``query-fresh``  post-re-ingest: ``Hybrid-Reindexed`` (collection) plus
                   ``FAST@paths`` / ``DEEP@paths`` (explicit whitelist, D2 dual
                   tracking: architecture no-index freshness vs this project's
                   integration coupling).
- ``tco``          linear TCO curves and break-even $Q^*$ for the time and token
                   dimensions from measured unit costs (erratum #5: extrapolated,
                   only unit prices are measured).

Live gate: ingestion / query phases refuse to run unless ``RAG_BENCHMARK_LIVE=1``
(SB5 precedent); without it they print the planned argv and exit 0. ``prepare``
and ``tco`` are offline and always allowed. Isolation protocol (§3.5): per-store
root via ``RAG_PROJECT_ROOT`` + CWD, dedicated sidecar via the config copy
patched by the ingest script, production ``data/db`` hash-checked by the caller.

Usage:
    python scripts/benchmark_sbf_suite_c.py prepare --store-id sbf-c-20261206
    python scripts/benchmark_sbf_suite_c.py build-d0 --store-id sbf-c-20261206 [--sidecar-url U]
    python scripts/benchmark_sbf_suite_c.py query-stale --store-id sbf-c-20261206
    python scripts/benchmark_sbf_suite_c.py ingest-d1 --store-id sbf-c-20261206
    python scripts/benchmark_sbf_suite_c.py query-fresh --store-id sbf-c-20261206
    python scripts/benchmark_sbf_suite_c.py tco --store-id sbf-c-20261206 \
        --q-h-time-ms 6900 --q-s-time-ms 3300 --q-h-tokens 6000 --q-s-tokens 19500
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(_SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE_ROOT = REPO_ROOT / "cache" / "benchmarks" / "sbf"
DEFAULT_SOURCE_ID = "sb1-public-20261205"
DEFAULT_QUESTIONS = (
    REPO_ROOT / "cache" / "benchmarks" / "sb" / "questions" / "sb1_suite_c_dq_frozen.jsonl"
)
Q_GRID = (1, 10, 50, 100, 500, 1000)

#: D2 终裁（2026-12-06 双轨）：collection 定界测集成耦合、paths 定界测免索引架构。
QUERY_PHASES: dict[str, dict[str, Any]] = {
    "query-stale": {
        "groups": ["Hybrid-Prod", "Sirchmunk-FAST"],
        "labels": {"Hybrid-Prod": "Hybrid-Stale", "Sirchmunk-FAST": "FAST@collection"},
        "sirchmunk_paths": False,
    },
    "query-fresh-hybrid": {
        "groups": ["Hybrid-Prod"],
        "labels": {"Hybrid-Prod": "Hybrid-Reindexed"},
        "sirchmunk_paths": False,
    },
    "query-fresh-agentic": {
        "groups": ["Sirchmunk-FAST", "Sirchmunk-DEEP"],
        "labels": {"Sirchmunk-FAST": "FAST@paths", "Sirchmunk-DEEP": "DEEP@paths"},
        "sirchmunk_paths": True,
    },
}


# ---------------------------------------------------------------------------
# TCO 纯函数（§3.3；离线单测锁口径）
# ---------------------------------------------------------------------------


def _validate_tco_inputs(
    b_h: float, u_h: float, q_h: float, q_s: float, n_u: int
) -> None:
    """零 / 负输入拒绝：单查询成本必须为正，建库 / 更新 / 次数非负。"""
    for name, value in (("b_h", b_h), ("u_h", u_h)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError(f"{name} must be a non-negative number, got {value!r}")
    for name, value in (("q_h", q_h), ("q_s", q_s)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise ValueError(f"{name} must be a positive number (per-query cost), got {value!r}")
    if isinstance(n_u, bool) or not isinstance(n_u, int) or n_u < 0:
        raise ValueError(f"n_u must be a non-negative integer, got {n_u!r}")


def break_even_q(
    b_h: float, u_h: float, q_h: float, q_s: float, n_u: int = 0
) -> float | None:
    """$Q^* = (B_H + n_u U_H) / (q_S - q_H)$；$q_S \\le q_H$ 时不存在（返回 None）。"""
    _validate_tco_inputs(b_h, u_h, q_h, q_s, n_u)
    denominator = q_s - q_h
    if denominator <= 0:
        return None
    return (b_h + n_u * u_h) / denominator


def tco_curve(
    b_h: float,
    u_h: float,
    q_h: float,
    q_s: float,
    n_u: int = 0,
    q_grid: Sequence[int] = Q_GRID,
) -> list[dict[str, float]]:
    """累计成本曲线（线性外推，勘误 #5）：只有单价是实测值。"""
    _validate_tco_inputs(b_h, u_h, q_h, q_s, n_u)
    fixed = b_h + n_u * u_h
    return [
        {"q": float(q), "hybrid": fixed + q * q_h, "sirchmunk": q * q_s} for q in q_grid
    ]


# ---------------------------------------------------------------------------
# prepare（离线）
# ---------------------------------------------------------------------------


def prepare_store(source: Path, target: Path) -> dict[str, Any]:
    """按 manifest 只复制语料文件（含 d1_delta/，D1 应用方式 = D1-a），逐文件验 SHA256。

    R6：新根下断言无 ``data/``（SB4 store 的索引库绝不随拷贝进入）。
    """
    manifest_path = source / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"source manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest["files"]
    if target.exists():
        raise FileExistsError(f"target store already exists: {target}")

    copied = 0
    total_bytes = 0
    for entry in entries:
        rel = str(entry["path"])
        src = source / rel
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        digest = hashlib.sha256(dst.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            raise ValueError(f"SHA256 mismatch after copy: {rel}")
        copied += 1
        total_bytes += int(entry["bytes"])

    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if (target / "data").exists():  # R6：防御性断言（上面只复制 manifest 文件）
        raise AssertionError("prepare must never create a data/ subtree in the target store")
    return {"source": str(source), "target": str(target), "files": copied, "bytes": total_bytes}


# ---------------------------------------------------------------------------
# 共享工具
# ---------------------------------------------------------------------------


def _store_dir(store_id: str, stores_root: Path | None = None) -> Path:
    return (stores_root or (CACHE_ROOT / "stores")) / store_id


def _runs_dir(store_id: str) -> Path:
    return CACHE_ROOT / "runs" / store_id


def _require_live() -> bool:
    if os.environ.get("RAG_BENCHMARK_LIVE") == "1":
        return True
    print(
        "refusing to run: set RAG_BENCHMARK_LIVE=1 for a live phase "
        "(ingestion / query hit real endpoints); offline phases: prepare / tco",
        file=sys.stderr,
    )
    return False


def _anchor_store(store: Path) -> None:
    """隔离锚点（§3.5，与 benchmark_ingest_sb_corpus 同机制）：项目根 = 快照 store。"""
    os.environ["RAG_PROJECT_ROOT"] = str(store)
    os.chdir(store)


def _update_timings(store_id: str, **values: float) -> dict[str, float]:
    """把 B_H / U_H 计时并进 runs/<store-id>/timings.json（幂等覆盖各自键）。"""
    path = _runs_dir(store_id) / "timings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    timings: dict[str, Any] = {}
    if path.exists():
        timings = json.loads(path.read_text(encoding="utf-8"))
    timings.update({k: v for k, v in values.items() if v is not None})
    path.write_text(json.dumps(timings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return timings


def _timings(store_id: str) -> dict[str, Any]:
    path = _runs_dir(store_id) / "timings.json"
    if not path.exists():
        raise FileNotFoundError(
            f"timings missing: {path} (run build-d0 / ingest-d1 first, or pass --b-h-s/--u-h-s)"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _ingest_argv(args: argparse.Namespace, subset: str, store: Path) -> list[str]:
    argv = [
        "--snapshot-id", args.store_id,
        "--store-root", str(store),
        "--collection", args.collection,
        "--subset", subset,
    ]
    if args.sidecar_url:
        argv += ["--sidecar-url", args.sidecar_url]
    if args.force:
        argv += ["--force"]
    return argv


def _cmd_ingest(args: argparse.Namespace, subset: str) -> int:
    store = _store_dir(args.store_id, args.stores_root)
    if not (store / "manifest.json").exists():
        print(f"store not prepared: {store} (run prepare first)", file=sys.stderr)
        return 2
    argv = _ingest_argv(args, subset, store)
    if not _require_live():
        print(f"[dry-run] benchmark_ingest_sb_corpus.main({' '.join(argv)})", file=sys.stderr)
        return 0
    import benchmark_ingest_sb_corpus as ingest

    rc = ingest.main(argv)
    if rc != 0:
        return rc
    report = json.loads((store / "sb2_ingest_report.json").read_text(encoding="utf-8"))
    elapsed = report.get("elapsed_s")
    timings = _update_timings(
        args.store_id, **({"b_h_s": elapsed} if subset == "d0" else {"u_h_s": elapsed})
    )
    print(f"timings: {json.dumps(timings, ensure_ascii=False)}")
    return 0


# ---------------------------------------------------------------------------
# 查询阶段（runner 复用）
# ---------------------------------------------------------------------------


def _query_argv(
    args: argparse.Namespace, store: Path, phase: str
) -> list[str]:
    spec = QUERY_PHASES[phase]
    argv = [
        "--questions", str(args.questions),
        "--collection", args.collection,
        "--groups", ",".join(spec["groups"]),
        "--group-labels", ",".join(f"{k}={v}" for k, v in spec["labels"].items()),
        "--run-id", f"{args.store_id}-{phase}",
        "--output-dir", str(CACHE_ROOT),
        "--resume",
        "--runs", str(args.runs),
    ]
    if spec["sirchmunk_paths"]:
        argv += ["--sirchmunk-paths", str(store)]
    return argv


def _cmd_query(args: argparse.Namespace, phases: Sequence[str]) -> int:
    store = _store_dir(args.store_id, args.stores_root)
    if not (store / "config" / "settings.yaml").exists():
        print(f"store not ingested: {store} (run build-d0 first)", file=sys.stderr)
        return 2
    if not args.questions.exists():
        print(f"questions missing: {args.questions}", file=sys.stderr)
        return 2
    for phase in phases:
        argv = _query_argv(args, store, phase)
        if not _require_live():
            print(f"[dry-run] benchmark_sirchmunk_vs_hybrid.main({' '.join(argv)})", file=sys.stderr)
            continue
        import benchmark_sirchmunk_vs_hybrid as runner

        _anchor_store(store)
        rc = runner.main(argv)
        if rc != 0:
            return rc
    return 0


# ---------------------------------------------------------------------------
# tco（离线）
# ---------------------------------------------------------------------------


def _tco_dimension(
    name: str,
    b_h: float,
    u_h: float,
    q_h: float,
    q_s: float,
    n_u: int,
) -> dict[str, Any]:
    q_star = break_even_q(b_h, u_h, q_h, q_s, n_u)
    q_star_n1 = break_even_q(b_h, u_h, q_h, q_s, 1)
    return {
        "dimension": name,
        "inputs": {"b_h": b_h, "u_h": u_h, "q_h": q_h, "q_s": q_s, "n_u": n_u},
        "curve": tco_curve(b_h, u_h, q_h, q_s, n_u),
        "q_star": q_star,
        "q_star_n_u_1": q_star_n1,
        "q_star_note": None if q_star is not None else "不存在（q_S <= q_H，Hybrid 在该维度从不摊平）",
    }


def _cmd_tco(args: argparse.Namespace) -> int:
    timings: dict[str, Any] = {}
    if args.b_h_s is None or args.u_h_s is None:
        measured = _timings(args.store_id)
        timings.update(measured)
    b_h_s = args.b_h_s if args.b_h_s is not None else timings.get("b_h_s")
    u_h_s = args.u_h_s if args.u_h_s is not None else timings.get("u_h_s")
    if b_h_s is None or u_h_s is None:
        print("B_H / U_H missing: run build-d0 / ingest-d1 or pass --b-h-s / --u-h-s", file=sys.stderr)
        return 2
    # 时间维度统一为 ms（单价与 B_H / U_H 同量纲）；token 维度建库 / 更新为
    # embedding 下界（可选，默认 0）。
    result = {
        "store_id": args.store_id,
        "n_updates": args.n_updates,
        "time_ms": _tco_dimension(
            "time_ms", float(b_h_s) * 1000.0, float(u_h_s) * 1000.0,
            args.q_h_time_ms, args.q_s_time_ms, args.n_updates,
        ),
        "tokens": _tco_dimension(
            "tokens", args.b_h_tokens, args.u_h_tokens,
            args.q_h_tokens, args.q_s_tokens, args.n_updates,
        ),
        "note": "线性外推（勘误 #5）：仅单价为实测；Sirchmunk 的 sidecar 启动与 .cache 预热不计入（复用关闭）",
    }
    out_dir = (args.runs_root / args.store_id) if args.runs_root else _runs_dir(args.store_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "tco.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    q_star_time = result["time_ms"]["q_star"]
    q_star_tokens = result["tokens"]["q_star"]
    print(
        f"tco written: {out_path} "
        f"(Q* time: {q_star_time if q_star_time is not None else '不存在'}, "
        f"Q* tokens: {q_star_tokens if q_star_tokens is not None else '不存在'})"
    )
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _add_common_store_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--store-id", required=True, help="SBF store id, e.g. sbf-c-20261206")
    parser.add_argument(
        "--stores-root", type=Path, default=None,
        help="store 根覆盖（默认 cache/benchmarks/sbf/stores/；测试用）",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SBF Suite C: freshness & TCO orchestration.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prepare = sub.add_parser("prepare", help="copy snapshot corpus into a new SBF store (offline)")
    _add_common_store_args(p_prepare)
    p_prepare.add_argument("--source-id", default=DEFAULT_SOURCE_ID)
    p_prepare.add_argument(
        "--source-store", type=Path, default=None,
        help="源快照 store 路径覆盖（默认 cache/benchmarks/sb/stores/<source-id>；测试用）",
    )

    for name, help_text in (
        ("build-d0", "full D0 ingestion (subset d0) → B_H"),
        ("ingest-d1", "incremental d1_delta ingestion (subset delta) → U_H"),
    ):
        p = sub.add_parser(name, help=help_text)
        _add_common_store_args(p)
        p.add_argument("--collection", default=None, help="default: sb_<store-id>")
        p.add_argument("--sidecar-url", default=None, help="dedicated benchmark sidecar base URL")
        p.add_argument("--force", action="store_true", help="re-ingest even if unchanged")

    for name, phases in (
        ("query-stale", ("query-stale",)),
        ("query-fresh", ("query-fresh-hybrid", "query-fresh-agentic")),
    ):
        p = sub.add_parser(name, help="ΔQ runner pass (see QUERY_PHASES)")
        _add_common_store_args(p)
        p.add_argument("--collection", default=None, help="default: sb_<store-id>")
        p.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
        p.add_argument("--runs", type=int, default=3)

    p_tco = sub.add_parser("tco", help="linear TCO curves + break-even Q* (offline)")
    _add_common_store_args(p_tco)
    p_tco.add_argument("--q-h-time-ms", type=float, required=True)
    p_tco.add_argument("--q-s-time-ms", type=float, required=True)
    p_tco.add_argument("--q-h-tokens", type=float, required=True)
    p_tco.add_argument("--q-s-tokens", type=float, required=True)
    p_tco.add_argument("--b-h-s", type=float, default=None, help="default: timings.json b_h_s")
    p_tco.add_argument("--u-h-s", type=float, default=None, help="default: timings.json u_h_s")
    p_tco.add_argument("--b-h-tokens", type=float, default=0.0, help="embedding build cost lower bound")
    p_tco.add_argument("--u-h-tokens", type=float, default=0.0)
    p_tco.add_argument("--n-updates", type=int, default=0)
    p_tco.add_argument(
        "--runs-root", type=Path, default=None,
        help="timings / 输出根覆盖（默认 cache/benchmarks/sbf/runs/<store-id>/；测试用）",
    )

    args = parser.parse_args(argv)
    if args.command in ("build-d0", "ingest-d1", "query-stale", "query-fresh") and not args.collection:
        args.collection = f"sb_{args.store_id}"

    if args.command == "prepare":
        source = args.source_store or (
            REPO_ROOT / "cache" / "benchmarks" / "sb" / "stores" / args.source_id
        )
        target = _store_dir(args.store_id, args.stores_root)
        try:
            result = prepare_store(source, target)
        except (FileExistsError, FileNotFoundError, ValueError) as exc:
            print(f"prepare failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "build-d0":
        return _cmd_ingest(args, "d0")
    if args.command == "ingest-d1":
        return _cmd_ingest(args, "delta")
    if args.command == "query-stale":
        return _cmd_query(args, ("query-stale",))
    if args.command == "query-fresh":
        return _cmd_query(args, ("query-fresh-hybrid", "query-fresh-agentic"))
    if args.command == "tco":
        return _cmd_tco(args)
    parser.error(f"unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
