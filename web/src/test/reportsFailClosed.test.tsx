import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PublicSnapshot, RunResult, Variant } from "../api/types";
import { AssessmentProvider } from "../context/AssessmentContext";
import { CatalogProvider } from "../context/CatalogContext";
import { DataProvider } from "../context/DataContext";
import { ApiError, type DataSource } from "../data/source";
import { Reports, verifyReportSnapshots } from "../pages/Reports";
import { clearSensitivityCache } from "../pages/results/useRunBundle";

const VARIANTS: Variant[] = [
  {
    id: "v-petrol",
    powertrain_code: "ICE_PETROL",
    make: "Test",
    model: "Car",
    variant: "Petrol",
    subcategory_code: "CAR_COMPACT_SUV",
    dataset_version: "v1",
  } as unknown as Variant,
  {
    id: "v-ev",
    powertrain_code: "BEV",
    make: "Test",
    model: "Car",
    variant: "EV",
    subcategory_code: "CAR_COMPACT_SUV",
    dataset_version: "v1",
  } as unknown as Variant,
];

function makeRun(id: string, variantId: string, overrides: Partial<RunResult> = {}): RunResult {
  return {
    run_id: id,
    variant_id: variantId,
    dataset_version: "v1",
    snapshot_hash: `sha256-${id}`,
    engine: "hybrid",
    engine_version: "1.0",
    functional_unit: "vehicle_lifetime",
    total_kg_co2e: 15000,
    fixed_kg_co2e: 6000,
    per_km_kg_co2e: 0.06,
    lifetime_km: 150000,
    eol_credit_kg_co2e: 0,
    stages: [{ stage: "materials_manufacturing", kg_co2e: 6000 }],
    inputs: [],
    versions: { engine: "1.0" },
    quality_shares: { by_field: {} },
    illustrative: false,
    disclosure_scope: "public",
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
    ...overrides,
  } as unknown as RunResult;
}

function makeSnapshot(run: RunResult, overrides: Partial<PublicSnapshot> = {}): PublicSnapshot {
  return {
    run_id: run.run_id,
    snapshot_hash: run.snapshot_hash,
    snapshot: {
      variant_id: run.variant_id,
      dataset_version: run.dataset_version,
      disclosure_scope: "public",
      variant: VARIANTS.find((v) => v.id === run.variant_id),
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
    ...overrides,
  } as unknown as PublicSnapshot;
}

function makeSource(
  runs: Record<string, RunResult>,
  publicSnapshot?: (runId: string) => Promise<PublicSnapshot>,
  mode: DataSource["mode"] = "live",
): DataSource {
  return {
    mode,
    segments: async () => [],
    powertrains: async () => [],
    pairs: async () => [],
    variants: async () => VARIANTS,
    parameters: async () => [],
    result: async (id: string) => runs[id],
    compare: async () => ({ comparable: true, scientific_suitability: { mathematical_comparable: true, comparison_suitable: true, breakeven_suitable: true, publication_eligible: true, status: "SUITABLE", reasons: [] } }),
    tornado: async () => ({ baseline_difference: 0, bars: [], illustrative: false }),
    publicSnapshot,
  } as unknown as DataSource;
}

function renderReports(source: DataSource, runIds: string[]) {
  return render(
    <MemoryRouter initialEntries={[{ pathname: "/app/reports", state: { snapshotRunIds: runIds } }]}>
      <DataProvider source={source}>
        <CatalogProvider>
          <AssessmentProvider>
            <Reports />
          </AssessmentProvider>
        </CatalogProvider>
      </DataProvider>
    </MemoryRouter>,
  );
}

describe("Reports fail-closed print and snapshot evidence", () => {
  beforeEach(() => {
    clearSensitivityCache();
    vi.restoreAllMocks();
  });

  it("enables print and mounts printable portal for a valid single-run report", async () => {
    const run1 = makeRun("run-1", "v-petrol");
    const source = makeSource({ "run-1": run1 }, async (id) => makeSnapshot(run1, { run_id: id }));
    renderReports(source, ["run-1"]);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /print or save pdf/i })).toBeEnabled();
      expect(document.body.querySelector(".assessment-print")).not.toBeNull();
    });
  });

  it("enables print and mounts printable portal for a valid two-run report", async () => {
    const run1 = makeRun("run-1", "v-petrol");
    const run2 = makeRun("run-2", "v-ev");
    const runs = { "run-1": run1, "run-2": run2 };
    const source = makeSource(runs, async (id) => makeSnapshot(runs[id as keyof typeof runs]));
    renderReports(source, ["run-1", "run-2"]);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /print or save pdf/i })).toBeEnabled();
      expect(document.body.querySelector(".assessment-print")).not.toBeNull();
    });
  });

  it("disables print and hides portal on HTTP 404 and supports retry", async () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => undefined);
    const run1 = makeRun("run-1", "v-petrol");
    let shouldFail = true;
    const snapSpy = vi.fn(async () => {
      if (shouldFail) throw new ApiError(404, "NOT_FOUND", "missing");
      return makeSnapshot(run1);
    });
    const source = makeSource({ "run-1": run1 }, snapSpy);
    const loadRun = vi.spyOn(source, "result");
    let finishCatalogue!: () => void;
    const taxonomy = new Promise<[]>(resolve => {
      finishCatalogue = () => resolve([]);
    });
    vi.spyOn(source, "segments").mockReturnValue(taxonomy);
    renderReports(source, ["run-1"]);

    await screen.findByText(/not found \(HTTP 404\)/i);
    await act(async () => finishCatalogue());
    expect(loadRun).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: /print or save pdf/i })).toBeDisabled();
    expect(document.body.querySelector(".assessment-print")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /print or save pdf/i }));
    expect(printSpy).not.toHaveBeenCalled();

    shouldFail = false;
    fireEvent.click(await screen.findByRole("button", { name: /retry/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /print or save pdf/i })).toBeEnabled();
      expect(document.body.querySelector(".assessment-print")).not.toBeNull();
    });
  });

  it("disables print and hides portal on HTTP 403", async () => {
    const run1 = makeRun("run-1", "v-petrol");
    const source = makeSource({ "run-1": run1 }, async () => {
      throw new ApiError(403, "DISCLOSURE_RESTRICTED", "forbidden");
    });
    renderReports(source, ["run-1"]);

    const btn = await screen.findByRole("button", { name: /print or save pdf/i });
    await screen.findByText(/forbidden \(HTTP 403\)/i);
    expect(btn).toBeDisabled();
    expect(document.body.querySelector(".assessment-print")).toBeNull();
  });

  it("disables print and hides portal on HTTP 500 or network error", async () => {
    const run1 = makeRun("run-1", "v-petrol");
    const source = makeSource({ "run-1": run1 }, async () => {
      throw new ApiError(500, "INTERNAL_ERROR", "server error");
    });
    renderReports(source, ["run-1"]);

    const btn = await screen.findByRole("button", { name: /print or save pdf/i });
    await screen.findByText(/HTTP 500/i);
    expect(btn).toBeDisabled();
    expect(document.body.querySelector(".assessment-print")).toBeNull();
  });

  it("disables print on wrong snapshot hash, vehicle identity, dataset version, and non-public scope", async () => {
    const run1 = makeRun("run-1", "v-petrol");

    const wrongHash = await verifyReportSnapshots(
      [run1],
      "live",
      async () => makeSnapshot(run1, { snapshot_hash: "sha256-wrong" }),
    );
    expect(wrongHash.status).toBe("hash_mismatch");

    const wrongVehicle = await verifyReportSnapshots([run1], "live", async () => {
      const s = makeSnapshot(run1);
      s.snapshot.variant_id = "v-other";
      return s;
    });
    expect(wrongVehicle.status).toBe("identity_mismatch");

    const wrongDataset = await verifyReportSnapshots([run1], "live", async () => {
      const s = makeSnapshot(run1);
      s.snapshot.dataset_version = "v-other";
      return s;
    });
    expect(wrongDataset.status).toBe("identity_mismatch");

    const nonPublic = await verifyReportSnapshots([run1], "live", async () => {
      const s = makeSnapshot(run1);
      s.snapshot.disclosure_scope = "internal_educational";
      return s;
    });
    expect(nonPublic.status).toBe("disclosure_restricted");
  });

  it("disables print when one snapshot is valid and the other is invalid", async () => {
    const run1 = makeRun("run-1", "v-petrol");
    const run2 = makeRun("run-2", "v-ev");
    const source = makeSource({ "run-1": run1, "run-2": run2 }, async (id) => {
      if (id === "run-1") return makeSnapshot(run1);
      throw new ApiError(404, "NOT_FOUND", "missing");
    });
    renderReports(source, ["run-1", "run-2"]);

    const btn = await screen.findByRole("button", { name: /print or save pdf/i });
    await screen.findByText(/not found \(HTTP 404\)/i);
    expect(btn).toBeDisabled();
    expect(document.body.querySelector(".assessment-print")).toBeNull();
  });

  it("disables print when snapshot API is missing on a non-synthetic source", async () => {
    const run1 = makeRun("run-1", "v-petrol");
    const source = makeSource({ "run-1": run1 }, undefined, "live");
    renderReports(source, ["run-1"]);

    const btn = await screen.findByRole("button", { name: /print or save pdf/i });
    await screen.findByText(/does not provide verifiable public snapshot evidence/i);
    expect(btn).toBeDisabled();
    expect(document.body.querySelector(".assessment-print")).toBeNull();
  });

  it("ignores stale snapshot response after changing runs", async () => {
    let resolveSlow!: (s: PublicSnapshot) => void;
    const slowPromise = new Promise<PublicSnapshot>((r) => (resolveSlow = r));
    const run1 = makeRun("run-1", "v-petrol");
    const run2 = makeRun("run-2", "v-ev");
    const source = makeSource({ "run-1": run1, "run-2": run2 }, (id) =>
      id === "run-1"
        ? slowPromise
        : Promise.reject(new ApiError(404, "NOT_FOUND", "missing")),
    );
    const { rerender } = render(
      <MemoryRouter initialEntries={[{ pathname: "/app/reports", state: { snapshotRunIds: ["run-1"] } }]}>
        <DataProvider source={source}>
          <CatalogProvider>
            <AssessmentProvider>
              <Reports />
            </AssessmentProvider>
          </CatalogProvider>
        </DataProvider>
      </MemoryRouter>,
    );
    await screen.findByText(/Loading public snapshot evidence/i);

    // Load run-2 via the form
    const input = screen.getByLabelText(/Historical run IDs/i);
    fireEvent.change(input, { target: { value: "run-2" } });
    fireEvent.submit(input.closest("form")!);

    await screen.findByText(/not found \(HTTP 404\)/i);
    // Resolve stale run-1 snapshot late; run-2 must stay disabled & unmounted
    resolveSlow(makeSnapshot(run1));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /print or save pdf/i })).toBeDisabled();
      expect(document.body.querySelector(".assessment-print")).toBeNull();
    });
    rerender(<div />);
  });

  it("allows explicitly disclaimed synthetic-only reporting but never for restricted research records", async () => {
    const synthRun = makeRun("run-synth", "v-petrol", {
      illustrative: true,
      engine: "illustrative-model",
      disclosure_scope: undefined,
    });
    const synthResult = await verifyReportSnapshots([synthRun], "illustrative", undefined);
    expect(synthResult.status).toBe("synthetic_only");

    const restrictedRun = makeRun("run-res", "v-petrol", {
      illustrative: true,
      engine: "illustrative-model",
      research_scenario: true,
      disclosure_scope: undefined,
    });
    const restrictedResult = await verifyReportSnapshots([restrictedRun], "illustrative", undefined);
    expect(restrictedResult.status).toBe("missing_api");
  });
});
