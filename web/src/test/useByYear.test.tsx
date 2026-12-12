import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RunResult } from "../api/types";
import { annualUseProfile, InventoryByStage, stageCoverageText, UseByYear } from "../pages/cockpit/ResultsOverview";
import type { RunBundle } from "../pages/results/useRunBundle";

// Only the fields the panel reads; these are test inputs, not MOBIUS results.
const run = (id: string, annual: number[] | undefined, grid: RunResult["scenario"]["grid_scenario"] = "constant") =>
  ({ run_id: `run-${id}`, variant_id: id, annual_use_kg_co2e: annual, scenario: { grid_scenario: grid } }) as unknown as RunResult;

const bundle = (results: RunResult[]): RunBundle => ({
  results,
  variants: [],
  names: Object.fromEntries(results.map((r) => [r.variant_id, `Vehicle ${r.variant_id}`])),
  colors: Object.fromEntries(results.map((r) => [r.variant_id, "red"])),
  comparison: null,
  tornado: null,
  tornadoPending: false,
});

describe("annualUseProfile", () => {
  it("reports a flat series as flat and a falling one with its change", () => {
    expect(annualUseProfile(run("a", [1000, 1000, 1000]))).toMatchObject({ flat: true, first: 1000, last: 1000 });
    const falling = annualUseProfile(run("b", [1000, 800, 500]))!;
    expect(falling.flat).toBe(false);
    expect(falling.change).toBeCloseTo(-0.5);
  });
  it("returns nothing when the API sent no annual values", () => {
    expect(annualUseProfile(run("c", undefined))).toBeNull();
    expect(annualUseProfile(run("d", []))).toBeNull();
  });
});

describe("UseByYear", () => {
  it("renders nothing for runs without annual values (older stored runs)", () => {
    const { container } = render(<UseByYear b={bundle([run("a", undefined)])} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("summarises each run in text and lists every year in a table", () => {
    render(<UseByYear b={bundle([run("ice", [1050, 1050]), run("ev", [900, 600], "switch_to_renewables")])} />);
    const panel = screen.getByRole("region", { name: "Use phase, year by year" });
    expect(within(panel).getByRole("img", { name: /Vehicle ice: 1\.1 t in every year/ })).toBeInTheDocument();
    expect(within(panel).getByRole("img", { name: /Vehicle ev: 0\.9 t in year 1, 0\.6 t in year 2 \(−33%\)/ })).toBeInTheDocument();
    expect(panel).toHaveTextContent("Grid scenario: Constant · Switch to renewables");
    const table = within(panel).getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(within(table).getByRole("cell", { name: "600" })).toBeInTheDocument();
  });
});

describe("InventoryByStage", () => {
  const withInv = (id: string, inv: unknown) => ({ ...run(id, undefined), inventory_completeness: inv }) as unknown as RunResult;
  it("words a stage's flows and keeps an unreported stage distinct from zero", () => {
    expect(stageCoverageText({ connected: 3, cutoff: 1, recovered_coproduct: 0 })).toBe("3 connected · 1 cut off");
    expect(stageCoverageText({ connected: 0, cutoff: 0, recovered_coproduct: 2 })).toBe("0 connected · 2 recovered co-product");
    expect(stageCoverageText(undefined)).toBeNull();
  });
  it("lists reported stages per run, names unreported ones and keeps unknown stage keys", () => {
    const inv = (stage_coverage: Record<string, unknown>, status = "PARTIAL") =>
      ({ status, connected_flows: 4, cutoff_flows: 1, recovered_coproduct_flows: 0, total_flows: 5, cutoff_codes: [], stage_coverage });
    render(<InventoryByStage b={bundle([
      withInv("ice", inv({ materials: { connected: 3, cutoff: 1, recovered_coproduct: 0 }, unknown: { connected: 1, cutoff: 0, recovered_coproduct: 0 } })),
      withInv("ev", inv({ use: { connected: 2, cutoff: 0, recovered_coproduct: 0 } }, "RESEARCH_PROXY")),
    ])} />);
    const table = screen.getByRole("table");
    const materials = within(table).getByRole("row", { name: /Materials/ });
    expect(materials).toHaveTextContent("3 connected · 1 cut off");
    expect(materials).toHaveTextContent("Not reported");
    expect(within(table).getByRole("row", { name: /Stage “unknown”/ })).toHaveTextContent("1 connected");
    expect(within(table).getByRole("row", { name: /Inventory status/ })).toHaveTextContent("Partial: unresolved inputs cut off");
    expect(screen.getByText(/No inventory flows were reported for Components & battery/)).toBeInTheDocument();
  });
  it("renders nothing when no run reports inventory completeness", () => {
    const { container } = render(<InventoryByStage b={bundle([run("a", undefined)])} />);
    expect(container).toBeEmptyDOMElement();
  });
});
