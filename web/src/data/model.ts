// ILLUSTRATIVE lifecycle model for interface development. NOT the MOBIUS engine.
//
// The use stage follows methodology equations (2) and (3) with the documented Round 1
// parameters. Every other stage uses ILLUSTRATIVE constants (below) that are not sourced and must
// never be quoted. Production results always come from openLCA (ADR 0001) or the labelled NumPy
// fallback (ADR 0003).
import {
  STAGES,
  type Comparison,
  type InputUse,
  type ParameterDef,
  type QualityFields,
  type QualityShares,
  type RunResult,
  type Scenario,
  type Stage,
  type Tornado,
  type Variant,
} from "../api/types";
import { breakeven, numericalBreakeven, tailpipeFactor, evUsePhase, iceUsePhase } from "../lib/equations";
import { canonicalJson, sha256Hex } from "../lib/hash";
import { labelsFor } from "../lib/quality";
import { DATASET_VERSION, PARAMETERS, SOURCES } from "./fixtures";

/** Unsourced placeholders for non-use stages. Illustrative only. */
export const ILLUSTRATIVE = {
  placeholderKerbKg: 1250,
  batteryKgPerKwh: 7,
  materialIntensity: 4.0, // kg CO2e per kg of vehicle
  otherComponents: 1200,
  assembly: 600,
  distribution: 150,
  maintenancePerKm: { ICE_PETROL: 0.006, BEV: 0.004 } as Record<string, number>,
  eolBurden: { ICE_PETROL: 250, BEV: 300 } as Record<string, number>,
  eolCredit: { ICE_PETROL: -1200, BEV: -1500 } as Record<string, number>,
  refrigerantLeakPerYear: 0.1, // fraction of charge
  hfc134aGwp: 1530, // IPCC AR6 (methodology §3)
  evRefrigerantG: 560, // owner's manual, 45 kWh variant
  gridDecline: { constant: 0, switch_to_renewables: 0.03, high_ambition: 0.06, user_defined: 0 } as Record<
    string,
    number
  >,
};

const BLEND_SHARE = { E0: 1, E10: 0.9, E20: 0.8 } as const;

const qualityTeam: QualityFields = {
  source_type: "team",
  verification: "unverified",
  origin: "foreign_or_generic",
  transformation: "none",
  estimation_basis: "estimated",
  publication_status: "draft",
};
const qualityUser: QualityFields = { ...qualityTeam, origin: "india" };

export type ResolvedParams = Record<string, number>;

/** Base values, then scenario overrides (incl. user assumptions). */
export function resolveParams(scenario: Scenario, extra: Record<string, number> = {}): ResolvedParams {
  const out: ResolvedParams = {};
  for (const p of PARAMETERS) if (p.base !== null) out[p.code] = p.base;
  out.lifetime_km = scenario.lifetime_km;
  return { ...out, ...scenario.overrides, ...extra };
}

export function gridSeries(scenario: Scenario, base: number): number[] {
  const r = ILLUSTRATIVE.gridDecline[scenario.grid_scenario] ?? 0;
  return Array.from({ length: scenario.years }, (_, y) => base * Math.pow(1 - r, y));
}

interface Breakdown {
  stages: Record<Stage, number>;
  credit: number;
  fixed: number;
  perKm: number;
  replacementKg: number;
  inputs: Omit<InputUse, "share_of_total">[];
}

function paramQuality(code: string): QualityFields {
  return PARAMETERS.find((p) => p.code === code)?.quality ?? qualityTeam;
}

export function breakdown(variant: Variant, scenario: Scenario, extra: Record<string, number> = {}): Breakdown {
  const p = resolveParams(scenario, extra);
  const pt = variant.powertrain_code;
  const ev = pt === "BEV";
  const L = p.lifetime_km;
  const assumed = new Set(scenario.user_assumptions);
  const inputs: Breakdown["inputs"] = [];

  const kerb = variant.kerb_weight_kg ?? p.kerb_weight_kg ?? ILLUSTRATIVE.placeholderKerbKg;
  const batteryKg = ev ? p.battery_kwh * ILLUSTRATIVE.batteryKgPerKwh : 0;
  const materials = (kerb - batteryKg) * ILLUSTRATIVE.materialIntensity;
  inputs.push({
    code: "composition",
    label: "Vehicle composition × material intensity",
    stage: "materials",
    value: materials,
    unit: "kg CO2e",
    source: null,
    quality: !variant.kerb_weight_kg && assumed.has("kerb_weight_kg") ? qualityUser : qualityTeam,
  });

  const battery = ev ? p.battery_kwh * p.battery_ef : 0;
  const components = ILLUSTRATIVE.otherComponents + battery;
  inputs.push({
    code: "other_components",
    label: "Electronics, tyres and other components",
    stage: "components",
    value: ILLUSTRATIVE.otherComponents,
    unit: "kg CO2e",
    source: null,
    quality: qualityTeam,
  });
  if (ev)
    inputs.push({
      code: "battery_ef",
      label: "Battery pack production",
      stage: "components",
      value: battery,
      unit: "kg CO2e",
      source: SOURCES.kim_2016,
      quality: paramQuality("battery_ef"),
    });

  // Use stage: equations (2) and (3)
  const years = scenario.years;
  const perYear = Array.from({ length: years }, () => L / years);
  let energyUse: number;
  if (ev) {
    energyUse = evUsePhase(perYear, gridSeries(scenario, p.grid_ef), p.eta_batt, p.eta_chg, p.lambda_td);
    inputs.push({
      code: "grid_ef",
      label: "Charging electricity (grid factor × energy)",
      stage: "use",
      value: energyUse,
      unit: "kg CO2",
      source: SOURCES.cea_v22,
      quality: paramQuality("grid_ef"),
    });
  } else {
    const ef = tailpipeFactor(p.ef_fuel, p.ncv, p.density, BLEND_SHARE[scenario.blend]);
    // E20 burns more litres per km (methodology §3.3, §10.3). Only the vehicle-efficiency step is
    // applied: NITI's 1-2% loss for E20-calibrated cars. The theoretical energy-content step needs
    // ethanol density and NCV, which are not sourced yet. E10 and E0 carry no penalty here.
    const feLoss = scenario.blend === "E20" ? (p.e20_fe_penalty_e20_tuned ?? 0) : 0;
    energyUse = iceUsePhase(L, p.fe_test * (1 - feLoss), ef, 0, p.k_rw);
    inputs.push({
      code: "tailpipe",
      label: `Fossil tailpipe CO2 (${scenario.blend})`,
      stage: "use",
      value: energyUse,
      unit: "kg CO2",
      source: SOURCES.ipcc_2006,
      quality: { ...paramQuality("density"), transformation: "derived" },
    });
  }
  const chargeG = ev ? ILLUSTRATIVE.evRefrigerantG : (p.refrigerant_charge ?? 0);
  const refrigerant = (chargeG / 1000) * ILLUSTRATIVE.refrigerantLeakPerYear * years * ILLUSTRATIVE.hfc134aGwp;
  inputs.push({
    code: "refrigerant",
    label: "AC refrigerant leakage (R-134a)",
    stage: "use",
    value: refrigerant,
    unit: "kg CO2e",
    source: ev ? SOURCES.tata_manual : null,
    quality: ev
      ? { ...paramQuality("battery_kwh"), estimation_basis: "estimated" }
      : assumed.has("refrigerant_charge")
        ? qualityUser
        : qualityTeam,
  });

  const maintenance = ILLUSTRATIVE.maintenancePerKm[pt] * L;
  const eol = ILLUSTRATIVE.eolBurden[pt];
  const replacementKg = ev && scenario.battery_replacement ? battery : 0;
  for (const [code, label, stage, value] of [
    ["assembly", "Assembly energy", "assembly", ILLUSTRATIVE.assembly],
    ["distribution", "Plant-to-dealer logistics", "distribution", ILLUSTRATIVE.distribution],
    ["maintenance", "Maintenance (tyres, fluids, parts)", "maintenance", maintenance],
    ["eol", "End-of-life burdens", "end_of_life", eol],
  ] as const)
    inputs.push({ code, label, stage, value, unit: "kg CO2e", source: null, quality: qualityTeam });
  if (replacementKg)
    inputs.push({
      code: "battery_replacement",
      label: "Battery replacement (one, mid-life)",
      stage: "components",
      value: replacementKg,
      unit: "kg CO2e",
      source: SOURCES.kim_2016,
      quality: paramQuality("battery_ef"),
    });

  const stages: Record<Stage, number> = {
    materials,
    components: components + replacementKg,
    assembly: ILLUSTRATIVE.assembly,
    distribution: ILLUSTRATIVE.distribution,
    use: energyUse + refrigerant,
    maintenance,
    end_of_life: eol,
  };
  const fixed = materials + components + ILLUSTRATIVE.assembly + ILLUSTRATIVE.distribution + eol;
  const perKm = (energyUse + refrigerant + maintenance) / L;
  return { stages, credit: ILLUSTRATIVE.eolCredit[pt], fixed, perKm, replacementKg, inputs };
}

function qualityShares(inputs: InputUse[], scenario: Scenario): QualityShares {
  const fields = [
    "source_type",
    "verification",
    "origin",
    "transformation",
    "estimation_basis",
    "publication_status",
  ] as const;
  const by_field = Object.fromEntries(fields.map((f) => [f, {} as Record<string, number>])) as QualityShares["by_field"];
  let proxy = 0;
  let adapted = 0;
  let estimated = 0;
  let user = 0;
  const assumed = new Set(scenario.user_assumptions);
  for (const i of inputs) {
    for (const f of fields) by_field[f][i.quality[f]] = (by_field[f][i.quality[f]] ?? 0) + i.share_of_total;
    const labels = labelsFor(i.quality);
    if (labels.includes("PROXY")) proxy += i.share_of_total;
    if (labels.includes("ADAPTED")) adapted += i.share_of_total;
    if (labels.includes("ESTIMATED")) estimated += i.share_of_total;
    if (i.quality === qualityUser || assumed.has(i.code)) user += i.share_of_total;
  }
  return { by_field, proxy, adapted, estimated, user_assumption: user };
}

export async function computeResult(runId: string, variant: Variant, scenario: Scenario): Promise<RunResult> {
  const b = breakdown(variant, scenario);
  const total = STAGES.reduce((s, st) => s + b.stages[st], 0);
  const inputs: InputUse[] = b.inputs.map((i) => ({ ...i, share_of_total: i.value / total }));
  const snapshot = {
    dataset_version: DATASET_VERSION,
    variant_id: variant.id,
    scenario,
    parameters: resolveParams(scenario),
    characterisation: "IPCC-AR6-GWP100",
    versions: { "mobius-web": "0.1.0", model: "illustrative-0.1" },
  };
  return {
    run_id: runId,
    variant_id: variant.id,
    snapshot_hash: await sha256Hex(canonicalJson(snapshot)),
    dataset_version: DATASET_VERSION,
    engine: "illustrative-model",
    mode: "illustrative",
    illustrative: true,
    functional_unit: variant.functional_unit,
    lifetime_km: scenario.lifetime_km,
    total_kg_co2e: total,
    stages: STAGES.map((stage) => ({ stage, kg_co2e: b.stages[stage] })),
    eol_credit_kg_co2e: b.credit,
    fixed_kg_co2e: b.fixed,
    per_km_kg_co2e: b.perKm,
    quality_shares: qualityShares(inputs, scenario),
    inputs,
    scenario,
    versions: snapshot.versions,
  };
}

/** Cumulative emissions at distance d (battery replacement steps in at mid-life). */
function cumulativeCurve(variant: Variant, scenario: Scenario, samples = 40): [number, number][] {
  const b = breakdown(variant, scenario);
  const L = scenario.lifetime_km;
  const fixedNoReplacement = b.fixed;
  const ev = variant.powertrain_code === "BEV";
  // Year-by-year use with the grid trajectory, so the curve bends when the grid declines.
  const p = resolveParams(scenario);
  const perYearKm = L / scenario.years;
  const grid = gridSeries(scenario, p.grid_ef ?? 0);
  const maintPerKm = ILLUSTRATIVE.maintenancePerKm[variant.powertrain_code];
  const points: [number, number][] = [];
  for (let i = 0; i <= samples; i++) {
    const d = (L * i) / samples;
    let use: number;
    if (ev) {
      let rem = d;
      use = 0;
      for (let y = 0; y < scenario.years && rem > 0; y++) {
        const km = Math.min(perYearKm, rem);
        use += (km / p.eta_batt / p.eta_chg / (1 - p.lambda_td)) * grid[y];
        rem -= km;
      }
    } else {
      use = (b.stages.use / L) * d;
    }
    const refrigerant = ev ? ((ILLUSTRATIVE.evRefrigerantG / 1000) * ILLUSTRATIVE.refrigerantLeakPerYear * ILLUSTRATIVE.hfc134aGwp * d) / perYearKm : 0;
    const replacement = b.replacementKg && d >= L / 2 ? b.replacementKg : 0;
    points.push([d, fixedNoReplacement + use + refrigerant + maintPerKm * d + replacement]);
  }
  return points;
}

export function compare(
  a: { result: RunResult; variant: Variant },
  b: { result: RunResult; variant: Variant },
): Comparison {
  const [ev, ice] = a.variant.powertrain_code === "BEV" ? [a, b] : [b, a];
  const reasons: string[] = [];
  if (ev.result.functional_unit !== ice.result.functional_unit) reasons.push("Different functional units (V13).");
  if (ev.result.lifetime_km !== ice.result.lifetime_km) reasons.push("Different lifetime distances.");
  if (ev.result.scenario.full_chain !== ice.result.scenario.full_chain)
    reasons.push("Full-chain scenario must apply to both vehicles at once.");
  if (ev.result.dataset_version !== ice.result.dataset_version) reasons.push("Different dataset versions.");
  const evCurve = cumulativeCurve(ev.variant, ev.result.scenario);
  const iceCurve = cumulativeCurve(ice.variant, ice.result.scenario);
  const nonlinear = ev.result.scenario.grid_scenario !== "constant" || ev.result.scenario.battery_replacement === 1;
  let be = breakeven(
    ev.result.fixed_kg_co2e,
    ev.result.per_km_kg_co2e,
    ice.result.fixed_kg_co2e,
    ice.result.per_km_kg_co2e,
    ev.result.lifetime_km,
  );
  if (nonlinear) be = numericalBreakeven(evCurve, iceCurve);
  return {
    run_ids: [ev.result.run_id, ice.result.run_id],
    comparable: reasons.length === 0,
    reasons,
    difference_kg_co2e: ev.result.total_kg_co2e - ice.result.total_kg_co2e,
    breakeven: be,
    cumulative: [
      { variant_id: ev.variant.id, points: evCurve },
      { variant_id: ice.variant.id, points: iceCurve },
    ],
    illustrative: true,
  };
}

/** One-at-a-time sensitivity of the EV − ICE difference over each parameter's sourced range. */
export function tornado(ev: Variant, ice: Variant, scenario: Scenario): Tornado {
  const total = (v: Variant, extra: Record<string, number>) => {
    const s = { ...scenario, lifetime_km: extra.lifetime_km ?? scenario.lifetime_km };
    const b = breakdown(v, s, extra);
    return STAGES.reduce((sum, st) => sum + b.stages[st], 0);
  };
  const diff = (extra: Record<string, number>) => total(ev, extra) - total(ice, extra);
  const baseline = diff({});
  const ranged = PARAMETERS.filter((p): p is ParameterDef & { low: number; high: number } => p.low !== null && p.high !== null && p.low !== p.high);
  const bars = ranged.map((p) => ({
    code: p.code,
    label: p.label,
    unit: p.unit,
    low_value: p.low,
    high_value: p.high,
    low_difference: diff({ [p.code]: p.low }) - baseline,
    high_difference: diff({ [p.code]: p.high }) - baseline,
  }));
  bars.sort((x, y) => Math.abs(y.high_difference - y.low_difference) - Math.abs(x.high_difference - x.low_difference));
  return { baseline_difference: baseline, bars, illustrative: true };
}
