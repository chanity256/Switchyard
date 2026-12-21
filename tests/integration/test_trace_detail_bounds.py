"""TP2：Trace 详情 stage 有界返回，完整计数与 timings 不截断。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import create_app
from api.deps import ServiceContainer
from core.settings import ApiSettings
from observability.dashboard.services.trace_service import TraceService


def _stage(index: int, *, name: str = "dense_retrieval", elapsed_ms: float = 1.0):
    return {
        "stage": name,
        "elapsed_ms": elapsed_ms,
        "method": "test",
        "details": {"index": index},
    }


def _trace(trace_id: str, stages, *, trace_type: str = "query"):
    return {
        "trace_id": trace_id,
        "trace_type": trace_type,
        "started_at": "2026-12-09T00:00:00+00:00",
        "metadata": {"query": "bounded detail"},
        "stages": stages,
    }


def _service(path: Path, records) -> TraceService:
    path.write_text(
        "\n".join(json.dumps(record) for record in records) + "\n",
        encoding="utf-8",
    )
    return TraceService(path)


def _client(service: TraceService) -> TestClient:
    container = ServiceContainer(None, trace_service=service)
    return TestClient(
        create_app(api_settings=ApiSettings(), services=container),
        raise_server_exceptions=False,
    )


def test_detail_returns_first_200_with_full_count_timings_and_order(tmp_path: Path) -> None:
    stages = [_stage(index) for index in range(205)]
    service = _service(tmp_path / "traces.jsonl", [_trace("large", stages)])
    client = _client(service)

    response = client.get("/api/v1/traces/large")

    assert response.status_code == 200
    body = response.json()
    assert body["stage_count"] == 205
    assert body["returned_stage_count"] == 200
    assert body["omitted_stage_count"] == 5
    assert len(body["stages"]) == 200
    assert [stage["details"]["index"] for stage in body["stages"]] == list(range(200))
    assert body["timings"] == [{"stage": "dense_retrieval", "elapsed_ms": 205.0}]
    assert len(service.get_trace("large")["stages"]) == 205

    list_item = client.get("/api/v1/traces").json()["items"][0]
    assert list_item["stage_count"] == 205
    assert "returned_stage_count" not in list_item
    assert "omitted_stage_count" not in list_item


def test_ingestion_timings_use_stages_beyond_the_returned_window(tmp_path: Path) -> None:
    stages = [_stage(0, name="load", elapsed_ms=3.0)]
    stages.extend(_stage(index, name="store", elapsed_ms=2.0) for index in range(1, 202))
    service = _service(
        tmp_path / "traces.jsonl",
        [_trace("ingestion", stages, trace_type="ingestion")],
    )

    body = _client(service).get("/api/v1/traces/ingestion").json()

    assert body["stage_count"] == 202
    assert body["returned_stage_count"] == 200
    assert body["omitted_stage_count"] == 2
    assert body["timings"] == [
        {"stage": "load", "elapsed_ms": 3.0},
        {"stage": "store", "elapsed_ms": 402.0},
    ]


def test_exactly_200_stages_are_returned_without_omission(tmp_path: Path) -> None:
    service = _service(
        tmp_path / "traces.jsonl",
        [_trace("boundary", [_stage(index) for index in range(200)])],
    )

    body = _client(service).get("/api/v1/traces/boundary").json()

    assert body["stage_count"] == 200
    assert body["returned_stage_count"] == 200
    assert body["omitted_stage_count"] == 0
    assert len(body["stages"]) == 200


def test_small_detail_stage_content_is_unchanged(tmp_path: Path) -> None:
    stages = [_stage(0), _stage(1, name="rerank", elapsed_ms=2.5)]
    service = _service(tmp_path / "traces.jsonl", [_trace("small", stages)])

    body = _client(service).get("/api/v1/traces/small").json()

    assert body["stage_count"] == 2
    assert body["returned_stage_count"] == 2
    assert body["omitted_stage_count"] == 0
    assert body["stages"] == stages


def test_token_summary_computed_from_full_record_before_truncation(tmp_path: Path) -> None:
    """TUS5：token_summary 与 timings 同口径，在截取前 200 个 stage 之前基于完整记录计算。"""

    def token_stage(name: str, method: str, calls: int, prompt: int):
        return {
            "stage": name,
            "elapsed_ms": 1.0,
            "method": method,
            "details": {
                "token_usage": {
                    "calls": calls,
                    "calls_with_usage": calls,
                    "prompt_tokens": prompt,
                    "total_tokens": prompt,
                }
            },
        }

    stages = [token_stage("dense_retrieval", "test", 1, 10)]
    stages.extend(token_stage("transform", "chunk_refiner", 2, 5) for _ in range(204))
    service = _service(tmp_path / "traces.jsonl", [_trace("tokens", stages)])
    client = _client(service)

    body = client.get("/api/v1/traces/tokens").json()

    assert body["stage_count"] == 205
    assert body["returned_stage_count"] == 200
    assert body["omitted_stage_count"] == 5
    # 截断窗口外的 204 个 transform 全部计入：与完整记录计算结果一致。
    full_summary = service.stage_tokens(service.get_trace("tokens"))
    assert full_summary is not None
    keys = (
        "stage", "method", "category", "calls", "prompt_tokens", "completion_tokens", "total_tokens",
        "cached_prompt_tokens", "reasoning_tokens",
    )
    expected_rows = [{key: row.get(key) for key in keys} for row in full_summary["rows"]]
    assert body["token_summary"] == {"rows": expected_rows, "totals": full_summary["totals"]}
    assert body["token_summary"]["totals"] == {
        "embedding": {"calls": 1, "prompt_tokens": 10, "total_tokens": 10},
        "llm": {"calls": 408, "prompt_tokens": 1020, "total_tokens": 1020},
    }
