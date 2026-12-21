"""Trace 列表 / 详情模型。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from observability.dashboard.services.trace_service import TraceService

__all__ = ["StageRecord", "StageTiming", "TokenSummary", "TokenSummaryRow", "TraceDetail", "TraceSummary"]


class StageRecord(BaseModel):
    """trace 中的一个阶段；未建模字段原样保留（各阶段形态不同）。"""

    model_config = ConfigDict(extra="allow")

    stage: str = ""
    elapsed_ms: float | None = None
    method: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)

    @field_validator("details", mode="before")
    @classmethod
    def _none_details_as_empty(cls, value: Any) -> Any:
        return {} if value is None else value


class StageTiming(BaseModel):
    stage: str
    elapsed_ms: float


class TokenSummaryRow(BaseModel):
    """token 汇总单行：同阶段 + 同 method + 同类别的合并计数（TUS5 §3.4）。

    token 键只在该行实际累加到时非空（如 ``sidecar_llm`` 类没有 prompt /
    completion 拆分，序列化为 ``null``，前端显示 ``-``）。扩展口径键
    （TUF2/D3）是 prompt / completion 的子集、不计入 ``total_tokens``，只在
    provider 回传时非空；展示（追加两列）为 TUF3 的任务。
    """

    stage: str
    method: str | None = None
    category: Literal["llm", "embedding", "sidecar_llm"]
    calls: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    cached_prompt_tokens: int | None = None
    reasoning_tokens: int | None = None


class TokenSummary(BaseModel):
    """整条 trace 的 token 用量汇总（截断前基于完整记录计算，28 号 D2 口径）。

    ``totals`` 按类别小计、不跨类合计（D3：三类计量口径不同）；token 键只在该
    类别实际累加到时出现（对齐 D6「只出累加到的键」）。
    """

    rows: list[TokenSummaryRow] = Field(default_factory=list)
    totals: dict[str, dict[str, int]] = Field(default_factory=dict)


class TraceSummary(BaseModel):
    trace_id: str
    trace_type: str
    started_at: str | None = None
    finished_at: str | None = None
    total_elapsed_ms: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    stage_count: int = 0
    query: str | None = None
    source_path: str | None = None
    collection: str | None = None
    routes: str | None = None
    source: str = Field(
        default="default",
        description="Source tag used by the `routes` list filter: metadata.routes (chat / agentic / ...), else `default`",
    )
    skipped: bool | None = Field(default=None, description="Ingestion only: integrity check skipped the file")
    chunks: int | None = Field(default=None, description="Ingestion only: chunks written by the store stage")
    images: int | None = Field(default=None, description="Ingestion only: images written by the store stage")

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "TraceSummary":
        metadata = record.get("metadata") or {}
        stages = record.get("stages") or []
        is_ingestion = record.get("trace_type") == "ingestion"

        def _details(name: str) -> dict[str, Any]:
            for item in reversed(stages):
                if item.get("stage") == name:
                    return item.get("details") or {}
            return {}

        source_path = metadata.get("source_path") or _details("load").get("source_path")
        store = _details("store") if is_ingestion else {}
        return cls(
            trace_id=str(record.get("trace_id")),
            trace_type=str(record.get("trace_type") or ""),
            started_at=record.get("started_at"),
            finished_at=record.get("finished_at"),
            total_elapsed_ms=record.get("total_elapsed_ms"),
            metadata=metadata,
            stage_count=len(stages),
            query=str(metadata["query"]) if metadata.get("query") is not None else None,
            source_path=str(source_path) if source_path else None,
            collection=metadata.get("collection"),
            routes=metadata.get("routes"),
            source=TraceService.trace_source(record),
            skipped=bool(_details("integrity").get("skipped")) if is_ingestion else None,
            chunks=store.get("chunks"),
            images=store.get("images"),
        )


class TraceDetail(TraceSummary):
    stages: list[StageRecord] = Field(default_factory=list)
    returned_stage_count: int = 0
    omitted_stage_count: int = 0
    timings: list[StageTiming] = Field(default_factory=list)
    token_summary: TokenSummary | None = Field(
        default=None,
        description="Token usage summary computed from the full record before stage truncation; "
        "null when the trace has no token data (TUS5)",
    )
