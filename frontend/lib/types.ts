/** JSON shapes of the read-only dashboard endpoints (mirrors `src/api/schemas`). */

export interface ErrorBody {
  code: string;
  message: string;
  details: unknown;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface CollectionStats {
  name: string;
  document_count: number;
  chunk_count: number;
  image_count: number;
}

export interface ComponentCard {
  name: string;
  provider: string;
  model: string | null;
  headline: string;
  extras: Record<string, unknown>;
}

export interface OverviewTotals {
  collections: number;
  documents: number;
  chunks: number;
  images: number;
}

export type TraceType = "ingestion" | "query";

export interface TraceSummary {
  trace_id: string;
  trace_type: string;
  started_at: string | null;
  finished_at: string | null;
  total_elapsed_ms: number | null;
  metadata: Record<string, unknown>;
  stage_count: number;
  query: string | null;
  source_path: string | null;
  collection: string | null;
  routes: string | null;
  /** Server-side source tag (`routes` filter value; `default` when absent). Older servers omit it. */
  source: string | null;
  skipped: boolean | null;
  chunks: number | null;
  images: number | null;
}

/** One trace stage; stages carry unmodelled extra fields (e.g. `provider`), kept as-is. */
export interface StageRecord {
  stage: string;
  elapsed_ms: number | null;
  method: string | null;
  details: Record<string, unknown>;
  [extra: string]: unknown;
}

export interface StageTiming {
  stage: string;
  elapsed_ms: number;
}

/** Token usage categories (TUS5 D3): three metering scales, never summed across. */
export type TokenCategory = "llm" | "embedding" | "sidecar_llm";

/** One merged stage row of the token summary (`TokenSummaryRow` in `src/api/schemas/traces.py`). */
export interface TokenSummaryRow {
  stage: string;
  method: string | null;
  category: TokenCategory;
  calls: number;
  /** `null` when the category/row never accumulated this key (sidecar rows carry only totals). */
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  /**
   * Extension metering keys (TUF2/TUF3, D3): subsets of prompt / completion, never part of
   * `total_tokens`. Present only when the row actually accumulated them (absent otherwise).
   */
  cached_prompt_tokens?: number;
  reasoning_tokens?: number;
}

/** Per-category subtotal; token keys are absent when that category never accumulated them. */
export interface TokenCategoryTotals {
  calls: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  /** Extension metering keys (TUF2/TUF3, D3); absent when the category never accumulated them. */
  cached_prompt_tokens?: number;
  reasoning_tokens?: number;
}

export interface TokenSummary {
  rows: TokenSummaryRow[];
  totals: Partial<Record<TokenCategory, TokenCategoryTotals>>;
}

export interface TraceDetail extends TraceSummary {
  stages: StageRecord[];
  returned_stage_count: number;
  omitted_stage_count: number;
  timings: StageTiming[];
  /** Computed from the full record before stage truncation; `null` when the trace has no token data. */
  token_summary: TokenSummary | null;
}

export interface Overview {
  components: ComponentCard[];
  totals: OverviewTotals;
  collections: CollectionStats[];
  latest_ingestion: TraceSummary | null;
  latest_query: TraceSummary | null;
  warnings: string[];
}
