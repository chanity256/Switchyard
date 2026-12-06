#!/usr/bin/env python3
"""SB0 canary probe (SIRCHMUNK_HYBRID_BENCHMARK_SPEC §3.3 item 4 / §5 SB0).

Places a unique-marker file in the isolated snapshot store, then verifies
through the Chat-shared ``AgenticSearchTool`` that Sirchmunk FAST and DEEP
both hit it. Answers empirically whether the sidecar's rg / rga traversal
skips gitignored directories (``cache/`` under the repo root, §1.3 #8);
on a miss the snapshot must be moved outside the repo and retested.

Isolation invariants asserted by this probe:
- ``RAG_PROJECT_ROOT`` is anchored to this worktree, so no production
  ``data/db/`` is on the probe's write path (§3.3 mechanism ①);
- after the run the worktree still has no ``data/`` tree;
- the snapshot whitelist is overridden in-process (erratum #8 fix path).

This is a gated live probe: it talks to the real sidecar and spends real
tokens. Run it explicitly, never from ``pytest tests``.

Usage:
    python scripts/benchmark_canary_probe.py [--store DIR] [--modes FAST,DEEP] [--timeout S]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(_SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

MARKER_ID = "SB0-CANARY-20261205-K7QXZ2"
MARKER_FACTS = (
    "金丝雀档案：代号 K7QXZ2 的探针鸟于 2026-12-05 放飞，"
    "飞行编号 42，目的地是雷克雅未克，携带的信物是一枚黄铜罗盘。"
)
DEFAULT_QUERY = (
    f"仓库快照中哪个文件包含标记串 {MARKER_ID}？"
    "请给出该标记对应的飞行编号与目的地。"
)
DEFAULT_STORE = REPO_ROOT / "cache" / "benchmarks" / "sb" / "stores" / "sb0-canary"


def ensure_marker_file(store: Path) -> Path:
    """快照里放唯一标记文件（已存在则不动，幂等）。"""
    marker = store / "canary_note.md"
    if not marker.exists():
        store.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            f"# SB0 canary note\n\nThis file exists only for the SB0 canary probe.\n\n{MARKER_FACTS}\n",
            encoding="utf-8",
        )
    return marker


def _source_paths(result: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    for key in ("sources_a1", "sources_a2"):
        for src in result.get(key) or []:
            paths.append(src if isinstance(src, str) else str(src.get("source_path") or src.get("source") or ""))
    return paths


def run_mode(tool: Any, mode: str, query: str) -> dict[str, Any]:
    """单模式探针：命中判定 = 标记文件出现在来源 / 证据，或答案含标记。"""
    from observability.dashboard.services.chat_retrievers import DeepDisabledError

    started = time.perf_counter()
    try:
        result = _import_bench().run_sirchmunk(tool, query, mode=mode, collection="")
    except DeepDisabledError as exc:
        return {"mode": mode, "hit": False, "skipped": True, "reason": str(exc)}
    elapsed_s = time.perf_counter() - started
    paths = _source_paths(result)
    evidence = " ".join(result.get("evidence_texts") or [])
    answer = str(result.get("answer") or "")
    hit = (
        any("canary_note.md" in p for p in paths)
        or MARKER_ID in evidence
        or MARKER_ID in answer
    )
    return {
        "mode": mode,
        "hit": hit,
        "skipped": False,
        "elapsed_s": round(elapsed_s, 1),
        "sources_a1": result.get("sources_a1"),
        "sources_a2": result.get("sources_a2"),
        "llm_call_count": result.get("llm_call_count"),
        "total_llm_tokens": result.get("total_llm_tokens"),
        "answer_head": answer[:200],
    }


def _import_bench() -> Any:
    import benchmark_sirchmunk_vs_hybrid as bench

    return bench


def _tree_fingerprint(root: Path) -> str | None:
    """目录指纹（相对路径 + 大小聚合哈希）；不存在返回 None。"""
    if not root.exists():
        return None
    import hashlib

    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(str(path.stat().st_size).encode())
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SB0 canary probe (live sidecar, gated).")
    parser.add_argument("--store", default=str(DEFAULT_STORE), help="isolated snapshot store dir")
    parser.add_argument("--modes", default="FAST,DEEP", help="comma-separated subset of FAST,DEEP")
    parser.add_argument("--timeout", type=float, default=None, help="override sidecar timeout_s")
    parser.add_argument("--base-url", default=None, help="override sidecar base_url (isolated instance)")
    args = parser.parse_args(argv)

    # 隔离锚点：先于任何 settings 读取固定到本工作树（§3.3 机制①）。
    os.environ["RAG_PROJECT_ROOT"] = str(REPO_ROOT)
    if not (REPO_ROOT / "config" / "settings.yaml").exists():
        print(f"config not found under project root: {REPO_ROOT}", file=sys.stderr)
        return 2

    from core.settings import load_settings
    from mcp_server.tools.agentic_search import AgenticSearchTool

    store = Path(args.store).expanduser().resolve()
    marker = ensure_marker_file(store)
    settings = load_settings()
    # 进程内覆盖白名单到快照目录（erratum #8 修复路径）；PathGuard 要求根存在。
    settings.agentic_search.allowed_roots = [str(store)]
    if args.base_url:
        settings.agentic_search.base_url = args.base_url
    if args.timeout is not None:
        settings.agentic_search.timeout_s = args.timeout
    tool = AgenticSearchTool(settings=settings)

    modes = [m.strip().upper() for m in args.modes.split(",") if m.strip()]
    # 隔离判据：运行前后本工作树 data/db 指纹不变（客户端侧零写入；
    # sidecar 侧隔离由独立实例 + SIRCHMUNK_WORK_PATH 保证，见 §3.3）。
    data_before = _tree_fingerprint(REPO_ROOT / "data" / "db")
    report: dict[str, Any] = {
        "probe": "SB0 canary",
        "marker_id": MARKER_ID,
        "marker_file": str(marker),
        "store": str(store),
        "modes": [run_mode(tool, m, DEFAULT_QUERY) for m in modes],
    }
    report["data_db_fingerprint_unchanged"] = (
        _tree_fingerprint(REPO_ROOT / "data" / "db") == data_before
    )
    report["ok"] = all(m["hit"] for m in report["modes"]) and report[
        "data_db_fingerprint_unchanged"
    ]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
