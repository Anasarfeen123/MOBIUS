import { useId, useState } from "react";
import { STAGES, type RunResult } from "../../api/types";
import { isSyntheticApiRun } from "../../lib/disclosure";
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

/**
 * The lifecycle ribbon: one continuous seven-stage band per vehicle on a shared scale (the 7-stage
 * stacked bar). EoL credits hang left of a shared zero as a detached hatched tail and are never
 * netted. Hover, focus or the legend set the stage lens, which lights that stage everywhere.
 */
export function LifecycleRibbon({ series, stale = false }: { series: RibbonSeries[]; stale?: boolean }) {
  const { inspect } = useInspector();
  const { stage: lens, setStage } = useStageLens();
  // Lifetime tonnes or grams per km, as in the IEA calculator's breakdown. Comparisons share one
  // lifetime, so the band shapes are the same in both; only the figures change.
  const [perKm, setPerKm] = useState(false);
  const unitGroup = useId();
  const gkm = (kg: number, r: RunResult) => (kg / r.lifetime_km) * 1000;
  const amount = (kg: number, r: RunResult) => (perKm ? `${num(gkm(kg, r), 1)} g/km` : mass(kg));
  // A signed chart keeps removals on their own side of zero and preserves the separate credit row.
  if (series.some(({ run }) => run.stages.some((stage) => stage.kg_co2e < 0) || run.hybrid_detail?.missing_stages?.length)) {
    return <StageBars series={series} colors={series.map((item) => item.color)} title="Lifecycle ribbon · signed stage view" />;
  }
  const stageNumber = (stage: (typeof STAGES)[number]) => String(STAGES.indexOf(stage) + 1).padStart(2, "0");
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

  return (
    <ChartFrame
      title="Lifecycle ribbon"
      subtitle={
        <>
          {perKm ? `g CO2e per km over ${compact(series[0].run.lifetime_km)} km` : `kg CO2e per vehicle over ${compact(series[0].run.lifetime_km)} km`}
          <InfoTip label="How to read the ribbon" title="Lifecycle ribbon">
            Seven stages, cradle to grave. End-of-life credits hang below zero and are never netted from the total.
          </InfoTip>
        </>
      }
      illustrative={illustrative}
      synthetic={series.some(({ run }) => isSyntheticApiRun(run))}
      researchScenario={researchScenario}
      partialInventory={partialInventory}
      table={<StageTable series={series} perKm={perKm} />}
      actions={
        <div className="unit-toggle" role="radiogroup" aria-label="Units">
          <input className="sr-only" type="radio" name={unitGroup} id={`${unitGroup}-lifetime`} checked={!perKm} onChange={() => setPerKm(false)} />
          <label htmlFor={`${unitGroup}-lifetime`}>Lifetime</label>
          <input className="sr-only" type="radio" name={unitGroup} id={`${unitGroup}-per-km`} checked={perKm} onChange={() => setPerKm(true)} />
          <label htmlFor={`${unitGroup}-per-km`}>Per km</label>
        </div>
      }
      className="span-2"
    >
      <div className="ribbon" data-lens={lens ?? undefined} style={{ opacity: stale ? 0.55 : 1 }}>
        {series.map((s) => {
          const smallStages = s.run.stages.filter((stage) => stage.kg_co2e > 0 && stage.kg_co2e / scale < 0.12);
          return (
          <div className="ribbon-row" key={s.run.run_id}>
            {/* No vehicle swatch here: in the ribbon, colour means stage only. */}
            <span className="who">{s.name}</span>
            <div className="ribbon-track" role="group" aria-label={`${s.name} lifecycle stages`}>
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
                    {w >= 12 && <span>{pct(share, 0)}</span>}
                  </button>
                );
              })}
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
            {(smallStages.length > 0 || s.run.eol_credit_kg_co2e < 0) && (
              <ul className="ribbon-notes" aria-label={`${s.name} narrow stages and separate credits`}>
                {smallStages.map((stage) => (
                  <li key={stage.stage} title={`${STAGE_LABEL[stage.stage]} · ${amount(stage.kg_co2e, s.run)}`}>
                    <i aria-hidden="true" style={{ background: stageColor(stage.stage) }} />
                    <span className="sr-only">{STAGE_LABEL[stage.stage]} </span>
                    <span aria-hidden="true">{stageNumber(stage.stage)}</span> {pct(stage.kg_co2e / s.run.total_kg_co2e, 1)}
                  </li>
                ))}
                {s.run.eol_credit_kg_co2e < 0 && <li className="ribbon-credit-note"><i aria-hidden="true" /> Credits {amount(s.run.eol_credit_kg_co2e, s.run)} · separate</li>}
              </ul>
            )}
          </div>
          );
        })}
        <div className="ribbon-legend" role="group" aria-label="Stage lens">
          {STAGES.map((st) => (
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
              <i aria-hidden="true" style={{ ["--c" as string]: stageColor(st) }} />
              <span className="stage-index" aria-hidden="true">{stageNumber(st)}</span>
              {STAGE_LABEL[st]}
            </button>
          ))}
          <span className="ribbon-credit-note"><i aria-hidden="true" /> EoL credits (separate)</span>
        </div>
      </div>
    </ChartFrame>
  );
}
