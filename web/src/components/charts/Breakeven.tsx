import { useState } from "react";
import type { Comparison } from "../../api/types";
import { compact, km, mass, num, tonnes } from "../../lib/format";
import { ChartFrame, linear, niceTicks, useTooltip } from "./common";

/** Outcome sentence; a d* beyond the lifetime is "no crossover within lifetime" (methodology §2.3). */
export function outcomeText(b: Comparison["breakeven"], firstName = "EV"): string {
  if (b.within_lifetime === false) return "No crossover within lifetime";
  return OUTCOME_TEXT[b.outcome].replace(/^EV /, `${firstName} `);
}

export const OUTCOME_TEXT: Record<Comparison["breakeven"]["outcome"], string> = {
  ev_lower_beyond_d: "EV is lower beyond the breakeven distance",
  ev_lower_from_first_km: "EV is lower from the first kilometre",
  ev_lower_only_up_to_d: "EV is lower only up to the breakeven distance",
  ev_never_lower: "EV is never lower within these assumptions",
  no_crossover: "No crossover in the reported curves",
  multiple_crossovers: "Multiple crossovers; neither vehicle remains lower throughout",
  endpoint_equality: "The cumulative totals are equal at the last observed distance",
  unavailable: "Break-even not reported: the evidence does not support a crossover distance",
};

/** Cumulative emissions vs distance for both vehicles; crossover marked when it exists. */
export function Breakeven({
  data,
  names,
  colors,
  lifetimeKm,
  years,
}: {
  data: Comparison;
  names: Record<string, string>;
  colors: Record<string, string>;
  lifetimeKm: number;
  /** Lifetime in years; with it the distance axis also reads in years of driving (as the IEA tool does). */
  years?: number;
}) {
  const tt = useTooltip();
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const W = tt.width;
  const H = 300;
  const narrow = W < 480; // the legend names both lines; end labels only when there is room
  const kmPerYear = years && years > 0 ? lifetimeKm / years : 0;
  const m = { l: 44, r: narrow ? 24 : 96, t: 30, b: kmPerYear ? 46 : 30 };
  /** Whole years without a decimal, otherwise one decimal. */
  const yr = (v: number) => (Math.abs(v - Math.round(v)) < 0.05 ? num(Math.round(v), 0) : num(v, 1));
  const yearLabel = (dist: number) => (kmPerYear ? `year ${yr(dist / kmPerYear)}` : "");
  const all = data.cumulative.flatMap((c) => c.points);
  const xMax = Math.max(1, lifetimeKm, ...all.map((p) => p[0]));
  const yTicks = niceTicks(Math.min(0, ...all.map((p) => p[1])), Math.max(0, ...all.map((p) => p[1])), 5);
  const xTicks = niceTicks(0, xMax, W < 480 ? 3 : 6);
  const x = linear(0, xTicks.at(-1)!, m.l, W - m.r);
  const y = linear(yTicks[0], yTicks.at(-1)!, H - m.b, m.t);
  const d = data.breakeven_definitive === false || data.breakeven.outcome === "unavailable" ? null : data.breakeven.d_star_km;
  const crossY =
    d !== null && d > 0
      ? (() => {
          const pts = data.cumulative[0].points;
          const i = pts.findIndex((p) => p[0] >= d);
          if (i <= 0) return null;
          const [x0, y0] = pts[i - 1];
          const [x1, y1] = pts[i];
          return y0 + ((d - x0) / (x1 - x0)) * (y1 - y0);
        })()
      : null;
  const n = data.cumulative[0].points.length;
  // End labels: name over value, pushed apart when the lines finish close together.
  const endY = (() => {
    const want = data.cumulative.map((c, i) => ({ i, y: y(c.points.at(-1)![1]) - 2 }));
    const order = [...want].sort((a, b) => a.y - b.y);
    for (let k = 1; k < order.length; k++) order[k].y = Math.max(order[k].y, order[k - 1].y + 32);
    const out: number[] = [];
    for (const o of order) out[o.i] = o.y;
    return out;
  })();
  const seriesAt = data.cumulative.map((series) => new Map(series.points));
  const distances = [...new Set(all.map(([distance]) => distance))].sort((a, b) => a - b);
  const crossoverLabel =
    data.breakeven_definitive !== false &&
    data.breakeven.outcome !== "unavailable" &&
    data.breakeven.crossovers_km?.length
      ? ` · ${data.breakeven.crossovers_km.map((distance) => km(distance)).join(", ")}`
      : "";

  const table = (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col" className="r">Distance (km)</th>
            {kmPerYear > 0 && (
              <th scope="col" className="r">
                Years of driving
              </th>
            )}
            {data.cumulative.map((c) => (
              <th key={c.variant_id} scope="col" className="r">
                {names[c.variant_id]} (t CO2e)
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {distances.map((distance) => (
            <tr key={distance}>
              <th scope="row" className="r">{num(distance, 1)}</th>
              {kmPerYear > 0 && <td className="r">{yr(distance / kmPerYear)}</td>}
              {data.cumulative.map((c, i) => {
                const value = seriesAt[i].get(distance);
                return <td key={c.variant_id} className="r">{value == null ? "Unavailable" : tonnes(value)}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const partialInventory = data.inventory_completeness?.status === "PARTIAL";
  return (
    <ChartFrame
      title="Breakeven distance"
      subtitle={
        partialInventory
          ? `${outcomeText(data.breakeven, names[data.cumulative[0].variant_id] ?? "First vehicle")} · Conditional on incomplete inventory (excludes unresolved background inputs)`
          : outcomeText(data.breakeven, names[data.cumulative[0].variant_id] ?? "First vehicle") + crossoverLabel
      }
      legend={data.cumulative.map((c) => ({ label: names[c.variant_id], color: colors[c.variant_id], line: true }))}
      illustrative={data.illustrative}
      researchScenario={Boolean(data.research_scenario || data.scenario_classification === "internal_research_scenario")}
      partialInventory={partialInventory}
      table={table}
    >
      <div
        ref={tt.ref}
        className="chart-svg"
        onMouseLeave={() => {
          setHoverIdx(null);
          tt.hide();
        }}
      >
        <svg
          width={W}
          height={H}
          viewBox={`0 0 ${W} ${H}`}
          role="img"
          aria-label={`Cumulative emissions over distance. ${outcomeText(data.breakeven, names[data.cumulative[0].variant_id] ?? "First vehicle")}${d ? ` at about ${km(Math.round(d / 1000) * 1000)}` : ""}.`}
          onMouseMove={(e) => {
            const svg = e.currentTarget;
            const r = svg.getBoundingClientRect();
            const px = ((e.clientX - r.left) / r.width) * W;
            const dist = ((px - m.l) / (W - m.r - m.l)) * xTicks.at(-1)!;
            const idx = Math.max(0, Math.min(n - 1, Math.round((dist / xMax) * (n - 1))));
            setHoverIdx(idx);
            const at = data.cumulative[0].points[idx][0];
            const rows = data.cumulative.map((c, i): [string, string] => {
              const value = seriesAt[i].get(at);
              return [names[c.variant_id], value == null ? "Unavailable" : mass(value)];
            });
            tt.show(e, `${km(Math.round(at))}${kmPerYear ? ` · ${yearLabel(at)}` : ""}`, rows);
          }}
        >
          {yTicks.map((t) => (
            <g key={t} className="tick">
              <line x1={m.l} x2={W - m.r} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--axis)" : "var(--grid)"} />
              <text x={m.l - 8} y={y(t) + 4} textAnchor="end">
                {tonnes(t)}
              </text>
            </g>
          ))}
          {xTicks.map((t) => (
            <g key={t} className="tick">
              <text x={x(t)} y={H - m.b + 18} textAnchor="middle">
                {compact(t)}
                {t === 0 ? " km" : ""}
              </text>
              {kmPerYear > 0 && (
                <text x={x(t)} y={H - m.b + 34} textAnchor="middle" style={{ fill: "var(--ink-3)" }}>
                  {t === 0 ? "year 0" : yr(t / kmPerYear)}
                </text>
              )}
            </g>
          ))}
          <text x={m.l - 8} y={m.t - 16} textAnchor="end" className="tick">
            <tspan style={{ fill: "var(--ink-3)" }}>t CO2e</tspan>
          </text>
          <line x1={x(lifetimeKm)} x2={x(lifetimeKm)} y1={m.t} y2={H - m.b} stroke="var(--axis)" />
          <text x={x(lifetimeKm) + (narrow ? -4 : 4)} y={m.t + 10} textAnchor={narrow ? "end" : "start"} style={{ fill: "var(--ink-3)" }}>
            lifetime
          </text>
          {data.cumulative.map((c, ci) => {
            const path = c.points.map((p, i) => `${i ? "L" : "M"}${x(p[0])},${y(p[1])}`).join("");
            const last = c.points.at(-1)!;
            return (
              <g key={c.variant_id}>
                <path className="be-line" pathLength={1} d={path} fill="none" stroke={colors[c.variant_id]} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                <circle cx={x(last[0])} cy={y(last[1])} r={4} fill={colors[c.variant_id]} stroke="var(--chart-surface)" strokeWidth={2} />
                {!narrow && (
                  <text x={x(last[0]) + 10} y={endY[ci]} className="label-strong">
                    {names[c.variant_id]}
                    <tspan x={x(last[0]) + 10} dy={14} className="be-end-value">
                      {tonnes(last[1])} t
                    </tspan>
                  </text>
                )}
              </g>
            );
          })}
          {d !== null && d > 0 && d <= xMax && crossY !== null && (
            <g>
              <line x1={x(d)} x2={x(d)} y1={y(crossY)} y2={H - m.b} stroke="var(--ink-3)" />
              <circle cx={x(d)} cy={y(crossY)} r={5} fill="var(--ink)" stroke="var(--chart-surface)" strokeWidth={2} />
              <text x={x(d)} y={y(crossY) - 12} textAnchor="middle" className="label-strong">
                d* ≈ {km(Math.round(d / 1000) * 1000)}
                {kmPerYear > 0 && ` · ${yearLabel(d)}`}
              </text>
            </g>
          )}
          {hoverIdx !== null && (
            <line
              x1={x(data.cumulative[0].points[hoverIdx][0])}
              x2={x(data.cumulative[0].points[hoverIdx][0])}
              y1={m.t}
              y2={H - m.b}
              stroke="var(--edge-strong)"
            />
          )}
        </svg>
        {tt.node}
      </div>
    </ChartFrame>
  );
}
