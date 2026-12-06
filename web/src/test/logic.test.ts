import { describe, expect, it } from "vitest";
import { STAGES, type QualityFields } from "../api/types";
import { DEFAULT_SCENARIO } from "../context/AssessmentContext";
import { VARIANTS } from "../data/fixtures";
import { breakdown, compare, computeResult, tornado } from "../data/model";
import { breakeven, evUsePhase, iceUsePhase, numericalBreakeven, numericalCrossover, tailpipeFactor } from "../lib/equations";
import { compact, num } from "../lib/format";
import { canonicalJson, sha256Hex } from "../lib/hash";
import { labelsFor } from "../lib/quality";

const q = (p: Partial<QualityFields>): QualityFields => ({
  source_type: "government",
  verification: "unverified",
  origin: "india",
  transformation: "none",
  estimation_basis: "measured",
  publication_status: "draft",
  ...p,
});

const SCENARIO = {
  ...DEFAULT_SCENARIO,
  overrides: { eta_chg: 0.9, k_rw: 0.85, kerb_weight_kg: 1250, refrigerant_charge: 500 },
  user_assumptions: ["eta_chg", "k_rw", "kerb_weight_kg", "refrigerant_charge"],
};
const [ICE, EV] = VARIANTS;

describe("equations mirror api/app/calc", () => {
  it("tailpipe factor matches the methodology's 2.21 / 2.31 / 2.38 kg CO2/L", () => {
    expect(tailpipeFactor(69.3, 44.3, 0.72)).toBeCloseTo(2.21, 2);
    expect(tailpipeFactor(69.3, 44.3, 0.752)).toBeCloseTo(2.31, 2);
    expect(tailpipeFactor(69.3, 44.3, 0.775)).toBeCloseTo(2.38, 2);
    expect(tailpipeFactor(69.3, 44.3, 0.752, 0.8)).toBeCloseTo(0.8 * tailpipeFactor(69.3, 44.3, 0.752), 12);
  });

  it("EV use phase equals equation (2) for a constant grid", () => {
    const got = evUsePhase(Array(10).fill(15_000), Array(10).fill(0.675), 7.67, 0.9, 0.1763);
    expect(got).toBeCloseTo((150_000 / 7.67 / 0.9 / (1 - 0.1763)) * 0.675, 6);
  });

  it("real-world adjustment is applied once", () => {
    expect(iceUsePhase(150_000, 13, 2.31)).toBeCloseTo(iceUsePhase(150_000, 17.44, 2.31, 0, 13 / 17.44), 9);
  });

  it("rejects out-of-range parameters", () => {
    expect(() => evUsePhase([1], [0.7], 7, 1.2, 0.1)).toThrow();
    expect(() => tailpipeFactor(1, 1, 1, 1.5)).toThrow();
  });

  it.each([
    [12_000, 0.1, 6_000, 0.16, "ev_lower_beyond_d", 100_000],
    [5_000, 0.1, 6_000, 0.16, "ev_lower_from_first_km", 0],
    [5_000, 0.2, 6_000, 0.16, "ev_lower_only_up_to_d", 25_000],
    [7_000, 0.2, 6_000, 0.16, "ev_never_lower", null],
    [7_000, 0.16, 6_000, 0.16, "no_crossover", null],
  ])("breakeven sign table (%d, %d, %d, %d) → %s", (fe, ve, fi, vi, outcome, d) => {
    const r = breakeven(fe, ve, fi, vi);
    expect(r.outcome).toBe(outcome);
    if (d === null) expect(r.d_star_km).toBeNull();
    else expect(r.d_star_km).toBeCloseTo(d, 6);
  });

  it("numerical crossover finds the first crossing", () => {
    const ev: [number, number][] = [[0, 10], [10, 12], [20, 14]];
    const ice: [number, number][] = [[0, 5], [10, 11], [20, 17]];
    const x = numericalCrossover(ev, ice)!;
    expect(x.d).toBeCloseTo(12.5, 6);
    expect(x.evBecomesLower).toBe(true); // EV starts higher (10 > 5) and ends lower (14 < 17)
  });

  it("numerical breakeven reads both directions and the no-crossing cases", () => {
    const down: [number, number][] = [[0, 10], [10, 12], [20, 14]];
    const up: [number, number][] = [[0, 5], [10, 13], [20, 21]];
    // EV starts higher and drops below: lower beyond d*.
    expect(numericalBreakeven(down, up).outcome).toBe("ev_lower_beyond_d");
    // EV starts lower and rises above: lower only up to d*.
    expect(numericalBreakeven(up, down).outcome).toBe("ev_lower_only_up_to_d");
    expect(numericalBreakeven(up, down).d_star_km).toBeCloseTo(25 / 3, 6);
    // EV lower throughout, and higher throughout (no crossover within lifetime).
    const low: [number, number][] = [[0, 1], [10, 2]];
    const high: [number, number][] = [[0, 9], [10, 20]];
    expect(numericalBreakeven(low, high).outcome).toBe("ev_lower_from_first_km");
    const never = numericalBreakeven(high, low);
    expect(never.within_lifetime).toBe(false);
    expect(never.d_star_km).toBeNull();
  });

  it("E20 burns more litres per km than the blend share alone implies", () => {
    const tail = (blend: "E10" | "E20", extra: Record<string, number> = {}) =>
      breakdown(ICE, { ...SCENARIO, blend }, extra).inputs.find((i) => i.code === "tailpipe")!.value;
    // 1.5% fuel-economy loss → 1 / (1 − 0.015) ≈ 1.0152 times the litres.
    expect(tail("E20") / tail("E20", { e20_fe_penalty_e20_tuned: 0 })).toBeCloseTo(1 / 0.985, 9);
    // E10 carries no penalty.
    expect(tail("E10")).toBeCloseTo(tail("E10", { e20_fe_penalty_e20_tuned: 0 }), 9);
  });
});

describe("quality labels are derived from six fields", () => {
  it("a value can be peer-reviewed, proxy and unverified at once", () => {
    expect(labelsFor(q({ source_type: "peer_reviewed", origin: "foreign_or_generic" }))).toEqual(["PEER_REVIEWED", "PROXY"]);
  });
  it("adapted needs foreign origin and a documented adjustment", () => {
    expect(labelsFor(q({ origin: "foreign_or_generic", transformation: "adapted" }))).toContain("ADAPTED");
    expect(labelsFor(q({ origin: "india", transformation: "adapted" }))).not.toContain("ADAPTED");
  });
  it("placeholder and verified are flagged", () => {
    expect(labelsFor(q({ publication_status: "placeholder", verification: "verified" }))).toEqual(["PLACEHOLDER", "VERIFIED"]);
  });
});

describe("illustrative model integrity", () => {
  it("stage sums equal the total and credits stay out of it (V4 shape)", async () => {
    for (const v of VARIANTS) {
      const r = await computeResult("t", v, SCENARIO);
      const sum = r.stages.reduce((s, x) => s + x.kg_co2e, 0);
      expect(Math.abs(sum - r.total_kg_co2e) / r.total_kg_co2e).toBeLessThan(1e-9);
      expect(r.eol_credit_kg_co2e).toBeLessThanOrEqual(0);
      expect(r.stages.map((s) => s.stage)).toEqual([...STAGES]);
      expect(r.illustrative).toBe(true);
    }
  });

  it("each quality field's shares sum to 100% (V11 shape)", async () => {
    const r = await computeResult("t", EV, SCENARIO);
    for (const shares of Object.values(r.quality_shares.by_field)) {
      expect(Object.values(shares).reduce((a, b) => a + b, 0)).toBeCloseTo(1, 9);
    }
  });

  it("fixed + per-km reproduce the total at the lifetime distance", () => {
    const b = breakdown(EV, SCENARIO);
    const total = STAGES.reduce((s, st) => s + b.stages[st], 0);
    expect(b.fixed + b.perKm * SCENARIO.lifetime_km).toBeCloseTo(total, 6);
  });

  it("snapshot hash is deterministic and changes with the scenario (V9 shape)", async () => {
    const a = await computeResult("x", EV, SCENARIO);
    const b = await computeResult("y", EV, { ...SCENARIO });
    const c = await computeResult("z", EV, { ...SCENARIO, lifetime_km: 150_001 });
    expect(a.snapshot_hash).toBe(b.snapshot_hash);
    expect(a.snapshot_hash).not.toBe(c.snapshot_hash);
  });

  it("perturbation direction matches intuition (V7 shape)", () => {
    const base = tornado(EV, ICE, SCENARIO);
    const grid = base.bars.find((x) => x.code === "grid_ef")!;
    expect(grid.high_difference).toBeGreaterThan(0); // dirtier grid shrinks the EV advantage
    const fe = base.bars.find((x) => x.code === "fe_test")!;
    expect(fe.low_difference).toBeLessThan(0); // worse petrol economy grows the EV advantage
  });

  it("comparison refuses mismatched lifetimes", async () => {
    const a = await computeResult("a", EV, SCENARIO);
    const b = await computeResult("b", ICE, { ...SCENARIO, lifetime_km: 200_000 });
    const c = compare({ result: a, variant: EV }, { result: b, variant: ICE });
    expect(c.comparable).toBe(false);
    expect(c.reasons.join(" ")).toMatch(/lifetime/);
  });

  it("battery replacement makes the breakeven numerical", async () => {
    const s = { ...SCENARIO, battery_replacement: 1 as const };
    const a = await computeResult("a", EV, s);
    const b = await computeResult("b", ICE, s);
    const c = compare({ result: a, variant: EV }, { result: b, variant: ICE });
    const ev = c.cumulative[0].points;
    const jump = ev.findIndex(([d]) => d >= s.lifetime_km / 2);
    expect(ev[jump][1] - ev[jump - 1][1]).toBeGreaterThan(45 * 140 * 0.9);
  });
});

describe("hashing and formatting", () => {
  it("canonical JSON sorts keys and is compact", () => {
    expect(canonicalJson({ b: 1, a: [1, { d: 2, c: 3 }] })).toBe('{"a":[1,{"c":3,"d":2}],"b":1}');
    expect(() => canonicalJson({ x: NaN })).toThrow();
  });
  it("sha256 matches a known vector", async () => {
    expect(await sha256Hex("abc")).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  });
  it("keeps significant digits for small parameters", () => {
    expect(num(0.675)).toBe("0.675");
    expect(num(0.1763)).toBe("0.1763");
    expect(num(150000)).toBe("150,000");
    expect(compact(150000)).toBe("150K");
  });
});

describe("sources open at their page", () => {
  it("adds #page from the locator for PDFs only", async () => {
    const { sourceHref } = await import("../components/SourceInspector");
    expect(sourceHref({ url: "https://x.org/a.pdf", locator: "Maintenance paragraph; PDF page 59" })).toBe("https://x.org/a.pdf#page=59");
    expect(sourceHref({ url: "https://x.org/view-pdf/en/82", locator: "Appendix C, Table B" })).toBe("https://x.org/view-pdf/en/82");
    expect(sourceHref({ url: "https://x.org/article", locator: "page 4" })).toBe("https://x.org/article");
    expect(sourceHref({ url: null, locator: "page 4" })).toBeNull();
  });

  it("fixture sources take their URL from Track 1's registry", async () => {
    const { SOURCES, UNREGISTERED_SOURCES } = await import("../data/fixtures");
    expect(SOURCES.cea_v22.url).toMatch(/^https:\/\/cea\.nic\.in\//);
    // Known gaps: Track 1 still has to add these to data/records/sources.yaml. Shrink this list as they land.
    expect(UNREGISTERED_SOURCES).toEqual(["kim-2016-est", "tata-2025-nexon-ev-manual", "tata-nexon-petrol-spec", "thakur-2024-autocar"]);
  });
});
