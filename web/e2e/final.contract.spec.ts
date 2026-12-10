import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import type { Run, RunResult, Scenario, Variant } from "../src/api/types";
import { PAIRS, PARAMETERS, POWERTRAINS, SEGMENTS, VARIANTS } from "../src/data/fixtures";
import { num } from "../src/lib/format";
import { compare, computeResult, tornado } from "../src/data/model";

const CURRENT = "fixture-current";
const HISTORY = "fixture-historical";
const PRIVATE = "fixture-research";
const REFERENCE = "fixture-reference";
const SECRET = "RESTRICTED_TEST_SENTINEL";
const MOCK_DATE = "2026-12-08T00:00:00Z";
const scenario: Scenario = {
  dataset_version: HISTORY, lifetime_km: 150000, years: 15, grid_scenario: "constant",
  blend: "E0", full_chain: false, occupancy: 1, battery_replacement: 0, cell_country: "IN",
  overrides: {}, user_assumptions: [],
};
const ids = ["snapshot-petrol", "snapshot-ev"];

function versions(auth: boolean) {
  return [
    { id: CURRENT, label: CURRENT, status: "published", production_eligible: true },
    { id: HISTORY, label: HISTORY, status: "retired" },
    ...(auth ? [
      { id: PRIVATE, label: PRIVATE, status: "draft", research_eligible: true },
      { id: REFERENCE, label: REFERENCE, status: "draft", research_reference_only: true },
    ] : []),
  ].map((version) => ({ ...version, created_at: MOCK_DATE, published_at: null }));
}

async function fixtures() {
  const variants = VARIANTS.filter((v) => v.subcategory_code === "CAR_COMPACT_SUV").slice(0, 2);
  const historical = variants.map((v) => ({ ...v, dataset_version: HISTORY, has_specifications: true, has_product_system: true }));
  const raw = await Promise.all(historical.map((v, i) => computeResult(ids[i], v, scenario)));
  const results: RunResult[] = raw.map((result) => ({
    ...result, mode: "live", engine: "hybrid", illustrative: true,
    disclosure_scope: "public", dataset_version: HISTORY, scenario_classification: "illustrative_synthetic",
    hybrid_detail: { characterisation_method: "Illustrative test methodology", hybrid_engine_version: "test-1",
      component_versions: { numpy: "fixture", openlca: "fixture" },
      numpy_kg_co2e: result.stages[4].kg_co2e, openlca_kg_co2e: result.fixed_kg_co2e, missing_stages: [], unharmonized_exchanges: [] },
  }));
  const comparison = compare({ result: results[0], variant: historical[0] }, { result: results[1], variant: historical[1] });
  const ev = historical.find((v) => v.powertrain_code === "BEV")!;
  const petrol = historical.find((v) => v.powertrain_code === "ICE_PETROL")!;
  const sensitivity = { ...tornado(ev, petrol, scenario), excluded: [{ code: "test_exclusion", reason: "No sourced range in test fixture" }] };
  return { variants: historical, results, comparison, sensitivity };
}

async function mockApi(page: Page, options: { fail?: boolean; empty?: boolean; engine?: boolean; logoutFails?: boolean; large?: boolean } = {}) {
  const f = await fixtures();
  let authorized = false;
  let polls = 0;
  const created = new Map<string, { result: RunResult; variant: Variant }>();
  await page.route(/\/(?:demo-api\/)?(?:api\/v1\/|health(?:$|\?))/, async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const demo = url.pathname.startsWith("/demo-api");
    const path = url.pathname.replace(/^\/demo-api/, "").replace(/^\/api\/v1/, "");
    const method = req.method();
    // The mock checks browser auth intent via the same-origin credential transport.
    const internal = authorized && !demo && Boolean((await req.allHeaders()).cookie?.includes("mock-session"));
    const json = (value: unknown, status = 200, headers = {}) => route.fulfill({ json: value, status, headers: { "Cache-Control": "private, no-store", ...headers } });
    const forbidden = () => json({ error: { code: "FORBIDDEN", message: SECRET } }, 403);
    if (path === "/health") return json({ status: "ok", database: true, engine: "hybrid", engine_reachable: options.engine !== false,
      synthetic_executable: demo, production_executable: !demo && options.engine !== false,
      internal_calculation_configured: !demo, internal_access_authorized: internal, internal_calculation_executable: internal });
    if (path === "/internal/session") {
      if (method === "POST") {
        authorized = true;
        return json({ authorized: true }, 200, { "Set-Cookie": "mock-session=1; Path=/; HttpOnly; SameSite=Strict" });
      }
      if (method === "DELETE") {
        if (options.logoutFails) return json({ error: { code: "SERVER_ERROR", message: SECRET } }, 500);
        authorized = false;
        return json({ authorized: false }, 200, { "Set-Cookie": "mock-session=; Max-Age=0; Path=/; HttpOnly" });
      }
      return json({ authorized: internal });
    }
    if (path === "/dataset-versions") return json(options.empty ? [] : demo
      ? [{ id: CURRENT, label: CURRENT, status: "published", is_synthetic: true, created_at: MOCK_DATE, published_at: MOCK_DATE }]
      : versions(internal));
    if (path === "/taxonomy/segments") return json(SEGMENTS);
    if (path === "/taxonomy/powertrains") return json(POWERTRAINS);
    if (path === "/taxonomy/pairs") return json(PAIRS);
    const version = url.searchParams.get("dataset_version") ?? CURRENT;
    if (path === "/variants") {
      if (options.large) return json(Array.from({ length: 5000 }, (_, index) => ({
        ...f.variants[0], dataset_version: version, variant: `Illustrative variant ${String(index).padStart(4, "0")}`,
        id: `catalog-${index}`, has_product_system: index % 2 === 0, model_year: 2020 + index % 5,
      })));
      if ([PRIVATE, REFERENCE].includes(version) && !internal) return forbidden();
      return json(options.empty ? [] : f.variants.map((v) => ({ ...v, dataset_version: version, ...(version === REFERENCE ? { has_product_system: false } : {}) })));
    }
    if (path === "/parameters") return json(internal && version === PRIVATE ? [
      { ...PARAMETERS[0], label: "Internal fixture parameter", base: 12345.67, source: { ...PARAMETERS[0].source, title: SECRET } },
    ] : [...PARAMETERS, { ...PARAMETERS[0], code: "withheld-test", label: "Withheld fixture observation",
      base: 12345.67, low: 12340, high: 12350, withheld: "Licence forbids redistribution",
      source: { ...PARAMETERS[0].source, locator: SECRET, publisher: "=1+1" },
    }]);
    if (path.endsWith("/coverage")) return json({ variant_id: path.split("/")[2], complete: true, gaps: [] });
    if (path === "/runs" && method === "POST") {
      const body = req.postDataJSON();
      const variant = f.variants.find((v) => v.id === body.variant_id)!;
      const original = f.results.find((r) => r.variant_id === variant.id)!;
      const id = `created-${variant.id}`;
      const isPrivate = body.scenario.dataset_version === PRIVATE;
      const result: RunResult = { ...original, run_id: id, scenario: body.scenario, dataset_version: body.scenario.dataset_version,
        ...(isPrivate ? {
          illustrative: false, disclosure_scope: "internal_educational", research_scenario: true,
          scenario_classification: "internal_research_scenario", limitations: ["Mixed-GWP fixture", SECRET],
          hybrid_detail: { ...original.hybrid_detail, missing_stages: ["maintenance"], unharmonized_exchanges: ["test-exchange"] },
        } : {}),
      };
      created.set(id, { result, variant });
      return json({ id, status: "queued" }, 202);
    }
    const runMatch = /^\/runs\/([^/]+)(\/results|\/snapshot)?$/.exec(path);
    if (runMatch) {
      const [, id, isResult] = runMatch;
      if (id === "pending") return json({ error: { code: "RUN_NOT_READY", message: SECRET } }, 409);
      if (id === "failure") return json({ error: { code: "RUN_FAILED", message: SECRET } }, 409);
      const result = created.get(id)?.result ?? f.results.find((r) => r.run_id === id);
      if (id === "misrouted-research") return json({ ...f.results[0], run_id: id, disclosure_scope: "internal_educational", limitations: [SECRET] });
      if (!result) return forbidden();
      if (result.disclosure_scope === "internal_educational" && !internal) return forbidden();
      if (isResult === "/snapshot") return json({ run_id: id, snapshot_hash: result.snapshot_hash, snapshot: {
        disclosure_scope: result.disclosure_scope, dataset_version: result.dataset_version, variant_id: result.variant_id,
        specifications: { illustrative_fixture_mass: 1400 }, specification_units: { illustrative_fixture_mass: "kg" },
        applicable_parameter_codes: ["illustrative_fixture_param"], parameters: { illustrative_fixture_param: 1 },
      } });
      if (isResult) return json(result);
      polls++;
      return json({ id, status: options.fail ? "failed" : polls < 3 ? "running" : "succeeded",
        error: options.fail ? { code: "RUN_FAILED", message: SECRET } : null });
    }
    if (path === "/comparisons") return json({ ...f.comparison, run_ids: req.postDataJSON().run_ids });
    if (path === "/sensitivity/tornado") return json(f.sensitivity);
    return json({ error: { code: "NOT_AVAILABLE", message: SECRET } }, 404);
  });
  return f;
}

async function configureRun(page: Page) {
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();
  await page.getByRole("checkbox", { name: /Nexon petrol/ }).click();
  await page.getByRole("checkbox", { name: /Nexon\.ev/ }).click();
  await page.getByRole("button", { name: "Next: Scenario" }).click();
  await page.getByRole("button", { name: "Next: Missing data" }).click();
  await expect(page.getByText("No missing inputs.")).toBeVisible();
  await page.getByRole("button", { name: "Next: Parameters" }).click();
}

test("API fixture journey reconciles lifecycle, sources, sensitivity and printable report", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const f = await mockApi(page);
  await page.goto("/");
  await page.getByRole("link", { name: /Open the simulation/ }).first().click();
  await page.goto("/app?data=live");
  await configureRun(page);
  await page.getByRole("button", { name: /Run scenario/ }).first().click();
  await expect(page.getByRole("region", { name: "Run result" })).toBeVisible();
  await expect(page.getByText("NumPy contribution").first()).toBeVisible();
  await page.getByRole("tab", { name: "Lifecycle" }).click();
  await page.getByRole("tabpanel", { name: "Lifecycle", exact: true }).locator('[data-panel="lifecycle"]').getByRole("button", { name: /Nexon\.ev, Use:/ }).click();
  await expect(page.getByRole("dialog", { name: /Source Inspector: Use/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("tab", { name: "Break-even" }).click();
  await expect(page.getByRole("img", { name: /Cumulative emissions over distance/ })).toBeVisible();
  await page.getByRole("tab", { name: "Sensitivity" }).click();
  await page.getByText(/Excluded parameters/).click();
  await expect(page.getByText("No sourced range in test fixture")).toBeVisible();
  await page.getByRole("link", { name: "Assessment report" }).click();
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
  await page.evaluate(() => { window.print = () => { document.body.dataset.printInvoked = "true"; }; });
  await page.getByRole("button", { name: "Print or save PDF" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-print-invoked", "true");
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".assessment-print")).toBeVisible();
  await expect(page.locator(".assessment-print").getByText(/DO NOT QUOTE/)).toBeVisible();
  await expect(page.locator(".assessment-print").getByText("Retirement credits (reported separately)")).toBeVisible();
  await expect(page.locator(".assessment-print").getByText("Vehicle specifications pinned to the run").first()).toBeVisible();
  const printableTotal = num(f.results[0].total_kg_co2e, 2);
  await expect(page.locator(".assessment-print").getByRole("row", { name: /Lifecycle total before credits/ })).toContainText(printableTotal);
  await page.pdf({ path: test.info().outputPath("illustrative-assessment.pdf"), preferCSSPageSize: true });
  expect(errors).toEqual([]);
});

test("research is gated, CSV and print are blocked, logout clears research even when DELETE fails", async ({ page }) => {
  const logs: string[] = [];
  page.on("console", (message) => logs.push(message.text()));
  await mockApi(page, { logoutFails: true });
  await page.goto("/app?data=live");
  await expect(page.getByRole("combobox", { name: /Dataset version/ }).locator(`option[value="${PRIVATE}"]`)).toHaveCount(0);
  await page.getByLabel("Internal research access").fill("mock-token");
  await page.getByRole("button", { name: "Unlock research data" }).click();
  const dataset = page.getByRole("combobox", { name: /Dataset version/ });
  await dataset.selectOption(REFERENCE);
  await expect(page.getByText(/Reference-only dataset/).first()).toBeVisible();
  await dataset.selectOption(PRIVATE);
  await expect(page.getByTitle("Dataset version these runs use")).toContainText(PRIVATE);
  await configureRun(page);
  await page.getByRole("button", { name: /Run scenario/ }).first().click();
  await expect(page.getByRole("region", { name: "Run result" })).toContainText("cannot be definitively ranked");
  await page.getByRole("tab", { name: "Break-even" }).click();
  await expect(page.getByRole("tabpanel", { name: "Break-even" })).toContainText("Definitive breakeven unavailable");
  await page.getByRole("tab", { name: "Data & sources" }).click();
  await expect(page.getByRole("button", { name: "CSV" })).toHaveCount(0);
  await page.getByRole("link", { name: "Assessment report" }).click();
  await expect(page.getByText("Report export is restricted")).toBeVisible();
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".assessment-print")).toHaveCount(0);
  await expect(page.locator("#root")).toBeHidden();
  await page.emulateMedia({ media: "screen" });
  const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]));
  for (const item of [SECRET, PRIVATE, "mock-token", "created-"]) expect(storage).not.toContain(item);
  await page.getByRole("link", { name: "Open simulation results" }).click();
  await page.getByRole("button", { name: /Step 1: Vehicles/ }).click();
  await page.getByRole("button", { name: "Lock research access" }).click();
  await expect(page.getByLabel("Internal research access")).toBeVisible();
  await expect(page.locator("body")).not.toContainText(SECRET);
  await page.reload();
  await expect(page.getByRole("combobox", { name: /Dataset version/ }).locator(`option[value="${PRIVATE}"]`)).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(SECRET);
  expect(logs.join("\n")).not.toContain(SECRET);
  expect(logs.join("\n")).not.toContain("mock-token");
});

test("historical lookup handles pending, failed and inaccessible runs", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app/reports?data=live");
  const load = async (value: string) => {
    await page.getByLabel("Historical run IDs").fill(value);
    await page.getByRole("button", { name: "Load snapshot" }).click();
  };
  await load("pending");
  await expect(page.getByText(/still pending/)).toBeVisible();
  await load("failure");
  await expect(page.getByText("The calculation failed.")).toBeVisible();
  await load("forbidden");
  await expect(page.getByText("Access to this resource is restricted.")).toBeVisible();
  await expect(page.locator("body")).not.toContainText(SECRET);
  await load("misrouted-research");
  await expect(page.getByText("Access to this resource is restricted.")).toBeVisible();
  await expect(page.locator("body")).not.toContainText(SECRET);
  await load(ids.join(", "));
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
  await expect(page.locator(".report-screen")).toContainText(HISTORY);
});

test("empty and unavailable catalogs and failed runs stay explicit", async ({ page }) => {
  await mockApi(page, { empty: true, engine: false });
  await page.goto("/app/database?data=live&view=vehicles");
  await expect(page.getByText("No vehicles match this version and filter.")).toBeVisible();
  await page.goto("/app?data=live");
  await expect(page.getByText(/runs need the calculation engine/i).first()).toBeVisible();
});

test("failed run hides backend diagnostics", async ({ page }) => {
  await mockApi(page, { fail: true });
  await page.goto("/app?data=live");
  await configureRun(page);
  await page.getByRole("button", { name: /Run scenario/ }).first().click();
  await expect(page.getByText(/The calculation failed/).first()).toBeVisible();
  await expect(page.locator("body")).not.toContainText(SECRET);
});

test("network outage falls back to public historical snapshots without synthetic substitution", async ({ page }) => {
  const f = await fixtures();
  const runs: Run[] = f.results.map((result) => ({ id: result.run_id, variant_id: result.variant_id, status: "succeeded", snapshot_hash: result.snapshot_hash,
    dataset_version: HISTORY, engine: "hybrid", mode: "cached", created_at: MOCK_DATE, finished_at: MOCK_DATE, error: null }));
  await page.route("**/*", (route) => new URL(route.request().url()).hostname === "localhost"
    ? route.fallback() : route.abort("internetdisconnected"));
  await page.route(/\/health$/, (route) => route.abort("internetdisconnected"));
  await page.route("**/cache/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("index.json")) return route.fulfill({ json: { disclosure_scope: "public", dataset_version: HISTORY, generated_at: MOCK_DATE,
      segments: SEGMENTS, pairs: PAIRS, powertrains: POWERTRAINS, variants: f.variants, parameters: [], runs,
      comparisons: [{ run_ids: ids, file: "comparison.json", tornado_file: "sensitivity.json" }] } });
    // An intentionally fabricated response verifies the public cached-response contract.
    if (path.endsWith("comparison.json")) return route.fulfill({ json: { ...f.comparison, illustrative: false } });
    if (path.endsWith("sensitivity.json")) return route.fulfill({ json: { ...f.sensitivity, illustrative: false } });
    const run = f.results.find((r) => path.endsWith(`/${r.run_id}.json`));
    return run ? route.fulfill({ json: { ...run, illustrative: false, scenario_classification: "validated_production" } }) : route.abort();
  });
  await page.goto("/?data=auto");
  await expect(page.locator(".hsheet-drawing")).toHaveAttribute("data-3d", /ready|failed/, { timeout: 15_000 });
  const drawing = page.locator(".hsheet-drawing");
  if (await drawing.getAttribute("data-3d") === "ready") await expect(drawing.locator("canvas")).toBeVisible();
  else await expect(drawing.getByRole("img", { name: "Tata Nexon.ev reference image" })).toBeVisible();
  await page.getByRole("link", { name: /Open the simulation/ }).first().click();
  await expect(page.locator(".hsheet-3d canvas")).toHaveCount(0);
  await page.getByRole("link", { name: "Reports", exact: true }).click();
  await expect(page.getByText("CACHED", { exact: true }).first()).toBeVisible();
  await page.getByLabel("Historical run IDs").fill(ids.join(", "));
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
  await expect(page.locator(".report-screen")).toContainText("CACHED · HISTORICAL");
  await page.getByRole("link", { name: "View snapshot charts" }).click();
  await expect(page.getByRole("region", { name: "Run result" })).toBeVisible();
  await page.getByRole("tab", { name: "Lifecycle" }).click();
  const ribbon = page.getByRole("region", { name: "Lifecycle ribbon" });
  await ribbon.getByRole("button", { name: "Table" }).click();
  await expect(ribbon.getByRole("row", { name: /EoL credits/ })).toBeVisible();
  await page.getByRole("link", { name: "Assessment report" }).click();
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
});

test("public CSV excludes withheld values and spreadsheet formulas", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app/database?data=live");
  await page.getByLabel("Search the database").fill("Withheld fixture observation");
  const csv = page.getByRole("button", { name: "CSV" });
  await expect(csv).toBeEnabled();
  const download = page.waitForEvent("download");
  await csv.click();
  const body = await readFile((await (await download).path())!, "utf8");
  expect(body).toContain("Withheld fixture observation");
  expect(body).toContain("\x27=1+1");
  expect(body).not.toContain("12345.67");
  expect(body).not.toContain(SECRET);
});

test("large catalog caps rendered rows and keeps search and sorting usable", async ({ page }, testInfo) => {
  await mockApi(page, { large: true });
  await page.setViewportSize({ width: 390, height: 844 });
  const start = performance.now();
  await page.goto("/app/database?view=vehicles&data=live");
  await expect(page.getByText(/1–40 of 5000 vehicles/)).toBeVisible();
  const loaded = performance.now();
  const table = page.getByRole("region", { name: "Vehicle coverage table" });
  await expect(table.getByRole("row")).toHaveCount(41);
  await expect(page.getByRole("button", { name: "Next vehicles" })).toBeEnabled();
  await page.getByRole("button", { name: "Dark theme" }).click();
  const searched = performance.now();
  await page.getByRole("searchbox", { name: "Search vehicles" }).fill("4999");
  await expect(table.getByRole("row")).toHaveCount(2);
  const found = performance.now();
  await expect(table.getByRole("row").last()).toContainText("4999");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await testInfo.attach("catalog-performance", {
    contentType: "application/json",
    body: JSON.stringify({ rows: 5000, renderedRows: 40, navigationToFirstPageMs: Math.round(loaded - start), searchToSingleRowMs: Math.round(found - searched) }),
  });
});

test("dataset switching scopes results and does not send research cookies to demo", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app?data=live");
  await page.getByLabel("Internal research access").fill("mock-token");
  await page.getByRole("button", { name: "Unlock research data" }).click();
  await page.getByRole("combobox", { name: /Dataset version/ }).selectOption(PRIVATE);
  await expect(page.getByTitle("Dataset version these runs use")).toContainText(PRIVATE);
  await configureRun(page);
  await page.getByRole("button", { name: /Run scenario/ }).first().click();
  await expect(page.getByRole("region", { name: "Run result" })).toBeVisible();
  const request = page.waitForRequest((req) => new URL(req.url()).pathname === "/demo-api/api/v1/dataset-versions");
  await page.getByRole("button", { name: "Demo data", exact: true }).click();
  expect((await (await request).allHeaders()).cookie).toBeUndefined();
  await expect(page.getByText("DEMO", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Run result" })).toHaveCount(0);
  await page.getByRole("button", { name: "Real data", exact: true }).click();
  await expect(page.getByRole("region", { name: "Run result" })).toHaveCount(0);
});
