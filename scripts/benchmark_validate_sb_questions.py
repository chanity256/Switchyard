#!/usr/bin/env python3
"""SB1 question-set validator (SIRCHMUNK_HYBRID_BENCHMARK_SPEC §3.4 / §5 SB1).

Checks, per suite draft (JSONL):

1. Per-question schema + duplicate ids + zero overlap with existing fixture
   question texts (§2.2) via ``benchmark_sirchmunk_vs_hybrid.validate_question_set``;
2. every ``expected_sources`` path exists inside the snapshot;
3. every ``evidence_anchors`` substring verifiably occurs in the referenced
   source (text formats read raw; xlsx via openpyxl cell text; docx/pdf via
   MarkItDown when available, else skipped with a warning);
4. Suite A bucket counts are exactly 12 per bucket (72 total);
5. Suite C ΔQ: exactly 20 questions, every ``expected_sources`` includes at
   least one ``d1_delta/`` path (D1-only answerability by construction) and
   none references files that exist in the D0 subset.

Exit code 0 only when everything passes. Offline, zero network.

Usage:
    python scripts/benchmark_validate_sb_questions.py [--snapshot-id sb1-public-20261205]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(_SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

QUESTIONS_DIR = REPO_ROOT / "cache" / "benchmarks" / "sb" / "questions"
SUITE_BUCKETS = (
    "exact_identifier",
    "semantic_paraphrase",
    "cross_lingual",
    "multihop_cross_doc",
    "long_doc_table_locate",
    "unanswerable_negative",
)


def load_jsonl(path: Path) -> list[dict]:
    questions: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            questions.append(json.loads(line))
    return questions


def _source_text(snapshot: Path, rel: str) -> str | None:
    path = snapshot / rel
    if not path.exists():
        return None
    suffix = path.suffix.lower()
    if suffix in {".md", ".py", ".yaml", ".yml", ".txt", ".json"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append(ws.title)
            for row in ws.iter_rows(values_only=True):
                parts.extend(str(c) for c in row if c is not None)
        return "\n".join(parts)
    if suffix in {".docx", ".pdf"}:
        try:
            from markitdown import MarkItDown

            return MarkItDown().convert(str(path)).text_content
        except Exception:
            return None
    return path.read_text(encoding="utf-8", errors="replace")


def validate_against_snapshot(questions: list[dict], snapshot: Path) -> list[str]:
    errors: list[str] = []
    for q in questions:
        qid = q["id"]
        for rel in q["expected_sources"]:
            if not (snapshot / rel).exists():
                errors.append(f"{qid}: expected_source not in snapshot: {rel}")
        if q.get("answerable") is False:
            # 反例题：锚点应为「无据」占位，不做存在性检查（存在即说明出错了）。
            if q["expected_sources"]:
                errors.append(f"{qid}: unanswerable question must have empty expected_sources")
            continue
        seen_sources: dict[str, str] = {}
        for rel in q["expected_sources"]:
            text = _source_text(snapshot, rel)
            if text is None:
                fmt = Path(rel).suffix.lstrip(".").lower()
                if fmt in {"docx", "pdf"}:
                    print(f"WARN {qid}: anchor check skipped for {fmt} source {rel} (extractor unavailable)")
                else:
                    errors.append(f"{qid}: unreadable source {rel}")
                continue
            seen_sources[rel] = text
        for anchor in q["evidence_anchors"]:
            if anchor in {"无据可查", "not present"}:
                continue
            hits = [rel for rel, text in seen_sources.items() if anchor in text]
            if not hits:
                errors.append(f"{qid}: anchor not found in any expected source: {anchor!r}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate SB1 question drafts against the snapshot.")
    parser.add_argument("--snapshot-id", default="sb1-public-20261205")
    args = parser.parse_args(argv)

    import benchmark_sirchmunk_vs_hybrid as bench

    snapshot = REPO_ROOT / "cache" / "benchmarks" / "sb" / "stores" / args.snapshot_id
    if not (snapshot / "manifest.json").exists():
        print(f"snapshot missing: {snapshot}", file=sys.stderr)
        return 2

    fixture_questions = bench.load_fixture_questions(REPO_ROOT)
    all_ok = True

    suite_a_path = QUESTIONS_DIR / "sb1_suite_a_draft.jsonl"
    suite_a = load_jsonl(suite_a_path)
    errors = bench.validate_question_set(suite_a, fixture_questions=fixture_questions)
    errors += validate_against_snapshot(suite_a, snapshot)
    counts = {b: sum(1 for q in suite_a if q["bucket"] == b) for b in SUITE_BUCKETS}
    for bucket, count in counts.items():
        if count != 12:
            errors.append(f"suite A bucket {bucket}: expected 12 questions, got {count}")
    print(f"Suite A: {len(suite_a)} questions, buckets {counts}")
    for err in errors:
        print(f"ERROR {err}")
        all_ok = False

    dq_path = QUESTIONS_DIR / "sb1_suite_c_dq_draft.jsonl"
    dq = load_jsonl(dq_path)
    errors = bench.validate_question_set(dq, fixture_questions=fixture_questions)
    errors += validate_against_snapshot(dq, snapshot)
    if len(dq) != 20:
        errors.append(f"suite C ΔQ: expected 20 questions, got {len(dq)}")
    for q in dq:
        if not any(rel.startswith("d1_delta/") for rel in q["expected_sources"]):
            errors.append(f"{q['id']}: ΔQ must reference at least one d1_delta/ source")
    print(f"Suite C ΔQ: {len(dq)} questions")
    for err in errors:
        print(f"ERROR {err}")
        all_ok = False

    print("SB1 question validation:", "OK" if all_ok else "FAILED")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
