"""One-off, read-only diagnostic for slow Trace pages (Ingestion / Query Traces).

Measures, with no writes to the repo:
  Part 1  trace file & record census (sizes, the giant record, which stage bloats it)
  Part 2  backend cost: TraceService load/list/get + Pydantic detail serialization
  Part 3  browser-side simulation: JSON.parse of detail + StageList's JSON.stringify

Run:  .venv/bin/python diagnose_trace_perf.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

TRACES_DIR = ROOT / "logs" / "traces"


def timed(label: str, fn) -> object:
    start = time.perf_counter()
    result = fn()
    elapsed = (time.perf_counter() - start) * 1000
    print(f"  {label:<58s} {elapsed:>9.1f} ms")
    return result


def main() -> None:
    # ---------- Part 1: census ----------
    print("=" * 78)
    print("Part 1  trace file & record census")
    print("=" * 78)
    all_records: list[tuple[Path, int, dict]] = []
    for path in sorted(TRACES_DIR.glob("traces-*.jsonl")):
        lines = path.read_text(encoding="utf-8").splitlines()
        print(f"  {path.name:<28s} {path.stat().st_size/1024:>9.1f} KB  {len(lines):>4d} lines")
        for i, line in enumerate(lines):
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and record.get("trace_id"):
                all_records.append((path, i, record))

    all_records.sort(key=lambda item: len(json.dumps(item[2])), reverse=True)
    print(f"\n  top records by serialized size:")
    for path, lineno, record in all_records[:5]:
        print(
            f"    {len(json.dumps(record))/1024:>9.1f} KB  {record.get('trace_type'):<9s} "
            f"{str(record.get('trace_id'))[:12]}  {path.name}:{lineno + 1}  "
            f"{(record.get('metadata') or {}).get('source_path') or (record.get('metadata') or {}).get('query')}"
        )

    giant_path, giant_lineno, giant = all_records[0]
    print(f"\n  stage breakdown of the largest record ({giant_path.name}:{giant_lineno + 1}):")
    stage_sizes = sorted(
        (
            (str(stage.get("stage")), len(json.dumps(stage.get("details") or {})) / 1024)
            for stage in giant.get("stages") or []
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    for name, kb in stage_sizes[:8]:
        print(f"    {kb:>9.1f} KB  {name}")
    print(f"    {sum(kb for _, kb in stage_sizes):>9.1f} KB  total across {len(stage_sizes)} stages")

    # ---------- Part 2: backend ----------
    print()
    print("=" * 78)
    print("Part 2  backend cost (TraceService + Pydantic, as the API endpoints do it)")
    print("=" * 78)
    from observability.dashboard.services.trace_service import TraceService

    service = TraceService(TRACES_DIR)

    timed("cold  _load() (parse every day file)", lambda: service._load())
    timed("warm  _load() (all files cached)", lambda: service._load())
    timed("warm  list_traces('query')", lambda: service.list_traces("query"))
    timed("warm  list_traces('ingestion')", lambda: service.list_traces("ingestion"))
    giant_id = str(giant.get("trace_id"))
    timed("warm  get_trace(giant_id) (linear scan)", lambda: service.get_trace(giant_id))

    # Simulate re-parse of the file holding the giant record (happens whenever its mtime/size changes).
    text = giant_path.read_text(encoding="utf-8")
    timed(f"re-parse {giant_path.name} ({len(text)/1024/1024:.1f} MB)", lambda: TraceService._parse(text))

    # Detail endpoint: Pydantic validation + JSON encoding, like GET /traces/{id}.
    from api.schemas.traces import StageRecord, TraceSummary

    def build_detail_json() -> str:
        summary = TraceSummary.from_record(giant)
        stages = [StageRecord(**stage) for stage in giant.get("stages") or []]
        return json.dumps(
            {**summary.model_dump(), "stages": [s.model_dump() for s in stages]}, default=str
        )

    detail_json = timed("detail endpoint: validate + serialize giant record", build_detail_json)
    print(f"    -> detail response body: {len(detail_json)/1024/1024:.2f} MB")

    # ---------- Part 3: browser-side simulation ----------
    print()
    print("=" * 78)
    print("Part 3  browser-side simulation (stdlib approximations of the frontend work)")
    print("=" * 78)
    timed("JSON.parse of detail response (browser JSON.parse ~ json.loads)", lambda: json.loads(detail_json))

    biggest_stage = max(giant.get("stages") or [], key=lambda s: len(json.dumps(s.get("details") or {})))

    def stringify_all_stages() -> str:
        parts = []
        for stage in giant.get("stages") or []:
            details = stage.get("details") or {}
            parts.append(json.dumps(details if details else stage, indent=2))
        return "".join(parts)

    timed("StageList: JSON.stringify(indent=2) of every stage", stringify_all_stages)
    print(
        f"    -> biggest stage: {biggest_stage.get('stage')!r} "
        f"details {len(json.dumps(biggest_stage.get('details') or {}))/1024:.1f} KB"
    )


if __name__ == "__main__":
    main()
