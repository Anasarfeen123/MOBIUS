import { describe, expect, it } from "vitest";
import type { Comparison, RunResult } from "../api/types";
import { cutoffLabel, exploratoryDifference } from "../pages/results/exploratoryDifference";

const run = (id: string, total: number, extra: Partial<RunResult> = {}) => ({
  run_id: id, total_kg_co2e: total, lifetime_km: 150000,
  functional_unit: "vehicle_lifetime", illustrative: false, ...extra,
}) as RunResult;
const comparison = (extra: Partial<Comparison> = {}) => ({
  run_ids: ["a", "b"], comparable: true, illustrative: false,
  scientific_suitability: { mathematical_comparable: true, comparison_suitable: false,
    breakeven_suitable: false, publication_eligible: false, status: "LIMITED_PARTIAL", reasons: [] },
  ...extra,
}) as Comparison;

describe("exploratory arithmetic", () => {
  it("reports the difference of stored totals without granting scientific suitability", () => {
    const c = comparison();
    const d = exploratoryDifference([run("a", 46600), run("b", 29100)], c);
    expect(d?.gap).toBe(17500);
    expect(d?.share).toBeCloseTo(0.37553648);
    expect(d?.lower.run_id).toBe("b");
    expect(c.scientific_suitability?.comparison_suitable).toBe(false);
    expect(c.scientific_suitability?.breakeven_suitable).toBe(false);
  });
  it("is independent of selection order and handles equal totals", () => {
    expect(exploratoryDifference([run("b", 29100), run("a", 46600)], comparison())?.gap).toBe(17500);
    expect(exploratoryDifference([run("a", 0), run("b", 0)], comparison())?.share).toBeNull();
  });
  it("fails closed for absent or incompatible mathematical evidence", () => {
    const results = [run("a", 10), run("b", 20)];
    expect(exploratoryDifference(results, null)).toBeNull();
    expect(exploratoryDifference(results, comparison({ comparable: false }))).toBeNull();
    expect(exploratoryDifference(results, comparison({ scientific_suitability: null }))).toBeNull();
    expect(exploratoryDifference(results, comparison({ scientific_suitability: {
      ...comparison().scientific_suitability!, status: "INCOMPATIBLE",
    } }))).toBeNull();
  });
  it("rejects mismatched run identity, distance, negative and non-finite values", () => {
    for (const b of [run("c", 20), run("b", 20, { lifetime_km: 100 }), run("b", -1), run("b", Infinity), run("b", 20, { illustrative: true })]) {
      expect(exploratoryDifference([run("a", 10), b], comparison())).toBeNull();
    }
  });
  it("humanizes identifiers without changing the raw codes", () => {
    expect(cutoffLabel("ev-brake-fluid-dot4-cutoff")).toBe("EV brake fluid (DOT 4)");
    expect(cutoffLabel("lfp-hydrometallurgy-output-graphite")).toBe("LFP hydrometallurgy output graphite");
    expect(cutoffLabel("lfp-mfg-cell-pvdf")).toBe("LFP cell manufacturing PVDF binder");
    expect(cutoffLabel("uslci-h2so4-msw-landfill-minor-cutoff")).toBe("USLCI H2SO4 MSW landfill (minor)");
    expect(cutoffLabel("unknown-new-flow")).toBe("Unknown new flow");
  });
});
