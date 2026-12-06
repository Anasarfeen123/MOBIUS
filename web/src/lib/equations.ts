// TypeScript twins of api/app/calc (methodology equations (2)–(4)). Used only by the
// ILLUSTRATIVE data source and for in-browser "assumption lens" previews; production
// numbers always come from the engine.
import type { BreakevenOutcome } from "../api/types";

export function tailpipeFactor(efKgPerGj: number, ncvMjPerKg: number, densityKgPerL: number, petrolShare = 1) {
  if (petrolShare < 0 || petrolShare > 1) throw new Error("petrol share must be within [0, 1]");
  return (efKgPerGj * ncvMjPerKg * densityKgPerL * petrolShare) / 1000;
}

export function evUsePhase(
  distanceByYear: number[],
  gridByYear: number[],
  etaBatt: number,
  etaChg: number,
  lambdaTd: number,
  kRw = 1,
): number {
  if (distanceByYear.length !== gridByYear.length) throw new Error("series length mismatch");
  if (!(etaChg > 0 && etaChg <= 1 && lambdaTd >= 0 && lambdaTd < 1 && etaBatt > 0 && kRw > 0))
    throw new Error("efficiency or loss parameter out of range");
  return distanceByYear.reduce((sum, l, i) => sum + (l / (etaBatt * kRw) / etaChg / (1 - lambdaTd)) * gridByYear[i], 0);
}

export function iceUsePhase(lifetimeKm: number, feTest: number, efTailpipe: number, efWtt = 0, kRw = 1): number {
  if (feTest <= 0 || kRw <= 0) throw new Error("fuel economy and k_rw must be positive");
  return (lifetimeKm / (feTest * kRw)) * (efTailpipe + efWtt);
}

export function breakeven(
  fEv: number,
  vEv: number,
  fIce: number,
  vIce: number,
  lifetimeKm?: number,
): { outcome: BreakevenOutcome; d_star_km: number | null; within_lifetime: boolean | null } {
  const dv = vIce - vEv;
  const df = fEv - fIce;
  if (dv === 0) return { outcome: "no_crossover", d_star_km: null, within_lifetime: null };
  if (dv > 0 && df <= 0) return { outcome: "ev_lower_from_first_km", d_star_km: 0, within_lifetime: true };
  if (dv < 0 && df >= 0) return { outcome: "ev_never_lower", d_star_km: null, within_lifetime: null };
  const d = df / dv;
  return {
    outcome: dv > 0 ? "ev_lower_beyond_d" : "ev_lower_only_up_to_d",
    d_star_km: d,
    within_lifetime: lifetimeKm === undefined ? null : d <= lifetimeKm,
  };
}

/**
 * First crossing of two cumulative curves sampled at the same distances (numerical d*), in either
 * direction. `evBecomesLower` is true when the EV starts above the petrol curve and drops below it,
 * false when it starts below and rises above it (methodology §3.2.3, read numerically).
 */
export function numericalCrossover(
  ev: [number, number][],
  ice: [number, number][],
): { d: number; evBecomesLower: boolean } | null {
  for (let i = 1; i < ev.length; i++) {
    const a0 = ev[i - 1][1] - ice[i - 1][1];
    const a1 = ev[i][1] - ice[i][1];
    if ((a0 > 0 && a1 <= 0) || (a0 < 0 && a1 >= 0)) {
      const t = a0 / (a0 - a1);
      return { d: ev[i - 1][0] + t * (ev[i][0] - ev[i - 1][0]), evBecomesLower: a0 > 0 };
    }
  }
  return null;
}

/** Outcome of a numerical crossover search, using the same outcome names as equation (4). */
export function numericalBreakeven(
  ev: [number, number][],
  ice: [number, number][],
): { outcome: BreakevenOutcome; d_star_km: number | null; within_lifetime: boolean | null } {
  const x = numericalCrossover(ev, ice);
  if (x) return { outcome: x.evBecomesLower ? "ev_lower_beyond_d" : "ev_lower_only_up_to_d", d_star_km: x.d, within_lifetime: true };
  // No crossing within the sampled lifetime: whichever starts lower stays lower.
  const start = ev[0][1] - ice[0][1];
  const end = ev.at(-1)![1] - ice.at(-1)![1];
  if (start <= 0 && end < 0) return { outcome: "ev_lower_from_first_km", d_star_km: 0, within_lifetime: true };
  if (start === 0 && end === 0) return { outcome: "no_crossover", d_star_km: null, within_lifetime: null };
  // EV higher throughout the lifetime. A crossover may lie beyond it, so this is not "never".
  return { outcome: "ev_lower_beyond_d", d_star_km: null, within_lifetime: false };
}
