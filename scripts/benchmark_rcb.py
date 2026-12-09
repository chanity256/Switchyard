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
- ``summarize``      merge the three layer runs (judge scores already merged
                     back) into ``rcb_summary.json``: per-stratum / stratum ×
                     bucket aggregates, the 18 preregistered tests (3 strata ×
                     3 pairs × 2 metrics, L1 metric per stratum per §3.6,
                     answerable questions only) under ONE unified Holm
                     correction, plus official EM / F1 for the hotpotqa layer
                     (§3.5). Fails unless the runs share the same snapshot
                     manifest SHA256, collection and config snapshot.
- ``spot-check``     layered manual spot-check sample (D7): ≥ 15% of each
                     stratum's judged answerable answers, stratified by label
                     within the layer, fixed seed.
- ``ingest``         RCB4 gated isolated ingestion orchestration (D8 budget
                     gate: refused without ``--confirm-budget``): preconditions
                     (snapshot manifest + stratum counts) → production
                     ``data/db`` fingerprint before → subprocess call of
                     ``benchmark_ingest_sb_corpus.py --config-source git:HEAD``
                     → fingerprint unchanged after + recorded config commit
                     equals ``HEAD`` → ``rcb_ingest_report.json``. The
                     orchestration logic is offline-testable; the real run
                     costs embedding tokens and is user-gated.

All zero-network, zero real models; tests run on built-in small fixtures.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(_SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import benchmark_sb5_perf as sb5  # noqa: E402  (reuses production_hash_snapshot)
import benchmark_sbf_hotpotqa as hq  # noqa: E402  (reuses slugify / unique_slugs / dataset IO)
import benchmark_sirchmunk_vs_hybrid as runner  # noqa: E402  (reuses aggregate / _binary_series / stats)

RCB_ROOT = REPO_ROOT / "cache" / "benchmarks" / "rcb"
RCB_QUESTIONS_DIR = RCB_ROOT / "questions"
TENK_QUESTIONS_JSON = (
    REPO_ROOT / "cache" / "benchmarks" / "pageindex-benchmarks" / "financial-qa" / "questions" / "questions.json"
)
SB1_FROZEN_QUESTIONS = REPO_ROOT / "cache" / "benchmarks" / "sb" / "questions" / "sb1_suite_a_frozen.jsonl"

# §3.2 read-only sources.
SB1_STORE = REPO_ROOT / "cache" / "benchmarks" / "sb" / "stores" / "sb1-public-20261205"
SBF_HOTPOT_CORPUS = REPO_ROOT / "cache" / "benchmarks" / "sbf" / "hotpotqa" / "corpus"
SBF_SAMPLE_IDS = REPO_ROOT / "cache" / "benchmarks" / "sbf" / "hotpotqa" / "sample_ids.json"
HOTPOT_DATASET = REPO_ROOT / "cache" / "benchmarks" / "sbf" / "external" / "hotpotqa" / "hotpot_dev_distractor_v1.json"
TENK_PDFS = REPO_ROOT / "cache" / "benchmarks" / "pageindex-benchmarks" / "financial-qa" / "corpus" / "pdfs"
LB1_MANIFEST = REPO_ROOT / "cache" / "benchmarks" / "lb1" / "corpus_manifest_alite.json"

SNAPSHOT_ID = "rcb1-merged"
TENK_FILES = ("AAPL_2024_10K.pdf", "NVDA_2024_10K.pdf", "BRK_2024_10K.pdf", "WMT_2024_10K.pdf")

# RCB4（§3.7 / §3.8 D8）：隔离摄取目标 collection 与编排产物名。
INGEST_COLLECTION = f"sb_{SNAPSHOT_ID}"
INGEST_REPORT_NAME = "rcb_ingest_report.json"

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
# 锚点核验（D10：字母数字规范化 + 双抽取器；§3.4 出题纪律 #3）
# ---------------------------------------------------------------------------

ANCHOR_MIN_CHARS = 20
STRATA_DIRS = {"repo": "repo", "hotpotqa": "hotpotqa", "tenk": "tenk"}
RCB_BUCKETS = (
    "exact_identifier",
    "semantic_paraphrase",
    "cross_lingual",
    "multihop_cross_doc",
    "long_doc_table_locate",
    "unanswerable_negative",
    "bridge",
    "comparison",
)
QUESTION_REQUIRED_FIELDS = (
    "id",
    "bucket",
    "lang",
    "question",
    "expected_sources",
    "evidence_anchors",
    "reference_answer",
    "answerable",
    "source_format",
    "stratum",
)


def normalize_anchor(text: str) -> str:
    """D10：只保留字母数字并转小写（跨行丢空格、标点差异不影响命中）。"""
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


def _extract_md(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_pypdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_markitdown(path: Path) -> str:
    from markitdown import MarkItDown

    return MarkItDown().convert(str(path)).text_content


def default_extractors(source_format: str) -> dict[str, Any]:
    if source_format == "pdf":
        return {"pypdf": _extract_pypdf, "markitdown": _extract_markitdown}
    return {"md": _extract_md}


class AnchorVerifier:
    """按 (文件, 抽取器) 缓存规范化全文，逐锚点子串判定。

    命中口径（§3.4 #3 / D10）：md 读原文；PDF 在 pypdf 与 MarkItDown 任一抽取
    结果中命中即可；只在 pypdf 下命中 → ``layout_artifact``；规范化后不足
    ``ANCHOR_MIN_CHARS`` 的锚点 ``short=True``（不计分，不算失败）。
    """

    def __init__(self, extractors: Mapping[str, Mapping[str, Any]] | None = None):
        # extractors: {source_format: {extractor_name: callable(Path) -> str}}
        self._extractors = extractors
        self._cache: dict[tuple[str, str], str] = {}
        self.extractions: dict[tuple[str, str], bool] = {}  # 是否真实抽取过（供测试断言）

    def _fns(self, source_format: str) -> Mapping[str, Any]:
        if self._extractors is not None:
            return self._extractors[source_format]
        return default_extractors(source_format)

    def _normalized_text(self, path: Path, source_format: str, name: str) -> str:
        key = (str(path), name)
        if key not in self._cache:
            fns = self._fns(source_format)
            if name not in fns:
                raise CorpusBuildError(f"unknown extractor {name!r} for format {source_format!r}")
            try:
                text = fns[name](path)
            except OSError:
                text = ""  # 源文件缺失：按未命中处理（来源错误由校验器另行报告）
            self._cache[key] = normalize_anchor(text)
            self.extractions[key] = True
        return self._cache[key]

    def check(self, anchor: str, source_path: Path, source_format: str) -> dict[str, Any]:
        result: dict[str, Any] = {
            "anchor": str(anchor),
            "short": False,
            "hit": None,
            "layout_artifact": False,
        }
        norm = normalize_anchor(anchor)
        if len(norm) < ANCHOR_MIN_CHARS:
            result["short"] = True
            return result
        fns = self._fns(source_format)
        hits = [
            name
            for name in fns
            if norm in self._normalized_text(source_path, source_format, name)
        ]
        if hits:
            if "pypdf" in hits and set(hits) == {"pypdf"}:
                result["hit"] = "pypdf"
                result["layout_artifact"] = True
            else:
                result["hit"] = hits[0] if "pypdf" not in hits else "pypdf+markitdown"
        return result

    def check_question(self, question: Mapping[str, Any], snapshot_root: Path) -> list[dict[str, Any]]:
        """校验一题的锚点：逐条锚点须能在其 expected_sources 对应源文件中验证。"""
        fmt = str(question.get("source_format", "md"))
        sources = [str(p) for p in question.get("expected_sources", [])]
        anchors = list(question.get("evidence_anchors", []))
        if not sources or not anchors:
            return []  # 不可答题（expected_sources 为空）无锚点可验证
        results = []
        for anchor in anchors:
            hits = [self.check(anchor, snapshot_root / src, fmt) for src in sources]
            # 任一来源文件命中即可（单文件题天然如此；多跳题按 D10 在指标侧
            # 另行要求「每个来源各命中」，冻结校验只要求可验证）。
            best = max(hits, key=lambda r: (r["hit"] is not None, not r["short"]))
            results.append(best)
        return results


# ---------------------------------------------------------------------------
# 官方题转换（tenk-official / hotpot-questions；§3.4）
# ---------------------------------------------------------------------------

# 9 道官方单文件题按题意归桶（RCB2 回填时在规格中记录该口径）。
OFFICIAL_BUCKET = {
    "fh-10": "exact_identifier",
    "fh-13": "exact_identifier",
    "fh-63": "exact_identifier",
    "fh-54": "long_doc_table_locate",
    "fh-01": "semantic_paraphrase",
    "fh-20": "semantic_paraphrase",
    "fh-75": "semantic_paraphrase",
    "fh-80": "semantic_paraphrase",
    "fh-85": "semantic_paraphrase",
}


def tenk_official(
    questions_json_path: Path, snapshot_root: Path, *, tenk_files: Sequence[str] = TENK_FILES
) -> list[dict[str, Any]]:
    """官方 questions.json 中 4 份所选文件的单文件题 → tenk 官方题草案（9 题）。"""
    raw = json.loads(questions_json_path.read_text(encoding="utf-8"))
    chosen = set(tenk_files)
    questions: list[dict[str, Any]] = []
    for record in raw:
        files = [str(f) for f in record.get("files", [])]
        if files != [q for q in files if q in chosen] or len(files) != 1 or files[0] not in chosen:
            continue  # 跨公司题与未选文件题一律排除（§1.3 #5）
        official_id = str(record.get("id", ""))
        if official_id not in OFFICIAL_BUCKET:
            raise CorpusBuildError(f"official question {official_id} has no bucket mapping")
        questions.append(
            {
                "id": f"rcb-tenk-{official_id}",
                "bucket": OFFICIAL_BUCKET[official_id],
                "lang": "en",
                "question": str(record.get("question", "")),
                "expected_sources": [f"tenk/{files[0]}"],
                "evidence_anchors": [
                    str(e["quote"]).strip()
                    for e in record.get("evidence", [])
                    if str(e.get("quote", "")).strip()
                ],
                "reference_answer": str(record.get("answer", "")),
                "answerable": True,
                "source_format": "pdf",
                "stratum": "tenk",
                "origin": "official",
                "official_id": official_id,
                "key_points": list(record.get("key_points", [])),
            }
        )
    for q in questions:
        for src in q["expected_sources"]:
            if not (snapshot_root / src).is_file():
                raise CorpusBuildError(f"official question source missing from snapshot: {src}")
    return questions


def hotpot_questions(
    dataset_path: Path, sample_ids_path: Path, original_manifest_path: Path, extension_manifest_path: Path
) -> list[dict[str, Any]]:
    """50 道官方题（冻结 25 + 续抽 25）→ hotpotqa 题集（路径加 hotpotqa/ 前缀）。"""
    freeze = json.loads(sample_ids_path.read_text(encoding="utf-8"))
    wanted = [str(s["id"]) for s in freeze["frozen"]] + [str(s["id"]) for s in freeze["extended"]]
    records = {str(r.get("_id", "")): r for r in hq.load_dataset(dataset_path)}
    title_to_file: dict[str, str] = {}
    for manifest_path in (original_manifest_path, extension_manifest_path):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            title_to_file[str(entry["title"])] = str(entry["path"])
    questions: list[dict[str, Any]] = []
    for qid in wanted:
        record = records.get(qid)
        if record is None:
            raise CorpusBuildError(f"question id missing from dataset: {qid}")
        supporting = record.get("supporting_facts", {}) or {}
        sup_titles = [str(t) for t in (supporting.get("title") or [])]
        sup_sent_ids = [int(i) for i in (supporting.get("sent_id") or [])]
        contexts = hq._context_map(record)
        anchors: list[str] = []
        for title, sent_id in zip(sup_titles, sup_sent_ids):
            sentences = contexts.get(title) or []
            if 0 <= sent_id < len(sentences) and str(sentences[sent_id]).strip():
                anchors.append(str(sentences[sent_id]).strip())
        sources = []
        for title in sup_titles:
            if title not in title_to_file:
                raise CorpusBuildError(f"supporting title not pooled: {title!r} ({qid})")
            sources.append(f"hotpotqa/{title_to_file[title]}")
        questions.append(
            {
                "id": f"rcb-hotpotqa-{qid}",
                "bucket": str(record.get("type", "")),
                "lang": "en",
                "question": str(record.get("question", "")),
                "expected_sources": sources,
                "evidence_anchors": anchors,
                "reference_answer": str(record.get("answer", "")),
                "answerable": True,
                "source_format": "md",
                "stratum": "hotpotqa",
                "origin": "official",
                "official_id": qid,
            }
        )
    return questions


# ---------------------------------------------------------------------------
# 题集校验器（validate；§3.4 / §4）
# ---------------------------------------------------------------------------

# tenk 桶分布：官方 9 题按题意归桶（exact 3 / semantic 5 / table 1），
# 15 道新出补齐（exact +1 / table +3 / cross +4 / multihop +4 / unanswerable +3）。
TENK_BUCKET_COUNTS = {
    "exact_identifier": 4,
    "semantic_paraphrase": 5,
    "long_doc_table_locate": 4,
    "cross_lingual": 4,
    "multihop_cross_doc": 4,
    "unanswerable_negative": 3,
}
REPO_BUCKET_COUNTS = {b: 12 for b in RCB_BUCKETS[:6]}
HOTPOTQA_BUCKET_COUNTS = {"bridge": 25, "comparison": 25}
STRATUM_COUNTS = {"repo": 72, "hotpotqa": 50, "tenk": 24}
STRATUM_BUCKET_COUNTS = {
    "repo": REPO_BUCKET_COUNTS,
    "hotpotqa": HOTPOTQA_BUCKET_COUNTS,
    "tenk": TENK_BUCKET_COUNTS,
}


def question_text_key(text: str) -> str:
    """零重叠比较口径：规范化题面文本（字母数字小写）。"""
    return normalize_anchor(text)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def validate_question_set(
    questions: Sequence[Mapping[str, Any]],
    *,
    snapshot_root: Path,
    snapshot_manifest: Path | None = None,
    overlap_bases: Sequence[Mapping[str, Any]] = (),
    expected_stratum_counts: Mapping[str, int] | None = None,
    expected_bucket_counts: Mapping[str, Mapping[str, int]] | None = None,
    snapshot_root_path: Path | None = None,
    verifier: AnchorVerifier | None = None,
) -> list[str]:
    """RCB 题集校验器：schema / 计数 / 同层来源 / 锚点可验证 / 零重叠。

    计数参数为 ``None`` 时跳过对应检查（子集校验用）；CLI 传全量口径。
    返回错误列表（空 = 全绿）；``layout_artifact`` 与 ``short`` 锚点只统计不判错。
    """
    errors: list[str] = []
    verifier = verifier or AnchorVerifier()

    seen_ids: set[str] = set()
    per_stratum: dict[str, list[Mapping[str, Any]]] = {"repo": [], "hotpotqa": [], "tenk": []}
    for q in questions:
        qid = str(q.get("id", ""))
        if qid in seen_ids:
            errors.append(f"duplicate question id: {qid}")
        seen_ids.add(qid)
        for field in QUESTION_REQUIRED_FIELDS:
            if field not in q:
                errors.append(f"{qid}: missing required field {field!r}")
        stratum = str(q.get("stratum", ""))
        if stratum not in per_stratum:
            errors.append(f"{qid}: illegal stratum {stratum!r}")
            continue
        per_stratum[stratum].append(q)
        bucket = str(q.get("bucket", ""))
        if bucket not in RCB_BUCKETS:
            errors.append(f"{qid}: illegal bucket {bucket!r}")
        origin = str(q.get("origin", "authored"))
        if origin not in ("official", "authored"):
            errors.append(f"{qid}: illegal origin {origin!r}")
        # 来源必须属于同层（路径前缀 + 快照 manifest 中 stratum 一致）。
        manifest_by_path: dict[str, str] = {}
        if snapshot_manifest is not None and Path(snapshot_manifest).is_file():
            manifest = json.loads(Path(snapshot_manifest).read_text(encoding="utf-8"))
            manifest_by_path = {f["path"]: f["stratum"] for f in manifest["files"]}
        for src in q.get("expected_sources", []):
            src = str(src)
            prefix = STRATA_DIRS[stratum]
            if not src.startswith(f"{prefix}/"):
                errors.append(f"{qid}: source {src!r} not in stratum dir {prefix}/")
            if manifest_by_path and manifest_by_path.get(src) != stratum:
                errors.append(f"{qid}: source {src!r} missing or wrong stratum in snapshot manifest")

    # 层计数与桶计数（参数为 None 时跳过）。
    if expected_stratum_counts is not None:
        for stratum, expected in expected_stratum_counts.items():
            actual = len(per_stratum.get(stratum, []))
            if actual != expected:
                errors.append(f"stratum {stratum}: expected {expected} questions, got {actual}")
    if expected_bucket_counts is not None:
        for stratum, buckets in expected_bucket_counts.items():
            counter: dict[str, int] = {}
            for q in per_stratum.get(stratum, []):
                counter[str(q.get("bucket", ""))] = counter.get(str(q.get("bucket", "")), 0) + 1
            for bucket, expected in buckets.items():
                if counter.get(bucket, 0) != expected:
                    errors.append(
                        f"stratum {stratum} bucket {bucket}: expected {expected}, got {counter.get(bucket, 0)}"
                    )
            for bucket in counter:
                if bucket not in buckets:
                    errors.append(f"stratum {stratum}: unexpected bucket {bucket!r}")

    # 零重叠：authored 题面不得与 fixtures / SB1 冻结题集重复（official 豁免）。
    base_keys = {question_text_key(str(b.get("question", ""))) for b in overlap_bases}
    base_keys.discard("")
    for q in questions:
        if str(q.get("origin", "authored")) == "official":
            continue
        key = question_text_key(str(q.get("question", "")))
        if key and key in base_keys:
            errors.append(f"{q.get('id')}: question text overlaps an existing question set")

    # 锚点可验证（逐题；任一来源命中即可；layout_artifact 单列统计）。
    for q in questions:
        for res in verifier.check_question(q, snapshot_root):
            if res["hit"] is None and not res["short"]:
                errors.append(f"{q.get('id')}: anchor not verifiable in sources: {res['anchor'][:60]!r}")

    # 题集文件不得在快照根内由调用方保证（这里校验传入路径参数）。
    if snapshot_root_path is not None:
        try:
            snapshot_root_path.resolve().relative_to(snapshot_root.resolve())
            errors.append(f"question file must not live inside the snapshot root: {snapshot_root_path}")
        except ValueError:
            pass
    return errors


# ---------------------------------------------------------------------------
# summarize（§3.6：跨三次运行的 18 项预注册检验统一 Holm）与 spot-check（D7）
# ---------------------------------------------------------------------------

SPOT_CHECK_SEED = 42
SPOT_CHECK_MIN_FRACTION = 0.15

#: 18 项预注册检验的按层 L1 指标（§3.6：repo / hotpotqa 用 All-Supporting
#: Recall@5；tenk 用 anchor_hit_norm）；L2 三层都用 Judge Accuracy。
L1_METRIC_BY_STRATUM = {
    "repo": "all_supporting_recall@5",
    "hotpotqa": "all_supporting_recall@5",
    "tenk": "anchor_hit_norm",
}

#: 预注册比较的组对（与 SB 运行器同一组对，复用其常量）。
_PREREG_PAIRS = runner._PREREG_PAIRS  # noqa: SLF001  同族脚本复用（§3.9）

DEFAULT_FROZEN_QUESTIONS = (
    RCB_QUESTIONS_DIR / "rcb_repo_frozen.jsonl",
    RCB_QUESTIONS_DIR / "rcb_hotpotqa_frozen.jsonl",
    RCB_QUESTIONS_DIR / "rcb_tenk_frozen.jsonl",
)


def load_questions_by_id(paths: Sequence[Path]) -> dict[str, Mapping[str, Any]]:
    """三层冻结题集合并为 id → question 映射（id 冲突即失败）。"""
    out: dict[str, Mapping[str, Any]] = {}
    for path in paths:
        if not Path(path).is_file():
            raise CorpusBuildError(f"question file missing: {path}")
        for question in load_jsonl(Path(path)):
            qid = str(question.get("id", ""))
            if not qid:
                raise CorpusBuildError(f"question without id in {path}")
            if qid in out:
                raise CorpusBuildError(f"duplicate question id across sets: {qid}")
            out[qid] = question
    return out


def _load_run(run_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """读一个 run 目录：config 快照 + records（回填 judge 分数）。

    records 必须全部带 ``stratum``（RCB 运行）；``judge_scores.jsonl`` 缺失
    即失败（summarize 只在 judge 合并后运行，§3.6）。
    """
    config_path = run_dir / "config_snapshot.json"
    records_path = run_dir / "records.jsonl"
    scores_path = run_dir / "judge_scores.jsonl"
    for path in (config_path, records_path, scores_path):
        if not path.is_file():
            raise CorpusBuildError(f"run dir missing {path.name}: {run_dir}")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    records = [
        json.loads(line)
        for line in records_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # last-wins 去重（与运行器 run_benchmark 同语义）：--resume 补跑会在
    # records.jsonl 留下同一 (question_id, group) 的多条记录（旧 error 行 +
    # 补跑新行）；聚合与 errored 计数只看每对最终记录，防计数虚增。
    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        deduped[(str(record["question_id"]), str(record["group"]))] = record
    records = list(deduped.values())
    runner.apply_judge_scores(records, scores_path)
    for record in records:
        if "stratum" not in record:
            raise CorpusBuildError(
                f"record missing stratum (RCB runs only): {run_dir} #{record.get('question_id')}"
            )
    return config, records


def _official_em_f1(
    records: Sequence[Mapping[str, Any]], questions_by_id: Mapping[str, Mapping[str, Any]]
) -> dict[str, dict[str, Any]]:
    """hotpotqa 层官方口径 EM / F1（§3.5）：EM 取 3 轮多数，F1 取逐轮均值。

    用 ``benchmark_sbf_hotpotqa`` 的 SQuAD 风格规范化（去冠词），与运行器自带
    ``em`` / ``token_f1`` 不同（SBF4：生成式长答案在字符串 EM 下系统性判 0，
    只作描述、不作主判据）。
    """
    by_group: dict[str, list[tuple[list[bool], list[float]]]] = {}
    for record in records:
        if record.get("error") or not record.get("answerable", True):
            continue
        question = questions_by_id.get(str(record["question_id"]))
        if question is None:
            continue
        reference = str(question.get("reference_answer", ""))
        if not reference.strip():
            continue
        rounds = record.get("rounds") or []
        em_flags = [hq.hotpot_exact_match(str(rr.get("answer", "")), reference) for rr in rounds]
        f1_values = [hq.hotpot_token_f1(str(rr.get("answer", "")), reference) for rr in rounds]
        if em_flags:
            by_group.setdefault(str(record["group"]), []).append((em_flags, f1_values))
    out: dict[str, dict[str, Any]] = {}
    for group, rows in sorted(by_group.items()):
        out[group] = {
            "questions": len(rows),
            "official_em_majority_rate": sum(
                1 for flags, _ in rows if runner.majority_binary(flags)
            ) / len(rows),
            "official_token_f1_mean": sum(
                sum(f1s) / len(f1s) for _, f1s in rows
            ) / len(rows),
        }
    return out


def summarize(
    run_dirs: Sequence[Path],
    *,
    questions_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    expected_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    """跨三次运行统一汇总（§3.6）：18 项检验 + 按（层 ×）组/桶聚合。

    - 三次运行的 ``collection`` / ``git_head`` / ``snapshot_manifest_sha256``
      必须一致（config 快照核对，不一致即失败）；``snapshot_manifest_sha256``
      缺失同样失败（RCB 运行经 ``--snapshot-manifest`` 落盘）。
    - L1 检验指标按层取（:data:`L1_METRIC_BY_STRATUM`），L2 一律 judge；
      L1 / L2 都只取可答题（§1.3 #11）；18 项一次 Holm 校正。
    - ``questions_by_id`` 提供时另算 hotpotqa 层官方口径 EM / F1（描述性）。
    """
    configs: list[dict[str, Any]] = []
    all_records: list[dict[str, Any]] = []
    for run_dir in run_dirs:
        config, records = _load_run(Path(run_dir))
        configs.append(config)
        all_records.extend(records)
        if len(run_dirs) == 1 and not records:
            raise CorpusBuildError(f"run has no records: {run_dir}")
    if not all_records:
        raise CorpusBuildError("no records in any run dir")

    def _same(field: str) -> Any:
        values = {str(config.get(field)) for config in configs}
        if len(values) != 1:
            raise CorpusBuildError(
                f"runs disagree on {field}: {sorted(values)} "
                f"(summarize requires one snapshot / collection / config, §3.6)"
            )
        return next(iter(values))

    collection = _same("collection")
    # 一致性门按 §3.6 口径比较「配置快照本体」（settings 载荷）。git_head 只是
    # 出处记录：分层长跑期间合入 docs-only 提交会使各层记录的 HEAD 合法地不同，
    # 而配置文件未变——以 settings 载荷的一致性取代 git_head 相等（RCB5 实测勘误）。
    settings_bodies = {
        json.dumps(config.get("settings"), sort_keys=True, ensure_ascii=False) for config in configs
    }
    if len(settings_bodies) != 1:
        raise CorpusBuildError(
            f"runs disagree on settings payload ({len(settings_bodies)} distinct) "
            f"(summarize requires one snapshot / collection / config, §3.6)"
        )
    git_head = str(configs[0].get("git_head", ""))
    manifest_sha = _same("snapshot_manifest_sha256")
    if manifest_sha in ("", "None"):
        raise CorpusBuildError(
            "config snapshots lack snapshot_manifest_sha256 (run the runner with "
            "--snapshot-manifest); summarize cannot verify snapshot identity"
        )
    if expected_manifest_sha256 is not None and manifest_sha != expected_manifest_sha256:
        raise CorpusBuildError(
            f"snapshot manifest sha mismatch: runs={manifest_sha} expected={expected_manifest_sha256}"
        )

    strata = sorted({str(r["stratum"]) for r in all_records})
    unknown = [s for s in strata if s not in L1_METRIC_BY_STRATUM]
    if unknown:
        raise CorpusBuildError(f"unknown strata in records: {unknown}")

    # 18 项预注册检验：3 层 × 3 组对 × 2 指标，一次 Holm（§3.6）。
    raw: dict[str, dict[str, Any]] = {}
    for stratum in strata:
        l1_metric = L1_METRIC_BY_STRATUM[stratum]
        for group_a, group_b in _PREREG_PAIRS:
            for metric in (l1_metric, "judge_accuracy"):
                key = f"{stratum} :: {group_a} vs {group_b} :: {metric}"
                series_a = runner._binary_series(  # noqa: SLF001
                    all_records, group_a, metric, stratum=stratum, answerable_only=True
                )
                series_b = runner._binary_series(  # noqa: SLF001
                    all_records, group_b, metric, stratum=stratum, answerable_only=True
                )
                shared = sorted(set(series_a) & set(series_b), key=str)
                only_a = sum(1 for qid in shared if series_a[qid] and not series_b[qid])
                only_b = sum(1 for qid in shared if series_b[qid] and not series_a[qid])
                raw[key] = {
                    "stratum": stratum,
                    "group_a": group_a,
                    "group_b": group_b,
                    "metric": metric,
                    "n": len(shared),
                    "a_only": only_a,
                    "b_only": only_b,
                    "p_mcnemar": runner.mcnemar_exact_p(only_a, only_b),
                    "cohens_h": runner.cohens_h(
                        sum(series_a[qid] for qid in shared) / len(shared) if shared else 0.0,
                        sum(series_b[qid] for qid in shared) / len(shared) if shared else 0.0,
                    ),
                }
    adjusted = runner.holm_adjust({key: value["p_mcnemar"] for key, value in raw.items()})
    tests = []
    for key, value in raw.items():
        tests.append({**value, "p_holm": adjusted[key]})

    strata_section: dict[str, Any] = {}
    for stratum in strata:
        layer_records = [r for r in all_records if r.get("stratum") == stratum]
        groups = sorted({str(r["group"]) for r in layer_records})
        buckets = sorted({str(r["bucket"]) for r in layer_records})
        # indeterminate 轮：已判定题目（任一轮 judge_correct 非 None）中
        # judge_correct 为 None 的轮数（§3.6：单列，不算失败）。
        judged_records = [
            r
            for r in layer_records
            if any(rr.get("judge_correct") is not None for rr in (r.get("rounds") or []))
        ]
        indeterminate = sum(
            1
            for r in judged_records
            for rr in (r.get("rounds") or [])
            if rr.get("judge_correct") is None
        )
        section: dict[str, Any] = {
            "groups": [
                runner.aggregate(all_records, group=group, stratum=stratum) for group in groups
            ],
            "buckets": {
                bucket: [
                    runner.aggregate(all_records, group=group, stratum=stratum, bucket=bucket)
                    for group in groups
                    if any(
                        r["group"] == group and r["bucket"] == bucket for r in layer_records
                    )
                ]
                for bucket in buckets
            },
            "indeterminate_rounds": indeterminate,
        }
        if stratum == "hotpotqa" and questions_by_id is not None:
            section["official_em_f1"] = _official_em_f1(layer_records, questions_by_id)
        strata_section[stratum] = section

    return {
        "runs": [str(Path(d)) for d in run_dirs],
        "collection": collection,
        "git_head": git_head,
        "snapshot_manifest_sha256": manifest_sha,
        "records": len(all_records),
        "strata": strata_section,
        "tests": tests,
    }


def spot_check(
    run_dir: Path,
    questions_by_id: Mapping[str, Mapping[str, Any]],
    *,
    fraction: float = SPOT_CHECK_MIN_FRACTION,
    seed: int = SPOT_CHECK_SEED,
) -> dict[str, Any]:
    """按层 × 标签分层的人工抽检样本（D7 / §3.6）。

    每层抽 ≥ ``fraction``（默认 15%）的已判定可答回答，层内按组标签均摊；
    固定 seed 可复现。写 ``spot_check_layered_sample.jsonl`` 与
    ``spot_check_layered_ids.json``（与 SB 的 ``--spot-check`` 产物文件名不同，
    互不覆盖）。层内样本数受层内小标签池限制时以实际可抽为准，返回值同时带
    ``minimums`` 供人工核对。
    """
    entries = [
        json.loads(line)
        for line in (run_dir / "blind_review.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    judged_keys: set[tuple[str, str, int]] = set()
    for line in (run_dir / "judge_verdicts.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        judged_keys.add((str(record["label"]), str(record["question_id"]), int(record["round"])))
    cells: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in entries:
        key = (str(entry["label"]), str(entry["question_id"]), int(entry["round"]))
        if key not in judged_keys:
            continue  # 只抽已判定条目（人工核对 judge 一致率，D7）
        question = questions_by_id.get(str(entry["question_id"]))
        if question is None:
            raise CorpusBuildError(f"question missing from question set: {entry['question_id']}")
        if not bool(question.get("answerable")):
            continue  # judge 语义只覆盖可答题
        stratum = str(question.get("stratum", ""))
        if stratum not in STRATA_DIRS:
            raise CorpusBuildError(f"question has illegal stratum: {entry['question_id']}")
        cells.setdefault((stratum, key[0]), []).append(entry)

    rng = random.Random(seed)
    sample: list[dict[str, Any]] = []
    per_stratum: dict[str, int] = {}
    minimums: dict[str, int] = {}
    for stratum in sorted({s for s, _ in cells}):
        pool_count = sum(len(es) for (s, _), es in cells.items() if s == stratum)
        minimum = max(1, math.ceil(fraction * pool_count))
        minimums[stratum] = minimum
        labels = sorted({label for (s, label) in cells if s == stratum})
        base, extra = divmod(minimum, len(labels))
        taken = 0
        for index, label in enumerate(labels):
            cell = sorted(
                cells[(stratum, label)],
                key=lambda e: (str(e["question_id"]), int(e["round"])),
            )
            take = min(len(cell), base + (1 if index < extra else 0))
            sample.extend(rng.sample(cell, take))
            taken += take
        per_stratum[stratum] = taken
    sample.sort(key=lambda e: (str(e["question_id"]), str(e["label"]), int(e["round"])))
    sample_path = run_dir / "spot_check_layered_sample.jsonl"
    sample_path.write_text(
        "".join(
            json.dumps(
                {**e, "stratum": questions_by_id[str(e["question_id"])].get("stratum", "")},
                ensure_ascii=False,
            )
            + "\n"
            for e in sample
        ),
        encoding="utf-8",
    )
    ids_path = run_dir / "spot_check_layered_ids.json"
    ids_path.write_text(
        json.dumps(
            [
                [e["label"], e["question_id"], e["round"], questions_by_id[str(e["question_id"])].get("stratum", "")]
                for e in sample
            ],
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return {"sample": len(sample), "per_stratum": per_stratum, "minimums": minimums}


# ---------------------------------------------------------------------------
# RCB4：门控隔离摄取编排（§3.7 / §3.8 D8；真实执行花 embedding token）
# ---------------------------------------------------------------------------


def run_ingest(
    *,
    store_root: Path,
    collection: str = INGEST_COLLECTION,
    config_source: str = "git:HEAD",
    force: bool = False,
    sidecar_url: str | None = None,
    confirm_budget: bool = False,
    runner=subprocess.run,
    hash_snapshot: Any = None,
    head_reader: Any = None,
    repo_root: Path = REPO_ROOT,
) -> tuple[int, dict[str, Any]]:
    """隔离摄取编排（RCB4 门控任务；编排逻辑离线可测，真实执行须 D8 确认）。

    D8 预算门：``confirm_budget=False`` 时拒绝执行（退出码 2，不写任何产物），
    预算口径见 §3.8（本步骤 embedding token 下界 ≈ raw_bytes/4 ≈ 90 万，墙钟
    15–20 分钟）。编排：前置校验（快照 manifest 存在、逐文件带 ``stratum``、
    分层计数与 §3.2 一致）→ 生产 ``data/db`` 前置指纹 → 子进程调用
    ``benchmark_ingest_sb_corpus.py --config-source git:HEAD``（三方一致性断言
    在脚本内）→ 后置指纹一致 + 报告记录的提交号与 ``HEAD`` 一致 → 落盘
    ``cache/benchmarks/rcb/rcb_ingest_report.json``。``runner`` /
    ``hash_snapshot`` / ``head_reader`` 供测试注入 fake（零网络、零真实摄取）。
    """
    if not confirm_budget:
        return 2, {
            "error": (
                "D8 budget gate not confirmed (§3.8): this step costs ~0.9M embedding tokens "
                "and 15-20 min wall clock; re-run with --confirm-budget after user confirmation"
            )
        }
    store_root = Path(store_root)
    manifest_path = store_root / "manifest.json"
    if not manifest_path.is_file():
        return 2, {"error": f"snapshot manifest missing: {manifest_path}"}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    counts: dict[str, int] = {}
    raw_bytes = 0
    for entry in manifest["files"]:
        stratum = entry.get("stratum")
        if stratum is None:
            return 2, {"error": f"manifest file without stratum: {entry.get('path')}"}
        counts[stratum] = counts.get(stratum, 0) + 1
        raw_bytes += int(entry.get("bytes", 0))
    if counts != EXPECTED_COUNTS:
        return 2, {"error": f"stratum file counts {counts} != expected {EXPECTED_COUNTS}"}

    if hash_snapshot is None:
        hash_snapshot = sb5.production_hash_snapshot
    if head_reader is None:

        def head_reader() -> str:
            proc = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=str(repo_root), capture_output=True, text=True, check=True
            )
            return proc.stdout.strip()

    before = hash_snapshot()
    cmd = [
        sys.executable,
        str(repo_root / "scripts" / "benchmark_ingest_sb_corpus.py"),
        "--store-root", str(store_root),
        "--snapshot-id", SNAPSHOT_ID,
        "--collection", collection,
        "--config-source", config_source,
    ]
    if force:
        cmd.append("--force")
    if sidecar_url:
        cmd.extend(["--sidecar-url", sidecar_url])
    proc = runner(cmd, capture_output=True, text=True)
    record: dict[str, Any] = {
        "snapshot_id": SNAPSHOT_ID,
        "store_root": str(store_root),
        "collection": collection,
        "config_source": config_source,
        "stratum_file_counts": counts,
        "raw_bytes": raw_bytes,
        "embedding_token_lower_bound": raw_bytes // 4,
        "production_data_db_before": before,
        "ingest_returncode": proc.returncode,
        "ingest_stderr_tail": proc.stderr[-2000:] if proc.stderr else "",
    }
    out_path = repo_root / "cache" / "benchmarks" / "rcb" / INGEST_REPORT_NAME
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def _finish(code: int) -> tuple[int, dict[str, Any]]:
        record["rcb4_gate"] = code == 0
        out_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return code, record

    if proc.returncode != 0:
        return _finish(1)
    ingest_report = json.loads((store_root / "sb2_ingest_report.json").read_text(encoding="utf-8"))
    record["ingest_report"] = ingest_report
    after = hash_snapshot()
    record["production_data_db_after"] = after
    record["production_data_db_unchanged"] = before == after
    head = head_reader()
    record["git_head"] = head
    recorded_commit = ingest_report.get("config_source_git_commit")
    record["config_commit_matches_head"] = config_source != "git:HEAD" or recorded_commit == head
    ok = record["production_data_db_unchanged"] and record["config_commit_matches_head"]
    return _finish(0 if ok else 1)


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

    p_tenk = sub.add_parser("tenk-official", help="9 official single-file 10-K questions → tenk draft")
    p_tenk.add_argument("--questions-json", type=Path, default=TENK_QUESTIONS_JSON)
    p_tenk.add_argument("--snapshot-root", type=Path, default=RCB_ROOT / "stores" / SNAPSHOT_ID)
    p_tenk.add_argument("--out", type=Path, default=RCB_QUESTIONS_DIR / "rcb_tenk_official_draft.jsonl")

    p_hotpot = sub.add_parser("hotpot-questions", help="50 official HotpotQA questions → hotpotqa draft")
    p_hotpot.add_argument("--dataset", type=Path, default=HOTPOT_DATASET)
    p_hotpot.add_argument("--sample-ids", type=Path, default=RCB_ROOT / "rcb_hotpotqa_sample_ids.json")
    p_hotpot.add_argument("--original-manifest", type=Path, default=SBF_HOTPOT_CORPUS / "manifest.json")
    p_hotpot.add_argument(
        "--extension-manifest", type=Path, default=RCB_ROOT / "hotpotqa-extension" / "manifest.json"
    )
    p_hotpot.add_argument("--out", type=Path, default=RCB_QUESTIONS_DIR / "rcb_hotpotqa_draft.jsonl")

    p_validate = sub.add_parser("validate", help="validate question drafts (schema/counts/sources/anchors/overlap)")
    p_validate.add_argument("--questions", type=Path, action="append", required=True)
    p_validate.add_argument("--snapshot-root", type=Path, default=RCB_ROOT / "stores" / SNAPSHOT_ID)
    p_validate.add_argument("--snapshot-manifest", type=Path, default=None)
    p_validate.add_argument("--sb1-frozen", type=Path, default=SB1_FROZEN_QUESTIONS)
    p_validate.add_argument("--with-fixtures", action="store_true", help="also check overlap vs tests/fixtures")
    p_validate.add_argument("--no-overlap", action="store_true", help="skip overlap check (e.g. official-only)")

    p_sum = sub.add_parser(
        "summarize",
        help="merge layer runs → 18 preregistered tests with unified Holm + per-stratum aggregates (§3.6)",
    )
    p_sum.add_argument("--run-dirs", type=Path, action="append", required=True)
    p_sum.add_argument(
        "--questions",
        type=Path,
        action="append",
        default=None,
        help="frozen question JSONL files for official EM/F1 and spot-check strata "
        "(default: the three RCB frozen sets)",
    )
    p_sum.add_argument(
        "--snapshot-manifest",
        type=Path,
        default=None,
        help="verify the runs' snapshot_manifest_sha256 equals SHA256 of this manifest file",
    )
    p_sum.add_argument("--out", type=Path, default=RCB_ROOT / "rcb_summary.json")

    p_spot = sub.add_parser(
        "spot-check",
        help="layered (stratum × label) manual spot-check sample, ≥15% per layer (D7)",
    )
    p_spot.add_argument("--run-dir", type=Path, required=True)
    p_spot.add_argument("--questions", type=Path, action="append", required=True)
    p_spot.add_argument("--fraction", type=float, default=SPOT_CHECK_MIN_FRACTION)
    p_spot.add_argument("--seed", type=int, default=SPOT_CHECK_SEED)

    p_ingest = sub.add_parser(
        "ingest",
        help="gated isolated ingestion of the merged snapshot (RCB4; D8 budget gate via --confirm-budget)",
    )
    p_ingest.add_argument("--store-root", type=Path, default=RCB_ROOT / "stores" / SNAPSHOT_ID)
    p_ingest.add_argument("--collection", default=INGEST_COLLECTION)
    p_ingest.add_argument("--config-source", default="git:HEAD", choices=["workspace", "git:HEAD"])
    p_ingest.add_argument("--force", action="store_true")
    p_ingest.add_argument("--sidecar-url", default=None)
    p_ingest.add_argument(
        "--confirm-budget",
        action="store_true",
        help="D8 budget gate (§3.8): explicitly confirm the token budget before the real run",
    )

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

        if args.command == "tenk-official":
            questions = tenk_official(args.questions_json, args.snapshot_root)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("w", encoding="utf-8") as fh:
                for q in questions:
                    fh.write(json.dumps(q, ensure_ascii=False) + "\n")
            print(f"tenk official questions: {len(questions)} -> {args.out}")
            return 0

        if args.command == "hotpot-questions":
            questions = hotpot_questions(
                args.dataset, args.sample_ids, args.original_manifest, args.extension_manifest
            )
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("w", encoding="utf-8") as fh:
                for q in questions:
                    fh.write(json.dumps(q, ensure_ascii=False) + "\n")
            print(f"hotpotqa questions: {len(questions)} -> {args.out}")
            return 0

        if args.command == "validate":
            questions: list[dict[str, Any]] = []
            for path in args.questions:
                questions.extend(load_jsonl(path))
            overlap_bases: list[dict[str, Any]] = []
            if not args.no_overlap:
                if Path(args.sb1_frozen).is_file():
                    overlap_bases.extend(load_jsonl(args.sb1_frozen))
                if args.with_fixtures:
                    import benchmark_sirchmunk_vs_hybrid as runner

                    overlap_bases.extend(runner.load_fixture_questions())
            snapshot_manifest = args.snapshot_manifest or (args.snapshot_root / "manifest.json")
            errors = validate_question_set(
                questions,
                snapshot_root=args.snapshot_root,
                snapshot_manifest=snapshot_manifest,
                overlap_bases=overlap_bases,
                expected_stratum_counts=STRATUM_COUNTS,
                expected_bucket_counts=STRATUM_BUCKET_COUNTS,
                snapshot_root_path=args.questions[0],
            )
            if errors:
                for error in errors:
                    print(f"question set invalid: {error}", file=sys.stderr)
                return 1
            # 统计信息（layout_artifact / short 锚点单列，不判错）。
            verifier = AnchorVerifier()
            artifacts = shorts = 0
            for q in questions:
                for res in verifier.check_question(q, args.snapshot_root):
                    if res["layout_artifact"]:
                        artifacts += 1
                    if res["short"]:
                        shorts += 1
            print(
                f"question set valid: {len(questions)} questions, "
                f"layout_artifact anchors {artifacts}, short anchors {shorts}"
            )
            return 0

        if args.command == "summarize":
            question_paths = (
                [p for p in DEFAULT_FROZEN_QUESTIONS if Path(p).is_file()]
                if not args.questions
                else args.questions
            )
            questions_by_id = load_questions_by_id(question_paths) if question_paths else None
            expected_sha = None
            if args.snapshot_manifest is not None:
                if not args.snapshot_manifest.is_file():
                    raise CorpusBuildError(f"snapshot manifest missing: {args.snapshot_manifest}")
                expected_sha = hashlib.sha256(args.snapshot_manifest.read_bytes()).hexdigest()
            summary = summarize(
                args.run_dirs,
                questions_by_id=questions_by_id,
                expected_manifest_sha256=expected_sha,
            )
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            indeterminate = {s: v["indeterminate_rounds"] for s, v in summary["strata"].items()}
            print(
                f"rcb summary: {summary['records']} records, {len(summary['tests'])} preregistered tests, "
                f"indeterminate rounds {indeterminate} -> {args.out}"
            )
            return 0

        if args.command == "spot-check":
            questions_by_id = load_questions_by_id(args.questions)
            result = spot_check(
                args.run_dir,
                questions_by_id,
                fraction=args.fraction,
                seed=args.seed,
            )
            print(
                f"layered spot-check sample: {result['sample']} -> "
                f"{args.run_dir / 'spot_check_layered_sample.jsonl'} "
                f"(per stratum {result['per_stratum']}, minimum {result['minimums']})"
            )
            return 0

        if args.command == "ingest":
            code, record = run_ingest(
                store_root=args.store_root,
                collection=args.collection,
                config_source=args.config_source,
                force=args.force,
                sidecar_url=args.sidecar_url,
                confirm_budget=args.confirm_budget,
            )
            print(json.dumps({k: v for k, v in record.items() if k != "ingest_report"},
                             ensure_ascii=False, indent=2))
            if code == 0:
                print(f"RCB4 ingest gate: OK -> {RCB_ROOT / INGEST_REPORT_NAME}")
            return code
    except CorpusBuildError as exc:
        print(f"rcb build failed: {exc}", file=sys.stderr)
        return 1

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
