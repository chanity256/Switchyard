#!/usr/bin/env python
"""SB4 后置 D4 盲审 judge（SIRCHMUNK_HYBRID_BENCHMARK_SPEC §3.6 / D4 终裁）。

对 ``blind_review.jsonl`` 里的**去标识答案**逐条打分（judge 只见题面 +
参考答案 + 候选答案，不见产生它的对照组），再按 ``blind_key.json`` 去盲合并
为 ``judge_scores.jsonl``，供 runner ``--judge-scores`` 回填 ``judge_correct``
后重算 summary（L2 judge_accuracy / judge_majority_rate / McNemar）。

D4 终裁：judge 模型 = OpenCode ``custom:glm-5.3-Flash-2``（与实测组同一
``load_settings()`` / ``LLMFactory`` 装配，不经任何其他通道）；人工抽检
≥ 15% 样本、一致率 ≥ 0.85 方可采信。

RCB（SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC §3.6 / §1.3 #12）：judge
合法返回 ``{"correct": null}`` → 记 ``judge_correct: null``、计入
``indeterminate``、不算失败、不重试；网络错误与非法 JSON 仍按失败重试。

用法::

    # 盲判（--resume 幂等续跑；--limit 冒烟）
    python scripts/benchmark_judge_blind.py --run-dir <run_id目录> \
        --questions cache/benchmarks/sb/questions/sb1_suite_a_frozen.jsonl [--limit 3]
    # 去盲合并 → judge_scores.jsonl
    python scripts/benchmark_judge_blind.py --run-dir <run_id目录> --questions ... --merge
    # 人工抽检样本（按 label 分层、固定 seed）
    python scripts/benchmark_judge_blind.py --run-dir <run_id目录> --spot-check 54

离线测试见 ``tests/unit/test_benchmark_judge_blind.py``；真实调用走
``RAG_BENCHMARK_LIVE=1`` 门控（与实测 runner 同一纪律）。
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

SPOT_CHECK_SEED = 42
SPOT_CHECK_MIN_FRACTION = 0.15
JUDGE_ATTEMPTS = 3

#: 合法 ``{"correct": null}`` 判定的返回标记（RCB §3.6）：judge 明确表示无法
#: 判定 → 记 ``judge_correct: null``、计 ``indeterminate``、不算失败、不重试；
#: 网络错误与非法 JSON 仍按失败重试。
VERDICT_NULL = "indeterminate"

_SYSTEM_PROMPT = (
    "你是检索基准测试的严格判定器。给定问题、参考答案与候选答案，"
    "判断候选答案是否正确回答了问题（以参考答案为准，允许表述不同但语义一致；"
    "候选答案补充参考答案之外的正确细节不减分，与参考答案矛盾或含编造关键信息即错）。"
    "只输出一行 JSON：{\"correct\": true} 或 {\"correct\": false}；"
    "若参考答案与候选答案无法比较（如候选为拒答而问题可答），输出 {\"correct\": false}；"
    "若因信息不足确实无法判定，输出 {\"correct\": null}。不要输出其他内容。"
)


def _parse_verdict_ex(text: str) -> tuple[bool | None, bool]:
    """解析 judge 回复，返回 ``(verdict, legal_null)``。

    - ``True`` / ``False`` → ``(布尔, False)``；
    - 合法 ``{"correct": null}`` → ``(None, True)``（RCB §3.6，不重试、不算失败）；
    - 缺 ``correct`` 键 / 非布尔非法值 / 无 JSON / JSON 解析失败 → ``(None, False)``
      （重试后记失败）。
    """
    match = re.search(r"\{[^{}]*\}", text, re.DOTALL)
    if match is None:
        return None, False
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None, False
    value = payload.get("correct")
    if isinstance(value, bool):
        return value, False
    if "correct" in payload and value is None:
        return None, True
    return None, False


def _parse_verdict(text: str) -> bool | None:
    """从 judge 回复解析 ``correct`` 布尔；不可解析（含合法 null）返回 ``None``。"""
    return _parse_verdict_ex(text)[0]


def _judge_prompt(question: str, reference: str, answer: str) -> list[tuple[str, str]]:
    return [
        ("system", _SYSTEM_PROMPT),
        (
            "user",
            f"问题：{question}\n参考答案：{reference}\n候选答案：{answer}\n判定：",
        ),
    ]


def _load_questions(path: Path) -> dict[str, Mapping[str, Any]]:
    questions: dict[str, Mapping[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        questions[str(record["id"])] = record
    return questions


def _collect_stream(stream: Any) -> str:
    return "".join(stream)


def judge_one(llm: Any, question: str, reference: str, answer: str) -> bool | str | None:
    """单条盲判：``True`` / ``False`` / :data:`VERDICT_NULL`（合法 null）/
    ``None``（不可解析，调用方重试）。"""
    from libs.llm.base_llm import ChatMessage

    messages = [ChatMessage(role, content) for role, content in _judge_prompt(question, reference, answer)]
    verdict, legal_null = _parse_verdict_ex(_collect_stream(llm.chat_stream(messages)))
    return VERDICT_NULL if legal_null else verdict


def run_judging(
    llm: Any,
    entries: Sequence[Mapping[str, Any]],
    questions: Mapping[str, Mapping[str, Any]],
    verdicts_path: Path,
    *,
    concurrency: int = 4,
) -> dict[str, int]:
    """盲判全部未判定条目，逐条 append+flush（断点续跑）。返回计数。"""
    done: set[tuple[str, str, int]] = set()
    if verdicts_path.exists():
        for line in verdicts_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            done.add((str(record["label"]), str(record["question_id"]), int(record["round"])))
    pending = [
        e
        for e in entries
        if (str(e["label"]), str(e["question_id"]), int(e["round"])) not in done
    ]
    counts = {"total": len(entries), "already": len(entries) - len(pending), "judged": 0, "failed": 0}
    if not pending:
        return counts

    lock_work = list(pending)
    with verdicts_path.open("a", encoding="utf-8") as fh:

        def _work(entry: Mapping[str, Any]) -> None:
            nonlocal counts
            q = questions[str(entry["question_id"])]
            reference = str(q.get("reference_answer") or "")
            verdict: bool | str | None = None
            for attempt in range(JUDGE_ATTEMPTS):
                try:
                    verdict = judge_one(llm, str(entry["question"]), reference, str(entry["answer"]))
                except Exception:  # noqa: BLE001 网络瞬断重试（SB4 实证）
                    if attempt == JUDGE_ATTEMPTS - 1:
                        counts["failed"] += 1
                        return
                    time.sleep(2 * (attempt + 1))
                    continue
                if verdict is None:
                    continue  # 不可解析：重试（合法 null 是有效判定，见下）
                break  # 布尔或 VERDICT_NULL：有效判定，不重试（RCB §3.6）
            if verdict is None:
                counts["failed"] += 1
                return
            fh.write(
                json.dumps(
                    {
                        "label": entry["label"],
                        "question_id": entry["question_id"],
                        "round": entry["round"],
                        "judge_correct": None if verdict == VERDICT_NULL else bool(verdict),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            fh.flush()
            counts["judged"] += 1

        if concurrency <= 1:
            for entry in lock_work:
                _work(entry)
        else:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(_work, lock_work))
    return counts


def merge_scores(run_dir: Path, questions: Mapping[str, Mapping[str, Any]]) -> Path:
    """去盲合并：label → group（blind_key），只保留可答题（judge 语义限定）。

    合法 ``null``（indeterminate，RCB §3.6）原样传递：``judge_correct`` 为
    ``None`` 的行照写，由 runner ``apply_judge_scores`` / ``_binary_series``
    的 indeterminate 口径处理（不计 0 分、不进 McNemar 多数）。
    """
    blind_key = json.loads((run_dir / "blind_key.json").read_text(encoding="utf-8"))
    verdicts_path = run_dir / "judge_verdicts.jsonl"
    scores_path = run_dir / "judge_scores.jsonl"
    rows = []
    for line in verdicts_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        question = questions.get(str(record["question_id"]))
        if question is None or not bool(question.get("answerable")):
            continue  # 不可答题 judge_fn 本就不生效（§3.5）
        rows.append(
            {
                "question_id": record["question_id"],
                "group": blind_key[str(record["label"])],
                "round": int(record["round"]),
                "judge_correct": record["judge_correct"],
            }
        )
    scores_path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    return scores_path


def export_spot_check(run_dir: Path, sample_size: int) -> tuple[Path, Path]:
    """按 label 分层、固定 seed 抽取人工抽检样本（blind，含已判定的条目）。"""
    entries = [
        json.loads(line)
        for line in (run_dir / "blind_review.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    verdicts = {
        (str(json.loads(line)["label"]), str(json.loads(line)["question_id"]), int(json.loads(line)["round"]))
        for line in (run_dir / "judge_verdicts.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    judged = [
        e for e in entries if (str(e["label"]), str(e["question_id"]), int(e["round"])) in verdicts
    ]
    by_label: dict[str, list[Mapping[str, Any]]] = {}
    for entry in judged:
        by_label.setdefault(str(entry["label"]), []).append(entry)
    rng = random.Random(SPOT_CHECK_SEED)
    sample: list[Mapping[str, Any]] = []
    labels = sorted(by_label)
    base, extra = divmod(sample_size, len(labels))
    for index, label in enumerate(labels):
        pool = by_label[label]
        take = min(len(pool), base + (1 if index < extra else 0))
        sample.extend(rng.sample(sorted(pool, key=lambda e: (str(e["question_id"]), int(e["round"]))), take))
    sample_path = run_dir / "spot_check_sample.jsonl"
    sample_path.write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in sample), encoding="utf-8"
    )
    ids_path = run_dir / "spot_check_ids.json"
    ids_path.write_text(
        json.dumps(
            [[e["label"], e["question_id"], e["round"]] for e in sample], ensure_ascii=False, indent=1
        ),
        encoding="utf-8",
    )
    return sample_path, ids_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SB4 后置 D4 盲审 judge")
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--merge", action="store_true", help="去盲合并 → judge_scores.jsonl")
    parser.add_argument("--spot-check", type=int, default=0, help="抽取 N 条人工抽检样本")
    parser.add_argument("--limit", type=int, default=0, help="只判前 N 条（冒烟）")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--min-fraction", type=float, default=SPOT_CHECK_MIN_FRACTION)
    args = parser.parse_args(argv)

    run_dir = args.run_dir
    questions = _load_questions(args.questions)
    entries = [
        json.loads(line)
        for line in (run_dir / "blind_review.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # judge 语义只覆盖可答题（与 runner 内 judge_fn 一致）。
    entries = [e for e in entries if bool(questions.get(str(e["question_id"]), {}).get("answerable"))]
    if args.limit:
        entries = entries[: args.limit]

    if args.merge:
        scores_path = merge_scores(run_dir, questions)
        rows = scores_path.read_text(encoding="utf-8").splitlines()
        print(f"merge: {len(rows)} scores -> {scores_path}")
        return 0

    if args.spot_check:
        total_judgeable = len(
            [e for e in entries if bool(questions.get(str(e["question_id"]), {}).get("answerable"))]
        )
        minimum = max(1, int(total_judgeable * args.min_fraction))
        size = max(args.spot_check, minimum)
        sample_path, _ = export_spot_check(run_dir, size)
        print(f"spot-check sample: {size} -> {sample_path} (min {minimum} = {args.min_fraction:.0%})")
        return 0

    if os.environ.get("RAG_BENCHMARK_LIVE") != "1":
        print("RAG_BENCHMARK_LIVE=1 required for live judging", file=sys.stderr)
        return 2

    from core.settings import load_settings
    from libs.llm.llm_factory import LLMFactory

    llm = LLMFactory.create(load_settings())
    counts = run_judging(
        llm, entries, questions, run_dir / "judge_verdicts.jsonl", concurrency=args.concurrency
    )
    verdicts_path = run_dir / "judge_verdicts.jsonl"
    indeterminate = sum(
        1
        for line in verdicts_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and json.loads(line).get("judge_correct") is None
    )
    print(
        f"judging done: total={counts['total']} already={counts['already']} "
        f"judged={counts['judged']} failed={counts['failed']} indeterminate={indeterminate}"
    )
    return 0 if counts["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
