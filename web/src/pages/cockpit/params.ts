import type { Coverage, CoverageGap, ParameterDef, Run, Scenario } from "../../api/types";
import { useAssessment } from "../../context/AssessmentContext";
import { useSource } from "../../context/DataContext";
import { ApiError, type DataSource } from "../../data/source";
import { num } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";

/** Scenario panel groups, in reading order. */
export const GROUPS: { id: string; title: string; codes: string[] }[] = [
  { id: "life", title: "Lifetime", codes: ["lifetime_km"] },
  { id: "elec", title: "Electricity · EV use", codes: ["grid_ef", "lambda_td", "eta_batt", "eta_chg"] },
  { id: "fuel", title: "Fuel · petrol use", codes: ["fe_test", "e20_fe_penalty_e20_tuned", "k_rw", "density", "ef_fuel", "ncv"] },
  { id: "batt", title: "Battery", codes: ["battery_kwh", "battery_ef"] },
];

/** Physical bounds for field validation (not the sourced range). */
export const BOUNDS: Record<string, [number, number]> = {
  fraction: [0, 1],
  ratio: [0.3, 1.5],
  "km/kWh": [1, 20],
  "km/L": [3, 40],
  "kg/L": [0.6, 0.9],
  km: [10_000, 600_000],
  "kg CO2/kWh": [0, 2],
  "kg CO2e/kWh": [10, 500],
  "kg CO2/GJ": [40, 100],
  "MJ/kg": [30, 60],
  kWh: [1, 200],
  kg: [300, 4000],
  g: [100, 2000],
};

/**
 * Field validation. The unit bounds catch typos; the per-parameter rules mirror the API's own
 * checks (api/app/schemas.py), so a value the API would refuse is caught here and never sent.
 */
export function validate(value: number, unit: string, code?: string): string | null {
  if (!Number.isFinite(value)) return "Enter a number.";
  const b = BOUNDS[unit];
  if (b && (value < b[0] || value > b[1])) return `Must be between ${num(b[0])} and ${num(b[1])} ${unit}.`;
  if (unit === "fraction" && value === 0) return "Must be greater than 0.";
  if ((code === "eta_chg" || code === "k_rw") && !(value > 0 && value <= 1)) return "Must be above 0 and at most 1.";
  if (code === "lambda_td" && !(value >= 0 && value < 1)) return "Must be at least 0 and below 1.";
  if ((code === "grid_ef" || code === "battery_ef" || code === "battery_kwh") && value < 0) return "Cannot be negative.";
  if ((code === "eta_batt" || code === "fe_test" || code === "ncv" || code === "density" || code === "lifetime_km") && value <= 0) return "Must be greater than 0.";
  return null;
}

/**
 * The calculation refuses an adjusted sourced value outside its sourced range
 * (api/app/execution.py, "Override outside source range"). Lifetime is a scenario setting, not checked.
 */
export function rangeError(p: { code: string; low: number | null; high: number | null; unit: string }, value: number): string | null {
  if (p.code === "lifetime_km" || !Number.isFinite(value)) return null;
  const below = p.low !== null && value < p.low;
  const above = p.high !== null && value > p.high;
  if (!below && !above) return null;
  if (p.low !== null && p.high !== null) return `Must be within the sourced range, ${num(p.low)} to ${num(p.high)} ${p.unit}.`;
  return below ? `Must be at least ${num(p.low!)} ${p.unit}, the sourced low.` : `Must be at most ${num(p.high!)} ${p.unit}, the sourced high.`;
}

function useScenarioCoverage(variantIds: string[], s: Scenario) {
  const source = useSource();
  const key = JSON.stringify([variantIds, s]);
  const response = useAsync(
    async () => ({ key, source, rows: await Promise.all(variantIds.map((id) => source.coverage(id, s))) }),
    [source, key],
  );
  const current = response.data?.key === key && response.data.source === source;
  return { ...response, data: current ? response.data?.rows : undefined, loading: response.loading || (!current && !response.error) };
}

export function useCoverage(variantIds: string[]) {
  const { state } = useAssessment();
  return useScenarioCoverage(variantIds, state.scenario);
}

/** Keep editable ranges stable while an ordinary numerical override is being revalidated. */
export function useModelRanges(variantIds: string[], enabled: boolean) {
  const { state } = useAssessment();
  const s = state.scenario;
  const overrides = Object.fromEntries(Object.entries(s.overrides).filter(([code]) => s.user_assumptions.includes(code)));
  return useScenarioCoverage(enabled ? variantIds : [], { ...s, overrides });
}

/**
 * Dataset-wide controls are not proof of applicability or a vehicle's effective range.
 * A shared override needs a common numerical meaning and an overlapping sourced range.
 * Where there are different defaults/units, use the separate model defaults rather than
 * silently replacing them with a common number. The server remains the final validator.
 */
export function scopedParameterControls(catalog: ParameterDef[], coverage: Coverage[]): ParameterDef[] {
  return catalog.flatMap((p) => {
    if (p.code === "lifetime_km") return [p]; // scenario property, not a model override
    if (p.withheld || p.status !== "sourced") return [];
    // A model which consumes the input but withholds its range must not be treated
    // as a model which ignores the input.
    if (coverage.some((c) => c.applicable_override_codes?.includes(p.code) &&
      !(c.effective_override_ranges ?? []).some((r) => r.code === p.code))) return [];
    const ranges = coverage.flatMap((c) => (c.effective_override_ranges ?? []).filter((r) => r.code === p.code));
    if (!ranges.length) return [];
    const first = ranges[0];
    if (first.base === null || ranges.some((r) => r.unit !== first.unit || r.base !== first.base || r.source_id !== first.source_id)) return [];
    const lows = ranges.flatMap((r) => r.low === null ? [] : [r.low]);
    const highs = ranges.flatMap((r) => r.high === null ? [] : [r.high]);
    const low = lows.length ? Math.max(...lows) : null;
    const high = highs.length ? Math.min(...highs) : null;
    if ((low !== null && high !== null && low > high) ||
        (low !== null && first.base < low) || (high !== null && first.base > high)) return [];
    // Do not attach a dataset-wide source citation to a different resolved source.
    if (!p.source || p.source.id !== first.source_id || p.unit !== first.unit) return [];
    return [{ ...p, base: first.base, low, high }];
  });
}

/** First wait between polls. It grows to POLL_MAX_MS, since each poll costs the API a database connection. */
const POLL_MS = 250;
const POLL_MAX_MS = 1_500;
const TIMEOUT_MS = 125_000; // engine timeout is 120 s (architecture.md)

async function pollRuns(source: DataSource, created: Run[]) {
  const t0 = Date.now();
  const done: Run[] = [];
  let wait = POLL_MS;
  for (const r of created) {
    for (;;) {
      const cur = await source.run(r.id);
      if (cur.status === "succeeded" || cur.status === "failed") {
        done.push(cur);
        break;
      }
      if (Date.now() - t0 > TIMEOUT_MS) throw new ApiError(504, "ENGINE_TIMEOUT", "The run did not finish within 120 s.");
      await new Promise((res) => setTimeout(res, wait));
      wait = Math.min(wait * 1.5, POLL_MAX_MS);
    }
  }
  const failed = done.find((r) => r.status === "failed");
  if (failed) throw new ApiError(500, "RUN_FAILED", "The calculation failed. Retry when the engine is available.");
  return done;
}

/** Create one run per variant and wait for all of them (V8: no stuck jobs, timeout surfaced). */
export async function runAll(source: DataSource, variantIds: string[], scenario: Parameters<DataSource["createRun"]>[0]["scenario"]) {
  const created = await Promise.all(variantIds.map((id) => source.createRun({ variant_id: id, scenario })));
  return pollRuns(source, created);
}

/** Re-run existing runs from their stored immutable snapshots and wait for completion. */
export async function rerunAll(source: DataSource, runIds: string[]) {
  if (!source.rerun) {
    throw new ApiError(409, "RERUN_UNAVAILABLE", "Re-running from an immutable snapshot is only available against the LIVE backend.");
  }
  const created = await Promise.all(runIds.map((id) => source.rerun!(id)));
  return pollRuns(source, created);
}

/** Open gaps across vehicles, one entry per code; scenario-wide gaps are tagged as such. */
export function uniqueGaps(coverage: Coverage[] | undefined): { g: CoverageGap; variantId: string; scope: "variant" | "scenario" }[] {
  const seen = new Map<string, number>();
  const out: { g: CoverageGap; variantId: string; scope: "variant" | "scenario" }[] = [];
  for (const c of coverage ?? [])
    for (const g of c.gaps) {
      const existing = seen.get(g.code);
      if (existing !== undefined) {
        // The two models can reject different override keys. Preserve their union.
        if (g.code === "INVALID_OVERRIDE") {
          const prior = out[existing].g;
          out[existing] = { ...out[existing], g: {
            ...prior,
            override_codes: [...new Set([...(prior.override_codes ?? []), ...(g.override_codes ?? [])])].sort(),
          } };
        }
        continue;
      }
      seen.set(g.code, out.length);
      out.push({ g, variantId: c.variant_id, scope: g.stage === "scenario" ? "scenario" : "variant" });
    }
  return out;
}

/**
 * Every gap the selected vehicles have before any assumption is applied, in the API's order.
 * The Missing data tab renders this fixed list, so a row never moves or vanishes when filled.
 */
export function useBaselineGaps(variantIds: string[]) {
  const { state } = useAssessment();
  const s = state.scenario;
  const overrides = Object.fromEntries(Object.entries(s.overrides).filter(([k]) => !s.user_assumptions.includes(k)));
  return useScenarioCoverage(variantIds, { ...s, overrides, user_assumptions: [] });
}
