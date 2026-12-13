import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import { STAGES, type RunResult } from "../../api/types";
import { useInspector } from "../../context/InspectorContext";
import { useStageLens } from "../../context/StageLens";
import { compact, mass, num, pct, tonnes } from "../../lib/format";
import { STAGE_LABEL } from "../../lib/labels";
import { ChartFrame } from "./common";
import { InfoTip } from "../Tip";
import { StageBars, StageTable } from "./StageBars";

export interface RibbonSeries {
  run: RunResult;
  name: string;
  color: string;
}

export const stageColor = (s: string) => `var(--stage-${s})`;

/** A share as a label: never "0%" for a stage that is there; below half a percent it reads "<1%". */
export function shareLabel(share: number): string {
  if (share > 0 && share < 0.005) return "<1%";
  return pct(share, 0);
}

/** Segments narrower than this share put their label outside, below the bar, on a leader line. */
export const INSIDE_SHARE = 0.08;
const CALLOUT_GAP = 34;

/**
 * Places labels under a bar at their segments' centres, pushed apart so none overlap and kept inside
 * the track. Returns null when they cannot all fit; the values stay in the tooltip and the table.
 */
export function placeCallouts(centres: number[], width: number, gap = CALLOUT_GAP): number[] | null {
  if (centres.length === 0) return [];
  if (centres.length * gap > width) return null;
  const half = gap / 2;
  const out = centres.map((c) => Math.min(Math.max(c, half), width - half));
  for (let i = 1; i < out.length; i++) out[i] = Math.max(out[i], out[i - 1] + gap);
  out[out.length - 1] = Math.min(out[out.length - 1], width - half);
  for (let i = out.length - 2; i >= 0; i--) out[i] = Math.min(out[i], out[i + 1] - gap);
  return out[0] < half - 0.5 ? null : out;
}

interface Callout {
  stage: string;
  text: string;
}

/** The outside labels of one ribbon row, measured from the drawn segments. */
function Callouts({ track, items }: { track: RefObject<HTMLDivElement | null>; items: Callout[] }) {
  const [geo, setGeo] = useState<{ width: number; centres: number[] } | null>(null);
  const key = items.map((i) => i.stage).join(",");
  useLayoutEffect(() => {
    const el = track.current;
    if (!el) return;
    const measure = () => {
      const box = el.getBoundingClientRect();
      const centres = key
        .split(",")
        .filter(Boolean)
        .map((st) => {
          const seg = el.querySelector<HTMLElement>(`[data-stage="${st}"]`);
          if (!seg) return NaN;
          const r = seg.getBoundingClientRect();
          return r.left - box.left + r.width / 2;
        });
      setGeo((g) => (g && g.width === box.width && g.centres.join() === centres.join() ? g : { width: box.width, centres }));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [track, key]);
  if (!geo || items.length === 0 || geo.centres.some(Number.isNaN)) return null;
  const at = placeCallouts(geo.centres, geo.width);
  if (!at) return null;
  return (
    <svg className="ribbon-callouts" width={geo.width} height={26} viewBox={`0 0 ${geo.width} 26`} aria-hidden="true">
      {items.map((it, i) => (
        <g key={it.stage} data-stage={it.stage}>
          <path d={`M${geo.centres[i]} 0 V3 L${at[i]} 11`} />
          <text x={at[i]} y={23} textAnchor="middle">
            {it.text}
          </text>
        </g>
      ))}
    </svg>
  );
}

/**
 * The lifecycle ribbon: one continuous seven-stage band per vehicle on a shared scale (the 7-stage
 * stacked bar). EoL credits hang left of a shared zero as a detached hatched tail and are never
 * netted. Hover, focus or the legend set the stage lens, which lights that stage everywhere.
 */
export function LifecycleRibbon({ series, stale = false }: { series: RibbonSeries[]; stale?: boolean }) {
  const { inspect } = useInspector();
  const tracks = useRef<Record<string, { current: HTMLDivElement | null }>>({});
  const trackRef = (id: string) => (tracks.current[id] ??= { current: null });
  const { stage: lens, setStage } = useStageLens();
  // Lifetime tonnes or grams per km, as in the IEA calculator's breakdown. Comparisons share one
  // lifetime, so the band shapes are the same in both; only the figures change.
  const [perKm, setPerKm] = useState(false);
  const gkm = (kg: number, r: RunResult) => (kg / r.lifetime_km) * 1000;
  const amount = (kg: number, r: RunResult) => (perKm ? `${num(gkm(kg, r), 1)} g/km` : mass(kg));
  // A signed chart keeps removals on their own side of zero and preserves the separate credit row.
  if (series.some(({ run }) => run.stages.some((stage) => stage.kg_co2e < 0) || run.hybrid_detail?.missing_stages?.length)) {
    return <StageBars series={series} colors={series.map((item) => item.color)} title="Lifecycle ribbon · signed stage view" />;
  }
  const maxTotal = Math.max(...series.map((s) => s.run.total_kg_co2e));
  const maxCredit = Math.max(0, ...series.map((s) => -s.run.eol_credit_kg_co2e));
  const scale = maxTotal + maxCredit || 1;
  const creditZone = (maxCredit / scale) * 100;
  const illustrative = series.some((s) => s.run.illustrative);
  const researchScenario = series.some(
    (s) => Boolean(s.run.research_scenario || s.run.scenario_classification === "internal_research_scenario"),
  );
  const partialInventory = series.some(
    (s) => s.run.inventory_completeness?.status === "PARTIAL" || s.run.limitation_codes?.includes("MODEL_CUTOFFS"),
  );
  // Absent completeness metadata is unknown, never assumed complete.
  const unknownInventory = !partialInventory && series.some((s) => !s.run.inventory_completeness?.status);

  return (
    <ChartFrame
      title="Lifecycle ribbon"
      subtitle={
        <>
          {perKm ? `g CO2e per km over ${compact(series[0].run.lifetime_km)} km` : `kg CO2e per vehicle over ${compact(series[0].run.lifetime_km)} km`}
          <InfoTip label="How to read the ribbon" title="Lifecycle ribbon">
            {partialInventory
              ? "Seven stages, showing only the contributions in the stored model. Unresolved cut-off flows are left out, so this is not a complete cradle-to-grave total."
              : unknownInventory
                ? "Seven stages. This run does not report its inventory completeness, so whether it covers cradle to grave is unknown."
                : "Seven stages, cradle to grave."}{" "}
            End-of-life credits hang below zero and are never netted from the total.
          </InfoTip>
        </>
      }
      illustrative={illustrative}
      researchScenario={researchScenario}
      partialInventory={partialInventory}
      table={<StageTable series={series} perKm={perKm} />}
      actions={
        <div className="unit-toggle" role="radiogroup" aria-label="Units">
          <button type="button" role="radio" aria-checked={!perKm} onClick={() => setPerKm(false)}>
            Lifetime
          </button>
          <button type="button" role="radio" aria-checked={perKm} onClick={() => setPerKm(true)}>
            Per km
          </button>
        </div>
      }
      className="span-2"
    >
      <div className="ribbon" data-lens={lens ?? undefined} style={{ opacity: stale ? 0.55 : 1 }}>
        {series.map((s) => (
          <div className="ribbon-row" key={s.run.run_id}>
            {/* No vehicle swatch here: in the ribbon, colour means stage only. */}
            <span className="who">
              {s.name}
              {s.run.eol_credit_kg_co2e < 0 && (
                <small className="ribbon-credit-note">
                  <i aria-hidden="true" />
                  credits {amount(s.run.eol_credit_kg_co2e, s.run)}, separate
                </small>
              )}
            </span>
            <div className="ribbon-track" role="group" aria-label={`${s.name} lifecycle stages`} ref={(el) => void (trackRef(s.run.run_id).current = el)}>
              <div className="ribbon-credit" style={{ flex: `0 0 ${creditZone}%` }}>
                {s.run.eol_credit_kg_co2e < 0 && (
                  <span
                    style={{ width: `${(-s.run.eol_credit_kg_co2e / Math.max(maxCredit, 1)) * 100}%` }}
                    title={`End-of-life credits ${amount(s.run.eol_credit_kg_co2e, s.run)}, reported separately`}
                    aria-label={`${s.name}, end-of-life credits ${amount(s.run.eol_credit_kg_co2e, s.run)}, reported separately`}
                    role="img"
                  />
                )}
              </div>
              <span aria-hidden="true" style={{ width: 1, alignSelf: "stretch", background: "var(--axis)" }} />
              {s.run.stages.map((st) => {
                const share = s.run.total_kg_co2e ? st.kg_co2e / s.run.total_kg_co2e : 0;
                const w = (st.kg_co2e / scale) * 100;
                return (
                  <button
                    key={st.stage}
                    type="button"
                    className="ribbon-seg"
                    data-stage={st.stage}
                    data-on={lens === st.stage}
                    style={{ ["--c" as string]: stageColor(st.stage), flex: `0 1 ${w}%` }}
                    aria-label={`${s.name}, ${STAGE_LABEL[st.stage]}: ${amount(st.kg_co2e, s.run)}, ${pct(share)} of total`}
                    title={`${STAGE_LABEL[st.stage]} · ${amount(st.kg_co2e, s.run)} · ${pct(share)}`}
                    onMouseEnter={() => setStage(st.stage)}
                    onMouseMove={() => lens !== st.stage && setStage(st.stage)}
                    onMouseLeave={() => setStage(null)}
                    onFocus={() => setStage(st.stage)}
                    onBlur={() => setStage(null)}
                    onClick={() => inspect({ kind: "stage", stage: st, run: s.run, variantName: s.name })}
                  >
                    {share >= INSIDE_SHARE && <span>{shareLabel(share)}</span>}
                  </button>
                );
              })}
            </div>
            <div className="ribbon-callout-lane">
              <Callouts
                track={trackRef(s.run.run_id)}
                items={s.run.stages
                  .filter((st) => st.kg_co2e > 0 && s.run.total_kg_co2e > 0 && st.kg_co2e / s.run.total_kg_co2e < INSIDE_SHARE)
                  .map((st) => ({ stage: st.stage, text: shareLabel(st.kg_co2e / s.run.total_kg_co2e) }))}
              />
            </div>
            <span className="total">
              {perKm ? (
                <>
                  {num(gkm(s.run.total_kg_co2e, s.run), 0)} <small>g/km</small>
                </>
              ) : (
                <>
                  {tonnes(s.run.total_kg_co2e)} <small>t</small>
                </>
              )}
            </span>
          </div>
        ))}
        <div className="ribbon-legend" role="group" aria-label="Stage lens">
          {STAGES.map((st, i) => (
            <button
              key={st}
              type="button"
              aria-pressed={lens === st}
              onMouseEnter={() => setStage(st)}
              onMouseLeave={() => setStage(null)}
              onFocus={() => setStage(st)}
              onBlur={() => setStage(null)}
              onClick={() => setStage(lens === st ? null : st)}
            >
              <i style={{ ["--c" as string]: stageColor(st) }} />
              <b className="ribbon-legend-n" aria-hidden="true">
                {String(i + 1).padStart(2, "0")}
              </b>
              {STAGE_LABEL[st]}
            </button>
          ))}
          <button type="button" aria-pressed={false} disabled style={{ cursor: "default" }}>
            <i className="ribbon-legend-credit" style={{ ["--c" as string]: "var(--credit)" }} />
            EoL credits (separate, left of zero)
          </button>
        </div>
      </div>
    </ChartFrame>
  );
}
