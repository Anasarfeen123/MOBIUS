import { useEffect, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import type { QualityFields, RunResult } from "../../api/types";
import { Breakeven, outcomeText } from "../../components/charts/Breakeven";
import { LifecycleRibbon } from "../../components/charts/LifecycleRibbon";
import { Tornado, TornadoPending } from "../../components/charts/Tornado";
import { Icon } from "../../components/Icon";
import { InfoTip, Term } from "../../components/Tip";
import { ResultsSkeleton } from "../../components/Skeleton";
import { Banner, Empty, ErrorState, Panel, QualityBadges, Tabs } from "../../components/ui";
import { useAssessment } from "../../context/AssessmentContext";
import { useCatalog } from "../../context/CatalogContext";
import { useInspector } from "../../context/InspectorContext";
import { useStageLens } from "../../context/StageLens";
import { km, num, pct, shortHash, tonnes } from "../../lib/format";
import { GRID_LABEL, STAGE_LABEL } from "../../lib/labels";
import { FIELD_LABEL, VALUE_LABEL, labelsFor } from "../../lib/quality";
import { downloadText, toCsv } from "../../lib/csv";
import { useRunBundle, type RunBundle } from "../results/useRunBundle";
import { GapPanel, KeyFigures, TopInputs, pairOf, proxyEstimatedShare } from "./ResultsOverview";
import { AutoHeight, CountingNumber, Reveal, SwapPanel } from "../../components/animate/primitives";

type Tab = "overview" | "lifecycle" | "breakeven" | "sensitivity" | "inputs" | "assumptions";
const TABS: { value: Tab; label: string }[] = [
  { value: "overview", label: "Overview" },
  { value: "lifecycle", label: "Lifecycle" },
  { value: "breakeven", label: "Break-even" },
  { value: "sensitivity", label: "Sensitivity" },
  { value: "inputs", label: "Data & sources" },
  { value: "assumptions", label: "Assumptions" },
];

const ENGINE_LABEL: Record<string, string> = {
  "openlca-ipc": "openLCA (IPC)",
  "numpy-fallback": "NumPy fallback",
  hybrid: "Hybrid (NumPy AR6 + openLCA 2.7.1)",
  "illustrative-model": "Illustrative model",
};

// ------------------------------------------------------------------ result hero
/** Opens the run's reproducibility record (run id, snapshot hash, versions) in the Source Inspector. */
function Provenance({ r, name }: { r: RunResult; name: string }) {
  const { inspect } = useInspector();
  return (
    <button type="button" className="hero-hash" onClick={() => inspect({ kind: "run", run: r, variantName: name })} title="Reproducibility: run, snapshot hash, versions">
      sha256 {shortHash(r.snapshot_hash)}
    </button>
  );
}

/**
 * The answer first (abstract Fig. 7b): one sentence, the two lifecycle totals under it, and the breakeven
 * as supporting information. What the answer rests on (scenario, dataset version, engine, PROXY and
 * ESTIMATED share, user assumptions) stays on one quiet line, so it never disappears after Run.
 * Every figure comes from the stored runs.
 */
function ResultHero({ b, stale, onEdit, onRerun, canRerun, running }: { b: RunBundle; stale: boolean; onEdit?: (tab: "scenario" | "data" | "parameters") => void; onRerun?: () => void; canRerun?: boolean; running?: boolean }) {
  const c = b.comparison;
  const r0 = b.results[0];
  const s = r0.scenario;
  const km0 = km(r0.lifetime_km);
  const assumed = s.user_assumptions.length;
  const illustrative = b.results.some((r) => r.illustrative);
  const researchScenario =
    !illustrative &&
    (b.results.some((r) => Boolean(r.research_scenario || r.scenario_classification === "internal_research_scenario")) ||
      Boolean(c?.research_scenario || c?.scenario_classification === "internal_research_scenario"));
  const partialInventory =
    b.results.some(
      (r) => r.inventory_completeness?.status === "PARTIAL" || r.limitation_codes?.includes("MODEL_CUTOFFS"),
    ) || c?.inventory_completeness?.status === "PARTIAL";
  const completeness = c?.inventory_completeness ?? b.results.find((r) => r.inventory_completeness)?.inventory_completeness;
  const suitability = c?.scientific_suitability ?? b.results.find((r) => r.scientific_suitability)?.scientific_suitability;
  const unharmonizedHybrid = b.results.some(
    (r) =>
      (r.hybrid_detail?.unharmonized_exchanges?.length ?? 0) > 0 ||
      (r.hybrid_detail?.missing_stages?.length ?? 0) > 0,
  );
  const rankingRestricted =
    partialInventory ||
    researchScenario ||
    illustrative ||
    unharmonizedHybrid ||
    (suitability ? !suitability.comparison_suitable : false);
  const limitations = Array.from(
    new Set([...b.results.flatMap((r) => r.limitations ?? []), ...(c?.limitations ?? [])]),
  );
  const ev = b.variants.find((v) => v.powertrain_code === "BEV");
  const ice = b.variants.find((v) => v.powertrain_code !== "BEV");
  const occ = s.occupancy;
  // The scenario's own annual distance (lifetime km over lifetime years), for year equivalents.
  const kmPerYear = s.years > 0 ? r0.lifetime_km / s.years : 0;
  const iceTotal = (ice && b.results.find((r) => r.variant_id === ice.id)?.total_kg_co2e) ?? 0;

  let headline: ReactNode;
  if (b.results.length === 1) {
    headline = (
      <>
        The {b.names[r0.variant_id]} emits <span className="num">{tonnes(r0.total_kg_co2e)} t CO2e</span> over its lifetime.
      </>
    );
  } else if (!c || !c.comparable || !ev || !ice || suitability?.status === "INCOMPATIBLE" || suitability?.status === "BLOCKED") {
    headline = <>These two vehicles cannot be definitively ranked in this state.</>;
  } else {
    const d = c.difference_kg_co2e;
    const lower = d < 0 ? ev : ice;
      headline =
        Math.abs(d) < 1 ? (
          <>The {b.names[ev.id]} and the {b.names[ice.id]} emit about the same{rankingRestricted ? " (exploratory / not definitive)" : ""}.</>
        ) : rankingRestricted ? (
          <>
            The {b.names[lower.id]} shows <span className="num hero-delta">{tonnes(Math.abs(d))} t CO2e lower</span> modeled emissions ({partialInventory ? "partial inventory" : "not comparison-suitable"}).
          </>
        ) : (
          <>
            The {b.names[lower.id]} is <span className="num hero-delta">{tonnes(Math.abs(d))} t CO2e lower</span>.
          </>
        );
  }

  return (
    <Reveal as="section" onMount className={`glass result-hero${stale ? " stale" : ""}`} aria-label="Run result" aria-live="polite">
      <svg className="hero-ridge" viewBox="0 0 600 160" preserveAspectRatio="none" aria-hidden="true" focusable="false">
        <path d="M0 160V96l60-30 50 22 70-52 60 36 48-20 72 44 64-58 70 40 56-18 50 26v74Z" />
        <path d="M0 160v-34l80-24 70 18 90-40 80 30 70-16 90 30 60-12 60 18v30Z" />
      </svg>
      <div className="hero-kicker">
        {assumed > 0 ? (
          <span className="badge badge-user" title="This run uses values you entered to fill gaps. It is not an official run.">
            <i /> Exploratory · {assumed} user assumption{assumed === 1 ? "" : "s"}
          </span>
        ) : (
          <span className="badge badge-verified">
            <i /> No user assumptions
          </span>
        )}
        {researchScenario && (
          <span
            className="badge badge-research"
            title="Internal research scenario (non-redistributable draft): uses mixed-GWP factors and model-family-range mass midpoint; not validated for public or production ranking."
          >
            <i /> Internal research scenario · mixed-GWP draft
          </span>
        )}
        {partialInventory && (
          <span
            className="badge badge-user"
            title="Partial inventory — lifecycle emissions exclude unresolved background inputs. Results are not suitable for definitive environmental comparisons."
          >
            <i /> Partial inventory{completeness ? ` · ${completeness.cutoff_flows} unresolved cut-offs` : ""}
          </span>
        )}
      </div>
      <h2 className="hero-line">{headline}</h2>
      <p className="hero-sub">
        {b.results.map((r) => b.names[r.variant_id]).join(" vs ")} · {km0} lifetime
        {c?.comparable && (
          <InfoTip label="What this result depends on" title="Conditional result">
            In this scenario; conditional on grid factor, efficiency, battery factor and lifetime.
          </InfoTip>
        )}
      </p>
      {((c && !c.comparable && c.reasons.length > 0) || illustrative || researchScenario || partialInventory || (suitability && !suitability.comparison_suitable)) && (
        <div className="hero-note">
          {c && !c.comparable && c.reasons.length > 0 && <>{c.reasons.join(" ")} </>}
          {suitability && !suitability.comparison_suitable && !partialInventory && (
            <Banner tone="warning" title={`Comparison suitability restricted (${suitability.status})`}>
              Scientific comparison suitability is disabled ({suitability.reasons.join("; ") || "incomplete or unharmonized scope"}). Do not interpret as a definitive ranking.
            </Banner>
          )}
          {partialInventory && (
            <Banner tone="warning" title="Partial inventory — unresolved background inputs excluded.">
              Partial inventory — lifecycle emissions exclude unresolved background inputs. Results are not suitable for definitive environmental comparisons.
              {completeness && completeness.cutoff_codes.length > 0
                ? ` Unresolved cut-offs (${completeness.cutoff_flows}): ${completeness.cutoff_codes.slice(0, 8).join(", ")}${completeness.cutoff_codes.length > 8 ? "…" : ""}.`
                : ""}
            </Banner>
          )}
          {illustrative && (
            <strong className="hero-illus">
              <Term k="illustrative">Illustrative data</Term>: not MOBIUS results, do not quote.
            </strong>
          )}
          {researchScenario && (
            <p className="hero-research" style={{ margin: 0 }}>
              <strong>Internal research scenario (not production-validated):</strong>{" "}
              {limitations.length > 0
                ? limitations.join(" ")
                : "Non-redistributable mixed-GWP100 draft using model-family-range mass midpoint and literature/proxy estimates; do not quote as exact OEM data or public ranking."}
            </p>
          )}
        </div>
      )}

      <div className="hero-metrics">
        {b.results.map((r) => {
          const isEv = b.variants.find((v) => v.id === r.variant_id)?.powertrain_code === "BEV";
          return (
            <div key={r.run_id} className="hero-metric" data-hue={isEv ? "elec" : "fuel"}>
              <span className="hero-metric-head">
                <span className="hero-icon" aria-hidden="true">
                  <Icon name={isEv ? "use" : "fuel"} />
                </span>
                <span className="label">{b.names[r.variant_id]}</span>
              </span>
              <span className="value num">
                <CountingNumber value={r.total_kg_co2e} format={tonnes} />
                <small>t CO2e</small>
              </span>
              <span className="sub">
                <Term k="lifecycle">Lifecycle</Term> total · <span className="num">{num((r.total_kg_co2e / r.lifetime_km) * 1000, 0)}</span> g/km
                {occ > 1 && (
                  <>
                    {" "}
                    · <span className="num">{num((r.total_kg_co2e / r.lifetime_km / occ) * 1000, 0)}</span> g/pkm
                  </>
                )}
              </span>
              <Provenance r={r} name={b.names[r.variant_id]} />
            </div>
          );
        })}
        {b.results.length === 2 && c?.comparable && (
          <div className="hero-metric hero-metric-diff" data-hue="green" data-tone={c.difference_kg_co2e > 0 ? "worse" : "better"}>
            <span className="hero-metric-head">
              <span className="hero-icon" aria-hidden="true">
                <Icon name="delta" />
              </span>
              <span className="label">Difference</span>
            </span>
            <span className="value num">
              {c.difference_kg_co2e > 0 ? "+" : c.difference_kg_co2e < 0 ? "−" : ""}
              <CountingNumber value={Math.abs(c.difference_kg_co2e)} format={tonnes} />
              <small>t CO2e</small>
            </span>
            <span className="sub">
              EV − petrol ·{" "}
              {c.difference_kg_co2e === 0 ? (
                "level"
              ) : (
                <>
                  the EV is {iceTotal > 0 && <span className="num">{pct(Math.abs(c.difference_kg_co2e) / iceTotal, 0)} </span>}
                  {c.difference_kg_co2e > 0 ? "higher" : "lower"}
                </>
              )}
            </span>
          </div>
        )}
        {b.results.length === 2 && c?.comparable && (
          <div className="hero-metric" data-hue="life">
            <span className="hero-metric-head">
              <span className="hero-icon" aria-hidden="true">
                <Icon name="flag" />
              </span>
              <span className="label">
                <Term k="breakeven">Break-even</Term>
              </span>
            </span>
            {c.breakeven.outcome === "ev_lower_from_first_km" ? (
              <span className="value value-text">From the first km</span>
            ) : c.breakeven.d_star_km && c.breakeven.within_lifetime !== false ? (
              <span className="value num">
                {num(Math.round(c.breakeven.d_star_km / 1000) * 1000)}
                <small>km</small>
              </span>
            ) : (
              <span className="value value-text">None within {km0}</span>
            )}
            {c.breakeven.within_lifetime === false ? (
              <span className="sub">
                {c.breakeven.d_star_km
                  ? `If per-km emissions held, the lines would meet at ≈ ${num(Math.round(c.breakeven.d_star_km / 1000) * 1000)} km${
                      kmPerYear > 0 ? `, about ${num(Math.round(c.breakeven.d_star_km / kmPerYear), 0)} years of driving` : ""
                    }`
                  : outcomeText(c.breakeven)}
              </span>
            ) : (
              <span className="sub">
                {outcomeText(c.breakeven)}
                {c.breakeven.d_star_km && kmPerYear > 0 && (
                  <> · about year {num(Math.max(1, Math.ceil(c.breakeven.d_star_km / kmPerYear)), 0)} at {num(kmPerYear, 0)} km a year</>
                )}
              </span>
            )}
          </div>
        )}
        {b.results.length === 1 && (
          <div className="hero-metric">
            <span className="hero-metric-head">
              <span className="hero-icon" aria-hidden="true">
                <Icon name="compare" />
              </span>
              <span className="label">Comparison</span>
            </span>
            <span className="sub">Add a second variant in the same functional unit to see the difference, breakeven and sensitivity.</span>
          </div>
        )}
      </div>

      <div className="hero-foot">
        <span className="hero-quality">
          <Term k="proxy_estimated">PROXY and ESTIMATED</Term> inputs contribute{" "}
          {b.results.map((r, k) => (
            <span key={r.run_id}>
              {k > 0 && " · "}
              <strong className="num">{pct(proxyEstimatedShare(r), 0)}</strong> of the {b.names[r.variant_id]} total
            </span>
          ))}
        </span>
        <span className="hero-ctx">
          <span>{GRID_LABEL[s.grid_scenario]} grid</span>
          <span>{s.blend}</span>
          <span>Full chain {s.full_chain ? "on" : "off"}</span>
          <span>{s.battery_replacement ? "One battery replacement" : "No battery replacement"}</span>
          <span className="hash">
            <Term k="dataset_version">{r0.dataset_version}</Term>
          </span>
          <span className="hash">{ENGINE_LABEL[r0.engine] ?? r0.engine}</span>
          <span>
            {researchScenario
              ? "Climate change (GWP100, mixed-GWP research draft)"
              : r0.versions?.method
                ? `Climate change (${r0.versions.method})`
                : "Climate change only (GWP100, IPCC AR6)"}
          </span>
        </span>
        {(onEdit || (onRerun && canRerun)) && (
          <span className="ctx-links">
            {onEdit && (
              <>
                <button type="button" className="link-btn" onClick={() => onEdit("scenario")}>
                  Scenario
                </button>
                <button type="button" className="link-btn" onClick={() => onEdit("data")}>
                  Missing data
                </button>
                <button type="button" className="link-btn" onClick={() => onEdit("parameters")}>
                  Parameters
                </button>
              </>
            )}
            {onRerun && canRerun && (
              <button type="button" className="link-btn" onClick={onRerun} disabled={running} title="Re-execute directly from the pinned immutable snapshot">
                Re-run snapshot
              </button>
            )}
          </span>
        )}
      </div>
    </Reveal>
  );
}

// ------------------------------------------------------------------ quality composition
const Q_ROWS: { key: "verified" | "proxy" | "adapted" | "estimated" | "user_assumption"; label: string; cls: string }[] = [
  { key: "verified", label: "VERIFIED", cls: "badge-verified" },
  { key: "proxy", label: "PROXY", cls: "badge-proxy" },
  { key: "adapted", label: "ADAPTED", cls: "badge-adapted" },
  { key: "estimated", label: "ESTIMATED", cls: "badge-estimated" },
  { key: "user_assumption", label: "USER ASSUMPTION", cls: "badge-user" },
];

function QualityPanel({ b }: { b: RunBundle }) {
  return (
    <Panel title="How much rests on what" sub="Shares of each lifecycle total (credits excluded). Labels overlap, so each is reported on its own. Neutral fills: solid verified, hatched proxy or adapted, dotted estimated, outlined user assumption.">
      <div className="qual-grid">
        {b.results.map((r) => {
          const q = r.quality_shares;
          const val = (k: (typeof Q_ROWS)[number]["key"]) => (k === "verified" ? (q.by_field.verification.verified ?? 0) : q[k]);
          // A user-assumption row shows for every vehicle when any of them has one, so rows align.
          const anyUser = b.results.some((x) => x.quality_shares.user_assumption > 0);
          return (
            <div key={r.run_id} className="stack" style={{ gap: 8 }}>
              <strong className="small" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <i style={{ width: 9, height: 9, borderRadius: 3, background: b.colors[r.variant_id] }} />
                {b.names[r.variant_id]}
              </strong>
              {Q_ROWS.map((row) => {
                const v = val(row.key);
                if (row.key === "user_assumption" && !anyUser) return null;
                return (
                  <div key={row.key} style={{ display: "grid", gridTemplateColumns: "132px 1fr 44px", alignItems: "center", gap: 10 }}>
                    <span className={`badge ${row.cls}`} style={{ justifySelf: "start" }}>
                      <i /> {row.label}
                    </span>
                    <span className="qtrack">
                      <span className={`qbar qbar-${row.key}`} style={{ width: `${v * 100}%` }} />
                    </span>
                    <span className="num small" style={{ textAlign: "right" }}>
                      {pct(v, 0)}
                    </span>
                  </div>
                );
              })}
              {(q.negative_total_kg_co2e ?? 0) < -1e-9 && (
                <p className="small ink-2" style={{ margin: 0 }}>
                  Separate negative contributions ({num(q.negative_total_kg_co2e ?? 0, 1)} kg CO2e
                  {q.negative_by_kind && Object.keys(q.negative_by_kind).length > 0
                    ? `: ${Object.entries(q.negative_by_kind)
                        .map(([k, val]) => `${k.replace(/_/g, " ")} ${num(val, 1)}`)
                        .join(", ")}`
                    : ""}
                  ) excluded from the positive attribution denominator.
                </p>
              )}
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

// ------------------------------------------------------------------ tabs
function Overview({ b, stale, go }: { b: RunBundle; stale: boolean; go: (t: Tab) => void }) {
  const series = b.results.map((r) => ({ run: r, name: b.names[r.variant_id], color: b.colors[r.variant_id] }));
  const pair = pairOf(b);
  // Two independent columns: each panel keeps its own height, so a short chart never sits in a
  // stretched, half-empty card beside a tall one.
  if (!(pair && (b.tornado || b.tornadoPending)))
    return (
      <div className="chart-grid">
        <div className="span-2">
          <LifecycleRibbon series={series} stale={stale} />
        </div>
        <KeyFigures b={b} />
        <TopInputs b={b} onAll={() => go("inputs")} />
      </div>
    );
  return (
    <div className="overview-cols">
      <div className="overview-col">
        <LifecycleRibbon series={series} stale={stale} />
        <KeyFigures b={b} />
      </div>
      <div className="overview-col">
        {b.tornado ? <Tornado data={b.tornado} /> : <TornadoPending />}
        <TopInputs b={b} onAll={() => go("inputs")} />
      </div>
    </div>
  );
}

function Lifecycle({ b, stale }: { b: RunBundle; stale: boolean }) {
  const series = b.results.map((r) => ({ run: r, name: b.names[r.variant_id], color: b.colors[r.variant_id] }));
  return (
    <div className="chart-grid">
      <div className="span-2">
        <LifecycleRibbon series={series} stale={stale} />
      </div>
      {pairOf(b) && (
        <div className="span-2">
          <GapPanel b={b} />
        </div>
      )}
    </div>
  );
}

function BreakevenTab({ b }: { b: RunBundle }) {
  if (!b.comparison?.comparable)
    return (
      <Panel>
        <Empty icon="chart" title="Break-even needs two comparable vehicles">
          Run the Nexon petrol and the Nexon.ev together to see where their running totals cross.
        </Empty>
      </Panel>
    );
  const breakevenRestricted =
    b.comparison.breakeven_definitive === false ||
    b.comparison.scientific_suitability?.breakeven_suitable === false ||
    b.comparison.inventory_completeness?.breakeven_suitable === false ||
    b.results.some((r) => r.scientific_suitability?.breakeven_suitable === false);
  return (
    <div className="chart-grid">
      {breakevenRestricted && (
        <div className="span-2">
          <Banner tone="warning" title="Exploratory breakeven only — not suitable for definitive comparison.">
            {b.comparison.scientific_suitability?.reasons?.join("; ") ||
              "Unresolved inventory cutoffs, mixed-GWP factors, or proxy specifications prevent definitive breakeven claims."}
          </Banner>
        </div>
      )}
      <div className="span-2">
        <Breakeven data={b.comparison} names={b.names} colors={b.colors} lifetimeKm={b.results[0].lifetime_km} years={b.results[0].scenario.years} />
      </div>
      <p className="chart-caption span-2">
        <Icon name="info" />
        Fixed emissions are carried from the first kilometre; running emissions grow with distance. The break-even is where the
        EV's lower running emissions have paid back its higher fixed emissions.
      </p>
    </div>
  );
}

function Sensitivity({ b }: { b: RunBundle }) {
  if (b.comparison && b.tornadoPending)
    return (
      <div className="chart-grid">
        <div className="span-2">
          <TornadoPending rows={8} />
        </div>
      </div>
    );
  if (b.comparison && !b.tornado)
    return (
      <Panel>
        <Empty icon="bars" title="Sensitivity could not be calculated">
          The engine did not return the one-at-a-time ranges for this pair. The result above is unaffected; re-run to try again.
        </Empty>
      </Panel>
    );
  if (!b.comparison || !b.tornado)
    return (
      <Panel>
        <Empty icon="bars" title="Sensitivity needs a petrol and an EV run">
          Run the Nexon petrol and the Nexon.ev together to see what moves the difference and where the curves cross.
        </Empty>
      </Panel>
    );
  return (
    <div className="chart-grid">
      <div className="span-2">
        <Tornado data={b.tornado} />
      </div>
      <p className="chart-caption span-2">
        <Icon name="info" />
        One-at-a-time over each parameter's sourced range. Parameters without a sourced range stay at base. Monte Carlo is a
        Phase 4 should-have and is not shown.
      </p>
    </div>
  );
}

function Inputs({ b }: { b: RunBundle }) {
  const { inspect } = useInspector();
  const { stage: lens, setStage } = useStageLens();
  const [which, setWhich] = useState(b.results[0].run_id);
  const r = b.results.find((x) => x.run_id === which) ?? b.results[0];
  const fields = Object.keys(FIELD_LABEL) as (keyof QualityFields)[];
  const unsourced = r.inputs.filter((i) => !i.source).reduce((s, i) => s + i.share_of_total, 0);
  return (
    <div className="stack-lg">
      <QualityPanel b={b} />
      <Panel
        title="Inputs behind this result"
        sub={`${pct(unsourced, 0)} of the total rests on inputs with no source on record yet. Click a row to open it.`}
        actions={
          <span className="panel-actions">
            {b.results.length > 1 && (
              <Tabs segmented label="Vehicle" value={which} onChange={setWhich} items={b.results.map((x) => ({ value: x.run_id, label: b.names[x.variant_id] }))} />
            )}
            <button type="button" className="btn btn-glass btn-sm" onClick={() => downloadInputs(b)} title="Download every input of both runs, with stage, share, quality fields, source, run and snapshot hash">
              <Icon name="download" /> CSV
            </button>
          </span>
        }
      >
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Stage</th>
                <th scope="col">Input</th>
                <th scope="col" className="r nowrap">kg CO2e</th>
                <th scope="col" className="r">Share</th>
                <th scope="col">Quality</th>
                <th scope="col">Source</th>
              </tr>
            </thead>
            <tbody>
              {r.inputs.map((i) => (
                <tr
                  key={i.code}
                  className={`clickable${lens === i.stage ? " lit" : lens ? " dim" : ""}`}
                  tabIndex={0}
                  onMouseEnter={() => setStage(i.stage)}
                  onMouseLeave={() => setStage(null)}
                  onClick={() => inspect({ kind: "input", input: i, run: r })}
                  onKeyDown={(e) => e.key === "Enter" && inspect({ kind: "input", input: i, run: r })}
                >
                  <td className="ink-3">{STAGE_LABEL[i.stage]}</td>
                  <th scope="row">{i.label}</th>
                  <td className="r">{Math.round(i.value).toLocaleString("en-GB")}</td>
                  <td className="r">{pct(i.share_of_total)}</td>
                  <td>
                    <QualityBadges quality={i.quality} />
                  </td>
                  <td className="ink-2 small">{i.source ? `${i.source.publisher ?? i.source.title} · ${i.source.locator}` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="Quality shares by field (V11)" sub="Within each field the values partition the total, so each row sums to 100%.">
        <div className="table-wrap">
          <table className="table">
            <tbody>
              {fields.map((f) => (
                <tr key={f}>
                  <th scope="row" style={{ width: 180 }}>
                    {FIELD_LABEL[f]}
                  </th>
                  <td className="ink-2">
                    {Object.entries(r.quality_shares.by_field[f])
                      .sort((a, z) => z[1] - a[1])
                      .map(([k, v]) => `${VALUE_LABEL[k] ?? k} ${pct(v, 0)}`)
                      .join(" · ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

/** Gap-fill values that are not catalogue parameters, named the way the Missing data step names them. */
const EXTRA_ASSUMPTIONS: Record<string, { label: string; unit: string }> = {
  kerb_weight_kg: { label: "Petrol kerb weight", unit: "kg" },
  refrigerant_charge: { label: "Petrol AC refrigerant charge", unit: "g" },
};

/** Every input of every run in the bundle as one CSV: what each figure rests on, with run and snapshot hash. */
function downloadInputs(b: RunBundle) {
  const header = ["vehicle", "stage", "code", "input", "kg_co2e", "share_of_total", "quality_labels", "verification", "source_publisher", "source_title", "source_locator", "source_url", "run_id", "snapshot_hash", "dataset_version"];
  const body = b.results.flatMap((r) =>
    r.inputs.map((i) => [
      b.names[r.variant_id],
      STAGE_LABEL[i.stage],
      i.code,
      i.label,
      Math.round(i.value),
      i.share_of_total.toFixed(4),
      labelsFor(i.quality).join(" "),
      i.quality.verification,
      i.source?.publisher,
      i.source?.title,
      i.source?.locator,
      i.source?.url,
      r.run_id,
      r.snapshot_hash,
      r.dataset_version,
    ]),
  );
  downloadText(`mobius-run-inputs-${shortHash(b.results[0].snapshot_hash).replace(/\W+/g, "")}.csv`, toCsv(header, body));
}

function Assumptions({ b }: { b: RunBundle }) {
  const { data } = useCatalog();
  const { inspect } = useInspector();
  const s = b.results[0].scenario;
  const pts = new Set(b.variants.map((v) => v.powertrain_code));
  const params = (data?.parameters ?? []).filter((p) => p.applies_to.length === 0 || p.applies_to.some((c) => pts.has(c)));
  const rows = [
    ...params.map((p) => {
      const v = p.code === "lifetime_km" ? s.lifetime_km : (s.overrides[p.code] ?? p.base);
      return { code: p.code, label: p.label, value: v, unit: p.unit, ua: s.user_assumptions.includes(p.code), p };
    }),
    ...s.user_assumptions
      .filter((c) => !params.some((p) => p.code === c))
      .map((c) => ({ code: c, label: EXTRA_ASSUMPTIONS[c]?.label ?? c.replace(/_/g, " "), value: s.overrides[c], unit: EXTRA_ASSUMPTIONS[c]?.unit ?? "", ua: true, p: null })),
  ];
  const download = () =>
    downloadText(
      `mobius-run-parameters-${shortHash(b.results[0].snapshot_hash).replace(/\W+/g, "")}.csv`,
      toCsv(
        ["code", "parameter", "value", "unit", "user_assumption", "quality_labels", "verification", "source_publisher", "source_title", "source_edition", "source_locator", "source_url", "dataset_version"],
        rows.map((r) => [
          r.code,
          r.label,
          r.value ?? null,
          r.unit,
          r.ua ? "yes" : "no",
          r.p?.quality ? labelsFor(r.p.quality).join(" ") : "",
          r.p?.quality?.verification,
          r.p?.source?.publisher,
          r.p?.source?.title,
          r.p?.source?.edition,
          r.p?.source?.locator,
          r.p?.source?.url,
          b.results[0].dataset_version,
        ]),
      ),
    );
  return (
    <div className="chart-grid assumptions-grid">
      <Panel title="Scenario of this run">
        <dl className="kv">
          <dt>Lifetime</dt>
          <dd>{km(s.lifetime_km)} over {s.years} years</dd>
          <dt>Grid over life</dt>
          <dd>{GRID_LABEL[s.grid_scenario]}</dd>
          <dt>Fuel blend</dt>
          <dd>{s.blend}</dd>
          <dt>Full chain</dt>
          <dd>{s.full_chain ? "On, both vehicles" : "Off: combustion CO2 on both sides"}</dd>
          <dt>Battery replacement</dt>
          <dd>{s.battery_replacement ? "One, at mid-life" : "None (base)"}</dd>
          <dt>Occupancy</dt>
          <dd>{s.occupancy}</dd>
          <dt>End of life</dt>
          <dd>Cut-off; credits reported separately</dd>
          <dt>Excluded</dt>
          <dd>Capital goods, infrastructure, impact categories other than climate change</dd>
        </dl>
      </Panel>
      <Panel title="Year gap" sub="Loss and grid years match where both are published.">
        <Banner tone="info" title="T&D losses FY 2023-24, grid factor FY 2025-26.">
          The gap is shown here and on the result until a matching CEA T&D figure is read.
        </Banner>
      </Panel>
      <div className="span-2">
        <Panel
          title="Parameters used"
          actions={
            <button type="button" className="btn btn-glass btn-sm" onClick={download} title="Download the parameters this run used, with values, quality and sources">
              <Icon name="download" /> CSV
            </button>
          }
        >
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Parameter</th>
                  <th scope="col" className="r">Value</th>
                  <th scope="col">Basis</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {params.map((p) => {
                  const v = p.code === "lifetime_km" ? s.lifetime_km : (s.overrides[p.code] ?? p.base);
                  const ua = s.user_assumptions.includes(p.code);
                  return (
                    <tr key={p.code} className="clickable" tabIndex={0} onClick={() => inspect({ kind: "parameter", parameter: p, value: v ?? undefined, userAssumption: ua })}>
                      <th scope="row">{p.label}</th>
                      <td className="r">{v === null || v === undefined ? "—" : `${num(v)} ${p.unit}`}</td>
                      <td>
                        <QualityBadges quality={p.quality} userAssumption={ua} />
                      </td>
                      <td className="ink-2 small">{p.source ? `${p.source.publisher ?? ""} ${p.source.edition ?? ""}`.trim() : "—"}</td>
                    </tr>
                  );
                })}
                {s.user_assumptions
                  .filter((c) => !params.some((p) => p.code === c))
                  .map((c) => {
                    const meta = EXTRA_ASSUMPTIONS[c];
                    return (
                      <tr key={c}>
                        <th scope="row">{meta?.label ?? c.replace(/_/g, " ")}</th>
                        <td className="r">
                          {num(s.overrides[c])}
                          {meta ? ` ${meta.unit}` : ""}
                        </td>
                        <td>
                          <QualityBadges quality={null} userAssumption />
                        </td>
                        <td className="ink-3">—</td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ canvas
export function ResultsCanvas({ onRun, onRerun, canRun, canRerun, running, hasVehicles, onEdit }: { onRun: () => void; onRerun?: () => void; canRun: boolean; canRerun?: boolean; running: boolean; hasVehicles: boolean; onEdit?: (tab: "scenario" | "data" | "parameters") => void }) {
  const { state, stale } = useAssessment();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab) ?? "overview";
  const setTab = (v: Tab) =>
    setParams((prev) => {
      const n = new URLSearchParams(prev);
      n.set("tab", v);
      return n;
    }, { replace: true });
  const bundle = useRunBundle(state.runIds);
  const tabIdx = TABS.findIndex((t) => t.value === tab);
  const prevTab = useRef(tabIdx);
  useEffect(() => {
    prevTab.current = tabIdx;
  }, [tabIdx]);

  if (!hasVehicles)
    return (
      <div className="results">
        <Panel>
          <Empty icon="CAR" title="Start with step 1: choose the vehicles">
            Six segments × nine powertrains are mapped. The Tata Nexon petrol vs Nexon.ev pair is the planned MVP and the
            only pair that can be calculated in this build.
          </Empty>
        </Panel>
      </div>
    );
  if (state.runIds.length === 0)
    return (
      <div className="results">
        <Panel>
          <Empty
            icon="play"
            title="Run the scenario to see results"
            action={
              <button className="btn btn-primary" onClick={onRun} disabled={!canRun || running}>
                <Icon name="play" /> Run scenario
              </button>
            }
          >
            Work through the steps on the left. The lifecycle ribbon, stage split, sensitivity and breakeven appear here once
            every input is sourced or explicitly assumed and the run succeeds.
          </Empty>
        </Panel>
      </div>
    );

  // Keep showing the previous valid result while a re-run loads (no skeleton flash), but never an
  // empty bundle left over from before the first run.
  const b = bundle.data && bundle.data.results.length > 0 ? bundle.data : undefined;
  return (
    <div className="results" aria-busy={bundle.loading}>
      {stale && (
        <div className="stale-bar">
          <Banner tone="warning" title="Scenario changed since this run.">
            These results reflect the earlier scenario. Re-run to update them.
          </Banner>
          <button className="btn btn-primary" onClick={onRun} disabled={!canRun || running} aria-busy={running}>
            {running ? <span className="spinner" /> : <Icon name="refresh" />} Re-run
          </button>
        </div>
      )}
      {bundle.error && ["NOT_FOUND", "VALIDATION_ERROR"].includes((bundle.error as { code?: string }).code ?? "") ? (
        <Panel>
          <Empty icon="refresh" title="These runs are no longer available" action={<button className="btn btn-primary" onClick={onRun} disabled={!canRun}>Re-run</button>}>
            {bundle.error.message} Your vehicles and parameters are kept.
          </Empty>
        </Panel>
      ) : bundle.error ? (
        <Panel>
          <ErrorState error={bundle.error} onRetry={bundle.reload} />
        </Panel>
      ) : !b ? (
        <ResultsSkeleton />
      ) : (
        <>
          <ResultHero b={b} stale={stale} onEdit={onEdit} onRerun={onRerun} canRerun={canRerun} running={running} />
          <div className="results-tabs">
            <Tabs label="Result views" value={tab} onChange={setTab} items={TABS} />
          </div>
          <AutoHeight className="results-panel-wrap">
          <div role="tabpanel" aria-label={TABS.find((t) => t.value === tab)?.label}>
            <SwapPanel id={tab} dir={TABS.findIndex((t) => t.value === tab) >= prevTab.current ? 1 : -1}>
              {tab === "overview" && <Overview b={b} stale={stale} go={setTab} />}
              {tab === "lifecycle" && <Lifecycle b={b} stale={stale} />}
              {tab === "breakeven" && <BreakevenTab b={b} />}
              {tab === "sensitivity" && <Sensitivity b={b} />}
              {tab === "inputs" && <Inputs b={b} />}
              {tab === "assumptions" && <Assumptions b={b} />}
            </SwapPanel>
          </div>
          </AutoHeight>
        </>
      )}
    </div>
  );
}
