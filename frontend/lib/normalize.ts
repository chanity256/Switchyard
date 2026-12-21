import type {
  CollectionStats,
  ComponentCard,
  Overview,
  Page,
  StageRecord,
  StageTiming,
  TokenCategory,
  TokenSummary,
  TokenSummaryRow,
  TraceDetail,
  TraceSummary,
} from "./types";

type Rec = Record<string, unknown>;

function isRecord(value: unknown): value is Rec {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function str(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function int(value: unknown): number {
  return num(value) ?? 0;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

export function normalizeTraceSummary(raw: unknown): TraceSummary {
  const r = isRecord(raw) ? raw : {};
  return {
    trace_id: str(r.trace_id) ?? "",
    trace_type: str(r.trace_type) ?? "",
    started_at: str(r.started_at),
    finished_at: str(r.finished_at),
    total_elapsed_ms: num(r.total_elapsed_ms),
    metadata: isRecord(r.metadata) ? r.metadata : {},
    stage_count: int(r.stage_count),
    query: str(r.query),
    source_path: str(r.source_path),
    collection: str(r.collection),
    routes: str(r.routes),
    source: str(r.source),
    skipped: typeof r.skipped === "boolean" ? r.skipped : null,
    chunks: num(r.chunks),
    images: num(r.images),
  };
}

export function normalizeStage(raw: unknown): StageRecord {
  const r = isRecord(raw) ? raw : {};
  return {
    ...r,
    stage: str(r.stage) ?? "",
    elapsed_ms: num(r.elapsed_ms),
    method: str(r.method),
    details: isRecord(r.details) ? r.details : {},
  };
}

function normalizeTiming(raw: unknown): StageTiming {
  const r = isRecord(raw) ? raw : {};
  return { stage: str(r.stage) ?? "", elapsed_ms: num(r.elapsed_ms) ?? 0 };
}

function tokenCategory(value: unknown): TokenCategory | null {
  return value === "llm" || value === "embedding" || value === "sidecar_llm" ? value : null;
}

function normalizeTokenRow(raw: unknown): TokenSummaryRow | null {
  const r = isRecord(raw) ? raw : null;
  const category = r ? tokenCategory(r.category) : null;
  if (!r || !category) return null;
  const row: TokenSummaryRow = {
    stage: str(r.stage) ?? "",
    method: str(r.method),
    category,
    calls: int(r.calls),
    prompt_tokens: num(r.prompt_tokens),
    completion_tokens: num(r.completion_tokens),
    total_tokens: num(r.total_tokens),
  };
  // Extension keys (TUF2/TUF3, D3): included only when the backend actually accumulated
  // them, so old backends (and new backends' absent-as-null rows) keep the baseline shape.
  const cached = num(r.cached_prompt_tokens);
  const reasoning = num(r.reasoning_tokens);
  if (cached !== null) row.cached_prompt_tokens = cached;
  if (reasoning !== null) row.reasoning_tokens = reasoning;
  return row;
}

/**
 * Token usage summary from the trace detail (TUS6); `null` for older backends that omit the
 * field or any malformed payload, so the section simply never renders (TP3 compat precedent).
 */
export function normalizeTokenSummary(raw: unknown): TokenSummary | null {
  const r = isRecord(raw) ? raw : null;
  if (!r) return null;
  const rows = list(r.rows)
    .map(normalizeTokenRow)
    .filter((row): row is TokenSummaryRow => row !== null);
  if (rows.length === 0) return null;
  const totals: TokenSummary["totals"] = {};
  const rawTotals = isRecord(r.totals) ? r.totals : {};
  for (const category of ["llm", "embedding", "sidecar_llm"] as const) {
    const entry = rawTotals[category];
    if (!isRecord(entry)) continue;
    const bucket: TokenSummary["totals"][TokenCategory] = { calls: int(entry.calls) };
    const prompt = num(entry.prompt_tokens);
    const completion = num(entry.completion_tokens);
    const total = num(entry.total_tokens);
    if (prompt !== null) bucket.prompt_tokens = prompt;
    if (completion !== null) bucket.completion_tokens = completion;
    if (total !== null) bucket.total_tokens = total;
    const cached = num(entry.cached_prompt_tokens);
    const reasoning = num(entry.reasoning_tokens);
    if (cached !== null) bucket.cached_prompt_tokens = cached;
    if (reasoning !== null) bucket.reasoning_tokens = reasoning;
    totals[category] = bucket;
  }
  return { rows, totals };
}

export function normalizeTraceDetail(raw: unknown): TraceDetail {
  const r = isRecord(raw) ? raw : {};
  const stages = list(r.stages).map(normalizeStage);
  return {
    ...normalizeTraceSummary(raw),
    stages,
    returned_stage_count: num(r.returned_stage_count) ?? stages.length,
    omitted_stage_count: num(r.omitted_stage_count) ?? 0,
    timings: list(r.timings).map(normalizeTiming),
    token_summary: normalizeTokenSummary(r.token_summary),
  };
}

export function normalizeTracePage(raw: unknown): Page<TraceSummary> {
  const r = isRecord(raw) ? raw : {};
  const items = list(r.items).map(normalizeTraceSummary);
  return {
    items,
    total: num(r.total) ?? items.length,
    limit: num(r.limit) ?? items.length,
    offset: int(r.offset),
  };
}

function normalizeCollection(raw: unknown): CollectionStats {
  const r = isRecord(raw) ? raw : {};
  return {
    name: str(r.name) ?? "",
    document_count: int(r.document_count),
    chunk_count: int(r.chunk_count),
    image_count: int(r.image_count),
  };
}

function normalizeCard(raw: unknown): ComponentCard {
  const r = isRecord(raw) ? raw : {};
  return {
    name: str(r.name) ?? "",
    provider: str(r.provider) ?? "",
    model: str(r.model),
    headline: str(r.headline) ?? "",
    extras: isRecord(r.extras) ? r.extras : {},
  };
}

export function normalizeOverview(raw: unknown): Overview {
  const r = isRecord(raw) ? raw : {};
  const totals = isRecord(r.totals) ? r.totals : {};
  return {
    components: list(r.components).map(normalizeCard),
    totals: {
      collections: int(totals.collections),
      documents: int(totals.documents),
      chunks: int(totals.chunks),
      images: int(totals.images),
    },
    collections: list(r.collections).map(normalizeCollection),
    latest_ingestion: isRecord(r.latest_ingestion) ? normalizeTraceSummary(r.latest_ingestion) : null,
    latest_query: isRecord(r.latest_query) ? normalizeTraceSummary(r.latest_query) : null,
    warnings: list(r.warnings).filter((w): w is string => typeof w === "string"),
  };
}
