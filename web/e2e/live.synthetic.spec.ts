import { expect, test } from "@playwright/test";

test("live synthetic pair reaches results and sensitivity", async ({ page }) => {
  test.setTimeout(240_000);
  await page.goto("/app?data=live");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto("/app?data=live");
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
  await expect(result.getByText("Difference", { exact: true })).toBeVisible({ timeout: 120_000 });
  await expect(result.getByText(/^EV − petrol · the EV is/)).toBeVisible();
  // Synthetic runs are illustrative even in LIVE mode: the warning must stay on the result.
  await expect(result.locator(".hero-illus")).toContainText(": not MOBIUS results, do not quote.");
  await expect(result.locator(".hero-illus")).toBeVisible();
  await page.getByRole("tab", { name: "Sensitivity" }).click();
  // The result shows first; the sensitivity re-runs every sourced range and fills in after.
  const sensitivity = page.getByRole("tabpanel", { name: "Sensitivity" });
  await expect(sensitivity.locator(".tornado-pending")).toHaveCount(0, { timeout: 120_000 });
  await expect(sensitivity.getByRole("heading", { name: "What moves the result" }).first()).toBeVisible();
  await expect(sensitivity.getByRole("button", { name: "Table" })).toBeVisible();
  await page.getByRole("tab", { name: "Data & sources" }).click();
  await expect(page.getByRole("tabpanel", { name: "Data & sources" }).getByRole("heading", { name: "Quality shares by field (V11)" })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("live-results.png") });
});
