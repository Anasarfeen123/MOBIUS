import { expect, test } from "@playwright/test";

const catalogUrl = "/app/database?view=vehicles";

test("the vehicle register preserves units and opens a keyboard-returnable record", async ({ page }) => {
  await page.goto(catalogUrl);
  const table = page.getByRole("table");
  const petrol = table.getByRole("button", { name: "Tata Nexon petrol", exact: true });
  await expect(page.getByText("1–2 of 2 vehicles")).toBeVisible();
  await expect(table.getByRole("row", { name: /Nexon petrol/ })).toContainText("vehicle-km");
  await expect(page.getByRole("img", { name: "2023 Tata Nexon XZA+" })).toBeVisible();
  await expect(page.getByText("Representative photo", { exact: false })).toHaveCount(2);

  await petrol.focus();
  await page.keyboard.press("Enter");
  const record = page.getByRole("region", { name: "Tata Nexon petrol" });
  await expect(record.getByRole("heading")).toBeFocused();
  await expect(record.getByText("Not recorded", { exact: true })).toBeVisible();
  await expect(record).toContainText("Dataset version");
  await expect(record).toContainText("Coverage unavailable");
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
