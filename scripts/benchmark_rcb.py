#!/usr/bin/env python3
"""RCB real-corpus benchmark offline facility (SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC §3.1).

Offline subcommands over read-only local sources (never network, never model):

- ``hotpot-extend``  keep the frozen 25 HotpotQA questions (SBF ``sample_ids.json``,
                     seed 20261206) and explicitly extend with 13 bridge / 12
                     comparison from the remaining pool (seed 20261207, D9).
                     Pooling registers the original 244 titles / filenames first
                     (§1.3 #14), then appends new titles in new-question order;
                     slug collisions get ``_2`` / ``_3`` suffixes. Writes
                     ``rcb_hotpotqa_sample_ids.json`` (both seeds + dataset
                     SHA256) and the extension paragraph files + manifest.
- ``build-corpus``   assemble the merged ``rcb1-merged`` snapshot from the §3.2
                     three-layer whitelist (repo 24 / hotpotqa 488 / tenk 4).
                     Every file is copied individually and its SHA256 checked
                     against the owning source manifest; any whitelist-external,
                     missing or hash-mismatched file fails the build (non-zero
                     exit). The question set never lives inside the snapshot
                     root (SB frozen spec §3.3 #6).

All zero-network, zero real models; tests run on built-in small fixtures.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(_SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import benchmark_sbf_hotpotqa as hq  # noqa: E402  (reuses slugify / unique_slugs / dataset IO)

RCB_ROOT = REPO_ROOT / "cache" / "benchmarks" / "rcb"

# §3.2 read-only sources.
SB1_STORE = REPO_ROOT / "cache" / "benchmarks" / "sb" / "stores" / "sb1-public-20261205"
SBF_HOTPOT_CORPUS = REPO_ROOT / "cache" / "benchmarks" / "sbf" / "hotpotqa" / "corpus"
SBF_SAMPLE_IDS = REPO_ROOT / "cache" / "benchmarks" / "sbf" / "hotpotqa" / "sample_ids.json"
HOTPOT_DATASET = REPO_ROOT / "cache" / "benchmarks" / "sbf" / "external" / "hotpotqa" / "hotpot_dev_distractor_v1.json"
TENK_PDFS = REPO_ROOT / "cache" / "benchmarks" / "pageindex-benchmarks" / "financial-qa" / "corpus" / "pdfs"
LB1_MANIFEST = REPO_ROOT / "cache" / "benchmarks" / "lb1" / "corpus_manifest_alite.json"

SNAPSHOT_ID = "rcb1-merged"
TENK_FILES = ("AAPL_2024_10K.pdf", "NVDA_2024_10K.pdf", "BRK_2024_10K.pdf", "WMT_2024_10K.pdf")

# §3.2 expected composition (enforced by build-corpus; parameterized in tests).
EXPECTED_COUNTS = {"repo": 24, "hotpotqa": 488, "tenk": 4}

# D9 extension sampling (explicit per-type counts; §1.3 #13).
EXTEND_SEED = 20261207
NEW_BRIDGE = 13
NEW_COMPARISON = 12

# §3.2 exclusion list: any source entry containing these path fragments is
# rejected before copying (unit-tested).
EXCLUDED_SEGMENTS = {"samples", "d1_delta", ".git"}


class CorpusBuildError(Exception):
    """Whitelist-external / missing / hash-mismatched / excluded source file."""


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(rel: str) -> PurePosixPath:
    return PurePosixPath(str(rel))


def check_excluded(rel: str) -> None:
    """Reject exclusion-list paths (§3.2 排除清单) before any copy."""
    parts = _rel(rel).parts
    if not parts:
        raise CorpusBuildError(f"empty path")
    for part in parts:
        if part in EXCLUDED_SEGMENTS:
            raise CorpusBuildError(f"excluded path fragment {part!r} in {rel!r}")
        if part.startswith(".env"):
            raise CorpusBuildError(f"excluded path fragment .env* in {rel!r}")
    if "data" in parts and "db" in parts:
        raise CorpusBuildError(f"excluded path fragment data/db in {rel!r}")


def check_relative(rel: str) -> None:
    """Reject absolute paths and traversal outside the snapshot root."""
    p = _rel(rel)
    if p.is_absolute() or ".." in p.parts:
        raise CorpusBuildError(f"path must be relative and inside the snapshot root: {rel!r}")


def _verify_and_copy(src: Path, dst: Path, rel: str, expected_sha: str, expected_bytes: int | None) -> int:
    if not src.is_file():
        raise CorpusBuildError(f"missing source file: {rel}")
    data = src.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_sha:
        raise CorpusBuildError(f"sha256 mismatch for {rel}: manifest={expected_sha} actual={digest}")
    if expected_bytes is not None and len(data) != expected_bytes:
        raise CorpusBuildError(f"byte size mismatch for {rel}: manifest={expected_bytes} actual={len(data)}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return len(data)


# ---------------------------------------------------------------------------
# hotpot-extend (D9)
# ---------------------------------------------------------------------------


def extend_hotpotqa(
    *,
    dataset_path: Path,
    frozen_ids_path: Path,
    out_ids_path: Path,
    extension_dir: Path,
    original_manifest_path: Path,
    seed: int = EXTEND_SEED,
    n_bridge: int = NEW_BRIDGE,
    n_comparison: int = NEW_COMPARISON,
) -> dict[str, Any]:
    """Keep the frozen 25 questions and extend the pool explicitly per type (D9).

    Returns the freeze manifest written to ``out_ids_path``.
    """
    frozen_payload = json.loads(frozen_ids_path.read_text(encoding="utf-8"))
    frozen_samples = frozen_payload["samples"]
    frozen_ids = [str(s["id"]) for s in frozen_samples]
    if len(set(frozen_ids)) != len(frozen_ids):
        raise CorpusBuildError("frozen sample ids contain duplicates")

    dataset_sha = hq.dataset_sha256(dataset_path)
    if str(frozen_payload.get("dataset_sha256", "")) != dataset_sha:
        raise CorpusBuildError(
            f"dataset sha256 mismatch: frozen={frozen_payload.get('dataset_sha256')} actual={dataset_sha}"
        )

    records = hq.load_dataset(dataset_path)
    by_id = {str(r.get("_id", "")): r for r in records}

    # Remaining pool, per type, sorted by _id (D9: explicit counts, not
    # stratified_sample(n) — that yields 12/13 for n=25, §1.3 #13).
    pools: dict[str, list[Mapping[str, Any]]] = {"bridge": [], "comparison": []}
    for record in records:
        qid = str(record.get("_id", ""))
        qtype = str(record.get("type", ""))
        if qid not in set(frozen_ids) and qtype in pools:
            pools[qtype].append(record)
    for pool in pools.values():
        pool.sort(key=lambda r: str(r.get("_id", "")))
    if len(pools["bridge"]) < n_bridge or len(pools["comparison"]) < n_comparison:
        raise CorpusBuildError(
            f"remaining pool too small: bridge {len(pools['bridge'])}/{n_bridge}, "
            f"comparison {len(pools['comparison'])}/{n_comparison}"
        )
    rng = random.Random(seed)
    picked = list(rng.sample(pools["bridge"], n_bridge)) + list(
        rng.sample(pools["comparison"], n_comparison)
    )
    picked_ids = [str(r.get("_id", "")) for r in picked]
    overlap = set(picked_ids) & set(frozen_ids)
    if overlap:
        raise CorpusBuildError(f"extended sample overlaps frozen ids: {sorted(overlap)}")

    # Pooling: register the original manifest titles / filenames first (§1.3 #14),
    # then append new titles in new-question order.
    original_manifest = json.loads(original_manifest_path.read_text(encoding="utf-8"))
    registered: dict[str, str] = {}  # title -> filename (original filenames are immutable)
    used_slugs: set[str] = set()
    for entry in original_manifest["files"]:
        title = str(entry["title"])
        registered[title] = str(entry["path"])
        used_slugs.add(str(entry["path"])[: -len(".md")])
    new_titles: list[str] = []
    for record in picked:
        for title in hq._context_map(record):
            if title not in registered and title not in new_titles:
                new_titles.append(title)
    title_to_file = dict(registered)
    for title in new_titles:
        base = hq.slugify(title)
        slug, counter = base, 1
        while slug in used_slugs:
            counter += 1
            slug = f"{base}_{counter}"
        used_slugs.add(slug)
        title_to_file[title] = f"{slug}.md"

    # Write only the new paragraph files; original corpus files are untouched.
    extension_dir.mkdir(parents=True, exist_ok=True)
    ext_files: list[dict[str, Any]] = []
    for record in picked:
        for title, sentences in hq._context_map(record).items():
            rel = title_to_file[title]
            if title in registered:
                continue  # reuse the original file verbatim
            dst = extension_dir / rel
            if dst.exists():
                continue
            text = f"# {title}\n\n{' '.join(s.strip() for s in sentences if s.strip())}\n"
            dst.write_text(text, encoding="utf-8")
            ext_files.append(
                {
                    "path": rel,
                    "title": title,
                    "bytes": len(text.encode("utf-8")),
                    "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                }
            )
    ext_manifest = {
        "corpus_dir": str(extension_dir),
        "files": ext_files,
        "question_count": len(picked),
    }
    (extension_dir / "manifest.json").write_text(
        json.dumps(ext_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    freeze = {
        "seed_frozen": int(frozen_payload.get("seed", 0)),
        "seed_extend": seed,
        "dataset": str(dataset_path),
        "dataset_sha256": dataset_sha,
        "frozen": [
            {"id": str(s["id"]), "type": str(s.get("type", "")), "level": str(s.get("level", ""))}
            for s in frozen_samples
        ],
        "extended": [
            {"id": str(r.get("_id", "")), "type": str(r.get("type", "")), "level": str(r.get("level", ""))}
            for r in picked
        ],
    }
    out_ids_path.parent.mkdir(parents=True, exist_ok=True)
    out_ids_path.write_text(json.dumps(freeze, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return freeze


# ---------------------------------------------------------------------------
# build-corpus (§3.2 / §3.3)
# ---------------------------------------------------------------------------


def _repo_entries(sb1_manifest_path: Path) -> list[Mapping[str, Any]]:
    manifest = json.loads(sb1_manifest_path.read_text(encoding="utf-8"))
    entries = [f for f in manifest.get("files", []) if str(f.get("path", "")).startswith("repo/")]
    if not entries:
        raise CorpusBuildError(f"no repo/ entries in {sb1_manifest_path}")
    return entries


def _tenk_entries(lb1_manifest_path: Path, tenk_files: Sequence[str]) -> list[Mapping[str, Any]]:
    manifest = json.loads(lb1_manifest_path.read_text(encoding="utf-8"))
    by_file = {str(e.get("file", "")): e for e in manifest}
    missing = [f for f in tenk_files if f not in by_file]
    if missing:
        raise CorpusBuildError(f"tenk files missing from LB1 manifest: {missing}")
    return [by_file[f] for f in tenk_files]


def build_corpus(
    out_dir: Path,
    *,
    sb1_store: Path = SB1_STORE,
    sb1_manifest: Path = SB1_STORE / "manifest.json",
    sbf_corpus: Path = SBF_HOTPOT_CORPUS,
    extension_dir: Path = RCB_ROOT / "hotpotqa-extension",
    tenk_pdfs: Path = TENK_PDFS,
    lb1_manifest: Path = LB1_MANIFEST,
    tenk_files: Sequence[str] = TENK_FILES,
    expected_counts: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Copy the §3.2 three-layer whitelist into ``out_dir`` with cross-checks.

    ``expected_counts`` defaults to the real composition (24 / 488 / 4); tests
    pass smaller fixtures.
    """
    counts = dict(EXPECTED_COUNTS if expected_counts is None else expected_counts)
    if (out_dir / "data" / "db").exists():
        raise CorpusBuildError(f"refusing to build into a root containing data/db: {out_dir}")

    files: list[dict[str, Any]] = []

    # --- repo layer: SB1 frozen copies, verified against the SB1 manifest. ---
    sb1 = json.loads(sb1_manifest.read_text(encoding="utf-8"))
    for entry in _repo_entries(sb1_manifest):
        rel = str(entry["path"])
        check_relative(rel)
        check_excluded(rel)
        if _rel(rel).parts[0] != "repo":
            raise CorpusBuildError(f"whitelist-external repo entry: {rel!r}")
        size = _verify_and_copy(
            sb1_store / rel, out_dir / rel, rel, str(entry["sha256"]), entry.get("bytes")
        )
        files.append(
            {
                "path": rel,
                "stratum": "repo",
                "sha256": str(entry["sha256"]),
                "bytes": size,
                "format": str(entry.get("format", "md")),
                "lang": str(entry.get("lang", "zh-en-mixed")),
                "source": f"sb1:{sb1.get('snapshot_id', 'unknown')}",
            }
        )

    # --- hotpotqa layer: original 244 (SBF manifest, immutable names) + extension. ---
    sbf_manifest = json.loads((sbf_corpus / "manifest.json").read_text(encoding="utf-8"))
    for entry in sbf_manifest.get("files", []):
        rel = f"hotpotqa/{entry['path']}"
        check_relative(rel)
        check_excluded(rel)
        size = _verify_and_copy(
            sbf_corpus / str(entry["path"]), out_dir / rel, rel, str(entry["sha256"]), entry.get("bytes")
        )
        files.append(
            {
                "path": rel,
                "stratum": "hotpotqa",
                "sha256": str(entry["sha256"]),
                "bytes": size,
                "format": "md",
                "lang": "en",
                "source": "sbf:hotpotqa-corpus",
            }
        )
    ext_manifest = json.loads((extension_dir / "manifest.json").read_text(encoding="utf-8"))
    for entry in ext_manifest.get("files", []):
        rel = f"hotpotqa/{entry['path']}"
        check_relative(rel)
        check_excluded(rel)
        size = _verify_and_copy(
            extension_dir / str(entry["path"]), out_dir / rel, rel, str(entry["sha256"]), entry.get("bytes")
        )
        files.append(
            {
                "path": rel,
                "stratum": "hotpotqa",
                "sha256": str(entry["sha256"]),
                "bytes": size,
                "format": "md",
                "lang": "en",
                "source": "rcb:hotpotqa-extension",
            }
        )

    # --- tenk layer: the chosen PDFs only, LB1 manifest hashes. ---
    for entry in _tenk_entries(lb1_manifest, tenk_files):
        name = str(entry["file"])
        rel = f"tenk/{name}"
        check_relative(rel)
        check_excluded(rel)
        size = _verify_and_copy(
            tenk_pdfs / name, out_dir / rel, rel, str(entry["sha256"]), entry.get("bytes")
        )
        files.append(
            {
                "path": rel,
                "stratum": "tenk",
                "sha256": str(entry["sha256"]),
                "bytes": size,
                "format": "pdf",
                "lang": "en",
                "source": "pageindex-benchmarks:financial-qa",
            }
        )

    # --- composition + final assertions. ---
    actual: dict[str, int] = {"repo": 0, "hotpotqa": 0, "tenk": 0}
    for f in files:
        actual[f["stratum"]] += 1
    for stratum, expected in counts.items():
        if actual[stratum] != expected:
            raise CorpusBuildError(
                f"stratum {stratum}: expected {expected} files, built {actual[stratum]}"
            )
    if (out_dir / "data" / "db").exists():
        raise CorpusBuildError(f"snapshot root must not contain data/db: {out_dir}")

    distribution = {
        stratum: {"files": actual[stratum], "bytes": sum(f["bytes"] for f in files if f["stratum"] == stratum)}
        for stratum in ("repo", "hotpotqa", "tenk")
    }
    manifest = {
        "snapshot_id": SNAPSHOT_ID,
        "built_by": "scripts/benchmark_rcb.py build-corpus",
        "total_files": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "distribution": distribution,
        "files": files,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


# ---------------------------------------------------------------------------
# CLI（全部离线；数据集下载是单独的用户显式步骤，绝不在此触发）
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="RCB real-corpus benchmark: HotpotQA pool extension + merged three-layer snapshot."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_extend = sub.add_parser("hotpot-extend", help="extend the frozen 25 with 13 bridge / 12 comparison (D9)")
    p_extend.add_argument("--dataset", type=Path, default=HOTPOT_DATASET)
    p_extend.add_argument("--frozen-ids", type=Path, default=SBF_SAMPLE_IDS)
    p_extend.add_argument("--original-manifest", type=Path, default=SBF_HOTPOT_CORPUS / "manifest.json")
    p_extend.add_argument("--out-ids", type=Path, default=RCB_ROOT / "rcb_hotpotqa_sample_ids.json")
    p_extend.add_argument("--extension-dir", type=Path, default=RCB_ROOT / "hotpotqa-extension")
    p_extend.add_argument("--seed", type=int, default=EXTEND_SEED)
    p_extend.add_argument("--n-bridge", type=int, default=NEW_BRIDGE)
    p_extend.add_argument("--n-comparison", type=int, default=NEW_COMPARISON)

    p_corpus = sub.add_parser("build-corpus", help="assemble the merged rcb1-merged snapshot (§3.2)")
    p_corpus.add_argument("--out-dir", type=Path, default=RCB_ROOT / "stores" / SNAPSHOT_ID)
    p_corpus.add_argument("--sb1-store", type=Path, default=SB1_STORE)
    p_corpus.add_argument("--sb1-manifest", type=Path, default=SB1_STORE / "manifest.json")
    p_corpus.add_argument("--sbf-corpus", type=Path, default=SBF_HOTPOT_CORPUS)
    p_corpus.add_argument("--extension-dir", type=Path, default=RCB_ROOT / "hotpotqa-extension")

    args = parser.parse_args(argv)

    try:
        if args.command == "hotpot-extend":
            freeze = extend_hotpotqa(
                dataset_path=args.dataset,
                frozen_ids_path=args.frozen_ids,
                out_ids_path=args.out_ids,
                extension_dir=args.extension_dir,
                original_manifest_path=args.original_manifest,
                seed=args.seed,
                n_bridge=args.n_bridge,
                n_comparison=args.n_comparison,
            )
            print(
                f"hotpotqa pool: {len(freeze['frozen'])} frozen + {len(freeze['extended'])} extended "
                f"(seeds {freeze['seed_frozen']}/{freeze['seed_extend']}) -> {args.out_ids}"
            )
            return 0

        if args.command == "build-corpus":
            manifest = build_corpus(
                args.out_dir,
                sb1_store=args.sb1_store,
                sb1_manifest=args.sb1_manifest,
                sbf_corpus=args.sbf_corpus,
                extension_dir=args.extension_dir,
            )
            dist = manifest["distribution"]
            print(
                f"snapshot: {manifest['total_files']} files "
                f"(repo {dist['repo']['files']} / hotpotqa {dist['hotpotqa']['files']} / tenk {dist['tenk']['files']}, "
                f"{manifest['total_bytes']} B) -> {args.out_dir}"
            )
            return 0
    except CorpusBuildError as exc:
        print(f"rcb build failed: {exc}", file=sys.stderr)
        return 1

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
