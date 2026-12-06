#!/usr/bin/env python3
"""SBF Suite B (HotpotQA) offline facility (SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC §3.4).

Three offline subcommands over a *local* ``hotpot_dev_distractor_v1.json`` (the
download itself is a separate, user-approved step and never runs here):

- ``sample``        stratified sampling (bridge / comparison half-half, fixed
                    seed) → ``sample_ids.json`` freeze manifest with the dataset
                    SHA256 (D4; upstream ``run_sampling.py`` freeze protocol).
- ``build-corpus``  pool the sampled questions' contexts: one ``<slug>.md`` per
                    unique title (sentences joined) + per-file SHA256 manifest.
                    The question set never lives inside the corpus root (SB
                    frozen spec §3.3 #6).
- ``to-questions``  convert to the SB question schema (``bucket`` = official
                    HotpotQA type, ``expected_sources`` = supporting-fact title
                    files, ``evidence_anchors`` = supporting-fact sentences,
                    official EM / F1 normalization, §3.4) and validate with the
                    SB question validator.

All zero-network, zero real models; tests run on a built-in fixture.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import string
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT / "src"), str(_SCRIPT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE_ROOT = REPO_ROOT / "cache" / "benchmarks" / "sbf" / "hotpotqa"
DEFAULT_N = 25
DEFAULT_SEED = 20261206
PREFIX = "sbf-B"


# ---------------------------------------------------------------------------
# 官方口径 EM / F1（SQuAD 风格：小写 → 去标点 → 去冠词 → 空白规整；§3.4 单测锁定）
# ---------------------------------------------------------------------------


def normalize_answer(text: str) -> str:
    lowered = str(text).lower()
    without_punc = "".join(ch for ch in lowered if ch not in set(string.punctuation))
    without_articles = re.sub(r"\b(a|an|the)\b", " ", without_punc)
    return " ".join(without_articles.split())


def hotpot_exact_match(prediction: str, gold: str) -> bool:
    return bool(str(prediction).strip()) and normalize_answer(prediction) == normalize_answer(gold)


def hotpot_token_f1(prediction: str, gold: str) -> float:
    pred_tokens = normalize_answer(prediction).split()
    gold_tokens = normalize_answer(gold).split()
    if not pred_tokens or not gold_tokens:
        return 0.0
    common = set(pred_tokens) & set(gold_tokens)
    if not common:
        return 0.0
    precision = len(common) / len(pred_tokens)
    recall = len(common) / len(gold_tokens)
    return 2 * precision * recall / (precision + recall)


# ---------------------------------------------------------------------------
# 数据集与抽样
# ---------------------------------------------------------------------------


def load_dataset(path: Path) -> list[dict[str, Any]]:
    """读本地 distractor 数据集：支持 JSON 数组与 JSONL 两种落盘形态。"""
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not isinstance(data, list) or not all(isinstance(item, Mapping) for item in data):
        raise ValueError(f"dataset must be a list of question objects: {path}")
    return list(data)


def dataset_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stratified_sample(
    records: Sequence[Mapping[str, Any]], *, n: int, seed: int
) -> list[Mapping[str, Any]]:
    """bridge / comparison 各半分层（不足时从另一类补齐），固定 seed 可复现。"""
    if n <= 0:
        raise ValueError(f"n must be positive, got {n!r}")
    pools: dict[str, list[Mapping[str, Any]]] = {"bridge": [], "comparison": []}
    for record in records:
        qtype = str(record.get("type", ""))
        if qtype in pools:
            pools[qtype].append(record)
        # 其余 type（不该出现在 distractor validation）不进抽样池。
    for pool in pools.values():
        pool.sort(key=lambda r: str(r.get("_id", "")))
    n_bridge = min(n // 2, len(pools["bridge"]))
    n_comparison = min(n - n_bridge, len(pools["comparison"]))
    n_bridge = min(n - n_comparison, len(pools["bridge"]))
    rng = random.Random(seed)
    picked = list(rng.sample(pools["bridge"], n_bridge)) + list(
        rng.sample(pools["comparison"], n_comparison)
    )
    picked.sort(key=lambda r: str(r.get("_id", "")))
    return picked


# ---------------------------------------------------------------------------
# 语料池化与题集转换
# ---------------------------------------------------------------------------


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(title).lower()).strip("_")
    return slug or "untitled"


def unique_slugs(titles: Sequence[str]) -> dict[str, str]:
    """标题 → 文件 slug；同标题恒同 slug，不同标题 slug 冲突按首现序追加 ``_2`` / ``_3``。"""
    used: dict[str, int] = {}
    mapping: dict[str, str] = {}
    for title in titles:
        if title in mapping:  # 同一标题出现在多题 context：保持一致，不重复计数
            continue
        base = slugify(title)
        used[base] = used.get(base, 0) + 1
        mapping[title] = base if used[base] == 1 else f"{base}_{used[base]}"
    return mapping


def _context_map(record: Mapping[str, Any]) -> dict[str, list[str]]:
    """HotpotQA distractor context（title/sentences 平行数组）→ title → 句子列表。"""
    titles = record.get("context", {}).get("title", []) or []
    sentences = record.get("context", {}).get("sentences", []) or []
    return {str(t): [str(s) for s in ss] for t, ss in zip(titles, sentences)}


def build_corpus(
    records: Sequence[Mapping[str, Any]], out_dir: Path
) -> dict[str, Any]:
    """抽样题的上下文按标题去重池化：每标题一份 ``<slug>.md`` + 逐文件 SHA256。"""
    titles: dict[str, list[str]] = {}
    ordered_titles: list[str] = []
    for record in records:
        for title, sentences in _context_map(record).items():
            if title not in titles:
                titles[title] = sentences
                ordered_titles.append(title)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug_map = unique_slugs(ordered_titles)
    files: list[dict[str, Any]] = []
    for title in ordered_titles:
        slug = slug_map[title]
        rel = f"{slug}.md"
        text = f"# {title}\n\n{' '.join(s.strip() for s in titles[title] if s.strip())}\n"
        (out_dir / rel).write_text(text, encoding="utf-8")
        files.append(
            {
                "path": rel,
                "title": title,
                "bytes": len(text.encode("utf-8")),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
        )
    manifest = {"corpus_dir": str(out_dir), "files": files, "question_count": len(records)}
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def to_questions(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """转 SB 题集 schema（§3.4）：bucket = 官方题型，expected_sources = supporting-fact 文件。"""
    slug_map = unique_slugs(
        [title for record in records for title in _context_map(record)]
    )
    questions: list[dict[str, Any]] = []
    for record in records:
        supporting = record.get("supporting_facts", {}) or {}
        sup_titles = [str(t) for t in (supporting.get("title") or [])]
        sup_sent_ids = [int(i) for i in (supporting.get("sent_id") or [])]
        contexts = _context_map(record)
        anchors: list[str] = []
        for title, sent_id in zip(sup_titles, sup_sent_ids):
            sentences = contexts.get(title) or []
            if 0 <= sent_id < len(sentences) and str(sentences[sent_id]).strip():
                anchors.append(str(sentences[sent_id]).strip())
        questions.append(
            {
                "id": f"{PREFIX}-{record.get('_id', '')}",
                "bucket": str(record.get("type", "")),
                "lang": "en",
                "question": str(record.get("question", "")),
                "expected_sources": [f"{slug_map[t]}.md" for t in sup_titles if t in slug_map],
                "evidence_anchors": anchors,
                "reference_answer": str(record.get("answer", "")),
                "answerable": True,
                "source_format": "md",
            }
        )
    return questions


# ---------------------------------------------------------------------------
# CLI（全部离线；数据集下载是单独的用户显式步骤，绝不在此触发）
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="SBF Suite B: HotpotQA stratified sampling, pooled corpus, SB question set."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_sample = sub.add_parser("sample", help="stratified sample_ids.json freeze manifest")
    p_sample.add_argument("--dataset", type=Path, required=True)
    p_sample.add_argument("--n", type=int, default=DEFAULT_N)
    p_sample.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p_sample.add_argument("--out", type=Path, default=CACHE_ROOT / "sample_ids.json")

    p_corpus = sub.add_parser("build-corpus", help="pool contexts into <slug>.md files + manifest")
    p_corpus.add_argument("--dataset", type=Path, required=True)
    p_corpus.add_argument("--sample-ids", type=Path, required=True)
    p_corpus.add_argument("--out", type=Path, default=CACHE_ROOT / "corpus")

    p_questions = sub.add_parser("to-questions", help="convert to SB question schema and validate")
    p_questions.add_argument("--dataset", type=Path, required=True)
    p_questions.add_argument("--sample-ids", type=Path, required=True)
    p_questions.add_argument("--out", type=Path, default=CACHE_ROOT / "questions.jsonl")

    args = parser.parse_args(argv)

    if args.command == "sample":
        records = load_dataset(args.dataset)
        picked = stratified_sample(records, n=args.n, seed=args.seed)
        if len(picked) < args.n:
            print(
                f"warning: only {len(picked)}/{args.n} sampled (bridge/comparison pool smaller than n)",
                file=sys.stderr,
            )
        payload = {
            "seed": args.seed,
            "n": args.n,
            "sampled": len(picked),
            "dataset": str(args.dataset),
            "dataset_sha256": dataset_sha256(args.dataset),
            "samples": [
                {"id": str(r.get("_id", "")), "type": str(r.get("type", "")), "level": str(r.get("level", ""))}
                for r in picked
            ],
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"sampled {len(picked)} questions (seed={args.seed}) -> {args.out}")
        return 0

    sample_ids = json.loads(args.sample_ids.read_text(encoding="utf-8"))["samples"]
    wanted = {str(s["id"]) for s in sample_ids}
    records = [r for r in load_dataset(args.dataset) if str(r.get("_id", "")) in wanted]
    if len(records) != len(wanted):
        print(
            f"sample-id mismatch: {len(wanted) - len(records)} ids missing from dataset",
            file=sys.stderr,
        )
        return 2

    if args.command == "build-corpus":
        manifest = build_corpus(records, args.out)
        print(f"corpus: {len(manifest['files'])} files -> {args.out}")
        return 0

    import benchmark_sirchmunk_vs_hybrid as runner

    questions = to_questions(records)
    errors = runner.validate_question_set(questions, fixture_questions=runner.load_fixture_questions())
    if errors:
        for error in errors:
            print(f"question set invalid: {error}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as fh:
        for question in questions:
            fh.write(json.dumps(question, ensure_ascii=False) + "\n")
    print(f"questions: {len(questions)} validated -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
