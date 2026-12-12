import { describe, expect, it } from "vitest";
import type { Comparison, InventoryCompleteness, RunResult, ScientificSuitability } from "../api/types";
import { RESEARCH_PROXY_RANKING_APPROVED, researchProxyHold, scientificRestriction } from "../pages/results/suitability";

const inventory = (over: Partial<InventoryCompleteness>): InventoryCompleteness => ({
  status: "COMPLETE", connected_flows: 2, cutoff_flows: 0, recovered_coproduct_flows: 0, total_flows: 2,
  cutoff_codes: [], stage_coverage: {}, breakeven_suitable: true, comparison_suitable: true, ...over,
});
const suitable: ScientificSuitability = {
  mathematical_comparable: true, comparison_suitable: true, breakeven_suitable: true,
  publication_eligible: false, status: "SUITABLE", reasons: [],
};
const run = (over: Partial<RunResult>) => ({ engine: "numpy", scientific_suitability: suitable, ...over }) as RunResult;
const cmp = (over: Partial<Comparison>) => ({ scientific_suitability: suitable, breakeven_definitive: true, ...over }) as Comparison;

describe("scientific restriction", () => {
  // Shape returned by the isolated synthetic API on 12 Dec: foreign-proxy inventory rated suitable.
  it("holds a research-proxy ranking until approved, even when the API rates it suitable", () => {
    const inv = inventory({ status: "RESEARCH_PROXY" });
    const runs = [run({ inventory_completeness: inv }), run({ inventory_completeness: inv })];
    expect(RESEARCH_PROXY_RANKING_APPROVED).toBe(false);
    expect(scientificRestriction(runs, cmp({ inventory_completeness: inv }), "comparison")).toBe(true);
    expect(scientificRestriction(runs, cmp({ inventory_completeness: inv }), "breakeven")).toBe(true);
    expect(researchProxyHold(runs, null)).toBe(true);
    expect(researchProxyHold([run({ inventory_completeness: inventory({}) })], null)).toBe(false);
  });

  it("once approved, follows the API verdict for a research-proxy inventory", () => {
    const inv = inventory({ status: "RESEARCH_PROXY" });
    const runs = [run({ inventory_completeness: inv }), run({ inventory_completeness: inv })];
    expect(scientificRestriction(runs, cmp({ inventory_completeness: inv }), "comparison", true)).toBe(false);
    expect(scientificRestriction(runs, cmp({ inventory_completeness: inv }), "breakeven", true)).toBe(false);
    expect(researchProxyHold(runs, null, true)).toBe(false);
    const unrated = { ...inventory({ status: "RESEARCH_PROXY" }), comparison_suitable: undefined } as unknown as InventoryCompleteness;
    expect(scientificRestriction([run({ inventory_completeness: unrated })], null, "comparison", true)).toBe(true);
    const unsuitable = inventory({ status: "RESEARCH_PROXY", breakeven_suitable: false });
    expect(scientificRestriction([run({ inventory_completeness: unsuitable })], null, "comparison", true)).toBe(false);
    expect(scientificRestriction([run({ inventory_completeness: unsuitable })], null, "breakeven", true)).toBe(true);
  });

  it("always restricts partial and blocked inventories, even if flagged suitable", () => {
    for (const status of ["PARTIAL", "BLOCKED"] as const) {
      expect(scientificRestriction([run({ inventory_completeness: inventory({ status }) })], null, "comparison")).toBe(true);
    }
  });

  it("restricts on suitability verdicts, research scenarios and a non-definitive breakeven", () => {
    expect(scientificRestriction([run({ scientific_suitability: { ...suitable, comparison_suitable: false } })], null, "comparison")).toBe(true);
    expect(scientificRestriction([run({ research_scenario: true })], null, "comparison")).toBe(true);
    expect(scientificRestriction([run({})], cmp({ breakeven_definitive: false }), "breakeven")).toBe(true);
    expect(scientificRestriction([run({})], cmp({ breakeven_definitive: false }), "comparison")).toBe(false);
  });
});
