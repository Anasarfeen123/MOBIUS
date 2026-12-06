import { render, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { Variant } from "../api/types";
import { AssessmentProvider, useAssessment } from "../context/AssessmentContext";
import { CatalogProvider } from "../context/CatalogContext";
import { DataProvider } from "../context/DataContext";
import type { DataSource } from "../data/source";
import { useSimulation } from "../pages/cockpit/useSimulation";

const LIVE = [
  { id: "3f0c6a52-8f7e-4d1e-9a51-6f4f1d2c9b10", powertrain_code: "ICE_PETROL", subcategory_code: "CAR_COMPACT_SUV", dataset_version: "d" },
  { id: "8a2b7c61-1d3e-4f5a-8b9c-0d1e2f3a4b5c", powertrain_code: "BEV", subcategory_code: "CAR_COMPACT_SUV", dataset_version: "d" },
] as unknown as Variant[];

function liveSource() {
  const coverage = vi.fn(async (id: string) => ({ variant_id: id, gaps: [], complete: true }));
  const source = {
    mode: "live",
    segments: async () => [],
    powertrains: async () => [],
    pairs: async () => [],
    variants: async () => LIVE,
    parameters: async () => [],
    coverage,
  } as unknown as DataSource;
  return { source, coverage };
}

function Probe({ onState }: { onState: (ids: string[], runs: string[]) => void }) {
  useSimulation();
  const { state } = useAssessment();
  onState(state.variantIds, state.runIds);
  return null;
}

describe("a saved selection from other data", () => {
  it("drops vehicles and runs the loaded database doesn't have, and never requests them", async () => {
    // What the browser keeps after the built-in example was opened while the API was unreachable.
    const { source, coverage } = liveSource();
    let seen: { ids: string[]; runs: string[] } = { ids: [], runs: [] };
    render(
      <MemoryRouter>
        <DataProvider source={source}>
          <CatalogProvider>
            <AssessmentProvider initial={{ variantIds: ["var-nexon-petrol-12t-mt", LIVE[1].id], runIds: ["run-example-1"] }}>
              <Probe onState={(ids, runs) => (seen = { ids, runs })} />
            </AssessmentProvider>
          </CatalogProvider>
        </DataProvider>
      </MemoryRouter>,
    );
    await waitFor(() => expect(seen.ids).toEqual([LIVE[1].id]));
    expect(seen.runs).toEqual([]);
    const asked = coverage.mock.calls.map((c) => c[0]);
    expect(asked).not.toContain("var-nexon-petrol-12t-mt");
  });
});
