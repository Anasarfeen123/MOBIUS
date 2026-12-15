import type { Scenario } from "../../api/types";

/**
 * The API refuses some scenario settings until their data is sourced (api/app/execution.py), and
 * reports each refusal as a gap labelled "Scenario". This names the setting behind each one and the
 * change that clears it, so the row can say what to do and do it in one click.
 */
export interface ScenarioFix {
  label: string;
  action: string;
  patch: Partial<Scenario>;
}

const FIXES: { match: RegExp; fix: ScenarioFix }[] = [
  { match: /^Full-chain (factors|parameter)/i, fix: { label: "Full chain", action: "Turn full chain off", patch: { blend: "E0", full_chain: false, fuel_boundary_mode: undefined, ar6_edition: undefined } } },
  { match: /^Battery replacement/i, fix: { label: "Battery replacement", action: "Remove the replacement", patch: { battery_replacement: 0 } } },
  { match: /^Cell manufacturing country/i, fix: { label: "Cell manufacturing country", action: "Use cells made in India", patch: { cell_country: "IN" } } },
  { match: /^Occupancy scaling/i, fix: { label: "Occupancy", action: "Set occupancy to 1", patch: { occupancy: 1 } } },
  { match: /blend basis|E20 penalty/i, fix: { label: "Fuel blend", action: "Use E0 petrol", patch: { blend: "E0", full_chain: false, fuel_boundary_mode: undefined, ar6_edition: undefined } } },
  { match: /methane leakage|Full-chain.*CNG|not applicable to FCEV|Full-chain.*LPG/i, fix: { label: "Fuel boundary", action: "Turn full chain off", patch: { full_chain: false, fuel_boundary_mode: "legacy_ttw", ar6_edition: undefined } } },
  { match: /not applicable to ICE_DIESEL|E20 full-chain/i, fix: { label: "Fuel boundary", action: "Use E0 or turn full chain off", patch: { blend: "E0", full_chain: false, fuel_boundary_mode: "legacy_ttw", ar6_edition: undefined } } },
  { match: /grid trajectory/i, fix: { label: "Grid scenario", action: "Use the constant grid", patch: { grid_scenario: "constant" } } },
];

export function needsHydrogenPathway(reason: string): boolean {
  return /Hydrogen WTT pathway evidence is missing|Hydrogen pathway .*not (available|registered)|Hydrogen pathway .*failed|hydrogen_pathway cannot be combined/i.test(reason);
}

export function scenarioFix(reason: string): ScenarioFix | null {
  if (needsHydrogenPathway(reason)) return null;
  return FIXES.find((f) => f.match.test(reason))?.fix ?? null;
}

/** The API's reasons are fragments; end them as sentences. */
export function sentence(text: string): string {
  const t = text.trim();
  return /[.!?]$/.test(t) ? t : `${t}.`;
}
