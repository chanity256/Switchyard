#!/usr/bin/env python3
"""SB1 corpus snapshot builder (SIRCHMUNK_HYBRID_BENCHMARK_SPEC §3.4 / §5 SB1).

Builds the D6-a public-corpus snapshot under
``cache/benchmarks/sb/stores/<snapshot_id>/``:

- ``repo/``       selected repository docs + code (public, committed files);
- ``samples/``    self-built zh/en markdown, xlsx table, docx and pdf samples
                  (deterministic content, unique facts as retrieval targets);
- ``d1_delta/``   Suite C (SB6, gated) D1 increment: 10 new + 5 modified files
                  whose content answers only the ΔQ question set;
- ``manifest.json`` per-file SHA256 / size / format / lang + distribution.

Offline and deterministic: the same code always regenerates byte-identical
sample files. Repo files are copied as-is. This script never touches
``data/`` or any retrieval path.

Usage:
    python scripts/benchmark_build_sb_corpus.py [--snapshot-id ID] [--skip-office]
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
DEFAULT_SNAPSHOT_ID = "sb1-public-20261205"

# 代码 / 配置文件以「代码围栏孪生 .md」进入快照（SB2 勘误 #19：摄取管线按
# 双登记约束不支持 .py / .yaml；孪生内容逐字节含原文，expected_sources 与
# 摄取 metadata 均指向孪生路径，两侧文件集合对称）。原文件不进快照。
CODE_TWIN_EXTENSIONS = {".py", ".yaml", ".yml"}

REPO_FILES: list[str] = [
    "AGENTS.md",
    "README.md",
    "config/settings.yaml",
    "docs/MOC.md",
    "docs/reference/USAGE_GUIDE.md",
    "docs/frozen/01_DEV_SPEC_frozen.md",
    "docs/frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md",
    "docs/frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md",
    "docs/frozen/05_SIRCHMUNK_EXTENSION_SPEC_frozen.md",
    "docs/frozen/06_WEBUI_CHAT_SPEC_frozen.md",
    "docs/frozen/13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md",
    "docs/frozen/16_ROOT_ANCHOR_SPEC_frozen.md",
    "docs/frozen/18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md",
    "docs/frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md",
    "docs/frozen/20_CROSS_ENCODER_RERANKER_SPEC_frozen.md",
    "docs/frozen/21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md",
    "docs/frozen/22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md",
    "docs/frozen/24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md",
    "src/core/settings.py",
    "src/core/project_root.py",
    "src/core/query_engine/hybrid_search.py",
    "src/libs/agentic_search/path_guard.py",
    "src/libs/agentic_search/http_backend.py",
    "src/ingestion/pipeline.py",
]

# ---------------------------------------------------------------------------
# Self-built samples：内容确定、事实唯一（题目锚点的来源）。
# 实体钩子：青雀计划（zh）、Otterpoint（en）、K7 探针（跨文档）。
# ---------------------------------------------------------------------------

SAMPLE_MEETING_ZH = """# 青雀项目第四季度例会纪要（2026-12-01）

与会：林晚舟、苏砚、Kestrel、方鹤鸣。

## 决议

1. 青雀索引服务第四季度的并发预算定为 32 路回落到 24 路的弹性区间，触发阈值是 P95 延迟 850 毫秒。
2. 苏砚负责的「砚台」缓存层在 11 月 28 日上线，命中率首周为 71.4%，目标是 12 月底前达到 78%。
3. 方鹤鸣的迁徙方案（代号「候鸟-7」）预算上调至 46 万元，交付窗口顺延到 2027 年 1 月 15 日。
4. Kestrel 汇报的探针鸟 K7 于 2026-12-05 放飞，飞行编号 42，目的地雷克雅未克，信物黄铜罗盘（与 canary_note.md 交叉）。

## 风险

- 候鸟-7 的供应商报价含 3% 的汇率浮动条款。
- 砚台缓存层在 macOS 上的日志目录会随日期切分，需在 12 月 20 日前补清理任务。
"""

SAMPLE_POSTMORTEM_ZH = """# 候鸟-7 预研复盘（方鹤鸣，2026-11-20）

## 背景

候鸟-7 是青雀项目的跨区迁徙子计划，预研在雷克雅未克试点。试点期 9 月 2 日至 11 月 18 日。

## 数据

- 试点覆盖 412 只候鸟，其中佩戴信物环的 37 只。
- 平均单程耗时 9.6 天，最快的一只（编号 R-1024）用了 7 天 3 小时。
- 罗盘失效率 2.9%，全部发生在雨天。

## 结论与移交

1. 试点结论移交林晚舟，例会决议见《青雀项目第四季度例会纪要》。
2. 供应商短名单保存在 q4_procurement.xlsx 的「供应商」工作表，报价最低的是北纬供应链。
3. 失效率数据与英文月报 otterpoint_monthly_nov.md 的 November 湿度记录交叉验证。
"""

SAMPLE_MISSION_LOG_EN = """# Otterpoint Station — Monthly Operations Log (November 2026)

Keepers: M. Okafor, L. Vance.

## Key readings

- Average humidity in November: 78.2 percent; rain days: 19.
- Station generator ran 142 hours; diesel reserve at month end: 61 percent.
- The brass compass calibration for probe bird K7 was signed off on Nov 30
  by M. Okafor (cross-ref: the Kestrel item in the Chinese Q4 meeting notes).

## Incidents

- Nov 12: antenna mast guy-wire snapped; repaired same day by L. Vance.
- Nov 24: otter census counted 412 individuals along the estuary, matching
  the Reykjavik pilot census figure recorded in the Chinese postmortem doc.

## Looking ahead

December focus: replacing the north fence battery bank (estimated 18 kWh).
"""

SAMPLE_TECH_BRIEF_EN = """# Atlas Indexer — Design Brief (internal draft 2.3)

The Atlas Indexer keeps an inverted index over expedition documents.

## Parameters

- Commit interval: 900 seconds; compaction triggers at 64 MB.
- The default fanout is 16 shards, each capped at 250k postings.
- Latency SLO: p99 lookup under 12 ms on the reference laptop.

## Relations

- Atlas consumes the humidity and census exports produced at Otterpoint
  Station (see the monthly operations log).
- Shard count 16 was chosen after the Qingque (青雀) team measured throughput
  at 12, 16 and 24 shards; the 24-shard run regressed 9 percent.
"""

SAMPLE_TABLE_TITLE = "Q4 procurement and metrics"
SAMPLE_XLSX_SHEETS = {
    "供应商": [
        ["排名", "供应商名称", "报价（万元）", "交期（天）", "备注"],
        [1, "北纬供应链", 41.2, 45, "含汇率浮动条款 3%"],
        [2, "岬角精密", 43.8, 38, "预付 30%"],
        [3, "南屿工业", 44.5, 52, "需二次比价"],
    ],
    "缓存指标": [
        ["周", "砚台缓存命中率", "P95 延迟（ms）"],
        ["W48", 0.714, 812],
        ["W49", 0.738, 846],
    ],
}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_samples(root: Path, skip_office: bool) -> list[Path]:
    """root = 快照的 samples/ 目录；zh / en 子目录与 office 文件直接落其下。"""
    made: list[Path] = []
    zh = root / "zh"
    en = root / "en"
    _write(zh / "q4_meeting_notes.md", SAMPLE_MEETING_ZH)
    _write(zh / "migratory_bird_postmortem.md", SAMPLE_POSTMORTEM_ZH)
    _write(en / "otterpoint_monthly_nov.md", SAMPLE_MISSION_LOG_EN)
    _write(en / "atlas_indexer_brief.md", SAMPLE_TECH_BRIEF_EN)
    made += [zh / "q4_meeting_notes.md", zh / "migratory_bird_postmortem.md",
             en / "otterpoint_monthly_nov.md", en / "atlas_indexer_brief.md"]
    if skip_office:
        return made

    # xlsx：openpyxl 确定性生成（工作表与单元格内容固定）。
    from openpyxl import Workbook

    xlsx_path = root / "q4_procurement.xlsx"
    wb = Workbook()
    wb.remove(wb.active)
    for sheet, rows in SAMPLE_XLSX_SHEETS.items():
        ws = wb.create_sheet(sheet)
        for row in rows:
            ws.append(row)
    wb.save(xlsx_path)
    made.append(xlsx_path)

    # docx：固定 HTML → textutil（macOS 自带）；失败不阻塞（题目校验兜底）。
    docx_path = root / "atlas_operations_handbook.docx"
    html_path = docx_path.with_suffix(".html")
    _write(html_path, (
        "<html><body><h1>Atlas Operations Handbook</h1>"
        "<p>Handbook revision 7, effective 2026-10-01. Owner: M. Okafor.</p>"
        "<h2>Chapter 3 — Generator Protocol</h2>"
        "<p>The station generator must be serviced every 220 running hours; "
        "log entries go to the monthly operations log keeper.</p>"
        "<h2>Chapter 4 — Compass Custody</h2>"
        "<p>The brass compass of probe bird K7 is checked out only against "
        "signature number 2214; custody transfers require both keepers.</p>"
        "</body></html>"
    ))
    try:
        subprocess.run(
            ["textutil", "-convert", "docx", str(html_path), "-output", str(docx_path)],
            check=True, capture_output=True, timeout=60,
        )
        made.append(docx_path)
    finally:
        html_path.unlink(missing_ok=True)

    # pdf：cupsfilter text→pdf（macOS 自带）；失败不阻塞。
    pdf_path = root / "expedition_field_manual.pdf"
    txt_path = pdf_path.with_suffix(".txt")
    _write(txt_path, (
        "EXPEDITION FIELD MANUAL — edition 11 (public sample)\n\n"
        "Section 5.2 Cold-weather compass care:\n"
        "Keep the brass compass between minus 10 and plus 40 degrees Celsius.\n"
        "Below minus 10 the needle damping fluid thickens and readings drift.\n\n"
        "Section 7.1 Radio check-in schedule:\n"
        "Field teams check in on channel 9 at 07:10 and 19:10 local time.\n"
        "A missed evening check-in triggers search after 24 hours.\n"
    ))
    try:
        subprocess.run(
            ["cupsfilter", str(txt_path), "-o", "media=A4"],
            stdout=(pdf_path.open("wb")), stderr=subprocess.DEVNULL,
            check=True, timeout=120,
        )
        made.append(pdf_path)
    finally:
        txt_path.unlink(missing_ok=True)
    return made


# ---------------------------------------------------------------------------
# Suite C（SB6 门控）D1 增量：10 新增 + 5 修改。ΔQ 只能由这些内容回答。
# ---------------------------------------------------------------------------

D1_NEW_FILES: dict[str, str] = {
    "d1_delta/new/reindeer_census_2026.md": (
        "# Reindeer Census 2026\n\n"
        "The 2026 highland census counted 1,876 reindeer; median herd size 43.\n"
        "Lead surveyor: T. Halldors. Instrument: GPS collar batch C-9.\n"
    ),
    "d1_delta/new/harbor_draft_2027.md": (
        "# Harbor Dredging Draft 2027\n\n"
        "Planned dredge volume: 52,000 cubic meters; window: March to May 2027.\n"
        "Budget line HD-27; contact engineer R. Ilyes.\n"
    ),
    "d1_delta/new/aurora_schedule.md": (
        "# Aurora Station Viewing Schedule\n\n"
        "Peak viewing nights: January 9-14; backup nights January 21-23.\n"
        "Reservations open December 20 at 09:00; cap 44 guests per night.\n"
    ),
    "d1_delta/new/snowline_dataset_card.md": (
        "# Snowline Dataset Card (v2)\n\n"
        "Coverage winters 2001-2025; 1,102 station-years; gap fill method: kriging.\n"
        "Citation format: Snowline v2 (2026). License: CC-BY-4.0.\n"
    ),
    "d1_delta/new/kitchen_rota_dec.md": (
        "# December Kitchen Rota\n\n"
        "Week 1 duty cook: P. Aalto; Week 2: S. Nwosu; Week 3: P. Aalto; Week 4: H. Lind.\n"
        "Shared shopping day is Monday; budget 2,400 per week.\n"
    ),
    "d1_delta/new/ferry_winter_timetable.md": (
        "# Winter Ferry Timetable (effective Dec 15)\n\n"
        "Crossing 07:30 and 16:45 daily; duration 55 minutes; capacity 88 passengers.\n"
        "Storm threshold for cancellation: sustained wind over 21 m/s.\n"
    ),
    "d1_delta/new/battery_bank_plan.md": (
        "# North Fence Battery Bank Replacement Plan\n\n"
        "Bank capacity 18 kWh, LiFePO4 cells; install window Dec 27-29.\n"
        "Owner: L. Vance; electrician: F. Brandt. Cost cap 61,000.\n"
    ),
    "d1_delta/new/lichen_survey.md": (
        "# Lichen Survey — South Ridge\n\n"
        "Nine plots; indicator species: Xanthoria parietina density up 12 percent.\n"
        "Surveyor: J. Kettunen; next resurvey October 2027.\n"
    ),
    "d1_delta/new/comms_upgrade_rfp.md": (
        "# Comms Upgrade RFP 2026-11\n\n"
        "Require 99.5 percent uptime at -25 C; bids close January 8, 2027.\n"
        "Reference the Atlas Indexer shard study for load figures.\n"
    ),
    "d1_delta/new/first_aid_refresher.md": (
        "# First Aid Refresher — December Session\n\n"
        "Session Dec 11, 13:00-16:00, instructor A. Petran; room B.\n"
        "Bring the pocket mask from kit 7; certification valid 24 months.\n"
    ),
}

D1_MODIFIED_FILES: dict[str, tuple[str, str]] = {
    # D1 的「修改」副本统一落 d1_delta/modified/（不覆盖 D0 原件）；
    # ΔQ 的 expected_sources 指向这些修改副本（SB6 触发时按清单替换 D0 版本）。
    "d1_delta/modified/q4_meeting_notes.md": (
        "# 青雀项目第四季度例会纪要（2026-12-01，12-08 修订）\n\n"
        "与会：林晚舟、苏砚、Kestrel、方鹤鸣。\n\n"
        "## 决议\n\n"
        "1. 青雀索引服务第四季度的并发预算定为 32 路回落到 24 路的弹性区间，触发阈值是 P95 延迟 850 毫秒。\n"
        "2. 苏砚负责的「砚台」缓存层在 11 月 28 日上线，命中率首周为 71.4%，12 月 8 日修订：目标提前到 12 月 15 日达到 78%。\n"
        "3. 方鹤鸣的迁徙方案（代号「候鸟-7」）预算上调至 46 万元，交付窗口顺延到 2027 年 1 月 15 日。\n"
        "4. Kestrel 汇报的探针鸟 K7 于 2026-12-05 放飞，飞行编号 42，目的地雷克雅未克，信物黄铜罗盘。\n"
        "5.（12-08 新增）青雀与 Atlas 团队联合排期：索引合训定在 2027 年 1 月 6 日，地点 B2 机房。\n"
    ),
    "d1_delta/modified/otterpoint_monthly_nov.md": (
        "# Otterpoint Station — Monthly Operations Log (November 2026, revised Dec 6)\n\n"
        "Keepers: M. Okafor, L. Vance.\n\n"
        "## Key readings\n\n"
        "- Average humidity in November: 78.2 percent; rain days: 19.\n"
        "- Station generator ran 142 hours; diesel reserve at month end: 61 percent.\n"
        "- The brass compass calibration for probe bird K7 was signed off on Nov 30\n"
        "  by M. Okafor (cross-ref: the Kestrel item in the Chinese Q4 meeting notes).\n"
        "- (Dec 6 revision) November generator service due date moved to 220 running\n"
        "  hours from the previous 200-hour interval, per handbook chapter 3.\n"
        "\n## Incidents\n\n"
        "- Nov 12: antenna mast guy-wire snapped; repaired same day by L. Vance.\n"
        "- Nov 24: otter census counted 412 individuals along the estuary.\n"
        "\n## Looking ahead\n\n"
        "December focus: replacing the north fence battery bank (estimated 18 kWh).\n"
    ),
    "d1_delta/modified/atlas_indexer_brief.md": (
        "# Atlas Indexer — Design Brief (internal draft 2.4)\n\n"
        "The Atlas Indexer keeps an inverted index over expedition documents.\n\n"
        "## Parameters\n\n"
        "- Commit interval: 900 seconds; compaction triggers at 64 MB.\n"
        "- The default fanout is 16 shards, each capped at 250k postings.\n"
        "- Latency SLO: p99 lookup under 12 ms on the reference laptop.\n"
        "- (draft 2.4) Compaction will move to 96 MB after the January 6 joint\n"
        "  drill with the Qingque team in machine room B2.\n\n"
        "## Relations\n\n"
        "- Atlas consumes the humidity and census exports produced at Otterpoint\n"
        "  Station (see the monthly operations log).\n"
        "- Shard count 16 was chosen after the Qingque (青雀) team measured throughput\n"
        "  at 12, 16 and 24 shards; the 24-shard run regressed 9 percent.\n"
    ),
    "d1_delta/modified/procurement_note.md": (
        "# Procurement Note (updated Dec 7)\n\n"
        "Rank 1 supplier remains 北纬供应链 at 41.2 万元; delivery now 42 days\n"
        "(was 45) after the December 7 renegotiation. Rank 2 岬角精密 unchanged.\n"
    ),
    "d1_delta/modified/weather_station_log.md": (
        "# Weather Station Log — December entries\n\n"
        "Dec 5: wind 14 m/s, temp minus 3 C.\n"
        "Dec 7: wind 23 m/s sustained — ferry crossings that day were cancelled\n"
        "under the 21 m/s storm threshold (see winter timetable).\n"
    ),
}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def classify(path: Path, rel: str) -> tuple[str, str]:
    """(format, lang) 粗分类：格式按扩展名，语言按目录约定。"""
    fmt = path.suffix.lstrip(".").lower() or "bin"
    if rel.startswith("repo/"):
        lang = "code" if fmt == "py" else "zh-en-mixed"
    elif "/zh/" in rel or rel.startswith("d1_delta/new/kitchen") is False and "青雀" in rel:
        lang = "zh"
    elif "/en/" in rel:
        lang = "en"
    else:
        lang = "en"
    return fmt, lang


def build_snapshot(snapshot_id: str, skip_office: bool) -> Path:
    root = REPO_ROOT / "cache" / "benchmarks" / "sb" / "stores" / snapshot_id
    if root.exists():
        shutil.rmtree(root)
    entries: list[dict[str, object]] = []

    for rel in REPO_FILES:
        src = REPO_ROOT / rel
        if not src.exists():
            print(f"skip missing repo file: {rel}", file=sys.stderr)
            continue
        if Path(rel).suffix.lower() in CODE_TWIN_EXTENSIONS:
            text = src.read_text(encoding="utf-8")
            lang = Path(rel).suffix.lstrip(".")
            dest = root / "repo" / f"{rel}.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(
                f"# Source twin: `{rel}`\n\n"
                f"Verbatim copy of `{rel}` (ingested as markdown; see SB2 erratum #19).\n\n"
                f"```{lang}\n{text}```\n",
                encoding="utf-8",
            )
        else:
            dest = root / "repo" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
        entries.append(dest.relative_to(root).as_posix())

    for made in build_samples(root / "samples", skip_office):
        entries.append(made.relative_to(root).as_posix())

    for rel, text in D1_NEW_FILES.items():
        _write(root / rel, text)
        entries.append(rel)
    for rel, text in D1_MODIFIED_FILES.items():
        _write(root / rel, text)
        entries.append(rel)

    files = []
    dist: dict[str, int] = {}
    total_bytes = 0
    for rel in sorted(entries):
        path = root / rel
        fmt, lang = classify(path, rel)
        size = path.stat().st_size
        total_bytes += size
        key = f"{fmt}/{lang}"
        dist[key] = dist.get(key, 0) + 1
        files.append({"path": rel, "bytes": size, "sha256": sha256_of(path), "format": fmt, "lang": lang})

    manifest = {
        "snapshot_id": snapshot_id,
        "built_by": "scripts/benchmark_build_sb_corpus.py",
        "repo_head": subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip(),
        "total_files": len(files),
        "total_bytes": total_bytes,
        # Suite A/SB2 在 D0 上运行（不含 Suite C 的 D1 增量）；SB6 触发时
        # 先原样摄取 D0，再按 d1_delta/ 增量摄取（modified 副本按清单替换）。
        "d0_subset_excludes": ["d1_delta/"],
        "distribution": dist,
        "files": files,
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in manifest.items() if k != "files"}, ensure_ascii=False, indent=2))
    print(f"snapshot at {root}")
    return root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build SB1 public corpus snapshot.")
    parser.add_argument("--snapshot-id", default=DEFAULT_SNAPSHOT_ID)
    parser.add_argument("--skip-office", action="store_true", help="skip xlsx/docx/pdf generation")
    args = parser.parse_args(argv)
    build_snapshot(args.snapshot_id, args.skip_office)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
