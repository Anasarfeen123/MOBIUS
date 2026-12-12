import type { Tornado as TornadoData } from "../../api/types";
import { Bone, SkeletonRegion } from "../Skeleton";
import { compact, mass, num, signed } from "../../lib/format";
import { InfoTip } from "../Tip";
import { ChartFrame, hbar, linear, niceTicks, useTooltip } from "./common";

/**
 * One-at-a-time sensitivity of the EV − petrol difference. Each bar spans the change in the
 * difference when the parameter moves from its low to its high sourced bound.
 */
export function Tornado({ data, synthetic = false }: { data: TornadoData; synthetic?: boolean }) {
  const tt = useTooltip();
  const W = tt.width;
  const left = Math.min(220, Math.round(W * 0.38));
  const right = 24;
  const barH = 14;
  const rowH = 30;
  const top = 18;
  const axisH = 26;
  const H = top + data.bars.length * rowH + axisH;
  const vals = data.bars.flatMap((b) => [b.low_difference, b.high_difference, 0]);
  const ext = Math.max(1, ...vals.map(Math.abs));
  const ticks = niceTicks(-ext, ext, W < 480 ? 4 : 6);
  const x = linear(ticks[0], ticks.at(-1)!, left, W - right);
  // Left of zero the Lower EV − petrol Δ (the EV series hue); right of zero it shrinks (the petrol hue).
  const grows = "var(--series-ev)";
  const shrinks = "var(--series-ice)";

  const table = (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Parameter</th>
            <th scope="col" className="r">Low bound</th>
            <th scope="col" className="r">Δ at low (kg CO2e)</th>
            <th scope="col" className="r">High bound</th>
            <th scope="col" className="r">Δ at high (kg CO2e)</th>
          </tr>
        </thead>
        <tbody>
          {data.bars.map((b) => (
            <tr key={b.code}>
              <th scope="row">{b.label}</th>
              <td className="r">
                {num(b.low_value)} {b.unit}
              </td>
              <td className="r">{Math.round(b.low_difference).toLocaleString("en-GB")}</td>
              <td className="r">
                {num(b.high_value)} {b.unit}
              </td>
              <td className="r">{Math.round(b.high_difference).toLocaleString("en-GB")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  return (
    <ChartFrame
      title="What moves the result"
      subtitle={
        <>
          Baseline gap {signed(data.baseline_difference)}
          <InfoTip label="How to read the sensitivity chart" title="What moves the result">
            Each bar is the change in the EV − petrol lifecycle difference when one parameter moves across its sourced range, all others held at
            base. The longest bars matter most.
          </InfoTip>
        </>
      }
      illustrative={data.illustrative}
      synthetic={synthetic}
      researchScenario={Boolean(data.research_scenario || data.scenario_classification === "internal_research_scenario")}
      partialInventory={data.inventory_completeness?.status === "PARTIAL"}
      table={table}
    >
      {!!data.excluded?.length && <details><summary>Excluded parameters ({data.excluded.length})</summary>
        <ul>{data.excluded.map((item) => <li key={item.code}><strong>{item.code}</strong> · {item.reason}</li>)}</ul>
      </details>}
      {data.bars.length === 0 ? (
        <p className="muted">No parameter has a sourced range yet, so nothing is sampled.</p>
      ) : (
        <div ref={tt.ref} className="chart-svg">
          <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Tornado sensitivity chart">
            {W >= 560 ? (
              <text x={x(0)} y={10} textAnchor="middle" className="tick">
                <tspan style={{ fill: grows }}>← Lower EV − petrol Δ</tspan>
                <tspan style={{ fill: "var(--ink-3)" }}> · </tspan>
                <tspan style={{ fill: shrinks }}>Higher EV − petrol Δ →</tspan>
              </text>
            ) : (
              <>
                <text x={x(0) - 6} y={10} textAnchor="end" className="tick">
                  <tspan style={{ fill: grows }}>← Lower Δ</tspan>
                </text>
                <text x={x(0) + 6} y={10} textAnchor="start" className="tick">
                  <tspan style={{ fill: shrinks }}>Higher Δ →</tspan>
                </text>
              </>
            )}
            {ticks.map((t) => (
              <g key={t} className="tick">
                <line x1={x(t)} x2={x(t)} y1={top} y2={H - axisH} stroke={t === 0 ? "var(--axis)" : "var(--grid)"} />
                <text x={x(t)} y={H - 8} textAnchor="middle">
                  {t > 0 ? "+" : ""}
                  {compact(t)}
                </text>
              </g>
            ))}
            {data.bars.map((b, i) => {
              const y = top + i * rowH + (rowH - barH) / 2;
              const lo = Math.min(b.low_difference, b.high_difference);
              const hi = Math.max(b.low_difference, b.high_difference);
              const rows: [string, string][] = [
                [`At ${num(b.low_value)} ${b.unit}`, signed(b.low_difference)],
                [`At ${num(b.high_value)} ${b.unit}`, signed(b.high_difference)],
                ["Span", mass(hi - lo)],
              ];
              return (
                <g key={b.code}>
                  <text x={0} y={y + barH / 2 + 4} className="label-strong">
                    {b.label}
                  </text>
                  {lo < 0 && <path className="mark" d={hbar(x(0), x(lo), y, barH)} fill={grows} />}
                  {hi > 0 && <path className="mark" d={hbar(x(0), x(hi), y, barH)} fill={shrinks} />}
                  <rect
                    className="hit"
                    x={x(lo) - 4}
                    y={y - 6}
                    width={Math.max(x(hi) - x(lo), 8) + 8}
                    height={barH + 12}
                    tabIndex={0}
                    aria-label={`${b.label}: ${rows.map((r) => r.join(" ")).join("; ")}`}
                    onMouseMove={(e) => tt.show(e, b.label, rows)}
                    onMouseLeave={tt.hide}
                    onFocus={(e) => tt.showAt(e.currentTarget, b.label, rows)}
                    onBlur={tt.hide}
                  />
                </g>
              );
            })}
          </svg>
          {tt.node}
        </div>
      )}
    </ChartFrame>
  );
}

/** Stands in for the sensitivity chart while the pair is re-run across every sourced range. */
export function TornadoPending({ rows = 6 }: { rows?: number }) {
  return (
    <section className="glass panel chart-card tornado-pending" aria-label="What moves the result">
      <header className="panel-head">
        <div>
          <h2>What moves the result</h2>
          <p className="sub">
            <span className="spinner" aria-hidden="true" /> Calculating: each sourced parameter is re-run at its low and high value. This can take up to a minute.
          </p>
        </div>
      </header>
      <SkeletonRegion label="Calculating sensitivity">
        <div className="tornado-pending-rows">
          {Array.from({ length: rows }, (_, i) => (
            <div key={i} className="tornado-pending-row">
              <Bone w={`${70 - i * 6}%`} h={10} />
              <Bone w={`${78 - i * 11}%`} h={14} r={3} />
            </div>
          ))}
        </div>
      </SkeletonRegion>
    </section>
  );
}
