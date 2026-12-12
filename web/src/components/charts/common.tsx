import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../Icon";

/** Round tick values covering [min, max]. Always includes 0 when the domain spans it. */
export function niceTicks(min: number, max: number, count = 5): number[] {
  if (min === max) return [min];
  const span = max - min;
  const raw = span / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? 10 * mag;
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const out: number[] = [];
  for (let v = start; v <= end + step / 2; v += step) out.push(Math.round(v / step) * step);
  return out;
}

/**
 * Domain for bars that may dip below zero (EoL credits): ticks are nice, but the axis starts just
 * past the most negative value instead of at a whole negative tick step.
 */
export function signedDomain(min: number, max: number, count = 6): { d0: number; d1: number; ticks: number[] } {
  const ticks = niceTicks(Math.min(0, min), max, count);
  const d1 = ticks.at(-1)!;
  const d0 = min < 0 ? Math.max(ticks[0], min * 1.25) : 0;
  return { d0, d1, ticks: ticks.filter((t) => t >= d0) };
}

export function linear(d0: number, d1: number, r0: number, r1: number) {
  const k = d1 === d0 ? 0 : (r1 - r0) / (d1 - d0);
  return (v: number) => r0 + (v - d0) * k;
}

/** Horizontal bar path: square at the baseline, 4px rounded data-end. */
export function hbar(x0: number, x1: number, y: number, h: number, r = 4): string {
  const w = Math.abs(x1 - x0);
  const rr = Math.min(r, w / 2, h / 2);
  if (w < 0.5) return "";
  if (x1 >= x0)
    return `M${x0},${y}H${x1 - rr}Q${x1},${y} ${x1},${y + rr}V${y + h - rr}Q${x1},${y + h} ${x1 - rr},${y + h}H${x0}Z`;
  return `M${x0},${y}H${x1 + rr}Q${x1},${y} ${x1},${y + rr}V${y + h - rr}Q${x1},${y + h} ${x1 + rr},${y + h}H${x0}Z`;
}

export interface TooltipData {
  x: number;
  y: number;
  title: string;
  rows: [string, string][];
}

/**
 * Tooltip state plus the chart's measured width, so every chart draws at its real pixel size
 * (text stays 11px in a half-width panel instead of shrinking with a scaled viewBox).
 */
export function useTooltip(minWidth = 300) {
  const ref = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<TooltipData | null>(null);
  const [width, setWidth] = useState(minWidth);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(minWidth, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [minWidth]);
  const show = useCallback((e: { clientX: number; clientY: number }, title: string, rows: [string, string][]) => {
    const box = ref.current?.getBoundingClientRect();
    if (!box) return;
    setTip({ x: e.clientX - box.left, y: e.clientY - box.top, title, rows });
  }, []);
  /** Keyboard focus shows the same tooltip as hover, anchored to the element. */
  const showAt = useCallback((el: Element, title: string, rows: [string, string][]) => {
    const box = ref.current?.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    if (!box) return;
    setTip({ x: r.left + r.width / 2 - box.left, y: r.top - box.top, title, rows });
  }, []);
  const hide = useCallback(() => setTip(null), []);
  const node = tip ? (
    <div className="tooltip" style={{ left: tip.x, top: tip.y }} role="tooltip">
      <div className="t-title">{tip.title}</div>
      {tip.rows.map(([k, v]) => (
        <div className="t-row" key={k}>
          <span>{k}</span>
          <span>{v}</span>
        </div>
      ))}
    </div>
  ) : null;
  return { ref, show, showAt, hide, node, width };
}

export interface LegendItem {
  label: string;
  color: string;
  line?: boolean;
}

export function Legend({ items }: { items: LegendItem[] }) {
  return (
    <div className="legend" aria-label="Legend">
      {items.map((i) => (
        <span key={i.label}>
          <i className={i.line ? "line" : undefined} style={{ ["--c" as string]: i.color }} />
          {i.label}
        </span>
      ))}
    </div>
  );
}

/**
 * Glass panel for every chart: title, legend, a table-view twin (WCAG-clean equivalent), and an
 * ILLUSTRATIVE tag when the data is not from the engine. `lens` dims marks outside the active stage.
 */
export function ChartFrame({
  title,
  subtitle,
  legend,
  table,
  illustrative,
  synthetic = false,
  researchScenario = false,
  partialInventory = false,
  actions,
  lens,
  className = "",
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  legend?: LegendItem[];
  table: ReactNode;
  illustrative: boolean;
  synthetic?: boolean;
  researchScenario?: boolean;
  partialInventory?: boolean;
  actions?: ReactNode;
  lens?: string | null;
  className?: string;
  children: ReactNode;
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className={`glass panel chart-card ${className}`} aria-label={title}>
      <header className="panel-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p className="sub">{subtitle}</p>}
        </div>
        <div className="row" style={{ gap: 4, marginLeft: "auto" }}>
          {(illustrative || synthetic) && (
            <span className="chart-mode" title={synthetic ? "Synthetic test data, do not quote" : "Illustrative model data, do not quote"}>
              {synthetic ? "Synthetic · do not quote" : "Illustrative"}
            </span>
          )}
          {!illustrative && !synthetic && researchScenario && (
            <span
              className="chart-mode chart-mode-research"
              title="Internal research scenario with restricted disclosure."
            >
              Research scenario
            </span>
          )}
          {partialInventory && (
            <span
              className="chart-mode chart-mode-research"
              title="Partial inventory — lifecycle emissions exclude unresolved background inputs. Results are not suitable for definitive environmental comparisons."
            >
              Partial inventory
            </span>
          )}
          {actions}
          <button type="button" className="btn btn-ghost btn-sm" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
            <Icon name={asTable ? "chart" : "table"} /> {asTable ? "Chart" : "Table"}
          </button>
        </div>
      </header>
      <div className="panel-body">
        {asTable ? (
          table
        ) : (
          <div className="chart" data-lens={lens ?? undefined}>
            {legend && legend.length > 1 && <Legend items={legend} />}
            {children}
          </div>
        )}
      </div>
    </section>
  );
}

/** Measure text width roughly (11px Inter) to decide whether an in-mark label fits. */
export function fits(text: string, width: number, px = 11): boolean {
  return text.length * px * 0.56 + 12 <= width;
}
