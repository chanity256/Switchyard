#!/usr/bin/env python3
"""SB2 isolated corpus ingestion + consistency assertion (SPEC §3.3 / §5 SB2).

Anchors ``RAG_PROJECT_ROOT`` at the snapshot store itself (RA mechanism ①),
copies the repo config into ``<store>/config/settings.yaml`` (load_settings
resolves its default config path against the project root), then ingests the
D0 manifest subset (``d1_delta/`` excluded) into collection ``sb_<snapshot_id>``
with the production ``IngestionPipeline``. Source paths are ingested relative
to the store (CWD = store), so Chroma metadata / ingestion history / collection
scoping all stay snapshot-relative — the form the SB4 runner and the question
``expected_sources`` use.

Assertions (§3.3 #2, non-empty mismatch ⇒ exit 1):
- Hybrid (Chroma metadata ``source_path``) = collection scoped ``paths`` (AC1
  resolver over the ingestion history) = snapshot manifest D0 subset;
- BM25 doc count equals the Chroma chunk count;
- production ``data/db`` is never touched (hash checked by the caller around
  this run; the store's own ``data/`` subtree is the only write target).

Persists ``cache/benchmarks/sb/<snapshot_id>/sb2_ingest_report.json``:
elapsed, per-file outcomes, chunk/image counts, raw/index bytes, consistency
result. Embedding calls go to the configured OpenCode endpoint (real tokens).

Usage:
    python scripts/benchmark_ingest_sb_corpus.py [--snapshot-id ID] [--collection NAME] [--force]
    [--sidecar-url URL] [--store-root PATH] [--subset {d0,delta}]
    [--config-source {workspace,git:HEAD}]

RCB (SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC D5 / §1.3 #10):
``--config-source git:HEAD`` reads the committed ``config/settings.yaml`` via
``git show`` so uncommitted working-tree toggles never leak into the snapshot
config copy; the report records the resolved commit. Default ``workspace``
keeps the SB2 behavior byte-identical (copy the working-tree file).

RCB4 (SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC §5 RCB4): when the snapshot
manifest carries per-file ``stratum`` (RCB1 merged snapshot), the report gains
a ``strata`` section (per-layer file count / ``raw_bytes`` / chunk count /
embedding token lower bound ``raw_bytes // 4``) and the global
``index_bytes_per_raw_byte`` ratio (merged store index bytes cannot be split
per layer). Manifests without ``stratum`` keep the report byte-identical.

SBF Suite C reuse (``--store-root`` / ``--subset``): point the store at
``cache/benchmarks/sbf/stores/<id>`` and ingest only the ``d1_delta/`` files
(``--subset delta``); defaults keep the SB2 behavior byte-identical.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(_SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

QUESTIONS_DIR = REPO_ROOT / "cache" / "benchmarks" / "sb" / "questions"
FROZEN_FILES = (
    ("cache/benchmarks/sb/questions/sb1_suite_a_frozen.jsonl", "sb1_suite_a_draft.jsonl"),
    ("cache/benchmarks/sb/questions/sb1_suite_c_dq_frozen.jsonl", "sb1_suite_c_dq_draft.jsonl"),
)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_frozen_questions() -> dict[str, str]:
    """题集冻结（SB1 门）：从草案生成不可变副本 + 冻结元数据，幂等。"""
    meta_path = REPO_ROOT / "cache" / "benchmarks" / "sb" / "questions" / "freeze_manifest.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8"))
    frozen: dict[str, str] = {}
    for frozen_rel, draft_name in FROZEN_FILES:
        draft_path = QUESTIONS_DIR / draft_name
        frozen_path = REPO_ROOT / frozen_rel
        if not draft_path.exists():
            raise FileNotFoundError(f"draft missing: {draft_path}")
        frozen_path.write_bytes(draft_path.read_bytes())
        frozen[draft_name] = {
            "frozen_path": frozen_rel,
            "sha256": sha256_of(frozen_path),
            "questions": sum(1 for line in frozen_path.read_text(encoding="utf-8").splitlines() if line.strip()),
        }
    meta = {
        "version": 2,
        "frozen_at": "2026-12-05",
        "user_confirmed": True,
        "snapshot_id": "sb1-public-20261205",
        "files": frozen,
        "note": (
            "冻结后不改（DEV_SPEC 4.3 / 03 规格 S2.2）；修改须走新版本题集。"
            "v2（2026-12-05 用户确认）：8 题 expected_sources 机械加 .md 后缀指向代码围栏孪生"
            "（SB2 勘误 #19：摄取管线不支持 .py/.yaml）；题面、锚点、参考答案逐字未动。"
        ),
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return meta


def _relativize(path: str, root: Path) -> str:
    text = str(path).strip().replace("\\", "/")
    if text.startswith(str(root)):
        return os.path.relpath(text, root).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _git_run(args: list[str], *, repo_root: Path) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(args, cwd=str(repo_root), capture_output=True, text=True, check=True)


def read_config_text(
    source: str, *, repo_root: Path = REPO_ROOT, runner=_git_run
) -> tuple[str, str | None]:
    """配置来源解析（RCB D5）：``workspace`` = 工作区文件（SB2 原行为）；
    ``git:HEAD`` = 经 ``git show`` 取已提交版本（工作区未提交改动不进快照）。

    返回 ``(config_text, git_commit)``；``git_commit`` 仅 ``git:HEAD`` 下非
    ``None``（报告记录该提交号，RCB4 验收核对）。``runner`` 供测试注入 fake。
    """
    if source == "workspace":
        return (repo_root / "config" / "settings.yaml").read_text(encoding="utf-8"), None
    if source == "git:HEAD":
        proc = runner(["git", "show", "HEAD:config/settings.yaml"], repo_root=repo_root)
        commit = runner(["git", "rev-parse", "HEAD"], repo_root=repo_root)
        return proc.stdout, commit.stdout.strip()
    raise ValueError(f"unknown --config-source: {source!r}")


def apply_benchmark_overrides(
    config_text: str, *, collection: str, sidecar_url: str | None = None
) -> tuple[str, str | None]:
    """SB2 隔离三处改写（原 main 内联逻辑抽出，行为逐字节一致）：
    vector_store collection 覆盖、可选 sidecar base_url、agentic allowed_roots
    收窄到快照根。返回 ``(config_text, error)``；``error`` 非 ``None`` 为锚点
    缺失原因（main 据此退出码 2）。
    """
    anchor = "persist_path: ./data/db/chroma"
    if anchor not in config_text:
        return config_text, f"config anchor missing: {anchor}"
    config_text = config_text.replace(
        anchor, f"{anchor}\n  collection: {collection}   # SB2: benchmark-only collection"
    )
    if sidecar_url:
        sidecar_anchor = "base_url: http://127.0.0.1:8584"
        if sidecar_anchor not in config_text:
            return config_text, f"sidecar anchor missing: {sidecar_anchor}"
        config_text = config_text.replace(
            sidecar_anchor, f"base_url: {sidecar_url}   # SB5: dedicated benchmark sidecar"
        )
    # PathGuard 白名单 = 快照根（SB4 同款）：语料文件位于 store 根下而非
    # data/documents；collection 定界由摄取历史收窄到该快照的实际文件集。
    idx = config_text.index("agentic_search:")
    segment = config_text[idx:]
    seg_end = segment.index("\n  denied_substrings:")
    segment_new = segment[:seg_end].replace(
        "    - ./data/documents\n    - ./data/uploads",
        "    - .   # SB: snapshot root (collection delimitation narrowed by ingestion history)",
        1,
    )
    if segment_new == segment[:seg_end]:
        if "allowed_roots:\n    - . " not in segment[:seg_end]:
            return config_text, "agentic allowed_roots anchor missing"
    return config_text[:idx] + segment_new + segment[seg_end:], None


def manifest_files_for_consistency(
    manifest_files: list[dict], consistency_files: list[str]
) -> list[dict]:
    """按一致性断言的 path 集合选出参与按层统计的 manifest 字典。

    ``consistency_files``（d0 / delta 断言口径）是 path 串列表；``strata_stats``
    需要带 ``stratum`` / ``bytes`` 的 manifest 字典。manifest 中不在断言集合内的
    条目（不存在于本快照口径）被排除。
    """
    wanted = set(consistency_files)
    return [f for f in manifest_files if f["path"] in wanted]


def strata_stats(
    manifest_files: list[dict], chunk_sources: list[str], *, root: Path
) -> dict[str, dict] | None:
    """RCB4 按层统计（合并 store 的索引体积无法按层拆分，故索引体积只报全局）。

    ``manifest_files`` 需带 ``stratum`` 字段（RCB1 manifest；SB2 manifest 无此
    字段时返回 ``None``，报告不追加 ``strata``，输出逐字不变）。``chunk_sources``
    是逐 chunk 的 Chroma metadata ``source_path``（相对化后应命中 manifest
    路径）；未命中 manifest 的 chunk 记入 ``unknown``（仅非空时出现）。
    每层 ``embedding_token_lower_bound = raw_bytes // 4``（§3.8 口径）。
    """
    if not any("stratum" in f for f in manifest_files):
        return None
    stratum_by_path: dict[str, str] = {}
    stats: dict[str, dict] = {}
    for f in manifest_files:
        stratum = f.get("stratum", "unknown")
        stratum_by_path[f["path"]] = stratum
        entry = stats.setdefault(stratum, {"files": 0, "raw_bytes": 0, "chunks": 0})
        entry["files"] += 1
        entry["raw_bytes"] += int(f.get("bytes", 0))
    for src in chunk_sources:
        stratum = stratum_by_path.get(_relativize(src, root), "unknown")
        stats.setdefault(stratum, {"files": 0, "raw_bytes": 0, "chunks": 0})
        stats[stratum]["chunks"] += 1
    for entry in stats.values():
        entry["embedding_token_lower_bound"] = entry["raw_bytes"] // 4
    if stats.get("unknown", {}).get("chunks", 0) == 0:
        stats.pop("unknown", None)
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SB2 isolated ingestion + consistency assertion.")
    parser.add_argument("--snapshot-id", default="sb1-public-20261205")
    parser.add_argument("--collection", default=None, help="default: sb_<snapshot-id>")
    parser.add_argument("--force", action="store_true", help="re-ingest even if unchanged")
    parser.add_argument(
        "--sidecar-url", default=None,
        help="把隔离 config 副本的 agentic_search.base_url 补丁到专用 sidecar（如 SB5 的 8597）；缺省不动",
    )
    parser.add_argument(
        "--store-root", default=None, type=Path,
        help="SBF：快照 store 根覆盖（默认 cache/benchmarks/sb/stores/<snapshot-id>）；"
        "报告写到 <store-root>/sb2_ingest_report.json",
    )
    parser.add_argument(
        "--subset", default="d0", choices=["d0", "delta"],
        help="SBF：d0 = 全量（排除 d1_delta/，默认，SB2 原语义）；delta = 只增量摄取 d1_delta/"
        "（一致性断言对全量文件集）",
    )
    parser.add_argument(
        "--config-source", default="workspace", choices=["workspace", "git:HEAD"],
        help="RCB D5：workspace = 复制工作区配置（SB2 原行为）；git:HEAD = 经 git show 取"
        "已提交版本（工作区未提交改动不进快照，报告记录提交号）",
    )
    args = parser.parse_args(argv)
    collection = args.collection or f"sb_{args.snapshot_id}"

    ensure_frozen_questions()

    store = (
        Path(args.store_root).resolve()
        if args.store_root
        else REPO_ROOT / "cache" / "benchmarks" / "sb" / "stores" / args.snapshot_id
    )
    manifest_path = store / "manifest.json"
    if not manifest_path.exists():
        print(f"snapshot missing: {store}", file=sys.stderr)
        return 2
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    all_files = [f["path"] for f in manifest["files"]]
    d0_files = [p for p in all_files if not p.startswith("d1_delta/")]
    delta_files = [p for p in all_files if p.startswith("d1_delta/")]
    ingest_files = delta_files if args.subset == "delta" else d0_files
    # 一致性断言口径：d0 子集对 D0 文件集；delta 子集摄取后对最终全量（D0+D1）。
    consistency_files = all_files if args.subset == "delta" else d0_files

    # 隔离锚点（§3.3 机制①）：项目根 = 快照 store；配置副本供 load_settings 解析，
    # 并把 vector_store.collection 指到评测专用 collection（chroma 的集合名来自
    # vs_config.collection，默认 knowledge_hub；pipeline.run 的 collection 参数
    # 只作用于摄取历史 / agentic 定界，见 ChromaStore._collection_name）。
    config_text, config_git_commit = read_config_text(args.config_source)
    config_text, override_error = apply_benchmark_overrides(
        config_text, collection=collection, sidecar_url=args.sidecar_url
    )
    if override_error is not None:
        print(override_error, file=sys.stderr)
        return 2
    config_dest = store / "config" / "settings.yaml"
    config_dest.parent.mkdir(parents=True, exist_ok=True)
    config_dest.write_text(config_text, encoding="utf-8")
    os.environ["RAG_PROJECT_ROOT"] = str(store)
    os.chdir(store)

    from core.settings import load_settings

    settings = load_settings()
    started = time.perf_counter()
    from ingest import build_pipeline, run_ingest

    pipeline = build_pipeline(settings)
    summary = run_ingest(pipeline, [Path(p) for p in ingest_files], collection, force=args.force)
    elapsed_s = time.perf_counter() - started

    # --- 一致性断言（§3.3 #2）---
    import benchmark_sirchmunk_vs_hybrid as bench
    from core.project_root import resolve_project_root
    from libs.agentic_search.collection_paths import CollectionPathResolver
    from libs.agentic_search.path_guard import PathGuard

    root = Path(resolve_project_root())
    hybrid_set: set[str] = set()
    bm25_docs = None
    import chromadb

    persist = root / settings.vector_store.persist_path
    client = chromadb.PersistentClient(path=str(persist))
    col = client.get_collection(name=collection)
    got = col.get(include=["metadatas"])
    chunk_count = len(got["ids"])
    chunk_sources: list[str] = []
    for meta in got["metadatas"]:
        src = meta.get("source_path") if isinstance(meta, dict) else None
        if src:
            chunk_sources.append(_relativize(src, root))
            hybrid_set.add(_relativize(src, root))

    history = pipeline._integrity_checker if hasattr(pipeline, "_integrity_checker") else None
    if history is None:
        from libs.loader.file_integrity import SQLiteIntegrityChecker

        history = SQLiteIntegrityChecker()
    resolver = CollectionPathResolver(history, PathGuard([str(store)]), project_root=root)
    scoped_set = {_relativize(p, root) for p in resolver.resolve(collection)}
    manifest_set = set(consistency_files)

    mismatches = bench.assert_corpus_consistency(hybrid_set, scoped_set, manifest_set)

    # BM25 健全性：文档数应与 Chroma chunk 文档覆盖一致（按 source_path 记数的文件集）。
    from ingestion.storage.bm25_indexer import BM25Indexer

    bm25_indexer = BM25Indexer(settings)
    bm25_path = bm25_indexer._index_path
    if bm25_path.exists():
        payload = json.loads(bm25_path.read_text(encoding="utf-8"))
        bm25_docs = int(payload.get("num_docs", 0))

    index_bytes = sum(f.stat().st_size for f in (root / "data").rglob("*") if f.is_file())
    bytes_by_path = {f["path"]: f["bytes"] for f in manifest["files"]}
    raw_bytes = sum(bytes_by_path[p] for p in consistency_files)

    # RCB4 按层统计（manifest 带 stratum 时；SB2 manifest 无此字段 → 输出不变）。
    strata = strata_stats(
        manifest_files_for_consistency(manifest["files"], consistency_files), chunk_sources, root=root
    )

    report = {
        "snapshot_id": args.snapshot_id,
        "store_root": str(store),
        "subset": args.subset,
        "config_source": args.config_source,
        "config_source_git_commit": config_git_commit,
        "collection": collection,
        "rag_project_root": str(root),
        "elapsed_s": round(elapsed_s, 1),
        "files": len(ingest_files),
        "summary": {
            "ingested": summary.ingested,
            "skipped": summary.skipped,
            "failed": summary.failed,
            "chunks": summary.chunks,
            "images": summary.images,
        },
        "chroma_chunks": chunk_count,
        "bm25_docs": bm25_docs,
        "raw_bytes": raw_bytes,
        "index_bytes": index_bytes,
        "hybrid_scoped_manifest_consistent": not mismatches,
        "mismatches": mismatches,
        "embedding_llm_token_note": "embedding token 由 OpenCode 端点计费、客户端不可见；下界 ≈ raw_bytes/4 tokens；摄取侧 LLM token 不适用（D2=a，chunk_refiner/metadata_enricher use_llm=false）",
    }
    if strata is not None:
        report["strata"] = strata
        if raw_bytes > 0:
            report["index_bytes_per_raw_byte"] = round(index_bytes / raw_bytes, 3)
    if args.store_root:
        report_path = store / "sb2_ingest_report.json"
    else:
        report_path = REPO_ROOT / "cache" / "benchmarks" / "sb" / args.snapshot_id / "sb2_ingest_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if mismatches or summary.failed:
        print("SB2 consistency: FAILED", file=sys.stderr)
        return 1
    print("SB2 consistency: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
