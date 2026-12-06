import { useEffect, useState } from "react";
import { STAGES, type Stage } from "../../api/types";
import { DEFAULT_SCENARIO } from "../../context/AssessmentContext";
import { EXAMPLES } from "../../data/examples";
import { COVERAGE, PARAMETERS, VARIANTS } from "../../data/fixtures";
import { breakdown, computeResult } from "../../data/model";
import { VEHICLE_PHOTOS } from "../../data/vehiclePhotos";

/** Everything the public pages show comes from the illustrative model and the seed fixtures, never from literals. */
export const scenario = { ...DEFAULT_SCENARIO, ...EXAMPLES[0].scenario };

export const ribbon = VARIANTS.map((v) => {
  const b = breakdown(v, scenario);
  const total = STAGES.reduce((s, st) => s + b.stages[st], 0);
  const name = v.powertrain_code === "BEV" ? "Nexon.ev" : "Nexon petrol";
  return { v, b, total, name };
});
export const petrol = ribbon.find((r) => r.v.powertrain_code === "ICE_PETROL")!;
export const ev = ribbon.find((r) => r.v.powertrain_code === "BEV")!;
export const maxTotal = Math.max(...ribbon.map((r) => r.total));

export const grid = PARAMETERS.find((p) => p.code === "grid_ef")!;
export const evGridUse = ev.b.inputs.find((i) => i.code === "grid_ef")!.value;
export const gaps = Object.values(COVERAGE).flatMap((c) => c.gaps);
/** An input of the pair that still has no source: the home page shows it as the open gap. */
export const openGap = gaps.find((g) => g.code === "k_rw") ?? gaps[0];

export const PAIR = [
  { key: "ICE_PETROL", name: "Nexon petrol", spec: "1.2 L turbo · E20 reference", photo: VEHICLE_PHOTOS.ICE_PETROL, series: "var(--series-ice)" },
  { key: "BEV", name: "Nexon.ev", spec: "45 kWh LFP · 1,585 kg", photo: VEHICLE_PHOTOS.BEV, series: "var(--series-ev)" },
] as const;

export const STAGE_TEXT: Record<Stage, string> = {
  materials: "Steel by route, aluminium with captive-coal smelting, polymers, glass and copper, scaled from a composition template to the confirmed kerb weight.",
  components: "Electronics, tyres and the traction battery. LFP and NMC are modelled separately; foreign per-kWh values are never relabelled as Indian.",
  assembly: "Plant energy for body, paint and final assembly, on the all-India CEA grid factor.",
  distribution: "Plant-to-dealer logistics by road and rail, using Indian freight factors.",
  use: "Year-by-year grid factor, real-world efficiency, charging and T&D losses for the EV; derived fossil tailpipe CO2 for the pinned blend. Published studies diverge most here.",
  maintenance: "Tyres, fluids and parts that scale with distance, counted in the per-km term so breakeven never leaves them out.",
  end_of_life: "Formal and informal Indian scrapping under the ELV Rules 2025. Recycling credits are reported separately, below zero, never netted.",
};

/** The real snapshot hash of the illustrative Nexon.ev run, computed the same way the simulation does. */
export function useEvRunHash() {
  const [run, setRun] = useState<{ id: string; hash: string } | null>(null);
  useEffect(() => {
    let live = true;
    computeResult("ill-0002-bev", ev.v, scenario).then((r) => live && setRun({ id: r.run_id, hash: r.snapshot_hash }));
    return () => {
      live = false;
    };
  }, []);
  return run;
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = title;
  }, [title]);
}
