import { expect, test, type Page } from "@playwright/test";
import type { Comparison, RunResult } from "../src/api/types";
import { num } from "../src/lib/format";

/** Record every run result and comparison the API sends, so assertions compare against the API itself. */
function recordApi(page: Page) {
  const results = new Map<string, RunResult>();
  const comparisons: Comparison[] = [];
  page.on("response", async (response) => {
    if (!response.ok()) return;
    const path = new URL(response.url()).pathname;
    if (/^\/api\/v1\/runs\/[^/]+\/results$/.test(path)) {
      const body = (await response.json()) as RunResult;
      results.set(body.run_id, body);
    } else if (path === "/api/v1/comparisons") comparisons.push((await response.json()) as Comparison);
  });
  return { results, comparisons };
}

test("live synthetic pair reaches results, sensitivity, a matching report and historical replay", async ({ page, browser }) => {
  test.setTimeout(240_000);
  const api = recordApi(page);
  await page.goto("/app?data=live");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto("/app?data=live");
  await page.getByRole("combobox", { name: /Dataset version/ }).selectOption("synthetic-browser-v1");
  await expect(page.getByRole("combobox", { name: /Dataset version/ })).toContainText("synthetic-browser-v1 — Synthetic test data");
  await expect(page.getByRole("radio", { name: /Passenger cars/ })).toBeVisible();
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();
  await page.getByRole("checkbox", { name: /Synthetic Browser reference SUV petrol/ }).click();
  await page.getByRole("checkbox", { name: /Synthetic Browser reference SUV.*BEV/ }).click();
  await expect(page.getByTitle("Dataset version these runs use")).toContainText("synthetic-browser-v1");
  await page.getByRole("button", { name: "Next: Scenario" }).click();
  await page.getByRole("button", { name: "Next: Missing data" }).click();
  await expect(page.getByText("Complete · 0 assumed")).toBeVisible();
  await page.getByRole("button", { name: /Run scenario/ }).first().click();
  const result = page.getByRole("region", { name: "Run result" });
  // The API rates this research-proxy pair comparison-suitable, but ranking such inventories is held
  // until the scientific owner approves: no definitive ranking, and the reason is stated.
  await expect(result.getByText("Definitive ranking on hold for research-proxy inventories")).toBeVisible({ timeout: 120_000 });
  await expect(result.getByRole("heading", { name: "These two vehicles cannot be definitively ranked in this state." })).toBeVisible();
  await expect(result.getByText("Difference", { exact: true })).toHaveCount(0);
  // Synthetic runs are not MOBIUS results even in LIVE mode: the warning must stay on the result, and in LIVE
  // it names the data as synthetic test data (the pill reads LIVE · SYNTHETIC), not as illustrative.
  await expect(result.locator(".hero-illus").getByRole("button", { name: "Synthetic test data" })).toBeVisible();
  await expect(result.locator(".hero-illus")).toContainText(": not a MOBIUS result, do not quote.");
  await expect(page.locator(".mode-pill").first()).toContainText(/synthetic/i);
  await expect(result.locator(".hero-illus")).toBeVisible();

  expect(api.results.size).toBe(2);
  const runs = [...api.results.values()];
  const comparison = api.comparisons.at(-1)!;
  expect(comparison.scientific_suitability?.comparison_suitable).toBe(true);

  await page.getByRole("tab", { name: "Data & sources" }).click();
  const sources = page.getByRole("tabpanel", { name: "Data & sources" });
  const petrolRun = runs.find((run) => run.run_id === comparison.run_ids[1])!;
  const citation = petrolRun.inputs.find((input) => input.source)!;
  const [detail] = await Promise.all([
    page.waitForResponse((response) =>
      new URL(response.url()).pathname === `/api/v1/sources/${citation.source!.id}`
    ),
    sources.getByRole("rowheader", { name: citation.label, exact: true }).first().click(),
  ]);
  expect(detail.status()).toBe(200);
  expect((await detail.json()).citation_key).toBe(citation.source!.citation_key);
  const inspector = page.getByRole("dialog", { name: /Source Inspector/ });
  await expect(inspector).toContainText(citation.source!.locator);
  await inspector.getByRole("button", { name: "Close inspector" }).click();

  await page.getByRole("tab", { name: "Sensitivity" }).click();
  // The result shows first; the sensitivity re-runs every sourced range and fills in after (about 12 s here).
  const sensitivity = page.getByRole("tabpanel", { name: "Sensitivity" });
  await expect(sensitivity.getByRole("button", { name: "Table" })).toBeVisible({ timeout: 120_000 });
  await expect(sensitivity.locator(".tornado-pending")).toHaveCount(0);
  await expect(sensitivity.getByRole("heading", { name: "What moves the result" }).first()).toBeVisible();
  await page.getByRole("tab", { name: "Data & sources" }).click();
  await expect(page.getByRole("tabpanel", { name: "Data & sources" }).getByRole("heading", { name: "Quality shares by field (V11)" })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("live-results.png") });

  // The report states exactly what the API stored for these runs.
  await page.getByRole("link", { name: "Assessment report" }).click();
  const report = page.locator(".report-screen");
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled({ timeout: 120_000 });
  await expect(report).toContainText("SYNTHETIC TEST DATA · DO NOT QUOTE");
  const totals = report.getByRole("row", { name: /Lifecycle total before credits/ });
  for (const run of runs) {
    await expect(totals).toContainText(num(run.total_kg_co2e, 2));
    await expect(report).toContainText(run.run_id);
    await expect(report).toContainText(run.snapshot_hash);
  }
  await expect(report).toContainText("Definitive ranking on hold for research-proxy inventories.");
  await expect(report).not.toContainText(`EV minus petrol lifecycle emissions ${num(comparison.difference_kg_co2e, 2)}`);
  await expect(report.getByText("Publication eligibility").first()).toBeVisible();
  expect(await page.locator(".assessment-print").count()).toBe(1);

  // A fresh session replays the same runs by ID and reports the same stored values.
  const fresh = await browser.newContext();
  const replay = await fresh.newPage();
  await replay.goto("/app/reports?data=live");
  await replay.getByLabel("Historical run IDs").fill("00000000-0000-4000-8000-000000000000");
  await replay.getByRole("button", { name: "Load snapshot" }).click();
  await expect(replay.getByRole("alert")).toContainText("This database has no run with this ID");
  await replay.getByLabel("Historical run IDs").fill(runs.map((run) => run.run_id).join(", "));
  await replay.getByRole("button", { name: "Load snapshot" }).click();
  const replayed = replay.locator(".report-screen");
  await expect(replay.getByRole("button", { name: "Print or save PDF" })).toBeEnabled({ timeout: 120_000 });
  for (const run of runs) {
    await expect(replayed.getByRole("row", { name: /Lifecycle total before credits/ })).toContainText(num(run.total_kg_co2e, 2));
    await expect(replayed).toContainText(run.snapshot_hash);
  }
  // The replayed charts keep the run's own dataset version (a replay, not a recalculation), and the
  // replayed citation resolves to its full source record (403/404 handling is covered by unit tests).
  await replay.getByRole("link", { name: "View snapshot charts" }).click();
  await expect(replay.getByRole("heading", { name: "Historical results" })).toBeVisible();
  await expect(replay.getByText("Stored runs, replayed.")).toBeVisible();
  await expect(replay.getByText(/nothing is recalculated with today's inputs/)).toBeVisible();
  await expect(replay.getByText(runs[0].dataset_version).first()).toBeVisible({ timeout: 60_000 });
  await replay.getByRole("region", { name: /Top inputs/ }).getByRole("row").nth(1).click();
  const drawer = replay.getByRole("dialog");
  await expect(drawer).toContainText("Citation key");
  await expect(drawer.getByText("Not disclosed to this session")).toHaveCount(0);
  await expect(drawer).toContainText(/Store: (allowed|restricted)/);
  await fresh.close();
});
