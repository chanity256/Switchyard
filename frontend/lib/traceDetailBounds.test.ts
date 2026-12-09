import { describe, expect, it } from "vitest";
import { normalizeTraceDetail } from "./normalize";

describe("normalizeTraceDetail stage bounds", () => {
  it("keeps the counts returned by a bounded backend", () => {
    const trace = normalizeTraceDetail({
      trace_id: "large",
      stage_count: 205,
      returned_stage_count: 200,
      omitted_stage_count: 5,
      stages: [{ stage: "storage", details: { index: 0 } }],
    });

    expect(trace.stage_count).toBe(205);
    expect(trace.returned_stage_count).toBe(200);
    expect(trace.omitted_stage_count).toBe(5);
  });

  it("derives compatible defaults for an older backend", () => {
    const trace = normalizeTraceDetail({
      trace_id: "legacy",
      stage_count: 2,
      stages: [{ stage: "load" }, { stage: "store" }],
    });

    expect(trace.returned_stage_count).toBe(2);
    expect(trace.omitted_stage_count).toBe(0);
  });
});
