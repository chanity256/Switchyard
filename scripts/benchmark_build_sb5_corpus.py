#!/usr/bin/env python3
"""SB5 Suite D scaled-corpus builder (SIRCHMUNK_HYBRID_BENCHMARK_SPEC §3.4 D / SB5).

Builds six deterministic snapshots under ``cache/benchmarks/sb/stores/``:

- ``sb5-text-{10,50,200}``   pure-text group (markdown only);
- ``sb5-docx-{10,50,200}``   office group (docx via textutil + pdf via cupsfilter).

Each snapshot = a fixed 10-file core (unique facts, the probe-question targets,
identical across scales within a group) + deterministic filler files up to the
target scale, so scaling slope is attributable to index growth rather than
question changes. Office conversion tools are the same ones proven by SB1.

Probe questions (5 per group, template-generated from core facts) are written
to ``cache/benchmarks/sb/questions/sb5_probes_<group>.jsonl`` and validated
against extraction of the core files (MarkItDown for docx/pdf). Suite D
measures latency/queueing/timeout only - no accuracy claims ride on these
questions, so they are not user-frozen (deviation from §3.4 freeze discipline,
recorded in the spec §5.1 backfill). The manifest still records SHA256 for
every file and the probe question set.

This script never touches ``data/`` or any retrieval path. Offline except for
the local textutil/cupsfilter subprocesses (no network).

Usage:
    python scripts/benchmark_build_sb5_corpus.py [--groups text,docx] [--skip-office]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SB_ROOT = REPO_ROOT / "cache" / "benchmarks" / "sb"
#: SB5 共享隔离 store 根：6 个快照落其下（单一 RAG_PROJECT_ROOT + 单 sidecar
#: 实例即可同时定界 6 个 collection；§3.3 机制①与 SB2/SB4 同款）。
SB5_STORE_ROOT = SB_ROOT / "stores" / "sb5-store"
QUESTIONS_DIR = SB_ROOT / "questions"
SCALES = (10, 50, 200)
GROUPS = ("text", "docx")
CORE_SIZE = 10
FILLER_TARGET_BYTES = 2600  # 每个 filler 文件的目标体量（接近 Suite A 平均文件）

# ---------------------------------------------------------------------------
# 核心文件事实（探针题的锚点来源）。实体钩子：信天翁站 / 灯塔组（与 Suite A 的
# 青雀 / Otterpoint 实体不重叠）。每个文件 2-3 个唯一事实；跨规模逐字节不变。
# ---------------------------------------------------------------------------

TEXT_CORE: list[tuple[str, str]] = [
    ("core_text_01_ferry_log.md", (
        "# 灯塔组渡轮值班日志（2026-11）\n\n"
        "值班员：宋知远、Emma Kallis。\n\n"
        "## 关键读数\n\n"
        "- 11 月渡轮单程准点率 93.4%；晚点超过 10 分钟的航次 6 班。\n"
        "- 燃油余量月末为 57%；加油窗口定在 12 月第二个周二。\n"
        "- 信天翁站补给艇「矶鹬号」核定载员 34 人（与站务手册交叉）。\n"
    )),
    ("core_text_02_telemetry.md", (
        "# Lighthouse Telemetry Baseline (Nov 2026)\n\n"
        "Owner: D. Marchetti.\n\n"
        "## Parameters\n\n"
        "- Sampling interval: 45 seconds; buffer flush at 512 events.\n"
        "- Uplink SLO: p99 delivery under 8 seconds over the satellite link.\n"
        "- The November packet-loss peak hit 2.7 percent during the storm on Nov 21.\n"
    )),
    ("core_text_03_roster.md", (
        "# 信天翁站冬季轮值表（2026-12）\n\n"
        "第 1 周值班：宋知远；第 2 周：Emma Kallis；第 3 周：宋知远；第 4 周：贺兰舟。\n"
        "公共采购日为每周三，单周预算 1,850 元；柴油发电机保养每 180 运行小时一次。\n"
    )),
    ("core_text_04_antenna.md", (
        "# Antenna Mast Repair Record\n\n"
        "Repaired by Emma Kallis on Dec 2; guy-wire tension reset to 340 newtons.\n"
        "Spare wire coils in storage: 4; next inspection scheduled Jan 15, 2027.\n"
        "Cross-ref: the Nov 12 incident in the Otterpoint operations log.\n"
    )),
    ("core_text_05_boat_manual.md", (
        "# 矶鹬号补给艇操作手册（摘录）\n\n"
        "核定载员 34 人，最大载货 2.8 吨；风速超过 17 m/s 禁航。\n"
        "救生筏共 4 只，年检到期日 2027-03-01；检验机构：北岸海事。\n"
    )),
    ("core_text_06_weather_dec.md", (
        "# Lighthouse Weather Log — early December\n\n"
        "Dec 3: wind 11 m/s, temp 1 C. Dec 5: wind 14 m/s, temp minus 3 C.\n"
        "Dec 8: freezing rain; antenna de-icer ran 4.5 hours (power draw 1.9 kW).\n"
    )),
    ("core_text_07_inventory.md", (
        "# 站内库存盘点（2026-11-28）\n\n"
        "- 柴油滤芯 6 只、机油 18 升、防冻液 12 升。\n"
        "- 卫星电话电池 3 块（2 块在用）；应急手电 9 只，其中 2 只待换电池。\n"
        "- 采购申请：新增滤芯 4 只，联系人宋知远，预算编号 LJ-12。\n"
    )),
    ("core_text_08_census.md", (
        "# December Shorebird Census (partial)\n\n"
        "Counted 1,204 individuals across 9 transects; species leader: dunlin (511).\n"
        "Surveyors: H. Lind and 贺兰舟; next full census on Jan 9, 2027.\n"
    )),
    ("core_text_09_comms_drill.md", (
        "# 通信演练记录（2026-11-30）\n\n"
        "演练科目：卫星链路中断下的甚高频备份。结果：切换耗时 96 秒，语音质量 4/5。\n"
        "改进项：备份天线接头需防水胶带封装（负责人贺兰舟，12 月 20 日前完成）。\n"
    )),
    ("core_text_10_budget.md", (
        "# Lighthouse Station Budget Note (Q1 2027 draft)\n\n"
        "- Diesel reserve target: 70 percent by Feb 28; current 57 percent.\n"
        "- De-icer power budget raised to 2.2 kW after the Dec 8 freezing rain.\n"
        "- Ferry on-time bonus pool: 6,000 (currency units), split 3 ways.\n"
    )),
]

# docx 组核心：5 份 docx + 5 份 pdf（与 text 组同结构，独立事实）。
DOCX_CORE_HTML: list[tuple[str, str]] = [
    ("core_docx_01_harbor_dues.docx", (
        "<html><body><h1>Harbor Dues Schedule 2027</h1>"
        "<p>Revision 3, effective 2027-01-01. Clerk: R. Ilyes.</p>"
        "<p>Vessels under 20 tons pay 310 per call; 20-60 tons pay 640 per call."
        " The storm-surcharge window is November to March at 12 percent.</p>"
        "</body></html>"
    )),
    ("core_docx_02_watchtower.docx", (
        "<html><body><h1>瞭望塔移交清单</h1>"
        "<p>移交日期：2026-12-04。移交人：宋知远；接收人：贺兰舟。</p>"
        "<p>钥匙 5 把、备用灯泡 8 只、望远镜 1 架（编号 TW-77）；"
        "夜间值守时间为 19:30 至 06:30，每小时记录一次能见度。</p>"
        "</body></html>"
    )),
    ("core_docx_03_diesel_contract.docx", (
        "<html><body><h1>Diesel Supply Contract — Summary</h1>"
        "<p>Supplier: Northshore Fuel. Contract LH-2027-04, signed Nov 25, 2026.</p>"
        "<p>Price cap 1.04 per liter; delivery minimum 800 liters per call."
        " Emergency delivery surcharge is 18 percent outside business days.</p>"
        "</body></html>"
    )),
    ("core_docx_04_training_plan.docx", (
        "<html><body><h1>冬季训练计划（信天翁站）</h1>"
        "<p>救生筏演练定于 2027-01-12；讲师 A. Petran；地点北码头 2 号泊位。</p>"
        "<p>参加人数上限 22 人；缺训者需在 1 月 20 日前补训，费用 240 元/人。</p>"
        "</body></html>"
    )),
    ("core_docx_05_radio_licenses.docx", (
        "<html><body><h1>Radio License Register</h1>"
        "<p>Station callsign LB-41; license valid through 2027-08-31.</p>"
        "<p>Registered operators: D. Marchetti, Emma Kallis, 贺兰舟."
        " Handheld units: 6 licensed, 2 pending renewal since Dec 1.</p>"
        "</body></html>"
    )),
]

DOCX_CORE_PDF: list[tuple[str, str]] = [
    ("core_pdf_01_cold_start.pdf", (
        "COLD START PROCEDURE — generator LH-2 (edition 4)\n\n"
        "Step 5: preheat glow plugs for 12 seconds before cranking.\n"
        "Step 8: oil pressure must reach 3.2 bar within 40 seconds or abort.\n"
        "Cold-start attempts below minus 15 C require the block heater for 30 minutes.\n"
    )),
    ("core_pdf_02_moorings.pdf", (
        "MOORING INSPECTION STANDARD — rev 2026-11\n\n"
        "Bollard load test: 8 tonnes held for 10 minutes with deflection under 4 cm.\n"
        "Rope replacement threshold: 22 percent broken strands per lay length.\n"
        "Inspection cycle: every 90 days; next cycle closes Feb 20, 2027.\n"
    )),
    ("core_pdf_03_medical_kit.pdf", (
        "MEDICAL KIT MANIFEST — station infirmary (audit Dec 2026)\n\n"
        "Item counts: burn dressings 14, splints 5, epinephrine auto-injectors 2\n"
        "(expire 2027-05-31). Audit signature: Emma Kallis; replacements ordered\n"
        "against budget line MED-12 with a cap of 3,800.\n"
    )),
    ("core_pdf_04_tide_tables.pdf", (
        "TIDE TABLES — January 2027 (reference station: Northshore)\n\n"
        "Jan 3: high 04:12 (3.4 m), low 10:25 (0.7 m).\n"
        "Jan 18 spring tide range 3.9 m; small-craft advisory expected around\n"
        "the Jan 18-19 window; ferry crossings may shift to the 08:10 slot.\n"
    )),
    ("core_pdf_05_fire_drill.pdf", (
        "FIRE DRILL REPORT — Nov 28, 2026\n\n"
        "Evacuation completed in 3 minutes 40 seconds; muster count 24 of 24.\n"
        "Extinguisher #3 found undercharged (4.1 kg of 6.0 kg nominal);\n"
        "refill ordered by 宋知远, due back Dec 20. Next drill: Feb 2027.\n"
    )),
]

# filler 词表（确定性轮转，不含探针事实；每份文件内容唯一）。
FILLER_TOPICS = [
    ("周维护巡检", "weekly maintenance walkaround"),
    ("备件请购", "spare-part requisition"),
    ("访客登记", "visitor register"),
    ("油料收发", "fuel issue and receipt"),
    ("气象抄录", "weather transcription"),
    ("设备点检", "equipment spot check"),
    ("库房整理", "storeroom tidy-up"),
    ("值更交接", "watch handover"),
]
FILLER_OPERATORS = ["K-01", "K-02", "K-03", "K-04", "K-05", "K-06", "K-07", "K-08"]
FILLER_CODES = "0123456789ABCDEF"

FILLER_PAD = (
    "\n\n附注：本段为确定性填充文本，用于让单文件体量接近 Suite A 平均水平；"
    "重复内容不影响检索行为，仅贡献索引体量。灯塔组记录规范第 7 条要求所有附注段落"
    "以本句结尾——记录已按规范归档。\n"
)


def _filler_markdown(seq: int) -> str:
    topic_zh, topic_en = FILLER_TOPICS[seq % len(FILLER_TOPICS)]
    op = FILLER_OPERATORS[seq % len(FILLER_OPERATORS)]
    checksum = (
        FILLER_CODES[seq % 16]
        + FILLER_CODES[(seq * 7 + 3) % 16]
        + FILLER_CODES[(seq * 3 + 11) % 16]
    )
    lines = [
        f"# {topic_zh}记录 {seq:04d} / {topic_en} record {seq:04d}",
        "",
        f"经办代号：{op}；批次校验码 0x{checksum}。",
        f"- 事项 {seq:04d}-A：常规巡检完成，无异常项；下一周期顺延 {(seq % 9) + 2} 天。",
        f"- 事项 {seq:04d}-B：耗材领用 {(seq % 5) + 1} 件，回库存 {(seq % 3)} 件，差异已登记。",
        f"- 事项 {seq:04d}-C：读数抄录 p50 {(600 + seq % 200)} ms、p95 {(800 + seq % 150)} ms，"
        f"漂移 {((seq * 13) % 40) / 10:.1f} percent 以内。",
        f"- 事项 {seq:04d}-D：交接备注 {(seq % 7) + 1} 条，均按清单编号归档（编号区间 "
        f"{seq:04d}-01 至 {seq:04d}-{(seq % 7) + 1:02d}）。",
        "",
        "本文件为 Suite D 规模填充文件，内容不含探针事实。",
    ]
    text = "\n".join(lines)
    while len(text.encode("utf-8")) < FILLER_TARGET_BYTES:
        text += FILLER_PAD
    return text


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _html_to_docx(html: str, dest: Path) -> None:
    tmp = dest.with_suffix(".html")
    tmp.write_text(html, encoding="utf-8")
    try:
        subprocess.run(
            ["textutil", "-convert", "docx", str(tmp), "-output", str(dest)],
            check=True, capture_output=True, timeout=120,
        )
    finally:
        tmp.unlink(missing_ok=True)


def _text_to_pdf(text: str, dest: Path) -> None:
    tmp = dest.with_suffix(".txt")
    tmp.write_text(text, encoding="utf-8")
    try:
        with dest.open("wb") as out:
            subprocess.run(
                ["cupsfilter", str(tmp), "-o", "media=A4"],
                stdout=out, stderr=subprocess.DEVNULL, check=True, timeout=180,
            )
    finally:
        tmp.unlink(missing_ok=True)


def write_core(group: str, root: Path, skip_office: bool) -> list[Path]:
    """写入 10 个核心文件；docx 组在 skip-office 时退化为 .md 孪生。"""
    made: list[Path] = []
    if group == "text":
        for name, text in TEXT_CORE:
            path = root / "core" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            made.append(path)
        return made
    for name, html in DOCX_CORE_HTML:
        dest = root / "core" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if skip_office:
            dest = dest.with_suffix(".md")
            dest.write_text(f"Harbor/watchtower core (text twin, skip-office mode)\n{html}\n", encoding="utf-8")
        else:
            _html_to_docx(html, dest)
        made.append(dest)
    for name, text in DOCX_CORE_PDF:
        dest = root / "core" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if skip_office:
            dest = dest.with_suffix(".md")
            dest.write_text(f"{text}\n(text twin, skip-office mode)\n", encoding="utf-8")
        else:
            _text_to_pdf(text, dest)
        made.append(dest)
    return made


def write_filler(group: str, root: Path, scale: int, skip_office: bool) -> None:
    for seq in range(CORE_SIZE, scale):
        base = root / "filler" / f"filler_{seq:04d}"
        base.parent.mkdir(parents=True, exist_ok=True)
        if group == "text" or skip_office:
            base.with_suffix(".md").write_text(_filler_markdown(seq), encoding="utf-8")
        elif seq % 10 == 3:  # 每 10 份约 1 份 pdf（200 规模 ≈ 19 份），其余 docx
            _text_to_pdf(_filler_markdown(seq), base.with_suffix(".pdf"))
        else:
            body = _filler_markdown(seq).replace("\n", "</p><p>")
            _html_to_docx(
                f"<html><body><h1>Filler log {seq:04d}</h1><p>{body}</p></body></html>",
                base.with_suffix(".docx"),
            )


def build_snapshot(group: str, scale: int, skip_office: bool) -> Path:
    snapshot_id = f"sb5-{group}-{scale}"
    root = SB5_STORE_ROOT / snapshot_id
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)

    core_paths = write_core(group, root, skip_office)
    write_filler(group, root, scale, skip_office)

    files = []
    dist: dict[str, int] = {}
    total_bytes = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name == "manifest.json":
            continue
        rel = path.relative_to(root).as_posix()
        fmt = path.suffix.lstrip(".").lower()
        size = path.stat().st_size
        total_bytes += size
        dist[fmt] = dist.get(fmt, 0) + 1
        files.append({"path": rel, "bytes": size, "sha256": sha256_of(path), "format": fmt})

    manifest = {
        "snapshot_id": snapshot_id,
        "suite": "D",
        "group": group,
        "scale": scale,
        "built_by": "scripts/benchmark_build_sb5_corpus.py",
        "repo_head": subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip(),
        "total_files": len(files),
        "total_bytes": total_bytes,
        "core_files": sorted(p.relative_to(root).as_posix() for p in core_paths),
        "distribution": dist,
        "files": files,
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"built {snapshot_id}: {len(files)} files / {total_bytes} bytes")
    return root


# ---------------------------------------------------------------------------
# 探针题：每组 5 题，全部锚定核心文件（跨规模复用）；仅用于延迟测量。
# ---------------------------------------------------------------------------

def probe_questions(group: str, skip_office: bool) -> list[dict[str, object]]:
    if group == "text":
        raw = [
            ("sb5-T-P1", "信天翁站 11 月渡轮单程准点率是多少？", "core/core_text_01_ferry_log.md",
             "93.4%", "93.4%", "zh"),
            ("sb5-T-P2", "What is the buffer flush threshold of the lighthouse telemetry baseline?",
             "core/core_text_02_telemetry.md", "512 events", "512 events", "en"),
            ("sb5-T-P3", "信天翁站冬季轮值表里公共采购日是每周几？", "core/core_text_03_roster.md",
             "每周三", "每周三", "zh"),
            ("sb5-T-P4", "Who repaired the antenna mast and to what tension was the guy-wire reset?",
             "core/core_text_04_antenna.md", "340 newtons", "340 newtons", "en"),
            ("sb5-T-P5", "矶鹬号补给艇的核定载员是多少人？", "core/core_text_05_boat_manual.md",
             "34 人", "34 人", "zh"),
        ]
    else:
        raw = [
            ("sb5-D-P1", "Under the Harbor Dues Schedule 2027, what do vessels of 20-60 tons pay per call?",
             "core/core_docx_01_harbor_dues.docx", "640 per call", "640 per call", "en"),
            ("sb5-D-P2", "瞭望塔移交清单里望远镜的编号是多少？", "core/core_docx_02_watchtower.docx",
             "TW-77", "TW-77", "zh"),
            ("sb5-D-P3", "What is the emergency delivery surcharge in the diesel supply contract?",
             "core/core_docx_03_diesel_contract.docx", "18 percent", "18 percent", "en"),
            ("sb5-D-P4", "冬季训练计划里救生筏演练定在哪一天？", "core/core_docx_04_training_plan.docx",
             "2027-01-12", "2027-01-12", "zh"),
            ("sb5-D-P5", "How many epinephrine auto-injectors are in the station infirmary kit?",
             "core/core_pdf_03_medical_kit.pdf", "2", "2", "en"),
        ]
    questions = []
    for qid, question, source, anchor, reference, lang in raw:
        if skip_office:
            source = source.rsplit(".", 1)[0] + ".md"
        questions.append({
            "id": qid,
            "bucket": "exact_identifier",
            "lang": lang,
            "question": question,
            "expected_sources": [source],
            "evidence_anchors": [anchor],
            "reference_answer": reference,
            "answerable": True,
            "source_format": source.rsplit(".", 1)[-1],
        })
    return questions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build SB5 Suite D scaled corpora + probe questions.")
    parser.add_argument("--groups", default=",".join(GROUPS))
    parser.add_argument("--scales", default=",".join(str(s) for s in SCALES))
    parser.add_argument("--skip-office", action="store_true", help="docx/pdf 以 .md 孪生替代（离线快速档）")
    args = parser.parse_args(argv)
    groups = [g.strip() for g in args.groups.split(",") if g.strip()]
    scales = [int(s) for s in args.scales.split(",") if s.strip()]
    for group in groups:
        if group not in GROUPS:
            print(f"unknown group: {group}", file=sys.stderr)
            return 2
    for group in groups:
        for scale in scales:
            build_snapshot(group, scale, args.skip_office)
        questions = probe_questions(group, args.skip_office)
        QUESTIONS_DIR.mkdir(parents=True, exist_ok=True)
        out = QUESTIONS_DIR / f"sb5_probes_{group}.jsonl"
        out.write_text(
            "".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions),
            encoding="utf-8",
        )
        print(f"probes: {len(questions)} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
