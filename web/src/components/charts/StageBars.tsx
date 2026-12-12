import { STAGES } from "../../api/types";
import { isSyntheticApiRun } from "../../lib/disclosure";
import { useInspector } from "../../context/InspectorContext";
import { compact, mass, signed } from "../../lib/format";
import { STAGE_LABEL } from "../../lib/labels";
import { ChartFrame, hbar, linear, signedDomain, useTooltip } from "./common";
import { useStageLens } from "../../context/StageLens";
import type { RunResult } from "../../api/types";

export interface SeriesRun {
  run: RunResult;
  name: string;
}

/** Petrol vs EV per stage, grouped. Credits row sits below zero. Colour = vehicle identity. */
export function StageBars({ series, colors, title = "Stage by stage" }: { series: SeriesRun[]; colors: string[]; title?: string }) {
  const { inspect } = useInspector();
  const { stage: lens, setStage } = useStageLens();
  const tt = useTooltip();
  const rows = [...STAGES, "credits"] as const;
  const W = tt.width;
  const left = Math.min(156, Math.round(W * 0.45));
  const right = 24;
  const barH = 10;
  const inner = 2;
  const bandH = series.length * barH + (series.length - 1) * inner + 14;
  const top = 4;
  const axisH = 24;
  const H = top + rows.length * bandH + axisH;
  const vals = series.flatMap((s) => [...s.run.stages.map((x) => x.kg_co2e), s.run.eol_credit_kg_co2e]);
  const dom = signedDomain(Math.min(0, ...vals), Math.max(...vals));
  const x = linear(dom.d0, dom.d1, left, W - right);
  const shownTicks = dom.ticks;

  return (
    <ChartFrame
      title={title}
      subtitle="kg CO2e per vehicle. Credits are reported separately and never netted."
      legend={series.map((s, i) => ({ label: s.name, color: colors[i] }))}
      illustrative={series.some((s) => s.run.illustrative)}
      synthetic={series.some(({ run }) => isSyntheticApiRun(run))}
      researchScenario={series.some(
        (s) => Boolean(s.run.research_scenario || s.run.scenario_classification === "internal_research_scenario"),
      )}
      partialInventory={series.some(
        (s) => s.run.inventory_completeness?.status === "PARTIAL" || s.run.limitation_codes?.includes("MODEL_CUTOFFS"),
      )}
      table={<StageTable series={series} />}
      lens={lens}
    >
      <div ref={tt.ref} className="chart-svg">
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Emissions per lifecycle stage for each vehicle">
          {shownTicks.map((t) => (
            <g key={t} className="tick">
              <line x1={x(t)} x2={x(t)} y1={top} y2={H - axisH} stroke={t === 0 ? "var(--axis)" : "var(--grid)"} />
              <text x={x(t)} y={H - 6} textAnchor="middle">
                {compact(t)}
              </text>
            </g>
          ))}
          {rows.map((row, ri) => {
            const y0 = top + ri * bandH + 7;
            const label = row === "credits" ? "EoL credits (separate)" : STAGE_LABEL[row];
            const diff =
              series.length === 2 && !series.some(({ run }) => run.hybrid_detail?.missing_stages?.includes(row))
                ? (row === "credits"
                    ? series[1].run.eol_credit_kg_co2e - series[0].run.eol_credit_kg_co2e
                    : series[1].run.stages.find((s) => s.stage === row)!.kg_co2e -
                      series[0].run.stages.find((s) => s.stage === row)!.kg_co2e)
                : null;
            return (
              <g key={row}>
                <text x={0} y={y0 + (series.length * (barH + inner)) / 2 + 3} className={row === "credits" ? "" : "label-strong"}>
                  {label}
                </text>
                {series.map((s, si) => {
                  if (s.run.hybrid_detail?.missing_stages?.includes(row)) return null;
                  const st = row === "credits" ? null : s.run.stages.find((x) => x.stage === row)!;
                  const v = st ? st.kg_co2e : s.run.eol_credit_kg_co2e;
                  const y = y0 + si * (barH + inner);
                  const rowsT: [string, string][] = series.map((o) => [
                    o.name,
                    o.run.hybrid_detail?.missing_stages?.includes(row) ? "Missing" : mass(row === "credits" ? o.run.eol_credit_kg_co2e : o.run.stages.find((x) => x.stage === row)!.kg_co2e),
                  ]);
                  if (diff !== null) rowsT.push(["Difference", signed(diff)]);
                  return (
                    <g key={s.run.run_id}>
                      <path
                        className="mark"
                        data-stage={row}
                        data-on={lens === row}
                        d={hbar(x(0), x(v), y, barH)}
                        fill={colors[si]}
                        opacity={row === "credits" ? 0.6 : 1}
                      />
                      <rect
                        className="hit"
                        x={Math.min(x(0), x(v)) - 2}
                        y={y - 1}
                        width={Math.max(Math.abs(x(v) - x(0)), 8) + 4}
                        height={barH + 2}
                        tabIndex={0}
                        aria-label={`${label}, ${s.name}: ${mass(v)}`}
                        onMouseMove={(e) => {
                          tt.show(e, label, rowsT);
                          if (row !== "credits") setStage(row);
                        }}
                        onMouseLeave={() => {
                          tt.hide();
                          setStage(null);
                        }}
                        onFocus={(e) => {
                          tt.showAt(e.currentTarget, label, rowsT);
                          if (row !== "credits") setStage(row);
                        }}
                        onBlur={() => {
                          tt.hide();
                          setStage(null);
                        }}
                        onClick={() => st && inspect({ kind: "stage", stage: st, run: s.run, variantName: s.name })}
                        onKeyDown={(event) => {
                          if (st && (event.key === "Enter" || event.key === " ")) {
                            event.preventDefault();
                            inspect({ kind: "stage", stage: st, run: s.run, variantName: s.name });
                          }
                        }}
                      />
                    </g>
                  );
                })}
              </g>
            );
          })}
        </svg>
        {tt.node}
      </div>
    </ChartFrame>
  );
}

export function StageTable({ series, perKm = false }: { series: SeriesRun[]; perKm?: boolean }) {
  const { stage: lens } = useStageLens();
  // Per km divides each stage by the vehicle's own lifetime distance; lifetime shows kg as stored.
  const f = (s: SeriesRun, kg: number) => (perKm ? (kg / s.run.lifetime_km) * 1000 : kg);
  const fmt = (v: number) => (perKm ? v.toLocaleString("en-GB", { maximumFractionDigits: 1, minimumFractionDigits: 1 }) : Math.round(v).toLocaleString("en-GB"));
  const unit = perKm ? "g CO2e/km" : "kg CO2e";
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Stage</th>
            {series.map((s) => (
              <th key={s.run.run_id} scope="col" className="r">
                {s.name} ({unit})
              </th>
            ))}
            {series.length === 2 && (
              <th scope="col" className="r">
                Difference
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {STAGES.map((st) => {
            const vals = series.map((s) => {
              const value = s.run.stages.find((x) => x.stage === st)?.kg_co2e;
              return value == null || s.run.hybrid_detail?.missing_stages?.includes(st) ? null : f(s, value);
            });
            return (
              <tr key={st} className={lens === st ? "lit" : lens ? "dim" : undefined}>
                <th scope="row">{STAGE_LABEL[st]}</th>
                {vals.map((v, i) => (
                  <td key={i} className="r">
                    {v == null ? "Missing" : fmt(v)}
                  </td>
                ))}
                {vals.length === 2 && <td className="r">{vals[1] == null || vals[0] == null ? "Unavailable" : fmt(vals[1] - vals[0])}</td>}
              </tr>
            );
          })}
          <tr>
            <th scope="row">
              <strong>Total</strong>
            </th>
            {series.map((s) => (
              <td key={s.run.run_id} className="r">
                <strong>{fmt(f(s, s.run.total_kg_co2e))}</strong>
              </td>
            ))}
            {series.length === 2 && (
              <td className="r">
                <strong>{fmt(f(series[1], series[1].run.total_kg_co2e) - f(series[0], series[0].run.total_kg_co2e))}</strong>
              </td>
            )}
          </tr>
          <tr>
            <th scope="row" className="muted">
              EoL credits (separate, not in total)
            </th>
            {series.map((s) => (
              <td key={s.run.run_id} className="r muted">
                {fmt(f(s, s.run.eol_credit_kg_co2e))}
              </td>
            ))}
            {series.length === 2 && <td />}
          </tr>
        </tbody>
      </table>
    </div>
  );
}
