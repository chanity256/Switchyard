import { describe, expect, it } from "vitest";
import { normalizeOverview, normalizeTokenSummary, normalizeTraceDetail, normalizeTracePage } from "./normalize";

describe("normalizeTracePage", () => {
  it("fills defaults for a sparse payload", () => {
    const page = normalizeTracePage({ items: [{ trace_id: "t1", trace_type: "query" }], total: 3, limit: 50, offset: 0 });
    expect(page.total).toBe(3);
    expect(page.items[0]).toMatchObject({
      trace_id: "t1",
      metadata: {},
      stage_count: 0,
      routes: null,
      source: null,
      skipped: null,
      total_elapsed_ms: null,
    });
  });

  it("survives garbage", () => {
    expect(normalizeTracePage(null)).toEqual({ items: [], total: 0, limit: 0, offset: 0 });
  });
});

describe("normalizeTraceDetail", () => {
  it("keeps unmodelled stage fields and defaults details", () => {
    const trace = normalizeTraceDetail({
      trace_id: "t",
      trace_type: "query",
      stages: [{ stage: "chat_generation", elapsed_ms: 12.5, method: "x", provider: "openai", details: null }],
      timings: [{ stage: "rerank", elapsed_ms: 3 }],
    });
    expect(trace.stages[0].provider).toBe("openai");
    expect(trace.stages[0].details).toEqual({});
    expect(trace.timings).toEqual([{ stage: "rerank", elapsed_ms: 3 }]);
  });

  it("ignores non-finite numbers", () => {
    const trace = normalizeTraceDetail({ trace_id: "t", total_elapsed_ms: "fast", stages: "nope" });
    expect(trace.total_elapsed_ms).toBeNull();
    expect(trace.stages).toEqual([]);
  });
});

describe("normalizeTokenSummary", () => {
  it("returns null for older backends that omit the field", () => {
    expect(normalizeTokenSummary(undefined)).toBeNull();
    expect(normalizeTokenSummary(null)).toBeNull();
    expect(normalizeTokenSummary("nope")).toBeNull();
    expect(normalizeTraceDetail({ trace_id: "legacy" }).token_summary).toBeNull();
  });

  it("returns null when no row survives normalization", () => {
    expect(normalizeTokenSummary({ rows: "nope", totals: {} })).toBeNull();
    expect(normalizeTokenSummary({ rows: [{ stage: "rerank", category: "unknown" }], totals: {} })).toBeNull();
    expect(normalizeTokenSummary({ rows: [] })).toBeNull();
  });

  it("normalizes rows and per-category totals of a three-category payload", () => {
    const summary = normalizeTokenSummary({
      rows: [
        { stage: "rerank", method: "llm", category: "llm", calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 },
        { stage: "embedding", method: "dense_encoder", category: "embedding", calls: 2, prompt_tokens: 96, total_tokens: 96 },
        { stage: "agentic_search", method: null, category: "sidecar_llm", calls: 3, total_tokens: 2700 },
        { stage: "bad", category: 42 },
      ],
      totals: {
        llm: { calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 },
        embedding: { calls: 2, prompt_tokens: 96, total_tokens: 96 },
        sidecar_llm: { calls: 3, total_tokens: 2700 },
      },
    });
    expect(summary).not.toBeNull();
    expect(summary!.rows).toEqual([
      { stage: "rerank", method: "llm", category: "llm", calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 },
      { stage: "embedding", method: "dense_encoder", category: "embedding", calls: 2, prompt_tokens: 96, completion_tokens: null, total_tokens: 96 },
      { stage: "agentic_search", method: null, category: "sidecar_llm", calls: 3, prompt_tokens: null, completion_tokens: null, total_tokens: 2700 },
    ]);
    expect(summary!.totals).toEqual({
      llm: { calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 },
      embedding: { calls: 2, prompt_tokens: 96, total_tokens: 96 },
      sidecar_llm: { calls: 3, total_tokens: 2700 },
    });
  });

  it("survives a malformed totals bucket", () => {
    const summary = normalizeTokenSummary({
      rows: [{ stage: "rerank", category: "llm", calls: 1 }],
      totals: { llm: "fast" },
    });
    expect(summary?.totals).toEqual({});
  });

  it("keeps the baseline row shape when extension keys are absent or null (TUF2/TUF3)", () => {
    // New backends serialize the two optional row fields as explicit nulls when a row never
    // accumulated them; normalization must drop them so output stays byte-identical to baseline.
    const summary = normalizeTokenSummary({
      rows: [
        { stage: "rerank", method: "llm", category: "llm", calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222, cached_prompt_tokens: null, reasoning_tokens: null },
      ],
      totals: { llm: { calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 } },
    });
    expect(summary!.rows).toEqual([
      { stage: "rerank", method: "llm", category: "llm", calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 },
    ]);
    expect(summary!.totals).toEqual({
      llm: { calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 },
    });
  });

  it("passes through extension keys on rows and totals when accumulated (TUF2/TUF3)", () => {
    const summary = normalizeTokenSummary({
      rows: [
        { stage: "chat_rewrite", method: null, category: "llm", calls: 1, prompt_tokens: 120, completion_tokens: 8, total_tokens: 128, cached_prompt_tokens: 96, reasoning_tokens: null },
        { stage: "chat_generation", method: "llm_stream", category: "llm", calls: 1, prompt_tokens: 150, completion_tokens: 30, total_tokens: 180, cached_prompt_tokens: null, reasoning_tokens: 20 },
      ],
      totals: {
        llm: { calls: 2, prompt_tokens: 270, completion_tokens: 38, total_tokens: 308, cached_prompt_tokens: 96, reasoning_tokens: 20 },
      },
    });
    expect(summary!.rows).toEqual([
      { stage: "chat_rewrite", method: null, category: "llm", calls: 1, prompt_tokens: 120, completion_tokens: 8, total_tokens: 128, cached_prompt_tokens: 96 },
      { stage: "chat_generation", method: "llm_stream", category: "llm", calls: 1, prompt_tokens: 150, completion_tokens: 30, total_tokens: 180, reasoning_tokens: 20 },
    ]);
    expect(summary!.totals).toEqual({
      llm: { calls: 2, prompt_tokens: 270, completion_tokens: 38, total_tokens: 308, cached_prompt_tokens: 96, reasoning_tokens: 20 },
    });
  });

  it("drops non-numeric extension values", () => {
    const summary = normalizeTokenSummary({
      rows: [{ stage: "rerank", category: "llm", calls: 1, cached_prompt_tokens: "many", reasoning_tokens: true }],
      totals: {},
    });
    expect(summary!.rows[0]).toEqual({
      stage: "rerank",
      method: null,
      category: "llm",
      calls: 1,
      prompt_tokens: null,
      completion_tokens: null,
      total_tokens: null,
    });
  });
});

describe("normalizeOverview", () => {
  it("normalizes cards, totals, collections and latest traces", () => {
    const overview = normalizeOverview({
      components: [{ name: "LLM", provider: "openai", model: null, headline: "openai / gpt", extras: { a: 1 } }],
      totals: { collections: 1, documents: 2, chunks: 3, images: 4 },
      collections: [{ name: "default", document_count: 2, chunk_count: 3, image_count: 4 }],
      latest_ingestion: { trace_id: "i1", trace_type: "ingestion" },
      latest_query: null,
      warnings: ["collection stats unavailable", 5],
    });
    expect(overview.components[0].extras).toEqual({ a: 1 });
    expect(overview.totals).toEqual({ collections: 1, documents: 2, chunks: 3, images: 4 });
    expect(overview.latest_ingestion?.trace_id).toBe("i1");
    expect(overview.latest_query).toBeNull();
    expect(overview.warnings).toEqual(["collection stats unavailable"]);
  });

  it("defaults everything for an empty payload", () => {
    const overview = normalizeOverview({});
    expect(overview.components).toEqual([]);
    expect(overview.totals).toEqual({ collections: 0, documents: 0, chunks: 0, images: 0 });
  });
});
