import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RunResult } from "../api/types";
import { annualUseProfile, UseByYear } from "../pages/cockpit/ResultsOverview";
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
