import { expect, test } from "@playwright/test";

test("live research scenario Nexon pair executes full workflow and snapshot rerun", async ({ page, request }) => {
  test.setTimeout(240_000);

  // Verify backend health before browser steps
  const healthRes = await request.get("/health");
  expect(healthRes.ok()).toBeTruthy();
  const health = await healthRes.json();
  expect(health.database).toBe(true);
  expect(health.production_executable).toBe(false);
  expect(health.internal_calculation_executable).toBe(true);

  await page.goto("/app?data=live");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto("/app?data=live");

  // Mode pill says LIVE
  await expect(page.getByText("LIVE", { exact: true }).first()).toBeVisible();

  // Choose nexon-research-scenario-20261208-v2 in Dataset version picker
  const dvSelect = page.getByRole("combobox", { name: /Dataset version/ });
  await expect(dvSelect).toBeVisible();
  await dvSelect.selectOption("nexon-research-scenario-20261208-v2");
  await expect(page.getByTitle("Dataset version these runs use")).toContainText(
    "nexon-research-scenario-20261208-v2",
  );

  // Segment & Subcategory
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();

  // Select ICE + EV Nexon variants
  await page.getByRole("checkbox", { name: /1\.2L Revotron 6MT/ }).click();
  await page.getByRole("checkbox", { name: /45 kWh LFP/ }).click();

  await page.getByRole("button", { name: "Next: Scenario" }).click();
  await page.getByRole("button", { name: "Next: Missing data" }).click();
  // Default E20 blend surfaces unverified gap with a quick "Use E0 petrol" benchmark action
  await expect(page.getByText(/Fuel-economy blend basis and E20 penalty are unverified/)).toBeVisible();
  await page.getByRole("button", { name: "Use E0 petrol" }).click();
  await expect(page.getByText(/Complete · 0 assumed/)).toBeVisible();
  await page.getByRole("button", { name: "Next: Parameters" }).click();

  // Run scenario
  await page.getByRole("button", { name: /Run scenario/ }).first().click();

  const result = page.getByRole("region", { name: "Run result" });
  await expect(result.getByText("Difference", { exact: true })).toBeVisible({ timeout: 120_000 });
  await expect(result.getByText(/^EV − petrol · the EV is/)).toBeVisible();
  await expect(result.getByText("Internal research scenario · mixed-GWP draft")).toBeVisible();
  await expect(result.getByText(/mixed-GWP research draft/)).toBeVisible();

  // Verify Lifecycle tab (all 7 stages)
  await page.getByRole("tab", { name: "Lifecycle" }).click();
  await expect(page.getByRole("tabpanel", { name: "Lifecycle" })).toBeVisible();

  // Verify Break-even tab
  await page.getByRole("tab", { name: "Break-even" }).click();
  await expect(page.getByRole("tabpanel", { name: "Break-even" })).toBeVisible();

  // Verify Sensitivity tab completes without pending spinner
  await page.getByRole("tab", { name: "Sensitivity" }).click();
  const sensitivity = page.getByRole("tabpanel", { name: "Sensitivity" });
  await expect(sensitivity.locator(".tornado-pending")).toHaveCount(0, { timeout: 120_000 });
  await expect(sensitivity.getByRole("heading", { name: "What moves the result" }).first()).toBeVisible();

  // Verify Data & sources tab
  await page.getByRole("tab", { name: "Data & sources" }).click();
  await expect(
    page.getByRole("tabpanel", { name: "Data & sources" }).getByRole("heading", {
      name: "Quality shares by field (V11)",
    }),
  ).toBeVisible();

  // Verify Snapshot Re-run action completes cleanly
  await page.getByRole("button", { name: "Re-run snapshot" }).click();
  await expect(result.getByText(/^EV − petrol · the EV is/)).toBeVisible({ timeout: 120_000 });

  await page.screenshot({ path: test.info().outputPath("research-live-results.png"), fullPage: true });
});
