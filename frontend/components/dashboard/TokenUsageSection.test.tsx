import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { normalizeTokenSummary } from "@/lib/normalize";
import type { TokenSummary } from "@/lib/types";
import TokenUsageSection from "./TokenUsageSection";

afterEach(() => {
  cleanup();
});

function summary(raw: unknown): TokenSummary | null {
  return normalizeTokenSummary(raw);
}

function rawThreeCategorySummary(): unknown {
  return {
    rows: [
      { stage: "rerank", method: "llm", category: "llm", calls: 1, prompt_tokens: 210, completion_tokens: 12, total_tokens: 222 },
      { stage: "transform", method: "chunk_refiner", category: "llm", calls: 3, prompt_tokens: 900, completion_tokens: 150, total_tokens: 1050 },
      { stage: "embedding", method: "dense_encoder", category: "embedding", calls: 2, prompt_tokens: 96, total_tokens: 96 },
      { stage: "agentic_search", method: null, category: "sidecar_llm", calls: 3, total_tokens: 2700 },
    ],
    totals: {
      llm: { calls: 4, prompt_tokens: 1110, completion_tokens: 162, total_tokens: 1272 },
      embedding: { calls: 2, prompt_tokens: 96, total_tokens: 96 },
      sidecar_llm: { calls: 3, total_tokens: 2700 },
    },
  };
}

describe("TokenUsageSection", () => {
  it("renders nothing without a summary (older backend / no token data)", () => {
    const { container } = render(<TokenUsageSection summary={null} />);
    expect(container.innerHTML).toBe("");
  });

  it("renders one grouped table per category with subtotals", () => {
    render(<TokenUsageSection summary={summary(rawThreeCategorySummary())} />);

    const tables = screen.getAllByRole("table");
    expect(tables).toHaveLength(3);

    const headerCells = tables[0].querySelectorAll("th");
    expect(Array.from(headerCells).map((th) => th.textContent)).toEqual([
      "Stage",
      "Method",
      "Calls",
      "Prompt",
      "Completion",
      "Total",
    ]);

    // Rows render in first-appearance order; the category subtotal closes each table.
    expect(tables[0].textContent).toContain("rerank");
    expect(tables[0].textContent).toContain("chunk_refiner");
    expect(tables[0].textContent).toContain("1272");
    expect(tables[1].textContent).toContain("dense_encoder");
    expect(tables[1].textContent).toContain("96");
    // sidecar_llm has no prompt / completion split — renders "-".
    expect(tables[2].textContent).toContain("agentic_search");
    expect(tables[2].textContent).toContain("2700");
    expect(screen.getAllByText("Subtotal")).toHaveLength(3);
  });

  it("renders a single-category summary without empty categories", () => {
    render(
      <TokenUsageSection
        summary={summary({
          rows: [{ stage: "chat_rewrite", method: null, category: "llm", calls: 1, prompt_tokens: 120, completion_tokens: 8, total_tokens: 128 }],
          totals: { llm: { calls: 1, prompt_tokens: 120, completion_tokens: 8, total_tokens: 128 } },
        })}
      />,
    );

    const tables = screen.getAllByRole("table");
    expect(tables).toHaveLength(1);
    expect(tables[0].textContent).toContain("chat_rewrite");
    expect(screen.getAllByText("Subtotal")).toHaveLength(1);
  });
});
