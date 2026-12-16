import type { Tornado as TornadoData } from "../../api/types";
import { Bone, SkeletonRegion } from "../Skeleton";
import { compact, mass, num, signed } from "../../lib/format";
import { InfoTip } from "../Tip";
import { ChartFrame, hbar, linear, niceTicks, useTooltip } from "./common";

/**
 * One-at-a-time sensitivity of the EV − petrol difference. Each bar spans the change in the
 * difference when the parameter moves from its low to its high sourced bound.
 */
export function Tornado({ data, pairLabel = "First run − second run" }: { data: TornadoData; pairLabel?: string }) {
  const tt = useTooltip();
  const W = tt.width;
  const narrow = W < 480;
  const left = Math.min(220, Math.round(W * (narrow ? 0.42 : 0.36)));
  const right = narrow ? 12 : 44;
  const barH = 14;
  const rowH = 30;
  const top = 26;
  const axisH = 44;
  const H = top + data.bars.length * rowH + axisH;
  const vals = data.bars.flatMap((b) => [b.low_difference, b.high_difference, 0]);
  const ext = Math.max(1, ...vals.map(Math.abs));
  // Symmetric about zero, the baseline: the axis is never truncated and the two directions compare fairly.
  const ticks = niceTicks(-ext, ext, narrow ? 4 : 6);
  const x = linear(ticks[0], ticks.at(-1)!, left, W - right);
  const zero = x(0);
  // Colour means stage or vehicle elsewhere, so here the bound is ink: the parameter at its low bound
  // is light ink, at its high bound full ink. Position (left or right of zero) carries the direction.
  const LOW = "var(--tor-low)";
  const HIGH = "var(--tor-high)";
  // Direct values on the three widest bars only; every value is in the tooltip and the table.
  const labelled = new Set(data.bars.slice(0, 3).map((b) => b.code));

  const table = (
    <div className="table-wrap">
      <table className="table">
        <caption className="sr-only">
          Change in the {pairLabel} lifecycle difference from the baseline {signed(data.baseline_difference)}, when one parameter moves to its
          low or high sourced bound
        </caption>
        <thead>
          <tr>
            <th scope="col">Parameter</th>
            <th scope="col" className="r">Low bound</th>
            <th scope="col" className="r">Change at low (kg CO2e)</th>
            <th scope="col" className="r">High bound</th>
            <th scope="col" className="r">Change at high (kg CO2e)</th>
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
            Each bar is the change in the {pairLabel} lifecycle difference when one parameter moves across its sourced range, all others held at
            base. Zero is the baseline. Light ink is the parameter at its low bound, dark ink at its high bound. The longest bars matter most.
          </InfoTip>
        </>
      }
      illustrative={data.illustrative}
      researchScenario={Boolean(data.research_scenario || data.scenario_classification === "internal_research_scenario")}
      partialInventory={data.inventory_completeness?.status === "PARTIAL"}
      table={table}
      className="tornado"
    >
      {!!data.excluded?.length && <details><summary>Excluded parameters ({data.excluded.length})</summary>
        <ul>{data.excluded.map((item) => <li key={item.code}><strong>{item.code}</strong> · {item.reason}</li>)}</ul>
      </details>}
      {data.bars.length === 0 ? (
        <p className="muted">No parameter has a sourced range yet, so nothing is sampled.</p>
      ) : (
        <>
          <ul className="tornado-key" aria-label="Key">
            <li>
              <i style={{ background: LOW }} aria-hidden="true" />
              Parameter at its low bound
            </li>
            <li>
              <i style={{ background: HIGH }} aria-hidden="true" />
              At its high bound
            </li>
          </ul>
          <div ref={tt.ref} className="chart-svg">
            <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Tornado sensitivity chart">
              <text x={zero - 8} y={12} textAnchor="end" className="tick tornado-dir">
                ← {narrow ? "Lower" : "Signed difference decreases"}
              </text>
              <text x={zero + 8} y={12} textAnchor="start" className="tick tornado-dir">
                {narrow ? "Higher" : "Signed difference increases"} →
              </text>
              {ticks.map((t) => (
                <g key={t} className="tick">
                  <line x1={x(t)} x2={x(t)} y1={top - 4} y2={H - axisH + 4} stroke={t === 0 ? "var(--axis)" : "var(--grid)"} />
                  <text x={x(t)} y={H - axisH + 18} textAnchor="middle">
                    {t > 0 ? "+" : t < 0 ? "−" : ""}
                    {compact(Math.abs(t))}
                  </text>
                </g>
              ))}
              <text x={zero} y={H - 6} textAnchor="middle" className="tick tornado-axis-title">
                Change from baseline, kg CO2e
              </text>
              {data.bars.map((b, i) => {
                const y = top + i * rowH + (rowH - barH) / 2;
                const lo = Math.min(b.low_difference, b.high_difference);
                const hi = Math.max(b.low_difference, b.high_difference);
                const rows: [string, string][] = [
                  [`Low bound ${num(b.low_value)} ${b.unit}`, signed(b.low_difference)],
                  [`High bound ${num(b.high_value)} ${b.unit}`, signed(b.high_difference)],
                  ["Span", mass(hi - lo)],
                ];
                // Both ends drawn from zero. When both fall on one side, the longer is drawn first and the
                // shorter on top with a surface ring, so neither hides the other.
                const ends = [
                  { v: b.low_difference, fill: LOW, key: "low" },
                  { v: b.high_difference, fill: HIGH, key: "high" },
                ].sort((p, q) => Math.abs(q.v) - Math.abs(p.v));
                const overlap = Math.sign(b.low_difference) === Math.sign(b.high_difference);
                return (
                  <g key={b.code} className="tornado-row" style={{ ["--i" as string]: i }}>
                    <text x={0} y={y + barH / 2 + 4} className="label-strong">
                      {b.label}
                    </text>
                    {ends.map((e, k) =>
                      e.v === 0 ? null : (
                        <path
                          key={e.key}
                          className="mark tornado-bar"
                          d={hbar(zero, x(e.v), overlap && k === 1 ? y + 3 : y, overlap && k === 1 ? barH - 6 : barH)}
                          fill={e.fill}
                          stroke={overlap && k === 1 ? "var(--panel-solid)" : undefined}
                          strokeWidth={overlap && k === 1 ? 2 : undefined}
                          paintOrder="stroke"
                          style={{ transformOrigin: `${zero}px 0` }}
                        />
                      ),
                    )}
                    {labelled.has(b.code) && !narrow && (
                      <>
                        {Math.round(lo) < 0 && x(lo) - left > 44 && (
                          <text x={x(lo) - 6} y={y + barH / 2 + 4} textAnchor="end" className="tick tornado-value">
                            {signed(lo)}
                          </text>
                        )}
                        {Math.round(hi) > 0 && (
                          <text x={x(hi) + 6} y={y + barH / 2 + 4} textAnchor="start" className="tick tornado-value">
                            {signed(hi)}
                          </text>
                        )}
                      </>
                    )}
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
        </>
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
