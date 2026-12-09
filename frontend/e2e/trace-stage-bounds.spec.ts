import { expect, test } from "@playwright/test";

const STAGE_COUNT = 205;
const stages = Array.from({ length: 200 }, (_, index) => ({
  stage: "storage",
  elapsed_ms: 1,
  method: "image_storage",
  details: { action: "put", images: 1, index },
}));

const summary = {
  trace_id: "large",
  trace_type: "ingestion",
  started_at: "2026-12-09T00:00:00+00:00",
  finished_at: "2026-12-09T00:00:01+00:00",
  total_elapsed_ms: 205,
  metadata: { source_path: "large.pdf" },
  stage_count: STAGE_COUNT,
  source_path: "large.pdf",
};

test("ingestion detail mounts at most 200 stages and unloads them on navigation", async ({ page }) => {
  await page.route("**/api/v1/traces**", async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname.endsWith("/large")) {
      await route.fulfill({
        json: {
          ...summary,
          stages,
          returned_stage_count: 200,
          omitted_stage_count: 5,
          timings: [{ stage: "store", elapsed_ms: 205 }],
        },
      });
      return;
    }
    await route.fulfill({ json: { items: [summary], total: 1, limit: 50, offset: 0 } });
  });

  await page.goto("/ingestion-traces");
  await expect(page.getByText("Showing first 200 of 205 stages; 5 omitted.")).toBeVisible();

  const disclosures = page.locator("details");
  await expect(disclosures).toHaveCount(200);
  await expect(page.locator("details pre")).toHaveCount(0);

  await disclosures.first().locator("summary").click();
  await expect(disclosures.first().locator("pre")).toBeVisible();
  await expect(disclosures.first().locator("pre")).toContainText('"index": 0');
  await expect(page.locator("details pre")).toHaveCount(1);

  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.locator("details")).toHaveCount(0);
});
