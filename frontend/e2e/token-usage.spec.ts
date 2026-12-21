import { expect, test, type Locator } from "@playwright/test";
import { resetBackend } from "./helpers";

/*
 * TUS6: both trace detail pages render a `Token usage` block above the stage timing.
 * The fake backend seeds token data (usage / token_usage on real stage names) and the
 * summary itself is computed server-side by the real `TraceService.stage_tokens()`, so
 * the numbers asserted here double as the rendering-vs-JSONL consistency check.
 */

/** Assert the exact cell sequence of a token-usage table row. */
async function expectRow(row: Locator, cells: string[]): Promise<void> {
  await expect(row.getByRole("cell")).toHaveText(cells);
}

test.describe("Token usage summary (TUS6)", () => {
  test.beforeEach(async ({ request }) => {
    await resetBackend(request);
  });

  test("query trace detail renders the llm table with per-stage rows and subtotal", async ({ page }) => {
    await page.goto("/query-traces");
    await page.getByRole("row", { name: /Seeded chat question about citations/ }).click();
    await expect(page.getByText("trace_id=seed-query-chat")).toBeVisible();

    const usage = page.getByTestId("token-usage");
    await expect(usage).toBeVisible();
    const tables = usage.getByRole("table");
    await expect(tables).toHaveCount(1); // chat trace: llm category only
    const llm = tables.nth(0);

    await expectRow(llm.getByRole("row", { name: /chat_history/ }), [
      "chat_history",
      "-",
      "1",
      "210",
      "12",
      "222",
    ]);
    await expectRow(llm.getByRole("row", { name: /chat_rewrite/ }), [
      "chat_rewrite",
      "-",
      "1",
      "120",
      "8",
      "128",
    ]);
    await expectRow(llm.getByRole("row", { name: /chat_generation/ }), [
      "chat_generation",
      "llm_stream",
      "1",
      "150",
      "30",
      "180",
    ]);
    await expectRow(llm.getByRole("row", { name: /Subtotal/ }), [
      "Subtotal",
      "-",
      "3",
      "480",
      "50",
      "530",
    ]);
  });

  test("query trace without token data renders no token usage block", async ({ page }) => {
    await page.goto("/query-traces");
    await page.getByRole("row", { name: /How does RRF fuse rankings\?/ }).click();
    await expect(page.getByText("trace_id=seed-query-rrf")).toBeVisible();
    await expect(page.getByTestId("token-usage")).toHaveCount(0);
  });

  test("ingestion trace detail renders llm and embedding tables with subtotals", async ({ page }) => {
    await page.goto("/ingestion-traces");
    await page.getByRole("row", { name: /guide\.md/ }).click();
    await expect(page.getByText("trace_id=seed-ing-guide")).toBeVisible();

    const usage = page.getByTestId("token-usage");
    await expect(usage).toBeVisible();
    const tables = usage.getByRole("table");
    await expect(tables).toHaveCount(2); // llm + embedding, sidecar absent

    const llm = tables.nth(0);
    await expectRow(llm.getByRole("row", { name: /chunk_refiner/ }), [
      "transform",
      "chunk_refiner",
      "3",
      "900",
      "150",
      "1050",
    ]);
    await expectRow(llm.getByRole("row", { name: /Subtotal/ }), [
      "Subtotal",
      "-",
      "3",
      "900",
      "150",
      "1050",
    ]);

    // Embedding has no completion split — that cell renders "-".
    const embedding = tables.nth(1);
    await expectRow(embedding.getByRole("row", { name: /dense_encoder/ }), [
      "embedding",
      "dense_encoder",
      "2",
      "96",
      "-",
      "96",
    ]);
    await expectRow(embedding.getByRole("row", { name: /Subtotal/ }), [
      "Subtotal",
      "-",
      "2",
      "96",
      "-",
      "96",
    ]);
  });

  test("ingestion trace without token data renders no token usage block", async ({ page }) => {
    await page.goto("/ingestion-traces");
    await page.getByRole("row", { name: /faq\.md/ }).click();
    await expect(page.getByText("trace_id=seed-ing-faq-skipped")).toBeVisible();
    await expect(page.getByTestId("token-usage")).toHaveCount(0);
  });

  test("trace with extension keys appends Cached/Reasoning columns (TUF3)", async ({ page }) => {
    await page.goto("/query-traces");
    await page.getByRole("row", { name: /Seeded extended-token question about caching/ }).click();
    await expect(page.getByText("trace_id=seed-query-chat-ext")).toBeVisible();

    const usage = page.getByTestId("token-usage");
    await expect(usage).toBeVisible();
    const tables = usage.getByRole("table");
    await expect(tables).toHaveCount(1); // chat trace: llm category only
    const llm = tables.nth(0);

    await expect(llm.getByRole("columnheader", { name: "Cached" })).toBeVisible();
    await expect(llm.getByRole("columnheader", { name: "Reasoning" })).toBeVisible();

    // cached_prompt_tokens rides on the caller-summed token_usage; reasoning_tokens comes
    // from the raw nested provider usage normalized server-side (seed-query-chat-ext).
    await expectRow(llm.getByRole("row", { name: /chat_rewrite/ }), [
      "chat_rewrite",
      "-",
      "1",
      "120",
      "8",
      "128",
      "64",
      "-",
    ]);
    await expectRow(llm.getByRole("row", { name: /chat_generation/ }), [
      "chat_generation",
      "llm_stream",
      "1",
      "150",
      "30",
      "180",
      "-",
      "20",
    ]);
    await expectRow(llm.getByRole("row", { name: /Subtotal/ }), [
      "Subtotal",
      "-",
      "2",
      "270",
      "38",
      "308",
      "64",
      "20",
    ]);
  });

  test("trace without extension keys keeps the baseline columns (TUF3)", async ({ page }) => {
    await page.goto("/query-traces");
    await page.getByRole("row", { name: /Seeded chat question about citations/ }).click();
    await expect(page.getByText("trace_id=seed-query-chat")).toBeVisible();

    const llm = page.getByTestId("token-usage").getByRole("table").nth(0);
    await expect(llm.getByRole("columnheader", { name: "Cached" })).toHaveCount(0);
    await expect(llm.getByRole("columnheader", { name: "Reasoning" })).toHaveCount(0);
    await expect(llm.getByRole("columnheader", { name: "Total" })).toBeVisible();
  });
});
