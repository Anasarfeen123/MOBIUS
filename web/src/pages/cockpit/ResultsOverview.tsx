import type { RunResult, Stage } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Panel, QualityBadges } from "../../components/ui";
import { useInspector } from "../../context/InspectorContext";
import { useStageLens } from "../../context/StageLens";
import { num, pct, tonnes } from "../../lib/format";
import { GRID_LABEL, STAGE_LABEL } from "../../lib/labels";
import { labelsFor } from "../../lib/quality";
import { InfoTip } from "../../components/Tip";
import { scientificRestriction } from "../results/suitability";
import type { RunBundle } from "../results/useRunBundle";
import "./use-years.css";

/*
  The Overview read of a run, following the abstract's comparison view (Fig. 7b): where the difference
  comes from, what each vehicle carries at purchase versus per km, the inputs that weigh most with
  their sources, and how much of each total rests on proxy or estimated data. Every figure here is
  computed from the stored runs; nothing is typed in.
*/

const STAGES: Stage[] = ["materials", "components", "assembly", "distribution", "use", "maintenance", "end_of_life"];
const stageKg = (r: RunResult, s: Stage) => r.stages.find((x) => x.stage === s)?.kg_co2e ?? 0;
const tSigned = (kg: number) => `${kg > 0 ? "+" : kg < 0 ? "−" : ""}${tonnes(Math.abs(kg))} t`;

/**
 * A per-stage difference at a precision that never hides it: tonnes from 50 kg, whole kilograms below
 * (so a 30 kg gap is "+30 kg", not "+0.0 t"), and "0 kg" only when it is zero to the kilogram.
 */
export function gapValue(kg: number): string {
  const a = Math.abs(kg);
  if (a >= 50) return tSigned(kg);
  const r = Math.round(a);
  if (r === 0) return a === 0 ? "0 kg" : `${kg > 0 ? "+" : "−"}<1 kg`;
  return `${kg > 0 ? "+" : "−"}${r.toLocaleString("en-GB")} kg`;
}

/** Resolve the signed pair in the API's run order, not by powertrain or display order. */
export function pairOf(b: RunBundle) {
  if (!b.comparison?.comparable || b.comparison.run_ids?.length !== 2 || b.comparison.run_ids[0] === b.comparison.run_ids[1]) return null;
  const ev = b.results.find((r) => r.run_id === b.comparison!.run_ids[0]);
  const ice = b.results.find((r) => r.run_id === b.comparison!.run_ids[1]);
  return ev && ice ? { ev, ice } : null;
}

// ------------------------------------------------------------------ where the difference comes from
/**
 * EV minus petrol, stage by stage, on one diverging axis. Bars to the right are stages where the EV
 * carries more; bars to the left are where it carries less. Credits are shown on their own row and
 * never netted into the total.
 */
export function GapPanel({ b }: { b: RunBundle }) {
  const { stage: lens, setStage } = useStageLens();
  const pair = pairOf(b);
  if (!pair || scientificRestriction(b.results, b.comparison, "comparison")) return null;
  const { ev, ice } = pair;
  const rows = STAGES.map((s) => ({ s, d: stageKg(ev, s) - stageKg(ice, s) }));
  const total = b.comparison!.difference_kg_co2e;
  const credit = ev.eol_credit_kg_co2e - ice.eol_credit_kg_co2e;
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.d)), Math.abs(credit), Math.abs(total));
  const up = [...rows].sort((a, z) => z.d - a.d)[0];
  const down = [...rows].sort((a, z) => a.d - z.d)[0];
  const evName = b.names[ev.variant_id];
  const iceName = b.names[ice.variant_id];
  return (
    <Panel
      title="Where the difference comes from"
      sub={`${evName} minus ${iceName}, per stage, over ${num(ev.lifetime_km, 0)} km. Right: the first vehicle carries more. Left: it carries less.`}
      className="gap-panel"
    >
      <p className="gap-read">
        {up.d > 0 && (
          <>
            {evName} is <strong className="num">{tonnes(up.d)} t</strong> higher in <strong>{STAGE_LABEL[up.s]}</strong>
          </>
        )}
        {up.d > 0 && down.d < 0 && "; "}
        {down.d < 0 && (
          <>
            <strong>{STAGE_LABEL[down.s]}</strong> {up.d > 0 ? "takes back" : "saves"} <strong className="num">{tonnes(-down.d)} t</strong>
          </>
        )}
        {". "}
        The reported lifecycle difference is <strong className="num">{tSigned(total)}</strong>.
      </p>
      <div className="gap-chart" role="table" aria-label={`Difference by stage, ${evName} minus ${iceName}`}>
        <div className="gap-axis" aria-hidden="true">
          <span />
          <span className="gap-axis-labels">
            <span>← First vehicle lower</span>
            <span>First vehicle higher →</span>
          </span>
          <span />
        </div>
        {rows.map(({ s, d }) => (
          <div
            key={s}
            role="row"
            className={`gap-row${lens === s ? " lit" : lens ? " dim" : ""}`}
            onMouseEnter={() => setStage(s)}
            onMouseLeave={() => setStage(null)}
          >
            <span role="rowheader" className="gap-label">
              <i style={{ background: `var(--stage-${s})` }} />
              {STAGE_LABEL[s]}
            </span>
            <span role="cell" className="gap-track">
              <span
                className="gap-bar"
                data-dir={d >= 0 ? "up" : "down"}
                style={{ ["--w" as string]: `${(Math.abs(d) / max) * 50}%` }}
              />
            </span>
            <span role="cell" className="gap-val num">
              {gapValue(d)}
            </span>
          </div>
        ))}
        <div role="row" className="gap-row gap-total">
          <span role="rowheader" className="gap-label">
            Lifecycle difference
          </span>
          <span role="cell" className="gap-track">
            <span className="gap-bar" data-dir={total >= 0 ? "up" : "down"} style={{ ["--w" as string]: `${Math.min(50, (Math.abs(total) / max) * 50)}%` }} />
          </span>
          <span role="cell" className="gap-val num">
            {tSigned(total)}
          </span>
        </div>
        {credit !== 0 && (
          <div role="row" className="gap-row gap-credit">
            <span role="rowheader" className="gap-label">
              EoL credits (separate)
            </span>
            <span role="cell" className="gap-track">
              <span className="gap-bar" data-dir={credit >= 0 ? "up" : "down"} style={{ ["--w" as string]: `${(Math.abs(credit) / max) * 50}%` }} />
            </span>
            <span role="cell" className="gap-val num">
              {tSigned(credit)}
            </span>
          </div>
        )}
      </div>
    </Panel>
  );
}

// ------------------------------------------------------------------ key figures
/**
 * The breakeven split (abstract §3.2.3): what each vehicle carries before its first kilometre (F)
 * and what it adds per kilometre (v), beside the totals and the largest stage.
 */
export function KeyFigures({ b }: { b: RunBundle }) {
  const cols = b.results;
  const largest = (r: RunResult) => {
    const top = [...r.stages].sort((a, z) => z.kg_co2e - a.kg_co2e)[0];
    return top ? { s: top.stage, share: r.total_kg_co2e ? top.kg_co2e / r.total_kg_co2e : 0 } : null;
  };
  const rows: { label: string; hint: string; cell: (r: RunResult) => string }[] = [
    { label: "Lifecycle total", hint: "Seven stages, credits excluded", cell: (r) => `${tonnes(r.total_kg_co2e)} t CO2e` },
    { label: "Per kilometre", hint: "Total over lifetime distance", cell: (r) => `${num((r.total_kg_co2e / r.lifetime_km) * 1000, 0)} g CO2e/km` },
    { label: "Before the first km", hint: "Fixed: does not grow with distance", cell: (r) => `${tonnes(r.fixed_kg_co2e)} t` },
    { label: "Added per km", hint: "Running: use and maintenance", cell: (r) => `${num(r.per_km_kg_co2e * 1000, 0)} g/km` },
    {
      label: "Largest stage",
      hint: "Share of the lifecycle total",
      cell: (r) => {
        const l = largest(r);
        return l ? `${STAGE_LABEL[l.s]} · ${pct(l.share, 0)}` : "—";
      },
    },
    { label: "EoL credits", hint: "Reported separately, never netted", cell: (r) => `${tonnes(r.eol_credit_kg_co2e)} t` },
  ];
  return (
    <Panel title="Key figures" sub={
        <>
          Fixed versus per-km emissions
          <InfoTip label="About the key figures" title="Key figures">
            Fixed emissions are carried from day one; running emissions grow with every kilometre. Their balance sets the breakeven.
          </InfoTip>
        </>
      }>
      <div className="table-wrap">
        <table className="table keyfig">
          <thead>
            <tr>
              <th scope="col">
                <span className="sr-only">Figure</span>
              </th>
              {cols.map((r) => (
                <th key={r.run_id} scope="col" className="r">
                  <span className="keyfig-name">
                    <i style={{ background: b.colors[r.variant_id] }} />
                    {b.names[r.variant_id]}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <th scope="row">
                  {row.label}
                  <span className="keyfig-hint">{row.hint}</span>
                </th>
                {cols.map((r) => (
                  <td key={r.run_id} className="r num">
                    {row.cell(r)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

// ------------------------------------------------------------------ behind the totals
/** What the totals rest on: use-phase emissions year by year, and the inventory each stage linked. */
export function BehindTotals({ b }: { b: RunBundle }) {
  const hasYears = b.results.some((r) => annualUseProfile(r));
  const hasInventory = b.results.some((r) => r.inventory_completeness);
  if (!hasYears && !hasInventory) return null;
  return (
    <Panel title="Behind the totals" sub="Year-by-year use and the inventory each stage linked, as calculated" className="behind-totals">
      <UseByYear b={b} />
      <InventoryByStage b={b} />
    </Panel>
  );
}

// ------------------------------------------------------------------ use phase, year by year
/**
 * How a run's use-phase emissions change across its years, exactly as the API reports them
 * (annual_use_kg_co2e, one value per scenario year). A flat profile is reported as flat; nothing is
 * projected or smoothed.
 */
export function annualUseProfile(r: RunResult) {
  const years = r.annual_use_kg_co2e;
  if (!years?.length) return null;
  const first = years[0], last = years[years.length - 1];
  const flat = years.every((value) => Math.abs(value - first) <= Math.abs(first) * 1e-9);
  return { years, first, last, flat, change: first ? (last - first) / first : null };
}

export function UseByYear({ b }: { b: RunBundle }) {
  const runs = b.results.filter((r) => annualUseProfile(r));
  if (!runs.length) return null;
  const max = Math.max(...runs.flatMap((r) => r.annual_use_kg_co2e!), 0);
  const grids = [...new Set(runs.map((r) => GRID_LABEL[r.scenario.grid_scenario] ?? r.scenario.grid_scenario))];
  const span = Math.max(...runs.map((r) => r.annual_use_kg_co2e!.length));
  return (
    <section className="use-years" aria-labelledby="use-years-title">
      <h4 id="use-years-title">Use phase, year by year</h4>
      <p className="small ink-3">Fuel or electricity emissions in each year of use, as calculated. Bars share one scale from zero. Grid scenario: {grids.join(" · ")}.</p>
      <ul className="use-years-rows">
        {runs.map((r) => {
          const p = annualUseProfile(r)!;
          const summary = p.flat
            ? `${tonnes(p.first)} t in every year`
            : `${tonnes(p.first)} t in year 1, ${tonnes(p.last)} t in year ${p.years.length}${p.change == null ? "" : ` (${p.change > 0 ? "+" : "−"}${pct(Math.abs(p.change), 0)})`}`;
          return (
            <li key={r.run_id}>
              <span className="keyfig-name"><i style={{ background: b.colors[r.variant_id] }} />{b.names[r.variant_id]}</span>
              <svg className="use-years-bars" viewBox={`0 0 ${span * 10} 40`} preserveAspectRatio="none" role="img"
                aria-label={`${b.names[r.variant_id]}: ${summary}`}>
                {p.years.map((value, i) => {
                  const h = max > 0 ? Math.max(0, (value / max) * 40) : 0;
                  return <rect key={i} x={i * 10 + 2} y={40 - h} width={6} height={h} style={{ fill: b.colors[r.variant_id] }}>
                    <title>{`Year ${i + 1}: ${num(value, 0)} kg CO2e`}</title>
                  </rect>;
                })}
                <line x1={0} x2={span * 10} y1={39.5} y2={39.5} className="use-years-base" />
              </svg>
              <span className="use-years-summary num">{summary}</span>
            </li>
          );
        })}
      </ul>
      <details className="use-years-table">
        <summary>Values by year (kg CO2e)</summary>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Use-phase emissions by year">
          <table className="table">
            <thead><tr><th scope="col">Year</th>{runs.map((r) => <th key={r.run_id} scope="col" className="r">{b.names[r.variant_id]}</th>)}</tr></thead>
            <tbody>{Array.from({ length: span }, (_, i) => <tr key={i}>
              <th scope="row">{i + 1}</th>
              {runs.map((r) => <td key={r.run_id} className="r num">{r.annual_use_kg_co2e![i] == null ? "—" : num(r.annual_use_kg_co2e![i], 0)}</td>)}
            </tr>)}</tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

// ------------------------------------------------------------------ inventory coverage by stage
// Same words as the dataset readiness strip (Database.tsx), which this file may not import from.
const INVENTORY_STATUS: Record<string, string> = {
  COMPLETE: "Complete",
  PARTIAL: "Partial: unresolved inputs cut off",
  RESEARCH_PROXY: "Research proxy: foreign, generic or unpublished inputs",
  BLOCKED: "Blocked",
};

/** One stage's flows in words; null when the API reported nothing for that stage. */
export function stageCoverageText(c: { connected: number; cutoff: number; recovered_coproduct: number } | undefined): string | null {
  if (!c) return null;
  const parts = [`${c.connected} connected`];
  if (c.cutoff) parts.push(`${c.cutoff} cut off`);
  if (c.recovered_coproduct) parts.push(`${c.recovered_coproduct} recovered co-product`);
  return parts.join(" · ");
}

/**
 * Which inventory flows each run actually linked, stage by stage (inventory_completeness.stage_coverage).
 * A stage the API did not report stays "Not reported"; it is never read as zero or as complete.
 */
export function InventoryByStage({ b }: { b: RunBundle }) {
  const runs = b.results.filter((r) => r.inventory_completeness);
  if (!runs.length) return null;
  const stages = STAGES.filter((s) => runs.some((r) => r.inventory_completeness!.stage_coverage?.[s]));
  // Flows the engine could not place in one of the seven stages are shown under their own key, never dropped.
  const other = [...new Set(runs.flatMap((r) => Object.keys(r.inventory_completeness!.stage_coverage ?? {})))]
    .filter((k) => !(STAGES as string[]).includes(k));
  return (
    <section className="use-years inv-stage" aria-labelledby="inv-stage-title">
      <h4 id="inv-stage-title">Inventory behind these figures</h4>
      <p className="small ink-3">Flows linked to a process in each run, by stage, as the engine reported them. A cut-off flow is left out of the total.</p>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Inventory flows by stage">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Stage</th>
              {runs.map((r) => <th key={r.run_id} scope="col">{b.names[r.variant_id]}</th>)}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Inventory status</th>
              {runs.map((r) => {
                const c = r.inventory_completeness!;
                return <td key={r.run_id} data-status={c.status}>{INVENTORY_STATUS[c.status] ?? c.status}
                  <span className="keyfig-hint">{c.connected_flows} of {c.total_flows} {c.total_flows === 1 ? "flow" : "flows"} connected{c.cutoff_flows ? ` · ${c.cutoff_flows} cut off` : ""}</span></td>;
              })}
            </tr>
            {stages.map((s) => (
              <tr key={s}>
                <th scope="row"><span className="keyfig-name"><i style={{ background: `var(--stage-${s})` }} />{STAGE_LABEL[s]}</span></th>
                {runs.map((r) => <td key={r.run_id}>{stageCoverageText(r.inventory_completeness!.stage_coverage?.[s]) ?? <span className="ink-3">Not reported</span>}</td>)}
              </tr>
            ))}
            {other.map((k) => (
              <tr key={k}>
                <th scope="row">Stage “{k}”</th>
                {runs.map((r) => <td key={r.run_id}>{stageCoverageText(r.inventory_completeness!.stage_coverage?.[k]) ?? <span className="ink-3">Not reported</span>}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {stages.length < STAGES.length && (
        <p className="small ink-3">
          No inventory flows were reported for {STAGES.filter((s) => !stages.includes(s)).map((s) => STAGE_LABEL[s]).join(", ")}.
        </p>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ quality share
/**
 * "PROXY and ESTIMATED inputs contribute x% of total" (abstract Fig. 7b). The two labels overlap, so
 * the share counts each input once if it carries either label.
 */
export function proxyEstimatedShare(r: RunResult): number {
  return r.inputs.reduce((s, i) => {
    const l = labelsFor(i.quality);
    return l.includes("PROXY") || l.includes("ESTIMATED") ? s + i.share_of_total : s;
  }, 0);
}

// ------------------------------------------------------------------ top inputs
/** The inputs that weigh most across both totals; a row opens the Source Inspector at that value. */
export function TopInputs({ b, limit = 5, onAll }: { b: RunBundle; limit?: number; onAll?: () => void }) {
  const { inspect } = useInspector();
  const rows = b.results
    .flatMap((r) => r.inputs.map((i) => ({ r, i })))
    .sort((a, z) => z.i.share_of_total - a.i.share_of_total)
    .slice(0, limit);
  return (
    <Panel
      title="Top inputs by contribution"
      sub="Open a row to see its source."
      actions={
        onAll && (
          <button type="button" className="link-btn view-all" onClick={onAll}>
            View all inputs <Icon name="arrowRight" />
          </button>
        )
      }
    >
      <div className="table-wrap">
        <table className="table prov-table">
          <thead>
            <tr>
              <th scope="col">Input</th>
              <th scope="col" className="r">
                Share
              </th>
              <th scope="col">Source</th>
              <th scope="col">Quality</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ r, i }) => (
              <tr
                key={`${r.run_id}-${i.code}`}
                className="clickable"
                tabIndex={0}
                onClick={() => inspect({ kind: "input", input: i, run: r })}
                onKeyDown={(e) => e.key === "Enter" && inspect({ kind: "input", input: i, run: r })}
              >
                <th scope="row">
                  <span className="prov-name">
                    <i style={{ background: b.colors[r.variant_id] }} aria-hidden="true" />
                    {i.label}
                  </span>
                  <span className="keyfig-hint">
                    {b.names[r.variant_id]} · {STAGE_LABEL[i.stage]}
                  </span>
                </th>
                <td className="r num">{pct(i.share_of_total, 0)}</td>
                <td className="small ink-2">
                  {i.source ? (
                    <span title={i.source.locator ?? undefined}>{i.source.publisher ?? i.source.title}</span>
                  ) : (
                    <span className="badge badge-source_required">
                      <i /> NO SOURCE YET
                    </span>
                  )}
                </td>
                <td>
                  <QualityBadges quality={i.quality} hasSource={Boolean(i.source)} userAssumption={r.scenario.user_assumptions.includes(i.code)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
