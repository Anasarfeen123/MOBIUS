import { expect, test } from "@playwright/test";
import { PAIRS, PARAMETERS, POWERTRAINS, SEGMENTS, VARIANTS } from "../src/data/fixtures";

const catalogUrl = "/app/database?view=vehicles";

test("the vehicle register preserves units and opens a keyboard-returnable record", async ({ page }) => {
  await page.goto(catalogUrl);
  const table = page.getByRole("table");
  const petrol = table.getByRole("button", { name: "Tata Nexon petrol", exact: true });
  await expect(page.getByText("1–2 of 2 vehicles")).toBeVisible();
  await expect(table.getByRole("row", { name: /Nexon petrol/ })).toContainText("vehicle-km");
  const photo = page.getByRole("img", { name: "Tata Nexon", exact: true });
  await expect(photo).toBeVisible();
  await expect(photo).toHaveAttribute("src", "/vehicles/models/nexon-ice.webp");
  await expect(page.getByText("Model family photo, not the exact trim")).toHaveCount(2);

  await petrol.focus();
  await page.keyboard.press("Enter");
  const record = page.getByRole("region", { name: "Tata Nexon petrol" });
  await expect(record.getByRole("heading")).toBeFocused();
  await expect(record.getByText("Not recorded", { exact: true })).toBeVisible();
  await expect(record).toContainText("Dataset version");
  await expect(record).toContainText("Coverage unavailable");
  await expect(record.getByRole("term")).toContainText(["Product system", "Baseline coverage"]);
  await expect(record).not.toContainText("Complete");
  await page.keyboard.press("Escape");
  await expect(record).toHaveCount(0);
  await expect(petrol).toBeFocused();
});

test("human-readable powertrain filters combine with text search and reset", async ({ page }) => {
  await page.goto(catalogUrl);
  const powertrain = page.getByRole("combobox", { name: "Powertrain", exact: true });
  const search = page.getByRole("searchbox", { name: "Search vehicles" });
  const table = page.getByRole("table");
  await powertrain.selectOption({ label: "Battery electric" });
  await expect(table.getByRole("row")).toHaveCount(2);
  await expect(table.getByRole("rowheader")).toContainText("Nexon.ev");
  await search.fill("petrol");
  await expect(page.getByText("No vehicles match this version and filter.")).toBeVisible();
  await page.getByRole("button", { name: "Clear vehicle filters" }).click();
  await expect(powertrain).toHaveValue("");
  await expect(search).toBeFocused();
  await expect(table.getByRole("row")).toHaveCount(3);
  await search.fill("battery electric");
  await expect(table.getByRole("rowheader")).toContainText("Nexon.ev");
});

test("linkage and baseline coverage are separate columns", async ({ page }) => {
  await page.goto(catalogUrl);
  const table = page.getByRole("table");
  await expect(table.getByRole("columnheader", { name: "Product system", exact: true })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "Baseline coverage", exact: true })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "Coverage", exact: true })).toHaveCount(0);
  await expect(table).not.toContainText("Complete");
  await expect(page.getByRole("combobox", { name: "Product system", exact: true })).toBeVisible();
});

test("phone filters come before compact reference photos with captions and touch targets", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(catalogUrl);
  const search = page.getByRole("searchbox", { name: "Search vehicles" });
  const photo = page.getByRole("img", { name: "Tata Nexon", exact: true });
  await expect(photo).toBeVisible();
  expect(await search.evaluate((input, img) =>
    Boolean(input.compareDocumentPosition(img!) & Node.DOCUMENT_POSITION_FOLLOWING), await photo.elementHandle()),
  "search precedes photos").toBe(true);
  const searchBox = (await search.boundingBox())!;
  expect(searchBox.y + searchBox.height, "search above the fold").toBeLessThan(844);
  expect((await photo.boundingBox())!.height, "photo masthead height").toBeLessThanOrEqual(100);
  await expect(page.getByText("Model family photo, not the exact trim")).toHaveCount(2);
  const plateLinks = page.locator(".catalog-plate .catalog-record-link");
  for (const link of await plateLinks.all()) expect((await link.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  for (const label of ["Powertrain", "Functional unit", "Specifications", "Product system", "Baseline coverage"])
    await expect(page.getByRole("row", { name: /Nexon\.ev/ })).toContainText(label);
});

// LIVE-CONTRACT FIXTURE (mocked API, no real data): shapes follow e2e/final.contract.spec.ts and api/types.ts.
test("live-contract fixture: incomplete coverage with zero listed gaps stays incomplete", async ({ page }) => {
  const version = "fixture-contract";
  const vehicle = { ...VARIANTS.find((v) => v.subcategory_code === "CAR_COMPACT_SUV")!, id: "fixture-eligible",
    dataset_version: version, has_specifications: true, has_product_system: true };
  await page.route(/\/(?:demo-api\/)?(?:api\/v1\/|health(?:$|\?))/, (route) => {
    const path = new URL(route.request().url()).pathname.replace(/^\/demo-api/, "").replace(/^\/api\/v1/, "");
    const json = (value: unknown, status = 200) => route.fulfill({ json: value, status });
    if (path === "/health") return json({ status: "ok", database: true, engine: "hybrid", engine_reachable: true,
      synthetic_executable: false, production_executable: true, internal_calculation_configured: false,
      internal_access_authorized: false, internal_calculation_executable: false });
    if (path === "/internal/session") return json({ authorized: false });
    if (path === "/dataset-versions") return json([{ id: version, label: version, status: "published", production_eligible: true,
      created_at: "2026-12-08T00:00:00Z", published_at: null }]);
    if (path === "/taxonomy/segments") return json(SEGMENTS);
    if (path === "/taxonomy/powertrains") return json(POWERTRAINS);
    if (path === "/taxonomy/pairs") return json(PAIRS);
    if (path === "/parameters") return json(PARAMETERS);
    if (path === "/variants") return json([vehicle]);
    if (path === `/variants/${vehicle.id}/coverage`) return json({ variant_id: vehicle.id, complete: false, gaps: [] });
    return json({ error: { code: "NOT_AVAILABLE", message: "fixture" } }, 404);
  });
  await page.goto("/app/database?data=live&view=vehicles");
  const row = page.getByRole("table").getByRole("row", { name: new RegExp(vehicle.model) });
  await expect(row).toContainText("Linked");
  await row.getByRole("button", { name: /Check baseline coverage/ }).click();
  const record = page.locator(".catalog-record");
  await expect(record).toContainText("Incomplete for the checked baseline · the check reported no specific gaps.");
  await expect(record.getByRole("listitem")).toHaveCount(0);
  await expect(record).not.toContainText("Complete");
  await expect(record).not.toContainText(/calculation-ready/i);
  await record.getByRole("button", { name: "Close vehicle record" }).click();
  await expect(row).toContainText("Check baseline coverage");
  await row.getByRole("rowheader").getByRole("button").click();
  await expect(page.locator(".catalog-record")).toContainText("Check available");
});

test("mobile and tablet register fields fit without horizontal scrolling", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(catalogUrl);
  for (const width of [320, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const region = page.getByRole("region", { name: "Vehicle coverage table" });
    await expect(region.getByRole("row", { name: /Nexon\.ev/ })).toContainText("Battery electric");
    expect(await region.evaluate((element) => element.scrollWidth - element.clientWidth), `register overflow at ${width}px`).toBeLessThanOrEqual(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `page overflow at ${width}px`).toBeLessThanOrEqual(1);
  }
});
