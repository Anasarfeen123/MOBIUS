import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { QualityFields, RunResult } from "../../api/types";
import { Breakeven, outcomeText } from "../../components/charts/Breakeven";
import { LifecycleRibbon } from "../../components/charts/LifecycleRibbon";
import { Tornado, TornadoPending } from "../../components/charts/Tornado";
import { Icon } from "../../components/Icon";
import { InfoTip, Term } from "../../components/Tip";
import { ResultsSkeleton } from "../../components/Skeleton";
import { Banner, Empty, ErrorState, Panel, QualityBadges, Tabs, useNotMobiusWord } from "../../components/ui";
import { useAssessment } from "../../context/AssessmentContext";
import { useData } from "../../context/DataContext";
import { canExportResults, publicSourceUrl } from "../../lib/disclosure";
import { EvidenceList, HybridEvidence, RunLimitations } from "../results/HybridEvidence";
import { researchProxyHold, scientificRestriction } from "../results/suitability";
import { cutoffLabel, exploratoryDifference } from "../results/exploratoryDifference";
import { useInspector } from "../../context/InspectorContext";
import { useStageLens } from "../../context/StageLens";
import { km, num, pct, shortHash, tonnes } from "../../lib/format";
import { AR6_EDITION_LABEL, FUEL_BOUNDARY_LABEL, GRID_LABEL, STAGE_LABEL, UNRESOLVED_MASS_FLOW } from "../../lib/labels";
import { FIELD_LABEL, VALUE_LABEL, labelsFor } from "../../lib/quality";
import { downloadText, toCsv } from "../../lib/csv";
import { useRunBundle, type RunBundle } from "../results/useRunBundle";
import { BehindTotals, GapPanel, KeyFigures, TopInputs, pairOf, proxyEstimatedShare } from "./ResultsOverview";
import "./results-polish.css";
import { AutoHeight, Reveal, SwapPanel } from "../../components/animate/primitives";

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
  hybrid: "Hybrid (NumPy + openLCA)",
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
  const notMobius = useNotMobiusWord();
  const researchScenario =
    !illustrative &&
    (b.results.some((r) => Boolean(r.research_scenario || r.scenario_classification === "internal_research_scenario")) ||
      Boolean(c?.research_scenario || c?.scenario_classification === "internal_research_scenario"));
  const partialInventory =
    b.results.some(
      (r) => r.inventory_completeness?.status === "PARTIAL" || r.limitation_codes?.includes("MODEL_CUTOFFS"),
    ) || c?.inventory_completeness?.status === "PARTIAL";
  const completeness = c?.inventory_completeness ?? b.results.find((r) => r.inventory_completeness)?.inventory_completeness;
  const unresolvedVehicles = b.results.filter((r) => r.inventory_completeness?.cutoff_codes.includes(UNRESOLVED_MASS_FLOW));
  const mixedGwp = b.results.some((r) => r.fuel_boundary?.mixed_gwp_disclosed ||
    r.limitation_codes?.some((code) => code.includes("MIXED_GWP")) ||
    /MIXED.GWP/i.test(r.hybrid_detail?.characterisation_method ?? r.versions?.method ?? ""));
  const editions = [...new Set(b.results.flatMap((r) => r.fuel_boundary?.ar6_edition ? [r.fuel_boundary.ar6_edition] : []))];
  const suitability = c?.scientific_suitability ?? b.results.find((r) => r.scientific_suitability)?.scientific_suitability;
  const rankingRestricted = scientificRestriction(b.results, c, "comparison");
  const breakevenRestricted = rankingRestricted || scientificRestriction(b.results, c, "breakeven");
  const proxyHold = rankingRestricted && researchProxyHold(b.results, c);
  const exploratory = rankingRestricted ? exploratoryDifference(b.results, c) : null;
  const cutoffCodes = [...new Set([...b.results.flatMap((r) => r.inventory_completeness?.cutoff_codes ?? []), ...(c?.inventory_completeness?.cutoff_codes ?? [])])];
  const limitations = Array.from(
    new Set([...b.results.flatMap((r) => r.limitations ?? []), ...(c?.limitations ?? [])]),
  );
  const signedPair = pairOf(b);
  const ev = b.variants.find((v) => v.id === signedPair?.ev.variant_id);
  const ice = b.variants.find((v) => v.id === signedPair?.ice.variant_id);
  const firstName = signedPair ? b.names[signedPair.ev.variant_id] : "First run";
  const secondName = signedPair ? b.names[signedPair.ice.variant_id] : "Second run";
  const occ = s.occupancy;
  // The scenario's own annual distance (lifetime km over lifetime years), for year equivalents.
  const kmPerYear = s.years > 0 ? r0.lifetime_km / s.years : 0;
  const iceTotal = (ice && b.results.find((r) => r.variant_id === ice.id)?.total_kg_co2e) ?? 0;
  const heroMax = Math.max(0, ...b.results.map((r) => r.total_kg_co2e));

  let headline: ReactNode;
  if (b.results.length === 1) {
    headline = (
      <>
        The {b.names[r0.variant_id]} emits <span className="num">{tonnes(r0.total_kg_co2e)} t CO2e</span> over its lifetime.
      </>
    );
  } else if (exploratory) {
    headline = <>Exploratory result: modelled lifecycle totals differ{exploratory.gap > 0 ? ` by ${tonnes(exploratory.gap)} t CO2e` : " by 0 t CO2e"}.</>;
  } else if (!c || !c.comparable || !ev || !ice || rankingRestricted) {
    headline = <>These two vehicles cannot be definitively ranked in this state.</>;
  } else {
    const d = c.difference_kg_co2e;
    const lower = d < 0 ? ev : ice;
    const higher = d < 0 ? ice : ev;
    // The headline is set in ink: the vehicle's own series swatch names it, never a coloured figure.
    const swatch = (v: typeof ev) => (
      <span className="hero-swatch" aria-hidden="true" style={{ ["--c" as string]: b.colors[v!.id] }} />
    );
    headline =
      Math.abs(d) < 1 ? (
        <>The {b.names[ev.id]} and the {b.names[ice.id]} emit about the same.</>
      ) : (
        <>
          {swatch(lower)}The {b.names[lower.id]} is <span className="num hero-delta">{tonnes(Math.abs(d))} t CO2e lower</span> than the{" "}
          {b.names[higher.id]}.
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
            title="Internal research scenario with restricted disclosure. Review the calculation evidence for limitations."
          >
            <i /> Internal research scenario
          </span>
        )}
        {mixedGwp && <span className="badge badge-adapted"><i /> Mixed GWP bases</span>}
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
      {exploratory && <p className="hero-sub">These two vehicles cannot be definitively ranked in this state. The difference is arithmetic only, not a verified emissions reduction or environmental benefit.</p>}
      {editions.length > 0 && <p className="hero-sub">Grid gas factors · {editions.map((edition) => AR6_EDITION_LABEL[edition]).join(" / ")}</p>}
      {/* One zero-based scale for every vehicle's bar, so their lengths compare directly. */}
      <div className="hero-metrics">
        {b.results.map((r, ri) => {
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
                {tonnes(r.total_kg_co2e)}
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
              <HeroScale r={r} max={heroMax} order={ri} />
              <Provenance r={r} name={b.names[r.variant_id]} />
            </div>
          );
        })}
        {exploratory && (
          <div className="hero-metric hero-metric-diff" data-hue="life">
            <span className="hero-metric-head"><span className="hero-icon" aria-hidden="true"><Icon name="delta" /></span><span className="label">Arithmetic difference (exploratory)</span></span>
            <span className="value num">{tonnes(exploratory.gap)}<small>t CO2e</small></span>
            <span className="sub">
              {exploratory.gap === 0 ? "Equal reported totals" : <>
                {b.names[exploratory.lower.variant_id]} has the smaller reported total
                {exploratory.share != null && <> · gap is <span className="num">{pct(exploratory.share, 1)}</span> of the {b.names[exploratory.higher.variant_id]} total</>}
              </>}
              <span className="hero-metric-caption"> Arithmetic only; not a definitive ranking.</span>
            </span>
          </div>
        )}
        {b.results.length === 2 && c?.comparable && !rankingRestricted && (
          <div className="hero-metric hero-metric-diff" data-hue="green" data-tone={c.difference_kg_co2e > 0 ? "worse" : "better"}>
            <span className="hero-metric-head">
              <span className="hero-icon" aria-hidden="true">
                <Icon name="delta" />
              </span>
              <span className="label">Difference</span>
            </span>
            <span className="value num">
              {c.difference_kg_co2e > 0 ? "+" : c.difference_kg_co2e < 0 ? "−" : ""}
              {tonnes(Math.abs(c.difference_kg_co2e))}
              <small>t CO2e</small>
            </span>
            <span className="sub">
              {c.difference_kg_co2e === 0 || !ev || !ice ? (
                "level"
              ) : (
                <>
                  {b.names[(c.difference_kg_co2e < 0 ? ev : ice).id]} lower
                  {iceTotal > 0 && (
                    <>
                      {" "}· gap is <span className="num">{pct(Math.abs(c.difference_kg_co2e) / iceTotal, 0)}</span> of {secondName} total
                    </>
                  )}
                </>
              )}
              <span className="hero-metric-caption"> Sign: {firstName} − {secondName}.</span>
            </span>
          </div>
        )}
        {b.results.length === 2 && c?.comparable && !breakevenRestricted && c.breakeven && (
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
            ) : c.breakeven.outcome === "multiple_crossovers" ? (
              <span className="value value-text">Multiple crossovers</span>
            ) : c.breakeven.d_star_km != null && c.breakeven.within_lifetime !== false ? (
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
                  : outcomeText(c.breakeven, firstName)}
              </span>
            ) : (
              <span className="sub">
                {outcomeText(c.breakeven, firstName)}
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

      {((c && !c.comparable && c.reasons.length > 0) || illustrative || researchScenario || partialInventory || mixedGwp || (suitability && !suitability.comparison_suitable)) && (
        <div className="hero-note">
          {c && !c.comparable && c.reasons.length > 0 && <p className="small">{c.reasons.join(" ")}</p>}
          {suitability && !suitability.comparison_suitable && !partialInventory && (
            <Banner tone="warning" title={`Comparison suitability restricted (${suitability.status})`}>
              Scientific comparison suitability is disabled — do not interpret as a definitive ranking.
              {mixedGwp && " Mixed GWP bases: factors are not fully harmonized, so reported totals remain method-dependent."}
              {suitability.reasons.length > 0 && (
                <details className="hero-research">
                  <summary>
                    <strong>Suitability details</strong>
                    <span>{suitability.reasons.length} {suitability.reasons.length === 1 ? "reason" : "reasons"}: show</span>
                  </summary>
                  <ul>{suitability.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
                </details>
              )}
            </Banner>
          )}
          {partialInventory && (
            <Banner tone="warning" title="Partial inventory — unresolved background inputs excluded.">
              Partial inventory — lifecycle emissions exclude unresolved background inputs. Results are not suitable for definitive environmental comparisons.
              {unresolvedVehicles.length > 0 && <p>Unresolved composition mass was cut off for {unresolvedVehicles.map((r) => b.names[r.variant_id]).join(" and ")}. Its associated emissions are excluded. See the vehicle process in Processes &amp; observations for inventory evidence.</p>}
              {cutoffCodes.length > 0 && (
                <details className="hero-research">
                  <summary><strong>View excluded inventory flows ({cutoffCodes.length} distinct identifiers)</strong></summary>
                  <ul>{cutoffCodes.map((code) => <li key={code}>{cutoffLabel(code)} <code>{code}</code></li>)}</ul>
                </details>
              )}
            </Banner>
          )}
          {mixedGwp && (!suitability || suitability.comparison_suitable || partialInventory) && (
            <p className="small">Mixed GWP bases: factors are not fully harmonized to a common global warming potential method. The reported totals remain method-dependent.</p>
          )}
          {illustrative && (
            <strong className="hero-illus">
              {notMobius === "Synthetic" ? (
                <><Term k="synthetic">Synthetic test data</Term>: not a MOBIUS result, do not quote.</>
              ) : (
                <><Term k="illustrative">Illustrative data</Term>: not MOBIUS results, do not quote.</>
              )}
            </strong>
          )}
          {researchScenario && (
            limitations.length > 0 ? (
              <details className="hero-research">
                <summary>
                  <strong>Internal research scenario (not production-validated)</strong>
                  <span>{limitations.length} {limitations.length === 1 ? "limitation" : "limitations"}: show</span>
                </summary>
                <ul>{limitations.map((item) => <li key={item}>{item}</li>)}</ul>
              </details>
            ) : (
              <p className="hero-research" style={{ margin: 0 }}>
                <strong>Internal research scenario (not production-validated):</strong>{" "}
                Internal research results are restricted to the authorized session.
              </p>
            )
          )}
        </div>
      )}

      {b.cached && <Banner tone="info" title="Cached historical results">These results replay saved snapshots.</Banner>}
      {((proxyHold && c?.comparable) || (breakevenRestricted && c?.comparable)) && (
        <div className="hero-notices">
          {proxyHold && c?.comparable && (
            <Banner tone="warning" title="Definitive ranking on hold for research-proxy inventories">
              This inventory relies on research proxies (foreign, generic or unpublished inputs). The API rates it for comparison, but definitive rankings and crossovers for such inventories await the scientific owner&apos;s approval. Totals and stage results are shown as calculated.
            </Banner>
          )}
          {breakevenRestricted && c?.comparable && (
            <Banner tone="warning" title="Definitive breakeven unavailable">
              A crossover distance is withheld because the evidence or method does not support it. The Break-even tab shows the reported fixed and per-km emissions and available reasons.
            </Banner>
          )}
        </div>
      )}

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
          {r0.fuel_boundary?.mode && !illustrative ? <span>{FUEL_BOUNDARY_LABEL[r0.fuel_boundary.mode]}</span> : <>
            <span>{s.blend}</span><span>Full chain {s.full_chain ? "on" : "off"}</span>
          </>}
          <span>{s.battery_replacement ? "One battery replacement" : "No battery replacement"}</span>
          <span className="hash">
            <Term k="dataset_version">{r0.dataset_version}</Term>
          </span>
          <span className="hash">{[...new Set(b.results.map((r) => ENGINE_LABEL[r.engine] ?? r.engine))].join(" · ")}</span>
          <span>
            {researchScenario
              ? "Climate change · research scenario"
              : (r0.hybrid_detail?.characterisation_method || r0.versions?.method)
                ? `Climate change (${r0.hybrid_detail?.characterisation_method || r0.versions.method})`
                : "Climate change · method unavailable"}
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
        <div className="overview-col">
          <TopInputs b={b} onAll={() => go("inputs")} />
          <BehindTotals b={b} />
        </div>
      </div>
    );
  return (
    <div className="overview-cols">
      <div className="overview-col">
        <LifecycleRibbon series={series} stale={stale} />
        <KeyFigures b={b} />
      </div>
      <div className="overview-col">
        {b.tornado ? <Tornado data={b.tornado} pairLabel={b.comparison?.run_ids?.map((id) => b.names[b.results.find((r) => r.run_id === id)?.variant_id ?? ""] ?? id).join(" − ")} /> : <TornadoPending />}
        <TopInputs b={b} onAll={() => go("inputs")} />
        <BehindTotals b={b} />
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
  if (b.comparison?.comparable && (scientificRestriction(b.results, b.comparison, "comparison") || scientificRestriction(b.results, b.comparison, "breakeven"))) {
    const reasons = [...new Set([...b.results.flatMap((r) => r.scientific_suitability?.reasons ?? []), ...(b.comparison.scientific_suitability?.reasons ?? []), ...(b.comparison.breakeven_unavailable_reason ? [b.comparison.breakeven_unavailable_reason] : [])])];
    return <BreakevenWithheld b={b} reasons={reasons} />;
  }
  if (!b.comparison?.comparable || !b.comparison.breakeven || !b.comparison.cumulative?.length || b.comparison.cumulative.some((series) => !series.points.length))
    return (
      <Panel>
        <Empty icon="chart" title="Break-even needs two comparable vehicles">
          Choose an electric and petrol vehicle with comparable runs.
        </Empty>
      </Panel>
    );
  return (
    <div className="chart-grid">
      <div className="span-2">
        <Breakeven data={b.comparison} names={b.names} colors={b.colors} lifetimeKm={b.results[0].lifetime_km} years={b.results[0].scenario.years} />
      </div>
      <p className="chart-caption span-2">
        <Icon name="info" />
        The curves show reported cumulative emissions by distance. A crossover can occur in either direction, occur multiple times, or fall outside the modeled lifetime.
      </p>
    </div>
  );
}

function Sensitivity({ b }: { b: RunBundle }) {
  if (b.sensitivityDeferred)
    return (
      <Panel>
        <Empty
          icon="bars"
          title="Sensitivity is not calculated automatically for this pair"
          action={b.requestSensitivity ? <button type="button" className="btn btn-glass" onClick={b.requestSensitivity}>Calculate exploratory sensitivity</button> : undefined}
        >
          The comparison is not scientifically suitable, so one-at-a-time ranges would only be exploratory.
        </Empty>
      </Panel>
    );
  if (b.comparison && b.tornadoPending)
    return (
      <div className="chart-grid">
        <div className="span-2">
          <TornadoPending rows={8} />
        </div>
      </div>
    );
  if (b.comparison && !b.tornado && b.tornadoEligible === false)
    return (
      <Panel>
        <Empty icon="bars" title="Sensitivity unavailable for this pair">
          Scientific limitations prevent automated sensitivity analysis for this comparison. Review the calculation evidence for details.
        </Empty>
      </Panel>
    );
  if (b.comparison && !b.tornado)
    return (
      <Panel>
        <Empty
          icon="bars"
          title="Sensitivity could not be calculated"
          action={b.retryTornado ? <button type="button" className="btn btn-glass" onClick={b.retryTornado}>Retry sensitivity</button> : undefined}
        >
          The engine did not return the one-at-a-time ranges for this pair. The result above is unaffected; retry or re-run to try again.
        </Empty>
      </Panel>
    );
  if (!b.comparison || !b.tornado)
    return (
      <Panel>
        <Empty icon="bars" title="Sensitivity needs two compatible runs">
          Choose two vehicles that share a compatible functional unit and calculation boundary.
        </Empty>
      </Panel>
    );
  return (
    <div className="chart-grid">
      {scientificRestriction(b.results, b.comparison, "comparison") && (
        <div className="span-2">
          <Banner tone="warning" title="Exploratory sensitivity">Scientific limitations apply to these modeled differences.</Banner>
        </div>
      )}
      <div className="span-2">
        <Tornado data={b.tornado} pairLabel={b.comparison?.run_ids?.map((id) => b.names[b.results.find((r) => r.run_id === id)?.variant_id ?? ""] ?? id).join(" − ")} />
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
  const { mode, internalAuthorized } = useData();
  const exportable = canExportResults(b.results, mode, internalAuthorized);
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
            {exportable && <button type="button" className="btn btn-glass btn-sm" onClick={() => downloadInputs(b)} title="Download every input of both runs, with stage, share, quality fields, source, run and snapshot hash">
              <Icon name="download" /> CSV
            </button>}
          </span>
        }
      >
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Stage</th>
                <th scope="col">Input</th>
                <th scope="col" className="r nowrap">Value</th>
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
                  <td className="r">{num(i.value)} {i.unit}</td>
                  <td className="r">{pct(i.share_of_total)}</td>
                  <td>
                    <QualityBadges quality={i.quality} hasSource={Boolean(i.source)} />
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

/**
 * Every exported row carries its own status: a CSV leaves the app without the on-screen banner, so
 * illustrative values must say "do not quote" in the file itself. Publication eligibility is the API's.
 */
function exportStatus(r: RunResult): [string, string] {
  const eligible = r.scientific_suitability?.publication_eligible;
  return [
    r.illustrative ? "ILLUSTRATIVE: not MOBIUS results, do not quote" : r.scenario_classification ?? "",
    eligible == null ? "" : eligible ? "yes" : "no",
  ];
}

/** Every input of every run in the bundle as one CSV: what each figure rests on, with run and snapshot hash. */
function downloadInputs(b: RunBundle) {
  const header = ["vehicle", "stage", "code", "input", "value", "unit", "share_of_total", "quality_labels", "verification", "source_publisher", "source_title", "source_locator", "source_url", "run_id", "snapshot_hash", "dataset_version", "data_status", "publication_eligible"];
  const body = b.results.flatMap((r) =>
    r.inputs.map((i) => [
      b.names[r.variant_id],
      STAGE_LABEL[i.stage],
      i.code,
      i.label,
      i.value,
      i.unit,
      i.share_of_total.toFixed(4),
      labelsFor(i.quality).join(" "),
      i.quality.verification,
      i.source?.publisher,
      i.source?.title,
      i.source?.locator,
      i.source && publicSourceUrl(i.source),
      r.run_id,
      r.snapshot_hash,
      r.dataset_version,
      ...exportStatus(r),
    ]),
  );
  downloadText(`mobius-run-inputs-${shortHash(b.results[0].snapshot_hash).replace(/\W+/g, "")}.csv`, toCsv(header, body));
}

function Assumptions({ b }: { b: RunBundle }) {
  const { mode, internalAuthorized } = useData();
  const exportable = canExportResults(b.results, mode, internalAuthorized);
  const overrides = b.results.flatMap((run) => Object.entries(run.scenario.overrides).map(([code, value]) => [
    run.run_id, run.snapshot_hash, run.dataset_version, code, value,
    run.scenario.user_assumptions.includes(code) ? "User assumption" : "Scenario override",
    ...exportStatus(run),
  ]));
  return <div className="chart-grid">
    {exportable && overrides.length > 0 && <div className="span-2">
      <button type="button" className="btn btn-glass btn-sm" onClick={() => downloadText(
        "mobius-snapshot-overrides.csv",
        toCsv(["run_id", "snapshot_hash", "dataset_version", "parameter_code", "value", "attribution", "data_status", "publication_eligible"], overrides),
      )}><Icon name="download" /> Scenario overrides CSV</button>
    </div>}
    {b.results.map((run) => {
      const s = run.scenario;
      return <Panel key={run.run_id} title={b.names[run.variant_id]} sub="Scenario saved with this run">
        <EvidenceList values={{
          Lifetime: `${km(s.lifetime_km)} over ${s.years} years`,
          Grid: GRID_LABEL[s.grid_scenario],
          "Fuel blend": s.blend,
          "Full chain requested": s.full_chain ? "Yes" : "No",
          ...(run.fuel_boundary?.mode && !run.illustrative ? { "Applied fuel boundary": FUEL_BOUNDARY_LABEL[run.fuel_boundary.mode] } : {}),
          ...(run.fuel_boundary?.ar6_edition ? { "Applied grid gas factors": AR6_EDITION_LABEL[run.fuel_boundary.ar6_edition] } : {}),
          "Battery replacements": s.battery_replacement,
          "Cell country": s.cell_country,
          Occupancy: s.occupancy,
          ...Object.fromEntries(Object.entries(s.overrides).map(([code, value]) => [
            code === "cast_al_recycled_share" ? "Cast-aluminium secondary share · sensitivity"
              : `${code} · ${s.user_assumptions.includes(code) ? "User assumption" : "Override"}`,
            code === "cast_al_recycled_share" ? pct(value, 0) : num(value),
          ])),
        }} />
        <p>See Data &amp; sources for the evidence attached to this result.</p>
      </Panel>;
    })}
  </div>;
}

// ------------------------------------------------------------------ canvas
export function ResultsCanvas({ onRun, onRerun, canRun, canRerun, running, hasVehicles, onEdit, snapshotRunIds }: { snapshotRunIds?: string[]; onRun: () => void; onRerun?: () => void; canRun: boolean; canRerun?: boolean; running: boolean; hasVehicles: boolean; onEdit?: (tab: "scenario" | "data" | "parameters") => void }) {
  const { state, stale: assessmentStale } = useAssessment();
  const stale = !snapshotRunIds && assessmentStale;
  const runIds = snapshotRunIds ?? state.runIds;
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((item) => item.value === params.get("tab"))?.value ?? "overview";
  const setTab = (v: Tab) =>
    setParams((prev) => {
      const n = new URLSearchParams(prev);
      n.set("tab", v);
      return n;
    }, { replace: true, state: snapshotRunIds ? { snapshotRunIds } : undefined });
  const bundle = useRunBundle(runIds);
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
            Select a vehicle from the active catalog to check coverage and run availability.
          </Empty>
        </Panel>
      </div>
    );
  if (runIds.length === 0)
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
  // Defense in depth for legacy sessions and unexpected API responses. Historical
  // routes deliberately use their explicit snapshot IDs, not the current selection.
  const unrelated = !snapshotRunIds && b && (
    b.results.length !== state.variantIds.length ||
    !state.variantIds.every((id) => b.results.some((r) => r.variant_id === id && r.dataset_version === state.scenario.dataset_version))
  );
  if (unrelated) return (
    <div className="results">
      <Panel>
        <Empty icon="refresh" title="Run the selected vehicles"
          action={<button className="btn btn-primary" onClick={onRun} disabled={!canRun || running}>Run scenario</button>}>
          Saved results belong to a different vehicle selection or dataset. They remain available in Reports.
          Run the current selection after resolving any missing inputs.
        </Empty>
      </Panel>
    </div>
  );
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
            <Link className="results-tabs-action" to="/app/reports" state={snapshotRunIds ? { snapshotRunIds } : undefined}>
              <Icon name="download" /> Assessment report
            </Link>
          </div>
          <AutoHeight className="results-panel-wrap">
          <div role="tabpanel" aria-label={TABS.find((t) => t.value === tab)?.label}>
            <SwapPanel id={tab} dir={TABS.findIndex((t) => t.value === tab) >= prevTab.current ? 1 : -1}>
              {tab === "overview" && <>
                <Overview b={b} stale={stale} go={setTab} />
                <Panel title="Calculation evidence" className="evidence-panel">
                  {b.results.map((run) => <details key={run.run_id} className="evidence-item" open={run.engine === "hybrid" || Boolean(run.validation_warnings?.length) || undefined}>
                    <summary>
                      {b.names[run.variant_id]}
                      {run.validation_mode && <span className="badge" style={{ marginLeft: 8 }}>{run.validation_mode}</span>}
                    </summary>
                    <RunLimitations run={run} />
                    {run.validation_warnings && run.validation_warnings.length > 0 && (
                      <ul className="be-reasons" aria-label="Validation warnings">
                        {run.validation_warnings.map((w, wi) => (
                          <li key={`${w.rule_code}-${w.field ?? wi}`}>
                            <strong>{w.severity}</strong> ({w.rule_code}): {w.message}
                          </li>
                        ))}
                      </ul>
                    )}
                    <HybridEvidence run={run} />
                  </details>)}
                </Panel>
              </>}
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

/**
 * A vehicle's lifecycle total as stage segments on one scale shared by every vehicle in the result,
 * starting at zero. Decorative: the total and every stage are stated in text and tables. Drawn only
 * when every stage is non-negative, so a length always means an amount.
 */
export function HeroScale({ r, max, order }: { r: RunResult; max: number; order: number }) {
  if (!(max > 0) || r.stages.some((st) => st.kg_co2e < 0)) return null;
  return (
    <span className="hero-scale" aria-hidden="true" style={{ ["--order" as string]: order }}>
      {r.stages.filter((st) => st.kg_co2e > 0).map((st) => (
        <i key={st.stage} title={`${STAGE_LABEL[st.stage]}: ${tonnes(st.kg_co2e)} t`} style={{ width: `${(st.kg_co2e / max) * 100}%`, background: `var(--stage-${st.stage})` }} />
      ))}
    </span>
  );
}

/**
 * When a definitive crossover is withheld: say why, and show the two quantities a break-even compares
 * (emissions before the first km, and emissions added per km) exactly as each run reported them.
 * No crossover distance is computed or drawn here.
 */
export function BreakevenWithheld({ b, reasons }: { b: RunBundle; reasons: string[] }) {
  const mainReasons = reasons.slice(0, 2);
  const additionalReasons = reasons.slice(2);
  return (
    <div className="chart-grid">
      <Panel className="span-2 be-inputs" title="What a break-even compares" sub="As each run reported them. The crossover itself is not calculated here until the evidence allows it.">
        <div className="be-cards">
          {b.results.map((r) => (
            <div key={r.run_id} className="be-card" style={{ ["--c" as string]: b.colors[r.variant_id] }}>
              <span className="be-name"><i aria-hidden="true" />{b.names[r.variant_id]}</span>
              <dl>
                <div><dt>Before the first km</dt><dd className="num">{tonnes(r.fixed_kg_co2e)} <small>t CO2e</small></dd></div>
                <div><dt>Added per km</dt><dd className="num">{num(r.per_km_kg_co2e * 1000, 0)} <small>g CO2e/km</small></dd></div>
              </dl>
            </div>
          ))}
        </div>
        <p className="small ink-3 be-explain">
          <Icon name="info" /> A vehicle that starts higher but adds less per km catches up after some distance. That distance is the break-even. It is reported only when the inventory and method support a definitive answer.
        </p>
      </Panel>
      <div className="span-2">
        <Banner tone="warning" title="Definitive breakeven unavailable">
          {mainReasons.length > 1 ? (
            <ul className="be-reasons">{mainReasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
          ) : (
            mainReasons[0] || "The inventory or characterization method does not support a definitive crossover."
          )}
          {additionalReasons.length > 0 && (
            <details className="be-details">
              <summary>More calculation details ({additionalReasons.length})</summary>
              <ul className="be-reasons">{additionalReasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
            </details>
          )}
        </Banner>
      </div>
    </div>
  );
}
