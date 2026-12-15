import { expect, test, type Page, type Route } from "@playwright/test";

const EV_VAR = "00000000-0000-0000-0000-000000000001";
const ICE_VAR = "00000000-0000-0000-0000-000000000002";
const RUN_EV_1 = "10000000-0000-0000-0000-000000000001";
const RUN_ICE_1 = "10000000-0000-0000-0000-000000000002";
const RUN_EV_2 = "20000000-0000-0000-0000-000000000001";
const RUN_ICE_2 = "20000000-0000-0000-0000-000000000002";
const RUN_INELIG_EV = "30000000-0000-0000-0000-000000000001";
const RUN_INELIG_ICE = "30000000-0000-0000-0000-000000000002";

const VARIANTS = [
  {
    id: ICE_VAR,
    subcategory_code: "CAR_COMPACT_SUV",
    powertrain_code: "ICE_PETROL",
    make: "Tata",
    model: "Nexon",
    variant: "Petrol",
    model_year: 2025,
    kerb_weight_kg: 1250,
    battery_kwh: null,
    dataset_version: "prod-v1",
    has_product_system: true,
    has_compatible_product_system: true,
    has_specifications: true,
  },
  {
    id: EV_VAR,
    subcategory_code: "CAR_COMPACT_SUV",
    powertrain_code: "BEV",
    make: "Tata",
    model: "Nexon.ev",
    variant: "45 kWh",
    model_year: 2025,
    kerb_weight_kg: 1450,
    battery_kwh: 45,
    dataset_version: "prod-v1",
    has_product_system: true,
    has_compatible_product_system: true,
    has_specifications: true,
  },
];

function makeResult(runId: string, variantId: string, ineligible = false) {
  return {
    run_id: runId,
    variant_id: variantId,
    dataset_version: "prod-v1",
    snapshot_hash: `sha256-${runId}`,
    engine: "numpy-fallback",
    engine_version: "1.0",
    functional_unit: "vehicle_lifetime",
    total_kg_co2e: variantId === EV_VAR ? 18000 : 28000,
    fixed_kg_co2e: variantId === EV_VAR ? 9000 : 5000,
    per_km_kg_co2e: variantId === EV_VAR ? 0.06 : 0.15,
    lifetime_km: 150000,
    eol_credit_kg_co2e: 0,
    annual_use_kg_co2e: Array(10).fill(variantId === EV_VAR ? 900 : 2250),
    stages: [
      { stage: "materials_manufacturing", kg_co2e: variantId === EV_VAR ? 9000 : 5000 },
      { stage: "maintenance", kg_co2e: 0 },
      { stage: "use_fuel_electricity", kg_co2e: variantId === EV_VAR ? 9000 : 22500 },
    ],
    inputs: [],
    versions: { engine: "1.0" },
    quality_shares: { overall: { exact: 1 }, by_field: {} },
    illustrative: false,
    disclosure_scope: "public",
    research_scenario: false,
    scenario_classification: "validated_production",
    limitations: ineligible ? ["Partial inventory"] : [],
    limitation_codes: ineligible ? ["MODEL_CUTOFFS"] : [],
    inventory_completeness: {
      status: ineligible ? "PARTIAL" : "COMPLETE",
      connected_flows: 10,
      cutoff_flows: ineligible ? 2 : 0,
      recovered_coproduct_flows: 0,
      total_flows: 10,
      cutoff_codes: ineligible ? ["cutoff-1"] : [],
      stage_coverage: {},
      breakeven_suitable: !ineligible,
      comparison_suitable: !ineligible,
    },
    scientific_suitability: {
      mathematical_comparable: true,
      comparison_suitable: !ineligible,
      breakeven_suitable: !ineligible,
      publication_eligible: !ineligible,
      status: ineligible ? "LIMITED_PARTIAL" : "SUITABLE",
      reasons: ineligible ? ["Partial inventory excludes unresolved background cut-off flows"] : [],
    },
    scenario: {
      lifetime_km: 150000,
      years: 10,
      grid_scenario: "constant",
      blend: "E20",
      full_chain: true,
      occupancy: 1,
      battery_replacement: false,
      cell_country: "IN",
      overrides: {},
      user_assumptions: [],
    },
  };
}

function makeSnapshot(runId: string, variantId: string, hashOverride?: string) {
  return {
    run_id: runId,
    snapshot_hash: hashOverride ?? `sha256-${runId}`,
    snapshot: {
      variant_id: variantId,
      dataset_version: "prod-v1",
      disclosure_scope: "public",
      variant: VARIANTS.find((v) => v.id === variantId),
      specifications: {},
      specification_units: {},
      specification_metadata: {},
      spec_sources: {},
      applicable_parameter_codes: [],
      parameter_defs: {},
      parameters: {},
      source_refs: {},
      source_documents: [],
    },
  };
}

async function setupApiMocks(
  page: Page,
  options: {
    snapshotMode?: "ok" | "404" | "403" | "hash_mismatch";
    tornadoFailOnce?: boolean;
  } = {},
) {
  let tornadoCalls = 0;
  let tornadoFailPending = Boolean(options.tornadoFailOnce);

  await page.route("**/health", async (route: Route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/demo-api/health") {
      return route.fulfill({ status: 404, json: {} });
    }
    return route.fulfill({
      json: {
        status: "ok",
        database: true,
        engine_reachable: true,
        method_approved: true,
        production_executable: true,
        production_blockers: [],
        internal_calculation_configured: false,
        internal_access_authorized: false,
      },
    });
  });

  await page.route("**/api/v1/**", async (route: Route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;

    if (path === "/api/v1/health") {
      return route.fulfill({
        json: {
          status: "ok",
          database: true,
          engine_reachable: true,
          method_approved: true,
          production_executable: true,
          production_blockers: [],
          internal_calculation_configured: false,
          internal_access_authorized: false,
        },
      });
    }
    if (path === "/api/v1/dataset-versions") {
      return route.fulfill({
        json: [
          {
            id: "ds-empty",
            label: "seed-v0.1",
            status: "published",
            created_at: "2026-12-01T00:00:00Z",
            published_at: "2026-12-01T00:00:00Z",
            is_synthetic: false,
            research_reference_only: false,
            variant_count: 0,
            pinned_count: 0,
            cutoff_count: 0,
            public_disclosure_allowed: true,
            production_eligible: false,
            research_eligible: false,
            inventory_completeness: {
              status: "NOT_APPLICABLE",
              cutoff_flows: 0,
              breakeven_suitable: false,
              comparison_suitable: false,
              executable_vehicle_count: 0,
              vehicle_count: 0,
              catalogue_available: false,
              product_systems_available: false,
              reasons: ["Dataset has no vehicles or pinned product systems"],
            },
          },
          {
            id: "ds-prod",
            label: "prod-v1",
            status: "published",
            created_at: "2026-12-02T00:00:00Z",
            published_at: "2026-12-02T00:00:00Z",
            is_synthetic: false,
            research_reference_only: false,
            variant_count: 2,
            pinned_count: 2,
            cutoff_count: 0,
            public_disclosure_allowed: true,
            production_eligible: true,
            research_eligible: false,
            inventory_completeness: {
              status: "COMPLETE",
              cutoff_flows: 0,
              breakeven_suitable: true,
              comparison_suitable: true,
              executable_vehicle_count: 2,
              vehicle_count: 2,
              catalogue_available: true,
              product_systems_available: true,
              reasons: [],
            },
          },
        ],
      });
    }
    if (path === "/api/v1/taxonomy/segments") {
      return route.fulfill({
        json: [
          { code: "CAR", name: "Passenger cars", subcategories: [{ code: "CAR_COMPACT_SUV", name: "Compact SUV" }] },
        ],
      });
    }
    if (path === "/api/v1/taxonomy/powertrains") {
      return route.fulfill({
        json: [
          { code: "ICE_PETROL", name: "Petrol" },
          { code: "BEV", name: "BEV" },
        ],
      });
    }
    if (path === "/api/v1/taxonomy/pairs") {
      return route.fulfill({ json: [] });
    }
    if (path === "/api/v1/variants") {
      return route.fulfill({ json: VARIANTS });
    }
    if (path === "/api/v1/parameters") {
      return route.fulfill({ json: [] });
    }
    if (path === `/api/v1/variants/${EV_VAR}/coverage`) {
      return route.fulfill({
        json: {
          variant_id: EV_VAR,
          dataset_version: "prod-v1",
          complete: false,
          gaps: [],
          specifications: [
            {
              code: "kerb_weight_kg",
              value: 1450,
              unit: "kg",
              evidence_class: "oem_declared",
              evidence_grade: "exact_oem_declaration",
              effective_disposition: "unverified_declaration",
              verification_passed: false,
              disposition_reason: "Raw exact declaration failed authoritative verification gate",
              source_id: null,
              locator: "Brochure p.2",
              withheld: false,
            },
          ],
          product_system: null,
        },
      });
    }
    if (path === "/api/v1/runs" && route.request().method() === "GET") {
      return route.fulfill({ json: { items: [] } });
    }
    if (path.startsWith("/api/v1/runs/") && path.endsWith("/results")) {
      const runId = path.split("/")[4];
      const ineligible = runId === RUN_INELIG_EV || runId === RUN_INELIG_ICE;
      const variantId = runId.endsWith("1") ? EV_VAR : ICE_VAR;
      return route.fulfill({ json: makeResult(runId, variantId, ineligible) });
    }
    if (path.startsWith("/api/v1/runs/") && path.endsWith("/snapshot")) {
      const runId = path.split("/")[4];
      const variantId = runId.endsWith("1") ? EV_VAR : ICE_VAR;
      if (options.snapshotMode === "404") {
        return route.fulfill({ status: 404, json: { error: { code: "NOT_AVAILABLE", message: "Not found" } } });
      }
      if (options.snapshotMode === "403") {
        return route.fulfill({ status: 403, json: { error: { code: "DISCLOSURE_RESTRICTED", message: "Forbidden" } } });
      }
      const hashOverride = options.snapshotMode === "hash_mismatch" ? "sha256-tampered" : undefined;
      return route.fulfill({ json: makeSnapshot(runId, variantId, hashOverride) });
    }
    if (path === "/api/v1/comparisons") {
      const body = route.request().postDataJSON() as { run_ids: [string, string] };
      const ineligible = body.run_ids.includes(RUN_INELIG_EV);
      return route.fulfill({
        json: {
          run_ids: body.run_ids,
          comparable: true,
          reasons: [],
          difference_kg_co2e: -10000,
          breakeven: ineligible
            ? { outcome: "not_eligible", d_star_km: null, within_lifetime: null, crossovers_km: [] }
            : { outcome: "ev_lower_beyond_d", d_star_km: 44444.4, within_lifetime: true, crossovers_km: [44444.4] },
          cumulative: [
            { variant_id: ICE_VAR, points: [[0, 5000], [150000, 28000]] },
            { variant_id: EV_VAR, points: [[0, 9000], [150000, 18000]] },
          ],
          illustrative: false,
          research_scenario: false,
          scenario_classification: "validated_production",
          limitations: ineligible ? ["Partial inventory"] : [],
          limitation_codes: ineligible ? ["MODEL_CUTOFFS"] : [],
          inventory_completeness: {
            status: ineligible ? "PARTIAL" : "COMPLETE",
            connected_flows: 10,
            cutoff_flows: ineligible ? 2 : 0,
            recovered_coproduct_flows: 0,
            total_flows: 10,
            cutoff_codes: ineligible ? ["cutoff-1"] : [],
            stage_coverage: {},
            breakeven_suitable: !ineligible,
            comparison_suitable: !ineligible,
          },
          scientific_suitability: {
            mathematical_comparable: true,
            comparison_suitable: !ineligible,
            breakeven_suitable: !ineligible,
            publication_eligible: !ineligible,
            status: ineligible ? "LIMITED_PARTIAL" : "SUITABLE",
            reasons: ineligible ? ["Partial inventory excludes unresolved background cut-off flows"] : [],
          },
          breakeven_definitive: !ineligible,
        },
      });
    }
    if (path === "/api/v1/sensitivity/tornado") {
      tornadoCalls += 1;
      if (tornadoFailPending) {
        tornadoFailPending = false;
        return route.fulfill({ status: 500, json: { error: { code: "ENGINE_ERROR", message: "boom" } } });
      }
      return route.fulfill({
        json: {
          baseline_difference: -10000,
          bars: [
            {
              code: "lifetime_km",
              label: "Lifetime distance",
              unit: "km",
              low_value: 100000,
              high_value: 200000,
              low_difference: -6000,
              high_difference: -14000,
            },
          ],
          illustrative: false,
          research_scenario: false,
          scenario_classification: "validated_production",
          limitations: [],
          limitation_codes: [],
        },
      });
    }
    return route.fulfill({ status: 404, json: {} });
  });

  return {
    getTornadoCalls: () => tornadoCalls,
  };
}

test("deduplicates sensitivity across Reports -> snapshot charts -> Reports and suppresses ineligible comparisons", async ({ page }) => {
  const api = await setupApiMocks(page);

  await page.goto("/app/reports?data=live");
  await page.getByLabel("Historical run IDs").fill(`${RUN_EV_1}, ${RUN_ICE_1}`);
  await page.getByRole("button", { name: "Load snapshot" }).click();

  await expect(page.getByRole("button", { name: /Print or save PDF/ })).toBeEnabled();
  expect(api.getTornadoCalls()).toBe(1);

  // Navigate to snapshot charts -> 0 new sensitivity requests
  await page.getByRole("link", { name: "View snapshot charts" }).click();
  await expect(page.getByRole("heading", { name: "Historical results" })).toBeVisible();
  await page.getByRole("tab", { name: "Sensitivity" }).click();
  const tornado = page.getByRole("tabpanel", { name: "Sensitivity" })
    .getByRole("img", { name: "Tornado sensitivity chart" });
  await expect(tornado.getByText("Lifetime distance", { exact: true })).toBeVisible();
  expect(api.getTornadoCalls()).toBe(1);

  // Return to Reports for same pair -> 0 new sensitivity requests
  await page.getByRole("link", { name: "Reports" }).first().click();
  await page.getByLabel("Historical run IDs").fill(`${RUN_EV_1}, ${RUN_ICE_1}`);
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await expect(page.getByRole("button", { name: /Print or save PDF/ })).toBeEnabled();
  expect(api.getTornadoCalls()).toBe(1);

  // Select a different pair -> 1 new sensitivity request
  await page.getByLabel("Historical run IDs").fill(`${RUN_EV_2}, ${RUN_ICE_2}`);
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await expect(page.getByRole("button", { name: /Print or save PDF/ })).toBeEnabled();
  expect(api.getTornadoCalls()).toBe(2);

  // Scientifically ineligible pair -> 0 sensitivity requests & breakeven suppressed
  await page.getByLabel("Historical run IDs").fill(`${RUN_INELIG_EV}, ${RUN_INELIG_ICE}`);
  await page.getByRole("button", { name: "Load snapshot" }).click();
  await expect(page.getByText("Scientific limitations prevent a definitive breakeven assessment.").first()).toBeVisible();
  expect(api.getTornadoCalls()).toBe(2);
});

test("fails closed on Report print for 404, 403, and mismatched SHA-256", async ({ page }) => {
  for (const mode of ["404", "403", "hash_mismatch"] as const) {
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await setupApiMocks(page, { snapshotMode: mode });
    await page.goto("/app/reports?data=live");
    await page.getByLabel("Historical run IDs").fill(`${RUN_EV_1}, ${RUN_ICE_1}`);
    await page.getByRole("button", { name: "Load snapshot" }).click();

    await expect(page.getByText("Print is off: provenance not verified")).toBeVisible();
    await expect(page.getByRole("button", { name: /Print or save PDF/ })).toBeDisabled();
    expect(await page.locator(".assessment-print").count()).toBe(0);
  }
});

test("displays NOT_APPLICABLE dataset readiness and effective evidence disposition in Database", async ({ page }) => {
  await setupApiMocks(page);
  await page.goto("/app/database?data=live");
  await page.locator(".version-inventory-disclosure > summary").click();
  await expect(page.getByText("No product systems").first()).toBeVisible();
  await page.getByRole("tab", { name: /Vehicles & coverage/ }).click();
  await page.getByRole("button", { name: /Check baseline coverage for Nexon\.ev/ }).click();
  await page.getByText("Recorded vehicle specifications").click();
  await expect(page.getByText(/Unverified declaration \(failed verification gate\)/)).toBeVisible();
});
