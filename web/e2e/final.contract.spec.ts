import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import type { Run, RunResult, Scenario, Variant } from "../src/api/types";
import { PAIRS, PARAMETERS, POWERTRAINS, SEGMENTS, VARIANTS } from "../src/data/fixtures";
import { num } from "../src/lib/format";

// Opt-in visual QA: SHOTS_DIR=<dir> [SHOTS_WIDTH=390|820|1440] [SHOTS_THEME=light|dark] saves screenshots.
const SHOTS = process.env.SHOTS_DIR;
const SHOTS_WIDTH = Number(process.env.SHOTS_WIDTH || 1440);
const SHOTS_THEME = process.env.SHOTS_THEME || "light";
async function prepareShots(page: Page) {
  if (!SHOTS) return;
  await page.addInitScript((theme) => localStorage.setItem("mobius.theme", theme), SHOTS_THEME);
  await page.setViewportSize({ width: SHOTS_WIDTH, height: SHOTS_WIDTH < 600 ? 844 : 1000 });
}
async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  await page.waitForTimeout(700); // let entrance transitions settle
  await page.screenshot({ path: `${SHOTS}/${name}-${SHOTS_WIDTH}-${SHOTS_THEME}.png` });
}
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

function versions(auth: boolean, lineage = false) {
  const parent = (label: string | null, open: boolean) => lineage ? { parent_label: label, public_disclosure_allowed: open } : {};
  return [
    { id: CURRENT, label: CURRENT, status: "published", production_eligible: true, variant_count: 2, pinned_count: 2, cutoff_count: 3,
      inventory_completeness: { status: "PARTIAL", cutoff_flows: 3, breakeven_suitable: false, comparison_suitable: false }, ...parent(null, true) },
    { id: HISTORY, label: HISTORY, status: "retired" },
    ...(auth ? [
      { id: PRIVATE, label: PRIVATE, status: "draft", research_eligible: true, ...parent(CURRENT, false) },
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
    fuel_boundary: { mode: "legacy_ttw", ar6_edition: "2021", mixed_gwp_disclosed: false },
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

async function mockApi(page: Page, options: { fail?: boolean; empty?: boolean; engine?: boolean; logoutFails?: boolean; large?: boolean; identityHistory?: boolean; lineage?: boolean; signInReadiness?: Promise<void>; session?: { revoked: boolean }; snapshot?: "missing" | "denied" | "mismatch"; unsuitable?: boolean } = {}) {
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
    const internal = authorized && !options.session?.revoked && !demo && Boolean((await req.allHeaders()).cookie?.includes("mock-session"));
    const json = (value: unknown, status = 200, headers = {}) => route.fulfill({ json: value, status, headers: { "Cache-Control": "private, no-store", ...headers } });
    // A revoked session answers as the API does when the token is rotated: INTERNAL_ACCESS_DENIED.
    const forbidden = () => json({ error: { code: options.session?.revoked ? "INTERNAL_ACCESS_DENIED" : "FORBIDDEN", message: SECRET } }, 403);
    if (path === "/health" && internal) await options.signInReadiness;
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
      : versions(internal, options.lineage));
    // Additive architecture reads (database-frontend contract, d67fb6a); without `lineage` they 404 as on main.
    if (options.lineage && path === `/dataset-versions/${PRIVATE}/differences`) return internal ? json({
      dataset_version: PRIVATE, base_dataset_version: CURRENT,
      processes: { added: 2, removed: 1, changed: 0, unchanged: 40 }, parameters: { added: 0, removed: 0, changed: 3, unchanged: 29 },
    }) : json({ error: { code: "NOT_AVAILABLE", message: SECRET } }, 404);
    if (options.lineage && path === "/corrections") return internal ? json({ next_cursor: null, items: [
      { id: "correction-1", code: "FIX-001", found_on: "2026-12-10", old_dataset_version: CURRENT, new_dataset_version: PRIVATE, has_resolution: true },
      { id: "correction-2", code: "FIX-002", found_on: "2026-12-11", old_dataset_version: CURRENT, new_dataset_version: null, has_resolution: false },
    ] }) : forbidden();
    // #103 source-version comparison for a correction's version pair.
    if (options.lineage && path === "/corrections/correction-1/source-differences") {
      if (!internal) return forbidden();
      const open = { code: "PUBLIC-FIXTURE", may_store_values: true, may_transform_values: true, may_redistribute_values: true };
      const cite = (locator: string) => ({ id: "catalog-source", citation_key: "fixture-primary", title: "Inventory fixture source", edition: null, locator });
      const side = (record_id: string, extra: object) => ({ record_id, value: null, low: null, high: null, unit: null, verification: "verified",
        withheld: false, citation: null, licence: open, ...extra });
      return json({ correction_id: "correction-1", old_dataset_version: CURRENT, new_dataset_version: PRIVATE, next_cursor: null, items: [
        { kind: "parameter", identity: ["charging_efficiency"],
          previous: side("p-old", { value: 0.85, low: 0.8, high: 0.9, unit: "fraction", citation: cite("Table 2") }),
          successor: side("p-new", { value: 0.88, low: 0.8, high: 0.9, unit: "fraction", citation: cite("Table 3") }) },
        { kind: "exchange", identity: ["nexon-inventory", "output", "nexon-vehicle", "true", "false", ""],
          previous: side("r-old", { value: 1, unit: "item", verification: "unverified" }),
          successor: side("r-new", { value: 1, unit: "item" }) },
        { kind: "exchange", identity: ["nexon-inventory", "input", "steel", "false", "false", "steel"],
          previous: side("s-old", { value: 600, unit: "kg", citation: cite("Table 4") }),
          successor: side("s-new", { withheld: true, licence: { ...open, code: "RESTRICTED-FIXTURE", may_redistribute_values: false } }) },
      ] });
    }
    const compositionMatch = options.lineage ? /^\/variants\/([^/]+)\/composition$/.exec(path) : null;
    if (compositionMatch) {
      const line = { material_id: "m", basis: "measured", origin: "india", mass_low_kg: null, mass_high_kg: null, withheld: false, source_id: "catalog-source" };
      const page = (items: object[], extra: object) => json({ variant_id: compositionMatch[1], dataset_version: PRIVATE, kerb_weight_kg: 1250,
        unresolved_material_cutoff: null, unresolved_material_kg: null, total: 3, next_cursor: null, ...extra, items });
      if (compositionMatch[1] === f.variants[0].id) return url.searchParams.get("cursor") === "second-lines"
        ? page([{ ...line, id: "l3", component: "Wheels", material_code: "al", material_name: "Fixture aluminium", mass_kg: 60, locator: "Table 3" }],
          { composition_kg: 1240, relative_error: 0.008, within_tolerance: true, unresolved_material_cutoff: false })
        : page([{ ...line, id: "l1", component: "Body", material_code: "steel", material_name: "Fixture steel", mass_kg: 800, mass_low_kg: 780, mass_high_kg: 820, locator: "Table 1" },
          { ...line, id: "l2", component: "Battery pack", material_code: "cells", material_name: "Fixture cells", mass_kg: 380, locator: "Table 2" }],
          { composition_kg: 1240, relative_error: 0.008, within_tolerance: true, unresolved_material_cutoff: false, next_cursor: "second-lines" });
      return page([{ ...line, id: "w1", component: "Body", material_code: "steel", material_name: "Fixture steel", mass_kg: 700, locator: "Table 1" },
        { ...line, id: "w2", component: "Restricted part", material_code: "x", material_name: "Fixture restricted material", mass_kg: null, withheld: true, source_id: null, locator: null }],
        { composition_kg: null, relative_error: null, within_tolerance: null, total: 2 });
    }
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
      return json(options.empty ? [] : [
        ...f.variants.map((v) => ({ ...v, id: options.identityHistory && version === HISTORY ? `historical-${v.id}` : v.id,
          vehicle_identity_id: `identity-${v.id}`, dataset_version: version, ...(version === REFERENCE ? { has_product_system: false } : {}) })),
        ...(url.searchParams.has("dataset_version") ? [{ ...f.variants[0], id: "wrong-version", variant: "Wrong version fixture", dataset_version: "unselected" }] : []),
      ]);
    }
    if (path === "/processes") {
      const cursor = url.searchParams.get("cursor");
      const q = url.searchParams.get("q");
      const process = { id: "vehicle-process", code: "vehicle", name: "Nexon fixture inventory", stage: "materials",
        verification: "verified", boundary: "cradle_to_grave", gwp_set: "Mixed GWP fixture", dataset_version: version };
      return json({ total: q ? 1 : 2, next_cursor: q || cursor ? null : "second-processes",
        items: [{ ...process, name: cursor ? "Second fixture process" : process.name },
          { ...process, id: "wrong-process", name: "Wrong version fixture", dataset_version: "unselected" }] });
    }
    if (path === "/observations") {
      const process_id = url.searchParams.get("process_id");
      const row = { id: "observation", process_id, process_code: "vehicle", code: "unresolved-vehicle-material-mass-cutoff",
        label: "Residual inventory fixture", unit: "kg", value: 4.125, withheld: null, derivation_status: "cutoff",
        may_redistribute_values: true, dataset_version: version,
        quality: PARAMETERS[0].quality, source: { id: "catalog-source", title: "Inventory fixture source", locator: "PDF page 9", citation_key: "fixture-primary" } };
      const restricted = { ...row, id: "restricted-observation", code: "restricted-flow",
        label: "Restricted fixture flow", value: 12345.67, may_redistribute_values: false,
        source: { id: "never-fetch", title: SECRET, locator: SECRET, url: "https://example.invalid/private.pdf", citation_key: "fixture-restricted" } };
      if (!options.lineage) return json({ total: 2, next_cursor: null, items: [row, restricted] });
      // #103 adds observation_kind and citation_status.
      const kinds = { is_reference: false, observation_kind: "inventory_observation", citation_status: "available" };
      return json({ total: 4, next_cursor: null, items: [{ ...row, ...kinds }, { ...restricted, ...kinds },
        { ...row, ...kinds, id: "reference-observation", code: "nexon-vehicle", label: "Reference output", unit: "item", value: 1,
          derivation_status: "measured", source: null, is_reference: true, observation_kind: "reference_flow", citation_status: "missing" },
        { ...row, ...kinds, id: "missing-citation", code: "paint", label: "Paint", unit: "kg", value: 9, derivation_status: "measured",
          source: null, citation_status: "missing" }] });
    }
    if (path === "/sources/catalog-source") return json({ id: "catalog-source", title: "Inventory fixture source",
      citation_key: "fixture-primary", publisher: "Fixture publisher", edition: "Fixture edition", licence_code: "PUBLIC-FIXTURE",
      url: "https://example.invalid/fixture.pdf", may_redistribute_values: true, document_available: false,
      history: [{ version: "correction", date: "2026-12-09", note: "Fixture correction history" }] });
    // The mocked LIVE catalogue and coverage must agree on the selected model's
    // consumed parameters and effective source ranges. Never expose restricted fixtures.
    const researchParameters = [
      { ...PARAMETERS[0], label: "Internal fixture parameter", base: 12345.67, note: SECRET,
        source: { ...PARAMETERS[0].source, title: SECRET, may_redistribute_values: false } },
      { ...PARAMETERS[0], code: "cast_al_recycled_share", label: "Fixture cast aluminium",
        unit: "fraction", base: 0, low: 0, high: 1 },
    ];
    if (path === "/parameters") return json(internal && version === PRIVATE ? researchParameters
      : [...PARAMETERS, { ...PARAMETERS[0], code: "withheld-test", label: "Withheld fixture observation",
      base: 12345.67, low: 12340, high: 12350, withheld: "Licence forbids redistribution",
      source: { ...PARAMETERS[0].source, locator: SECRET, publisher: "=1+1" },
    }]);
    if (path.endsWith("/coverage")) {
      const variantId = path.split("/")[2];
      const requestedScenario = JSON.parse(url.searchParams.get("scenario") ?? "null") as Scenario | null;
      const selectedVersion = requestedScenario?.dataset_version ?? version;
      if ([PRIVATE, REFERENCE].includes(selectedVersion) && !internal) return forbidden();
      const variant = f.variants.find((v) => v.id === variantId || `historical-${v.id}` === variantId);
      const catalogue = selectedVersion === PRIVATE ? researchParameters : PARAMETERS;
      const applicable = catalogue.filter((p) => p.code !== "lifetime_km" &&
        (p.applies_to.length === 0 || (variant && p.applies_to.includes(variant.powertrain_code))));
      const ranges = applicable.filter((p) => p.status === "sourced" && p.source && p.source.may_redistribute_values !== false)
        .map((p) => ({ code: p.code, unit: p.unit, base: p.base, low: p.low, high: p.high, source_id: p.source!.id }));
      return json({ variant_id: variantId, dataset_version: selectedVersion, complete: true, gaps: [],
        applicable_override_codes: applicable.map((p) => p.code), effective_override_ranges: ranges });
    }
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
          fuel_boundary: { mode: body.scenario.fuel_boundary_mode, ar6_edition: body.scenario.ar6_edition, mixed_gwp_disclosed: body.scenario.full_chain },
          ...(body.scenario.full_chain ? { inventory_completeness: {
            status: "PARTIAL", cutoff_codes: ["unresolved-vehicle-material-mass-cutoff"], cutoff_flows: 1,
            connected_flows: 1, recovered_coproduct_flows: 0, total_flows: 2, stage_coverage: {},
            breakeven_suitable: false, comparison_suitable: false,
          } } : {}),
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
      if (id === "malformed") return json({ error: { code: "VALIDATION_ERROR", message: SECRET } }, 422);
      if (id === "missing") return json({ error: { code: "NOT_AVAILABLE", message: SECRET } }, 404);
      const result = created.get(id)?.result ?? f.results.find((r) => r.run_id === id);
      if (id === "misrouted-research") return json({ ...f.results[0], run_id: id, disclosure_scope: "internal_educational", limitations: [SECRET] });
      if (!result) return forbidden();
      if (result.disclosure_scope === "internal_educational" && !internal) return forbidden();
      if (isResult === "/snapshot" && options.snapshot === "missing") return json({ error: { code: "NOT_AVAILABLE", message: SECRET } }, 404);
      if (isResult === "/snapshot" && options.snapshot === "denied") return forbidden();
      if (isResult === "/snapshot") return json({ run_id: id, snapshot_hash: options.snapshot === "mismatch" ? "f".repeat(64) : result.snapshot_hash, snapshot: {
        disclosure_scope: result.disclosure_scope, dataset_version: result.dataset_version, variant_id: result.variant_id,
        specifications: { illustrative_fixture_mass: 1400 }, specification_units: { illustrative_fixture_mass: "kg" },
        applicable_parameter_codes: ["illustrative_fixture_param"], parameters: { illustrative_fixture_param: 1 },
      } });
      if (isResult) return json(result);
      polls++;
      return json({ id, status: options.fail ? "failed" : polls < 3 ? "running" : "succeeded",
        error: options.fail ? { code: "RUN_FAILED", message: SECRET } : null });
    }
    if (path === "/comparisons") return json({ ...f.comparison, run_ids: req.postDataJSON().run_ids,
      ...(options.unsuitable ? { scientific_suitability: { mathematical_comparable: true, comparison_suitable: false,
        breakeven_suitable: false, publication_eligible: false, status: "LIMITED_PARTIAL", reasons: ["Fixture: partial inventory"] },
        breakeven: { outcome: "unavailable", d_star_km: null, within_lifetime: null, crossovers_km: [] },
        breakeven_definitive: false, breakeven_available: false } : {}) });
    if (path === "/sensitivity/tornado") return json(f.sensitivity);
    return json({ error: { code: "NOT_AVAILABLE", message: SECRET } }, 404);
  });
  return f;
}

async function configureRun(page: Page) {
  // The vehicle list loads after the segment choice; retry if a click lands before the catalogue settles.
  await expect(async () => {
    await page.getByRole("radio", { name: /Passenger cars/ }).check({ timeout: 3_000 });
    await page.getByRole("radio", { name: /Compact SUV/ }).check({ timeout: 3_000 });
    await expect(page.getByRole("checkbox", { name: /Nexon petrol/ })).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 20_000 });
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
  // The exported inputs leave the app without its banner, so each row must carry its own status.
  await page.getByRole("tab", { name: "Data & sources" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("tabpanel", { name: "Data & sources" }).getByRole("button", { name: "CSV", exact: true }).click();
  const rows = (await readFile((await (await download).path())!, "utf8")).replace(/^\uFEFF/, "").trim().split("\r\n");
  expect(rows[0]).toMatch(/,run_id,snapshot_hash,dataset_version,data_status,publication_eligible$/);
  expect(rows.length).toBeGreaterThan(2);
  for (const row of rows.slice(1)) {
    expect(row).toMatch(/,created-[^,]+,[^,]+,[^,]+,/);
    expect(row.endsWith(',"ILLUSTRATIVE: not MOBIUS results, do not quote",')).toBe(true);
  }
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
  // The report states the method and boundary the results hero shows, and how to replay the runs.
  const printed = page.locator(".assessment-print");
  await expect(printed).toContainText(/To reproduce, open MOBIUS Reports and load run IDs created-\S+, created-\S+\./);
  for (const [term, value] of [
    ["Characterization method", "Illustrative test methodology"],
    ["Fuel-cycle boundary", "E0 operational benchmark"],
    ["Grid gas factors", "IPCC AR6 GWP100 · 2021 edition"],
    ["Mixed GWP bases", "Not reported"],
  ]) await expect(printed.locator(".evidence-list > div", { has: page.locator("dt", { hasText: new RegExp(`^${term}$`) }) }).first().locator("dd")).toHaveText(value);
  await page.pdf({ path: test.info().outputPath("illustrative-assessment.pdf"), preferCSSPageSize: true });
  expect(errors).toEqual([]);
});

test("dataset-scoped catalog follows cursors, preserves vehicle identity and protects withheld evidence", async ({ page }) => {
  const f = await mockApi(page, { identityHistory: true });
  const sourceRequests: string[] = [];
  page.on("request", (request) => {
    const pathname = new URL(request.url()).pathname;
    if (pathname.includes("/sources/")) sourceRequests.push(pathname);
  });
  await page.goto("/app/database?data=live&view=vehicles");
  const identity = page.locator(`[data-vehicle-identity="identity-${f.variants[0].id}"]`);
  await expect(identity).toHaveCount(1);
  await page.getByLabel("Catalog dataset version").selectOption(HISTORY);
  await expect(page.getByRole("heading", { name: "Live vehicle catalog" })).toBeVisible();
  await expect(identity).toHaveCount(1);
  await expect(page.getByText("Wrong version fixture")).toHaveCount(0);
  await page.getByRole("tab", { name: "Processes & observations" }).click();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.getByRole("rowheader", { name: /Second fixture process/ })).toBeVisible();
  await page.getByRole("button", { name: "Previous page" }).click();
  await page.getByLabel("Search processes").fill("Nexon");
  await expect(page.getByText("1 match · Page 1")).toBeVisible();
  await page.getByRole("button", { name: "View observations for Nexon fixture inventory" }).click();
  const massRow = page.getByRole("row", { name: /Unresolved composition mass/ });
  await expect(massRow).toContainText("4.125 kg");
  await expect(massRow).toContainText("Cut off · emissions excluded");
  await massRow.getByRole("button", { name: /Inspect/ }).click();
  const inspector = page.getByRole("dialog");
  await expect(inspector).toContainText("Fixture correction history");
  await expect(inspector).toContainText("PDF page 9");
  await expect(inspector.getByRole("link", { name: "Open the source at page 9" })).toHaveAttribute("href", "https://example.invalid/fixture.pdf#page=9");
  const publicSourceRequests = sourceRequests.length;
  expect(publicSourceRequests).toBeGreaterThan(0);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Inspect restricted-flow" }).click();
  await expect(inspector).toContainText("Value withheld.");
  await expect(inspector).not.toContainText(SECRET);
  await expect(inspector).not.toContainText("12345.67");
  await expect(inspector.getByRole("link")).toHaveCount(0);
  expect(sourceRequests).toHaveLength(publicSourceRequests);
  expect(sourceRequests.every((path) => path === "/api/v1/sources/catalog-source")).toBe(true);
  await page.keyboard.press("Escape");
  await page.getByLabel("Catalog dataset version").selectOption(CURRENT);
  await expect(page.getByRole("region", { name: "Process observations" })).toHaveCount(0);
  await expect(page.getByLabel("Search processes")).toHaveValue("");
});

test("research controls submit the E20 boundary, grid edition and 80% secondary cast aluminium", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("combobox", { name: /Dataset version/ }).selectOption(PRIVATE);
  await configureRun(page);
  await page.getByRole("button", { name: /Step 2: Scenario/ }).click();
  await expect(page.getByRole("radio", { name: /E0 operational benchmark/ })).toHaveAttribute("aria-checked", "true");
  await page.getByRole("radio", { name: /E20 full-chain research/ }).click();
  await expect(page.getByLabel("AR6 edition for grid gases")).toHaveValue("2021");
  await page.getByLabel("AR6 edition for grid gases").selectOption("errata_2025");
  await page.getByLabel("Secondary cast aluminium").selectOption("0.8");
  const submit = page.waitForRequest((request) => request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/runs");
  await page.getByRole("button", { name: /Run scenario/ }).first().click();
  expect((await submit).postDataJSON().scenario).toMatchObject({
    blend: "E20", full_chain: true, fuel_boundary_mode: "e20_full_chain_research", ar6_edition: "errata_2025",
    overrides: { cast_al_recycled_share: 0.8 },
  });
  const result = page.getByRole("region", { name: "Run result" });
  await expect(result).toContainText("Mixed GWP bases");
  await expect(result).toContainText("IPCC AR6 GWP100 · 2025 errata");
  await expect(result).toContainText("E20 full-chain research");
  await expect(result).toContainText("Unresolved composition mass was cut off");
});

test("research is gated, CSV and print are blocked, logout clears research even when DELETE fails", async ({ page }) => {
  const logs: string[] = [];
  page.on("console", (message) => logs.push(message.text()));
  await mockApi(page, { logoutFails: true });
  await page.goto("/app?data=live");
  await expect(page.getByRole("combobox", { name: /Dataset version/ }).locator(`option[value="${PRIVATE}"]`)).toHaveCount(0);
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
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
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Open sign-in" }).first()).toBeVisible();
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
  // A mistyped ID is an input problem, not an outage, and extra IDs are refused rather than dropped.
  await load("malformed");
  await expect(page.getByRole("alert")).toContainText("This is not a valid run ID.");
  await load("missing");
  await expect(page.getByRole("alert")).toContainText("This database has no run with this ID");
  let requests = 0;
  page.on("request", (request) => { if (/\/runs\/(?:a|b|c)\//.test(request.url())) requests++; });
  await load("a, b c");
  await expect(page.getByText("Enter one or two run IDs. 3 were entered.")).toBeVisible();
  await expect(page.getByLabel("Historical run IDs")).toHaveAttribute("aria-invalid", "true");
  expect(requests).toBe(0);
  await expect(page.locator("body")).not.toContainText(SECRET);
  await load(ids.join(", "));
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
  await expect(page.locator(".report-screen")).toContainText(HISTORY);
});

test("empty and unavailable catalogs and failed runs stay explicit", async ({ page }) => {
  await mockApi(page, { empty: true, engine: false });
  await page.goto("/app/database?data=live&view=vehicles");
  // No version at all is not "no vehicles match the filter": say no dataset is readable.
  await expect(page.getByText("No dataset version is available to this session")).toBeVisible();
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
  await page.clock.install();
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
  const firstHealthRequest = page.waitForRequest(/\/health$/);
  await page.goto("/?data=auto");
  // Let the wake window expire while keeping the offline response and cache path real.
  await firstHealthRequest;
  await page.clock.setSystemTime(Date.now() + 91_000);
  await expect(page.locator(".hsheet-drawing")).toHaveAttribute("data-3d", /ready|failed/, { timeout: 15_000 });
  const drawing = page.locator(".hsheet-drawing");
  if (await drawing.getAttribute("data-3d") === "ready") await expect(drawing.locator("canvas")).toBeVisible();
  else await expect(drawing.getByRole("img", { name: "Tata Nexon pencil sketch" })).toBeVisible();
  await page.getByRole("link", { name: /Open the simulation/ }).first().click();
  await expect(page.locator(".hsheet-3d canvas")).toHaveCount(0);
  await page.getByRole("link", { name: "Reports", exact: true }).click();
  await expect(page.getByText("CACHED", { exact: true }).first()).toBeVisible({ timeout: 10_000 });
  await page.getByLabel("Historical run IDs").fill(ids.join(", "));
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
  await expect(page.locator(".report-screen")).toContainText("CACHED · HISTORICAL");
  await page.getByRole("link", { name: "View snapshot charts" }).click();
  await expect(page.getByRole("region", { name: "Run result" })).toBeVisible();
  await page.getByRole("tab", { name: "Lifecycle" }).click();
  const ribbon = page
    .getByRole("tabpanel", { name: "Lifecycle", exact: true })
    .locator('[data-panel="lifecycle"]')
    .getByRole("region", { name: "Lifecycle ribbon" });
  await ribbon.getByRole("button", { name: "Table" }).click();
  await expect(ribbon.getByRole("row", { name: /EoL credits/ })).toBeVisible();
  await page.getByRole("link", { name: "Assessment report" }).click();
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
});

for (const [kind, problem] of [["missing", "its snapshot was not found"], ["denied", "access to its snapshot was refused"], ["mismatch", "its stored snapshot does not match this result"]] as const) {
  test(`report print stays off when a run's snapshot is ${kind}`, async ({ page }) => {
    const f = await mockApi(page, { snapshot: kind });
    await page.goto("/app/reports?data=live");
    await page.getByLabel("Historical run IDs").fill(f.results.map((r) => r.run_id).join(", "));
    await page.getByRole("button", { name: "Load snapshot" }).click();
    await expect(page.getByText("Print is off: provenance not verified")).toBeVisible();
    await expect(page.getByText(problem).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeDisabled();
    await expect(page.locator(".assessment-print")).toHaveCount(0);
  });
}

test("report print is on when every snapshot matches", async ({ page }) => {
  const f = await mockApi(page);
  await page.goto("/app/reports?data=live");
  await page.getByLabel("Historical run IDs").fill(f.results.map((r) => r.run_id).join(", "));
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
  await expect(page.getByText("Print is off: provenance not verified")).toHaveCount(0);
});

for (const viewport of [{ name: "desktop", width: 1280, height: 900 }, { name: "mobile", width: 390, height: 844 }]) {
  test(`historical report then charts asks for sensitivity once and never reruns (${viewport.name})`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const f = await mockApi(page);
    const calls: string[] = [];
    page.on("request", (req) => {
      const path = new URL(req.url()).pathname;
      if (req.method() === "POST" && /\/api\/v1\/(sensitivity\/tornado|runs$|runs\/[^/]+\/rerun$)/.test(path)) calls.push(path);
    });
    await page.goto("/app/reports?data=live");
    await page.getByLabel("Historical run IDs").fill(f.results.map((r) => r.run_id).join(", "));
    await page.getByRole("button", { name: "Load snapshot" }).click();
    await expect(page.getByRole("button", { name: "Print or save PDF" })).toBeEnabled();
    await page.getByRole("link", { name: "View snapshot charts" }).click();
    await expect(page.getByRole("region", { name: "Run result" })).toBeVisible();
    await page.getByRole("tab", { name: "Sensitivity" }).click();
    await expect(page.getByRole("tabpanel", { name: "Sensitivity" }).locator("svg").first()).toBeVisible();
    await page.waitForTimeout(500);
    expect(calls.filter((path) => path.endsWith("/sensitivity/tornado"))).toHaveLength(1);
    expect(calls.filter((path) => !path.endsWith("/sensitivity/tornado"))).toEqual([]);
  });
}

test("an unsuitable pair requests sensitivity only when asked", async ({ page }) => {
  const f = await mockApi(page, { unsuitable: true });
  let tornado = 0;
  page.on("request", (req) => { if (req.method() === "POST" && req.url().includes("/sensitivity/tornado")) tornado++; });
  await page.goto("/app/reports?data=live");
  await page.getByLabel("Historical run IDs").fill(f.results.map((r) => r.run_id).join(", "));
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await page.getByRole("link", { name: "View snapshot charts" }).click();
  await page.getByRole("tab", { name: "Sensitivity" }).click();
  await expect(page.getByText("Sensitivity is not calculated automatically for this pair")).toBeVisible();
  await page.waitForTimeout(500);
  expect(tornado).toBe(0);
  await page.getByRole("button", { name: "Calculate exploratory sensitivity" }).click();
  await expect(page.getByText("Exploratory sensitivity")).toBeVisible();
  expect(tornado).toBe(1);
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
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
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

test("reference and retired vehicles stay visible without entering calculation selection", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const versions = page.getByRole("combobox", { name: /Dataset version/ });
  await versions.selectOption(REFERENCE);
  await page.getByRole("radio", { name: /Passenger cars/ }).click();
  await page.getByRole("radio", { name: /Compact SUV/ }).click();
  await expect(page.getByRole("checkbox", { name: /Nexon petrol/ })).toBeDisabled();
  await expect(page.getByRole("checkbox", { name: /Nexon\.ev/ })).toBeDisabled();
  await versions.selectOption(HISTORY);
  await expect(page.getByRole("checkbox", { name: /Nexon petrol/ })).toBeDisabled();
  await expect(page.getByRole("checkbox", { name: /Nexon\.ev/ })).toBeDisabled();
  await versions.selectOption(CURRENT);
  await expect(page.getByRole("checkbox", { name: /Nexon petrol/ })).toBeEnabled();
});

test("owner catalogue requires an authorized session and defaults to current records", async ({ page }) => {
  await mockApi(page);
  await page.route("**/api/v1/internal/owner-catalogue", async (route) => {
    const headers = await route.request().allHeaders();
    if (!headers.cookie?.includes("mock-session") || headers["x-mobius-owner-token"] !== "mock-owner-token") {
      return route.fulfill({ status: 404 });
    }
    const vehicle = {
      id: "owner-reference", make: "TVS", model: "Jupiter 110", variant: "Drum alloy",
      model_year: 2026, category: "2W_SCOOTER", powertrain: "ICE_PETROL",
      status: "specification_only", dataset_version: PRIVATE, kerb_weight_kg: 105,
      kerb_weight_evidence: { grade: "exact_oem_declared", locator: "PDF p. 84" },
      functional_unit: "vehicle_km", evidence_grades: ["exact_oem_declared"],
      uncertainty: "Unquantified", source_key: "manual", source_locator: "PDF p. 84",
      specification_count: 1, model_boundary: null, cutoff_reasons: [], engine: null,
    };
    return route.fulfill({ json: {
      vehicles: [vehicle], archive: [{ ...vehicle, id: "owner-archive", model: "Archived model", status: "historical" }],
      model_versions: [{ ...vehicle, id: "owner-model", model: "PR108 model", status: "unresolved_graph_relationships",
        archived_relationship_count: 11, calculation_readiness: "Archived material relationships block fresh runs.",
        model_form: "aggregate_study", study_exclusions: ["Study excludes infrastructure."],
        cutoff_scope: { vehicle_reachable: null, dataset_background: 1, other_vehicle_reachable: null, dataset_total: 1 } },
      { ...vehicle, id: "owner-physical-model", model: "Physical fixture", status: "currently_calculable_research",
        model_form: "detailed_physical_inventory", cutoff_reasons: ["Unavailable vehicle fluid inventory."],
        cutoff_scope: { vehicle_reachable: 1, dataset_background: 2, other_vehicle_reachable: 3, dataset_total: 6 } }],
      coverage_summary: { structural_pairs: 99, version_consistent_pairs: 89,
        currently_calculable_research_pairs: 85, publicly_calculable_pairs: 0 },
      pairs: [{ subcategory: "2W_SCOOTER", powertrain: "ICE_PETROL", functional_unit: "vehicle_km", identity_status: "reference_only" }],
      corrections: [{ type: "metadata_precision_projection", table: "source", row_id: "source-manual",
        projection: { publication_year: "2026" } }],
    } });
  });
  await page.goto("/app/database?data=live&view=vehicles");
  await expect(page.getByText("Owner-reviewed vehicle catalogue")).toHaveCount(0);
  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Open sign-in" })).toHaveCount(0);
  await page.goto("/app/database?data=live&view=vehicles");
  await expect(page.getByText("Owner-reviewed vehicle catalogue")).toHaveCount(0);
  await page.getByLabel("Owner catalogue access").fill("mock-token");
  await page.getByRole("button", { name: "Unlock owner catalogue" }).click();
  await expect(page.getByRole("alert")).toContainText("Owner catalogue access is unavailable");
  await page.getByLabel("Owner catalogue access").fill("mock-owner-token");
  await page.getByRole("button", { name: "Unlock owner catalogue" }).click();
  await expect(page.getByText("Owner-reviewed vehicle catalogue")).toBeVisible();
  await page.getByText(/TVS · Jupiter 110 · Drum alloy/).click();
  await expect(page.getByText(/105 kg · exact oem declared/)).toBeVisible();
  await expect(page.getByText(/Archived model/)).toHaveCount(0);
  await expect(page.getByText(/89 with same-version inventory/)).toBeVisible();
  await page.getByLabel("Owner catalogue view").selectOption("models");
  await page.getByText(/PR108 model/).click();
  await expect(page.getByText("Archived material relationships block fresh runs.")).toBeVisible();
  await expect(page.getByText("Study excludes infrastructure.")).toBeVisible();
  await expect(page.getByText("Not applicable to this model type")).toBeVisible();
  await page.getByText(/Physical fixture/).click();
  await expect(page.getByText("Unavailable vehicle fluid inventory.")).toBeVisible();
  await expect(page.getByText("Dataset background cutoffs outside all vehicle graphs").last()).toBeVisible();
  await expect(page.getByText("Cutoffs reachable only from other vehicle models")).toBeVisible();
  await page.getByLabel("Owner catalogue view").selectOption("archive");
  await expect(page.getByText(/Archived model/)).toBeVisible();
  await page.getByLabel("Owner catalogue view").selectOption("corrections");
  await expect(page.getByText("metadata precision projection")).toBeVisible();
});

test("LIVE with no readable dataset version says so instead of showing an empty database", async ({ page }) => {
  await mockApi(page, { empty: true });
  const unversioned: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname === "/api/v1/parameters" && !url.searchParams.has("dataset_version")) unversioned.push(url.href);
  });
  await page.goto("/app?data=live");
  await expect(page.getByText("Which vehicles are you comparing?")).toBeVisible();
  for (const view of ["", "&view=vehicles", "&view=processes"]) {
    await page.goto(`/app/database?data=live${view}`);
    await expect(page.getByText("No dataset version is available to this session")).toBeVisible();
    await expect(page.getByText("No matching parameters")).toHaveCount(0);
    await expect(page.getByText("No vehicles match this version and filter.")).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Simulation inputs", exact: true })).toBeVisible();
    await expect(page.locator(".db-stats")).toHaveCount(0);
  }
  await page.getByRole("tab", { name: /Bundled seed records/ }).click();
  await expect(page.getByRole("heading", { name: "Bundled seed records" })).toBeVisible();
  // With no readable version, nothing asks the API for an unversioned (and so refused) parameter list.
  expect(unversioned).toEqual([]);
});

test("database explorer states the selected version's status, vehicles, inventory and eligibility from the API", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app/database?data=live");
  const readiness = page.getByLabel(/^Dataset version .* readiness$/);
  await expect(readiness).toContainText("published");
  await expect(readiness).toContainText("2 · 2 with a pinned product system");
  await expect(readiness).toContainText("Partial: unresolved inputs cut off · 3 dataset-wide cut-off flows");
  await expect(readiness).toContainText("Production runs");
  await page.getByRole("combobox", { name: /Catalog dataset version/ }).selectOption(HISTORY);
  await expect(readiness).toContainText("retired");
  // A version that sends no inventory summary says so rather than implying a complete one.
  await expect(readiness).toContainText("InventoryUnavailable");
  await expect(readiness).toContainText("Not calculation-ready");
});

test("database explorer shows lineage, corrections and composition from the architecture API, and says when an API lacks them", async ({ page }) => {
  await mockApi(page, { lineage: true });
  await page.goto("/app/database?data=live");
  const lineage = page.getByLabel(/^Dataset version .* lineage$/);
  await expect(lineage).toContainText(`No parent version is recorded for ${CURRENT}.`);
  await expect(lineage).toContainText("Correction summaries require internal research access.");
  await expect(page.getByLabel(/readiness$/)).toContainText("Public catalogue accessAllowed (not a publication approval for results)");

  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("link", { name: "Database", exact: true }).click();
  await page.getByRole("combobox", { name: /Catalog dataset version/ }).selectOption(PRIVATE);
  await expect(page.getByLabel(/readiness$/)).toContainText("Not allowed: authorized sessions only");
  await page.locator(".version-lineage-disclosure > summary").click();
  await expect(lineage).toContainText(`Derived from ${CURRENT}.`);
  const diff = lineage.getByRole("table");
  await expect(diff.getByRole("row", { name: /Processes/ })).toHaveText(/Processes\s*2\s*1\s*0\s*40/);
  await expect(diff.getByRole("row", { name: /Parameters/ })).toHaveText(/Parameters\s*0\s*0\s*3\s*29/);
  await expect(lineage).toContainText("FIX-001 · found 2026-12-10");
  await expect(lineage).toContainText("not yet corrected in a version · no resolution recorded");

  await page.getByRole("tab", { name: "Vehicles & coverage" }).click();
  const buttons = page.getByRole("button", { name: /^Composition of / });
  await buttons.first().click();
  const panel = page.getByRole("region", { name: /composition$/ }).last();
  const balance = page.getByLabel("Mass balance");
  await expect(balance).toContainText("1,240.0 kg");
  await expect(balance).toContainText("0.8% difference · within the 3% tolerance");
  // A false marker is not a certificate that the whole inventory is complete.
  await expect(balance).toContainText("No marker on the database root (not a completeness check of the whole graph)");
  await expect(page.getByText("2 of 3 composition lines")).toBeVisible();
  await page.getByRole("button", { name: "More composition lines" }).click();
  await expect(page.getByText("3 of 3 composition lines")).toBeVisible();
  await expect(page.getByRole("cell", { name: "800.0 kg (780.0–820.0)" })).toBeVisible();

  await buttons.nth(1).click();
  await expect(balance).toContainText("Unavailable: a component mass is withheld");
  await expect(balance).toContainText("Mass balance" + "Not evaluated: a total or a permitted kerb mass is unavailable");
  await expect(balance).toContainText("Unresolved material cut-off" + "Unknown");
  await expect(page.getByRole("row", { name: /Restricted part/ })).toContainText("Withheld");
  await expect(panel).toBeVisible();
  // Each line opens the Source Inspector: the source loads by UUID, a withheld line shows neither value nor source.
  await page.getByRole("button", { name: "Inspect Body" }).click();
  const drawer = page.getByRole("dialog");
  await expect(drawer).toContainText("Inventory fixture source");
  await expect(drawer).toContainText("Table 1");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Inspect Restricted part" }).click();
  await expect(drawer).toContainText("Mass withheld.");
  await expect(drawer).toContainText("Source withheld.");
  await expect(drawer).not.toContainText("Inventory fixture source");
  await expect(page.locator("body")).not.toContainText(SECRET);
});

test("an API without the architecture reads says so instead of showing empty lineage or composition", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("link", { name: "Database", exact: true }).click();
  const lineage = page.getByLabel(/^Dataset version .* lineage$/);
  await expect(lineage).toContainText("Parent version not provided by this API.");
  await expect(lineage).toContainText("Correction summaries are not available: this API does not provide them");
  await page.getByRole("tab", { name: "Vehicles & coverage" }).click();
  await page.getByRole("button", { name: /^Composition of / }).first().click();
  await expect(page.getByText("Composition records are not available: this API does not provide them")).toBeVisible();
  await expect(page.getByLabel("Mass balance")).toHaveCount(0);
});

test("CACHED with no packaged cache says so instead of reporting a failure", async ({ page }) => {
  await page.route("**/cache/**", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("/app?data=cached");
  await expect(page.getByRole("heading", { name: "No cached results in this build" }).first()).toBeVisible();
  await expect(page.getByText("Something went wrong")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
});

test("database tables keep screen-reader labels inside their scroll area at phone width", async ({ page }) => {
  await mockApi(page);
  await page.setViewportSize({ width: 390, height: 844 });
  for (const view of ["processes", "vehicles", "inputs"]) {
    await page.goto(`/app/database?view=${view}&data=live`);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), view).toBeLessThanOrEqual(0);
  }
});

test("data review points to recorded corrections and offers no simulated review actions", async ({ page }) => {
  await mockApi(page);
  await page.goto("/app/curate?data=live");
  const panel = page.getByRole("region", { name: "Live parameter review" }).or(page.locator("section", { hasText: "Live parameter review" }).first());
  await expect(panel).toContainText("Lineage and corrections for recorded changes between versions");
  await expect(panel).toContainText("Read-only");
  await expect(page.getByRole("button", { name: /approve|reject|publish/i })).toHaveCount(0);
  await panel.getByRole("link", { name: "Open database explorer" }).click();
  await expect(page).toHaveURL(/\/app\/database/);
});

test("a composition material opens its process and that process's observations", async ({ page }) => {
  await mockApi(page, { lineage: true });
  await page.goto("/app/database?data=live&view=vehicles");
  await page.getByRole("button", { name: /^Composition of / }).first().click();
  await page.getByRole("link", { name: "Fixture steel" }).click();
  await expect(page).toHaveURL(/view=processes&process=steel/);
  await expect(page.getByLabel("Search processes")).toHaveValue("steel");
  // A code that matches a listed process opens its observations directly.
  await page.goto("/app/database?data=live&view=processes&process=vehicle");
  await expect(page.getByRole("button", { name: "Hide observations for Nexon fixture inventory" })).toBeVisible();
  await expect(page.getByRole("row", { name: /Unresolved composition mass/ })).toContainText("4.125 kg");
});

test("switching dataset version clears values set against the previous version and says so", async ({ page }) => {
  let finishSignIn!: () => void;
  const signInReadiness = new Promise<void>((resolve) => { finishSignIn = resolve; });
  await mockApi(page, { signInReadiness });
  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const dataset = page.getByRole("combobox", { name: /Dataset version/ });
  try {
    // Keep the public scope mounted while the server confirms the research session.
    await expect(dataset).toBeDisabled();
    await expect(page.getByRole("radio", { name: /Passenger cars/ })).toBeDisabled();
  } finally {
    finishSignIn();
  }
  await expect(dataset.locator(`option[value="${PRIVATE}"]`)).toHaveCount(1);
  await dataset.selectOption(CURRENT);
  await configureRun(page);
  await page.getByRole("navigation", { name: "Parameter groups" }).getByText(/Electricity/).click();
  const field = page.getByLabel("Charging efficiency", { exact: true });
  await field.fill("0.9");
  await field.press("Enter");
  await page.getByRole("button", { name: /Step 1: Vehicles/ }).click();
  // PRIVATE has no charging-efficiency parameter: carrying the value over would make the API refuse the run.
  await dataset.selectOption(PRIVATE);
  await expect(page.getByText("Scenario values cleared for the new dataset version")).toBeVisible();
  await expect(page.getByText(`set against ${CURRENT} and does not carry to ${PRIVATE}`)).toBeVisible();
  await configureRun(page);
  const submit = page.waitForRequest((request) => request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/runs");
  await page.getByRole("button", { name: /Run scenario/ }).first().click();
  expect((await submit).postDataJSON().scenario.overrides).toEqual({});
});

test("the simulation loads the version's parameters once, from the catalog", async ({ page }) => {
  await mockApi(page);
  const requests: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname === "/api/v1/parameters") requests.push(url.searchParams.get("dataset_version") ?? "none");
  });
  await page.goto("/app?data=live");
  await configureRun(page);
  await expect(page.getByLabel("Lifetime distance", { exact: true })).toBeVisible();
  expect(requests).toEqual([CURRENT]);
});

test("a research session the API stops accepting is noticed and the page drops research data", async ({ page }) => {
  const session = { revoked: false };
  await mockApi(page, { lineage: true, session });
  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.goto("/app/database?data=live");
  await page.getByRole("combobox", { name: /Catalog dataset version/ }).selectOption(PRIVATE);
  await expect(page.getByLabel(/^Dataset version .* lineage$/)).toContainText("FIX-001");
  session.revoked = true;
  // The next research read is refused; the page rechecks /health and stops presenting the session as signed in.
  await page.getByRole("combobox", { name: /Catalog dataset version/ }).selectOption(CURRENT);
  await expect(page.getByText("Your research session has ended. Sign in again from the sidebar")).toBeVisible();
  await expect(page.getByRole("combobox", { name: /Catalog dataset version/ }).locator(`option[value="${PRIVATE}"]`)).toHaveCount(0);
  await expect(page.getByText(SECRET)).toHaveCount(0);
});

test("observations separate structural reference flows from inventory values with a missing citation", async ({ page }) => {
  await prepareShots(page);
  await mockApi(page, { lineage: true });
  await page.goto("/app/database?data=live&view=processes&process=vehicle");
  const table = page.getByRole("region", { name: "Process observations" });
  await expect(table.getByRole("rowheader", { name: /nexon-vehicle/ })).toContainText("Reference flow");
  await expect(table.getByRole("rowheader", { name: /^paint$/ })).not.toContainText("Reference flow");
  await page.getByRole("button", { name: "Inspect nexon-vehicle" }).click();
  const inspector = page.getByRole("dialog");
  await expect(inspector).toContainText("Reference flow: no citation.");
  await expect(inspector).toContainText("not a measured inventory");
  await expect(inspector).toContainText("may be inherited from the process record");
  await expect(inspector).not.toContainText("Citation missing.");
  await expect(table.getByRole("row", { name: /nexon-vehicle/ })).toContainText("Structural · not an observation");
  await shot(page, "106-reference-flow-inspector");
  // Keyboard only: Tab and Shift+Tab stay inside the dialog, the page behind is inert, Escape returns focus.
  const insideDialog = () => page.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"]')));
  for (let i = 0; i < 12; i += 1) {
    await page.keyboard.press(i % 3 === 2 ? "Shift+Tab" : "Tab");
    expect(await insideDialog()).toBe(true);
  }
  expect(await page.evaluate(() => Boolean(document.querySelector("main")?.closest("[inert]")))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Inspect nexon-vehicle" })).toBeFocused();
  await page.getByRole("button", { name: "Inspect paint" }).click();
  await expect(inspector).toContainText("Citation missing.");
  await expect(inspector).not.toContainText("Reference flow");
});

test("a correction compares stored source values across its versions without revealing withheld ones", async ({ page }) => {
  await prepareShots(page);
  await mockApi(page, { lineage: true });
  await page.goto("/app?data=live");
  await page.getByRole("button", { name: "Open sign-in" }).first().click();
  await page.getByLabel("Access code").fill("mock-token");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("link", { name: "Database", exact: true }).click();
  await page.getByRole("combobox", { name: /Catalog dataset version/ }).selectOption(PRIVATE);
  const lineage = page.getByLabel(/^Dataset version .* lineage$/);
  await page.locator(".version-lineage-disclosure > summary").click();
  // FIX-002 has no successor version, so there is nothing to compare.
  await expect(lineage.getByRole("button", { name: /for FIX-002/ })).toHaveCount(0);
  await lineage.getByRole("button", { name: "Compare source values for FIX-001" }).click();
  const table = page.getByRole("region", { name: "Source values changed by FIX-001" });
  const param = table.getByRole("row", { name: /charging_efficiency/ });
  await expect(param).toContainText("Parameter");
  // Value and range share one precision, so stored digits compare column for column.
  await expect(param).toContainText("0.85 (0.80–0.90) fraction");
  await expect(param).toContainText("0.88 (0.80–0.90) fraction");
  await expect(param).toContainText("fixture-primary · Table 3");
  await expect(param).toContainText("value, locator");
  const reference = table.getByRole("row", { name: /nexon-vehicle/ });
  await expect(reference).toContainText("Reference flow (structural)");
  await expect(reference).toContainText("verification");
  const steel = table.getByRole("row", { name: /input steel/ });
  await expect(steel).toContainText("Inventory exchange");
  await expect(steel).toContainText("600 kg");
  await expect(steel).toContainText("Withheld (licence RESTRICTED-FIXTURE)");
  await expect(steel).toContainText("values not comparable (withheld), licence");
  await expect(lineage).toContainText("A listed change is not proof that this correction caused it.");
  await (SHOTS ? page.getByRole("region", { name: /Source values changed by/ }).scrollIntoViewIfNeeded() : Promise.resolve());
  await shot(page, "106-correction-comparison");
  await expect(lineage).not.toContainText(SECRET);
  await lineage.getByRole("button", { name: "Hide source values for FIX-001" }).click();
  await expect(table).toHaveCount(0);
});
