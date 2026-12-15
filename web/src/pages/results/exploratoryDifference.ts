import type { Comparison, RunResult } from "../../api/types";

/**
 * Arithmetic on already disclosed stored totals, not an environmental ranking.
 * Fail closed if the API does not affirm mathematical comparability, or if the
 * comparison does not identify exactly these runs. Never derive a crossover.
 */
export function exploratoryDifference(results: RunResult[], comparison: Comparison | null) {
  if (results.length !== 2 || !comparison?.comparable ||
      comparison.scientific_suitability?.mathematical_comparable !== true) return null;
  const [a, b] = results;
  if (a.run_id === b.run_id || new Set(comparison.run_ids).size !== 2 ||
      !comparison.run_ids.includes(a.run_id) || !comparison.run_ids.includes(b.run_id) ||
      a.functional_unit !== b.functional_unit || a.lifetime_km !== b.lifetime_km ||
      !Number.isFinite(a.lifetime_km) || a.lifetime_km <= 0) return null;
  if ([a, b, comparison].some((item) =>
    item.scientific_suitability?.mathematical_comparable === false ||
    ["BLOCKED", "INCOMPATIBLE"].includes(item.scientific_suitability?.status ?? "") ||
    item.inventory_completeness?.status === "BLOCKED"
  )) return null;
  if (![a, b].every((r) => !r.illustrative && Number.isFinite(r.total_kg_co2e) && r.total_kg_co2e >= 0) ||
      comparison.illustrative) return null;
  const [lower, higher] = a.total_kg_co2e <= b.total_kg_co2e ? [a, b] : [b, a];
  const gap = higher.total_kg_co2e - lower.total_kg_co2e;
  return { lower, higher, gap, share: higher.total_kg_co2e > 0 ? gap / higher.total_kg_co2e : null };
}

/** Readable descriptions for known identifiers; preserve the exact identifier in the UI. */
export function cutoffLabel(code: string): string {
  const known: Record<string, string> = {
    "ev-brake-fluid-dot4-cutoff": "EV brake fluid (DOT 4)",
    "ev-cabin-air-filter-cutoff": "EV cabin air filter",
    "lfp-mfg-cell-pvdf": "LFP cell manufacturing PVDF binder",
    "uslci-h2so4-msw-landfill-minor-cutoff": "USLCI H2SO4 MSW landfill (minor)",
    "uslci-sulfur-msw-landfill-minor-cutoff": "USLCI sulfur MSW landfill (minor)",
    "unresolved-vehicle-material-mass-cutoff": "Unresolved vehicle material mass",
  };
  if (Object.prototype.hasOwnProperty.call(known, code)) return known[code];
  const label = code.replace(/[-_]cutoff$/i, "").replace(/[-_]+/g, " ")
    .replace(/\blfp\b/gi, "LFP").replace(/\bev\b/gi, "EV")
    .replace(/\bpvdf\b/gi, "PVDF").replace(/\buslci\b/gi, "USLCI").replace(/\bmsw\b/gi, "MSW");
  return label ? label[0].toUpperCase() + label.slice(1) : code;
}
