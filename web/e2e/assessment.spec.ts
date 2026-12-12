import { expect, test, type Page } from "@playwright/test";

const SHOTS = process.env.SHOTS_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
};

const hero = (page: Page) => page.getByRole("region", { name: "Run result" });

async function fresh(page: Page) {
  await page.goto("/app");
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto("/app");
}

async function pickNexonPair(page: Page) {
  await fresh(page);
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();
  await page.getByRole("checkbox", { name: /Nexon petrol/ }).click();
  await page.getByRole("checkbox", { name: /Nexon\.ev/ }).click();
  await expect(page.getByText("DATA PENDING").first()).toBeVisible();
  const specs = page.getByRole("table", { name: "Selected vehicle specifications" });
  await expect(specs.getByRole("row", { name: /Engine or battery description/ })).toContainText("45 kWh");
  await expect(specs.getByRole("row", { name: /Kerb weight/ })).toContainText("SOURCE REQUIRED");
  await expect(specs.getByRole("row", { name: /Evidence/ })).toContainText("Illustrative catalogue · do not quote");
  await shot(page, "02-vehicles");
  await page.getByRole("button", { name: "Next: Scenario" }).click();
  await page.getByRole("button", { name: "Next: Missing data" }).click();
}

const stepTab = (page: Page, name: RegExp) => page.getByRole("navigation", { name: "Simulation steps" }).getByRole("button", { name });
const openStep = (page: Page, name: RegExp) => stepTab(page, name).click();

test("homepage leads into the cockpit", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Every kilometre has a footprint");
  await expect(page.getByText("SOURCE REQUIRED").first()).toBeVisible();
  const stageJump = page.getByRole("button", { name: "Jump to Use stage" });
  await stageJump.click();
  await expect(stageJump).toHaveAttribute("aria-pressed", "true");
  await shot(page, "01-home");
  await page.getByRole("link", { name: /Open the simulation/ }).first().click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByText("ILLUSTRATIVE").first()).toBeVisible();
});

test("homepage stays usable across the target viewport range", async ({ page }) => {
  for (const width of [375, 768, 1024, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("link", { name: /Open the simulation/ }).first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `horizontal overflow at ${width}px`).toBeLessThanOrEqual(0);
  }
});

test("full Nexon petrol vs Nexon.ev simulation", async ({ page }) => {
  await pickNexonPair(page);

  // Coverage gaps block the run until each is sourced or explicitly assumed.
  const run = page.getByRole("button", { name: /Run scenario/ }).first();
  await expect(run).toBeDisabled();
  await expect(page.getByText(/3 inputs in Missing data still need a source/)).toBeVisible();
  await page.getByLabel("Real-world-to-test ratio (petrol)").fill("0.85");
  await page.getByLabel("Assumption for Petrol kerb weight").fill("1250");
  await page.getByLabel("Assumption for Petrol AC refrigerant charge").fill("500");
  await expect(page.getByText("Coverage complete.")).toBeVisible();
  await expect(page.getByText("Complete · 3 assumed")).toBeVisible();

  // Validation sits next to the field.
  await page.getByLabel("Assumption for Petrol kerb weight").fill("50");
  await expect(page.getByText("Must be between 300 and 4,000 kg.")).toBeVisible();
  await page.getByLabel("Assumption for Petrol kerb weight").fill("1250");
  await shot(page, "03-scenario");

  await run.click();
  await expect(hero(page).getByText(/t CO2e lower|emit about the same/).first()).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "2 runs up to date" })).toBeVisible();
  await shot(page, "04-results");

  // The stage lens links the ribbon to every chart; clicking opens the Source Inspector.
  const useSeg = page.getByRole("button", { name: /Nexon\.ev, Use:/ });
  await useSeg.hover();
  await expect(page.getByRole("button", { name: "Use", exact: true })).toHaveAttribute("aria-pressed", "true");
  await useSeg.click();
  const drawer = page.getByRole("dialog", { name: /Source Inspector: Use/ });
  await expect(drawer).toContainText("Central Electricity Authority");
  await shot(page, "05-inspector");
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();

  for (const [tab, check] of [
    ["Sensitivity", "What moves the result"],
    ["Data & sources", "Quality shares by field (V11)"],
    ["Assumptions", "Scenario saved with this run"],
    ["Overview", "Lifecycle ribbon"],
  ] as const) {
    await page.getByRole("tab", { name: tab }).click();
    await expect(page.getByText(check).first()).toBeVisible();
    await shot(page, `06-${tab.toLowerCase().replace(/\W+/g, "-")}`);
  }

  // Every chart has a table twin.
  await page.getByRole("region", { name: "Lifecycle ribbon" }).getByRole("button", { name: "Table" }).click();
  await expect(page.getByRole("row", { name: /EoL credits \(separate, not in total\)/ })).toBeVisible();

  // Changing an assumption marks results stale; reload keeps illustrative runs in this tab.
  await openStep(page, /^Step 2: Scenario/);
  await page.getByRole("radio", { name: /^High ambition/ }).click();
  await expect(page.getByRole("status").filter({ hasText: "Inputs changed · re-run" }).first()).toBeVisible();
  await openStep(page, /^Step 5: Results/);
  await expect(page.getByText("Scenario changed since this run.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Re-run/ }).first()).toBeEnabled();
  await page.reload();
  await expect(hero(page).getByText(/t CO2e lower|emit about the same/).first()).toBeVisible();
  await openStep(page, /^Step 4: Parameters/);
  await page.getByRole("button", { name: /Re-run/ }).first().click();
  await expect(page).toHaveURL(/step=results/);
  await expect(page.getByText("Scenario changed since this run.")).toBeHidden();
});

test("full-chain scenario cannot be assumed away", async ({ page }) => {
  await fresh(page);
  await page.getByRole("button", { name: /Load example/ }).click();
  await openStep(page, /^Step 2: Scenario/);
  await page.getByRole("switch", { name: /Full chain/ }).check();
  await expect(page.getByText(/1 input in Missing data still need/)).toBeVisible();
  await openStep(page, /^Step 3: Missing data/);
  await expect(page.getByText("Indian upstream factor for electricity")).toBeVisible();
  await expect(page.getByText("Cannot be assumed", { exact: true })).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Simulation summary" }).getByRole("button", { name: /Run scenario/ })).toBeDisabled();
});

test("example loader runs the Nexon pair in two clicks", async ({ page }) => {
  await fresh(page);
  await page.getByRole("button", { name: /Load example/ }).click();
  await expect(page.getByText("Complete · 3 assumed")).toBeVisible();
  await page.getByRole("complementary", { name: "Simulation summary" }).getByRole("button", { name: /Run scenario/ }).click();
  await expect(hero(page).getByText(/t CO2e lower|emit about the same/).first()).toBeVisible();
  await expect(page).toHaveTitle(/Simulation · MOBIUS/);
});

test("story pages hand on from one to the next", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "Site" }).getByRole("link", { name: "Stages" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Seven stages, one loop");
  await page.getByRole("button", { name: /^Materials$/ }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Materials" })).toBeVisible();
  await page.getByRole("link", { name: /One number, traced end to end/ }).click();
  await expect(page).toHaveURL(/\/provenance$/);
  await expect(page.getByText("Central Electricity Authority, Version 22.0").first()).toBeVisible();
  await page.getByRole("link", { name: /Nexon petrol vs Nexon\.ev/ }).last().click();
  await expect(page).toHaveURL(/\/study$/);
  await expect(page.getByText("SOURCE REQUIRED").first()).toBeVisible();
  await page.getByRole("link", { name: /Open the simulation/ }).last().click();
  await expect(page).toHaveURL(/\/app$/);
});

test("database explorer filters by quality label", async ({ page }) => {
  await page.goto("/app/database");
  const quality = page.getByRole("group", { name: "Quality" });
  await quality.getByRole("button", { name: /^Proxy/ }).click();
  await expect(page.getByRole("row", { name: /Battery production factor/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /Grid emission factor/ })).toHaveCount(0);
  await quality.getByRole("button", { name: /^Source required/ }).click();
  await expect(page.getByRole("row", { name: /Real-world-to-test ratio/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /Charging efficiency/ })).toHaveCount(0);
  // The filtered view is a shareable link.
  await expect(page).toHaveURL(/quality=SOURCE_REQUIRED/);
  await shot(page, "07-database");
  // The curated seed records from data/records sit beside the simulation inputs.
  await page.getByRole("tab", { name: /Bundled seed records/ }).click();
  await page.getByRole("button", { name: /charging_efficiency/ }).click();
  await expect(page.getByText("data/records/parameters/charging_efficiency.yaml")).toBeVisible();
  await page.getByRole("group", { name: "Curated by" }).getByRole("button", { name: /Track 5/ }).click();
  await expect(page.getByRole("button", { name: /eol-elv-transport-fy2025-26/ })).toBeVisible();
});

test("old wizard URLs land in the cockpit; 404 and gallery render in the shell", async ({ page }) => {
  await page.goto("/app/assess/parameters");
  await expect(page).toHaveURL(/\/app$/);
  await page.goto("/app/does-not-exist");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Application" })).toBeVisible();
  await page.goto("/app/dev");
  await expect(page.getByRole("heading", { name: "Component gallery" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Lifecycle ribbon" })).toBeVisible();
});

for (const [path, width] of [["/app", 1440], ["/app", 320], ["/app/database", 1440]] as const) {
  test(`skip link reaches the main content: ${path} at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(path);
    const main = page.getByRole("main");
    await expect(main).toBeVisible();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(main).toBeFocused();
  });
}

test("lifecycle ribbon units support arrow-key selection", async ({ page }) => {
  await page.goto("/app/dev");
  const ribbon = page.getByRole("region", { name: "Lifecycle ribbon" });
  const lifetime = ribbon.getByRole("radio", { name: "Lifetime" });
  const perKm = ribbon.getByRole("radio", { name: "Per km" });
  await expect(lifetime).toBeChecked();
  await lifetime.focus();
  await page.keyboard.press("ArrowRight");
  await expect(perKm).toBeFocused();
  await expect(perKm).toBeChecked();
  await expect(ribbon.getByText(/^g CO2e per km over/)).toBeVisible();
  await page.keyboard.press("ArrowLeft");
  await expect(lifetime).toBeFocused();
  await expect(lifetime).toBeChecked();
  await expect(ribbon.getByText(/^kg CO2e per vehicle over/)).toBeVisible();
});

for (const theme of ["light", "dark"] as const) {
  test(`illustrative chart tags keep their own encoding and text contrast in ${theme} mode`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("mobius.theme", value), theme);
    await page.goto("/app/dev");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const tag = page.getByRole("region", { name: "Lifecycle ribbon" }).getByText("Illustrative", { exact: true });
    await expect(tag).toHaveCSS("background-image", /repeating-linear-gradient/);

    const { contrast, usesStageInk } = await tag.evaluate((element) => {
      const style = getComputedStyle(element);
      const reference = document.createElement("span");
      reference.style.color = "var(--stage-end_of_life)";
      element.parentElement!.append(reference);
      const stageInk = getComputedStyle(reference).color;
      reference.remove();
      const rgb = (color: string) => color.match(/\d+(?:\.\d+)?/g)!.slice(0, 3).map(Number);
      const luminance = (channels: number[]) => channels.reduce((sum, channel, i) => {
        const v = channel / 255;
        return sum + [0.2126, 0.7152, 0.0722][i] * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
      }, 0);
      const foreground = rgb(style.color);
      const hatch = rgb(style.backgroundColor).map((channel, i) => channel * 0.92 + foreground[i] * 0.08);
      const a = luminance(foreground);
      const b = luminance(hatch);
      return { contrast: (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), usesStageInk: style.color === stageInk };
    });
    expect(contrast).toBeGreaterThanOrEqual(4.5);
    expect(usesStageInk).toBe(false);
  });
}

for (const path of ["/", "/stages", "/provenance", "/study", "/app", "/app/database", "/app/methodology"]) {
  test(`no horizontal scroll at phone width: ${path}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });
}

for (const [width, path] of [[820, "/app/curate"], [820, "/app/database"], [820, "/app/reports"], [390, "/app/curate"], [390, "/app/reports"]] as const) {
  test(`no horizontal scroll at ${width} px: ${path}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 });
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });
}

test("mobile navigation shows labels and theme changes are available in workspace settings", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 844 });
  await page.goto("/app");
  const nav = page.getByRole("navigation", { name: "Application" });
  for (const label of ["Simulation", "Database", "Methodology", "Reports", "Data review"]) {
    await expect(nav.getByRole("link", { name: label }).getByText(label, { exact: true })).toBeVisible();
  }
  await expect(page.getByRole("note").filter({ hasText: "Not MOBIUS results · do not quote" })).toBeVisible();
  await page.getByText("Workspace settings", { exact: true }).click();
  await page.getByRole("button", { name: "Dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await nav.getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("heading", { name: "Reports", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No assessment report yet" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
});

test("results fit at phone width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await fresh(page);
  await page.getByRole("button", { name: /Load example/ }).click();
  await page.getByRole("button", { name: /Run scenario \(sticky\)/ }).click();
  await expect(hero(page).getByText(/t CO2e lower|emit about the same/).first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await page.getByRole("navigation", { name: "Simulation steps" }).scrollIntoViewIfNeeded();
  await expect(stepTab(page, /^Step 5: Results/)).toBeInViewport({ ratio: 0.95 });
  await shot(page, "08-mobile-results");
});

test("tabs gate, flag and navigate", async ({ page }) => {
  await fresh(page);
  // Locked steps stay focusable and explain themselves, so they carry aria-disabled, not disabled.
  await expect(stepTab(page, /^Step 2: Scenario/)).toHaveAttribute("aria-disabled", "true");
  await expect(stepTab(page, /^Step 5: Results/)).toHaveAttribute("aria-disabled", "true");
  await stepTab(page, /^Step 5: Results/).click({ force: true });
  await expect(page.getByText(/Results opens after a run/)).toBeVisible();
  await page.getByRole("button", { name: /Load example/ }).click();
  await expect(stepTab(page, /^Step 2: Scenario/)).not.toHaveAttribute("aria-disabled", "true");
  await expect(stepTab(page, /^Step 5: Results/)).toHaveAttribute("aria-disabled", "true"); // locked until a run exists
  // Summary Edit links jump to their tab, and the URL records it.
  await page.getByRole("button", { name: "Edit Parameters" }).click();
  await expect(page).toHaveURL(/step=parameters/);
  await expect(page.getByRole("heading", { name: /Sourced values/ })).toBeVisible();
  await page.getByRole("navigation", { name: "Parameter groups" }).getByRole("button", { name: /Battery/ }).click();
  await expect(page.getByLabel("Battery production factor", { exact: true })).toBeVisible();
  // Choosing a vehicle never moves the user off the Vehicles tab.
  await openStep(page, /^Step 1: Vehicles/);
  await page.getByRole("checkbox", { name: /Nexon petrol/ }).click();
  await expect(page).toHaveURL(/step=vehicles/);
  await page.getByRole("checkbox", { name: /Nexon petrol/ }).click();
  await expect(page).toHaveURL(/step=vehicles/);
});

test("light theme is the default and the toggle switches both themes", async ({ page }) => {
  await page.goto("/app/database");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  const theme = page.getByRole("group", { name: "Theme" });
  await expect(theme.getByRole("button", { name: "Light theme" })).toHaveAttribute("aria-pressed", "true");
  await theme.getByRole("button", { name: "Dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await theme.getByRole("button", { name: "Light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("homepage shows the matching pencil sketch when WebGL 2 is disabled", async ({ page }) => {
  await page.addInitScript(() => {
    const getContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type: string, options?: unknown) {
      return type === "webgl2" ? null : Reflect.apply(getContext, this, [type, options]);
    } as typeof getContext;
  });
  const modelRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/hero/car.glb")) modelRequests.push(request.url());
  });
  const poster = page.waitForResponse((response) => response.url().endsWith("/hero/car-sketch.webp"));
  await page.goto("/");
  await expect(page.getByRole("img", { name: "Tata Nexon pencil sketch" })).toBeVisible();
  expect((await poster).ok()).toBe(true);
  await expect(page.locator(".hsheet-balloons")).toBeVisible();
  await expect(page.locator(".hsheet-3d-canvas")).toHaveCount(0);
  expect(modelRequests).toEqual([]);
});
