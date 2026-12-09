"""TP1：连续 image_storage.put 的 trace 聚合契约。"""

from __future__ import annotations

from pathlib import Path

from core.trace.trace_context import TraceContext
from ingestion.storage import ImageStorage
from observability.dashboard.services.trace_service import TraceService


def _put(
    trace: TraceContext,
    *,
    elapsed_ms: float,
    put_elapsed_ms: float,
    replaced: bool = False,
) -> None:
    trace.record_stage(
        "storage",
        method="image_storage",
        elapsed_ms=elapsed_ms,
        details={
            "action": "put",
            "images": 1,
            "replaced": replaced,
            "elapsed_ms": put_elapsed_ms,
        },
    )


def test_consecutive_puts_preserve_counts_and_elapsed_totals() -> None:
    trace = TraceContext(trace_type="ingestion")
    _put(trace, elapsed_ms=4.0, put_elapsed_ms=2.0)
    _put(trace, elapsed_ms=6.0, put_elapsed_ms=3.0, replaced=True)

    assert len(trace.stages) == 1
    stage = trace.stages[0]
    assert stage["elapsed_ms"] == 10.0
    assert stage["details"] == {
        "action": "put",
        "images": 2,
        "replaced": True,
        "replaced_images": 1,
        "elapsed_ms": 5.0,
        "aggregated": True,
    }


def test_high_frequency_puts_stay_bounded_and_keep_stage_timings(tmp_path: Path) -> None:
    trace = TraceContext(trace_type="ingestion")
    for index in range(1_000):
        _put(
            trace,
            elapsed_ms=1.0,
            put_elapsed_ms=0.5,
            replaced=index % 2 == 0,
        )

    assert len(trace.stages) == 1
    assert trace.stages[0]["details"]["images"] == 1_000
    assert trace.stages[0]["details"]["replaced_images"] == 500
    service = TraceService(traces_path=tmp_path / "unused")
    assert service.stage_timings(trace.to_dict(), ["storage"]) == [
        {"stage": "storage", "elapsed_ms": 1_000.0}
    ]


def test_other_stage_breaks_the_aggregation_group() -> None:
    trace = TraceContext(trace_type="ingestion")
    _put(trace, elapsed_ms=1.0, put_elapsed_ms=1.0)
    _put(trace, elapsed_ms=1.0, put_elapsed_ms=1.0)
    trace.record_stage("store", method="pipeline", elapsed_ms=2.0)
    _put(trace, elapsed_ms=3.0, put_elapsed_ms=2.0)
    _put(trace, elapsed_ms=4.0, put_elapsed_ms=3.0, replaced=True)

    assert [stage["stage"] for stage in trace.stages] == ["storage", "store", "storage"]
    assert trace.stages[0]["details"]["images"] == 2
    assert trace.stages[0]["details"]["aggregated"] is True
    assert trace.stages[2]["details"]["images"] == 2
    assert trace.stages[2]["details"]["replaced_images"] == 1
    assert trace.stages[2]["details"]["aggregated"] is True


def test_delete_and_other_storage_methods_do_not_merge() -> None:
    trace = TraceContext(trace_type="ingestion")
    _put(trace, elapsed_ms=1.0, put_elapsed_ms=1.0)
    trace.record_stage(
        "storage",
        method="image_storage",
        details={"action": "delete_images", "deleted": 1},
    )
    trace.record_stage("storage", method="vector_upserter", details={"chunks": 2})
    trace.record_stage("transform", method="pipeline")

    assert len(trace.stages) == 4
    assert "aggregated" not in trace.stages[0]["details"]
    assert trace.stages[1]["details"]["action"] == "delete_images"
    assert trace.stages[2]["method"] == "vector_upserter"


def test_image_storage_business_behavior_is_unchanged(tmp_path: Path) -> None:
    storage = ImageStorage(
        images_root=str(tmp_path / "images"),
        db_path=str(tmp_path / "db" / "image_index.db"),
    )
    trace = TraceContext(trace_type="ingestion")

    storage.put("doc_0_0", b"first", collection="docs", trace=trace)
    storage.put("doc_0_1", b"second", collection="docs", trace=trace)
    replacement = storage.put("doc_0_0", b"updated", collection="docs", trace=trace)

    assert storage.count() == 2
    assert Path(replacement.file_path).read_bytes() == b"updated"
    assert len(trace.stages) == 1
    details = trace.stages[0]["details"]
    assert details["images"] == 3
    assert details["replaced_images"] == 1
    assert details["replaced"] is True
    assert details["aggregated"] is True
    assert details["elapsed_ms"] >= 0.0
    assert trace.stages[0]["elapsed_ms"] >= 0.0

    storage.close()
