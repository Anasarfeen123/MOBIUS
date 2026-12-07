// Database page analysis strip: three small read-outs computed from the parameters on screen.
// Nothing here is a new number: quality-label counts, each sourced range as a share of its base
// value, and how many parameters each publisher supplies. Each item is a control: it filters the
// table, searches it, or opens the record.
import type { ParameterDef } from "../../api/types";
import { num } from "../../lib/format";

export interface QualityItem {
  key: string;
  name: string;
  n: number;
  cls: string;
}

/** Sourced range as a share of the base value; null when there is no usable range. */
export function relativeSpread(p: ParameterDef): number | null {
  if (p.withheld || p.base === null || p.low === null || p.high === null)
    return null;
  if (!(p.high > p.low) || p.base === 0) return null;
  return (p.high - p.low) / Math.abs(p.base);
}

/** Where the base value sits inside its sourced range, 0 to 1. */
function basePosition(p: ParameterDef) {
  if (p.base === null || p.low === null || p.high === null || p.high === p.low)
    return 0.5;
  return Math.min(1, Math.max(0, (p.base - p.low) / (p.high - p.low)));
}

/** A small range bar for the table: the line is the sourced range, the tick is the base value. */
export function RangeGlyph({ p }: { p: ParameterDef }) {
  if (relativeSpread(p) === null) return null;
  return (
    <span className="range-glyph" aria-hidden="true">
      <i style={{ left: `${basePosition(p) * 100}%` }} />
    </span>
  );
}

const publisherOf = (p: ParameterDef) =>
  p.source ? p.source.publisher || p.source.title || null : null;

export function Insights({
  all,
  quality,
  activeQuality,
  onQuality,
  onSearch,
  onOpen,
}: {
  all: ParameterDef[];
  quality: QualityItem[];
  activeQuality: string;
  onQuality: (key: string) => void;
  onSearch: (text: string) => void;
  onOpen: (p: ParameterDef) => void;
}) {
  const qMax = Math.max(1, ...quality.map((q) => q.n));

  const spread = all
    .map((p) => ({ p, r: relativeSpread(p) }))
    .filter((x): x is { p: ParameterDef; r: number } => x.r !== null)
    .sort((a, b) => b.r - a.r);
  const sMax = Math.max(0.0001, ...spread.map((x) => x.r));
  const noRange = all.length - spread.length;

  const pubs = new Map<string, number>();
  for (const p of all) {
    const k = publisherOf(p);
    if (k) pubs.set(k, (pubs.get(k) ?? 0) + 1);
  }
  const sources = [...pubs.entries()].sort(
    (a, b) => b[1] - a[1] || a[0].localeCompare(b[0]),
  );
  const srcMax = Math.max(1, ...sources.map((s) => s[1]));

  return (
    <section className="db-insights" aria-label="Dataset analysis">
      <div className="db-insight" data-kind="quality">
        <header>
          <h3>Quality labels</h3>
          <p>
            How many parameters carry each label. A parameter can carry several.
          </p>
        </header>
        {quality.every((q) => q.n === 0) ? (
          <p className="small ink-3">
            No parameter carries a quality label yet.
          </p>
        ) : (
          <ul>
            {quality.map((q) => (
              <li key={q.key}>
                <button
                  type="button"
                  className="insight-row"
                  aria-pressed={activeQuality === q.key}
                  onClick={() =>
                    onQuality(activeQuality === q.key ? "ALL" : q.key)
                  }
                >
                  <span className="insight-name">{q.name}</span>
                  <span className="insight-bar">
                    <i
                      className={q.cls}
                      style={{ width: `${(q.n / qMax) * 100}%` }}
                    />
                  </span>
                  <span className="insight-n num">{q.n}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="db-insight" data-kind="spread">
        <header>
          <h3>Widest sourced ranges</h3>
          <p>
            Range width as a share of the base value: the least certain inputs.
            The tick marks where the base sits in its range.
          </p>
        </header>
        {spread.length === 0 ? (
          <p className="small ink-3">No parameter has a sourced range yet.</p>
        ) : (
          <ul>
            {spread.slice(0, 6).map(({ p, r }) => (
              <li key={p.code}>
                <button
                  type="button"
                  className="insight-row"
                  onClick={() => onOpen(p)}
                  title={`${p.label}: ${num(p.low!)}–${num(p.high!)} ${p.unit}, base ${num(p.base!)}`}
                >
                  <span className="insight-name">{p.label}</span>
                  <span className="insight-bar">
                    <i style={{ width: `${(r / sMax) * 100}%` }}>
                      <b style={{ left: `${basePosition(p) * 100}%` }} />
                    </i>
                  </span>
                  <span className="insight-n num">{Math.round(r * 100)}%</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="insight-foot small ink-3">
          {spread.length} with a range
          {noRange > 0 ? ` · ${noRange} single value or withheld` : ""}
        </p>
      </div>

      <div className="db-insight" data-kind="sources">
        <header>
          <h3>Who supplies the data</h3>
          <p>Parameters per publisher. Pick one to list its parameters.</p>
        </header>
        <ul>
          {sources.slice(0, 6).map(([name, n]) => (
            <li key={name}>
              <button
                type="button"
                className="insight-row"
                onClick={() => onSearch(name)}
                title={name}
              >
                <span className="insight-name">{name}</span>
                <span className="insight-bar">
                  <i style={{ width: `${(n / srcMax) * 100}%` }} />
                </span>
                <span className="insight-n num">{n}</span>
              </button>
            </li>
          ))}
        </ul>
        <p className="insight-foot small ink-3">
          {sources.length} publisher{sources.length === 1 ? "" : "s"}
          {(() => {
            const held = all.filter((p) => p.source && !publisherOf(p)).length;
            return held > 0
              ? ` · ${held} on licence hold, publisher not shown`
              : "";
          })()}{" "}
          · {all.filter((p) => !p.source).length} without a source
        </p>
      </div>
    </section>
  );
}
