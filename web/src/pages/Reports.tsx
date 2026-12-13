import { useMemo, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link, useLocation } from "react-router-dom";
import { STAGES, type PublicSnapshot, type SourceRef } from "../api/types";
import { Page } from "../components/AppShell";
import { Icon } from "../components/Icon";
import { Banner, ErrorState, Panel, useNotMobiusWord } from "../components/ui";
import { outcomeText } from "../components/charts/Breakeven";
import { useAssessment } from "../context/AssessmentContext";
import { useData, useSource } from "../context/DataContext";
import { ApiError } from "../data/source";
import { canExportResults, publicSourceUrl, restrictedAnalysis } from "../lib/disclosure";
import { km, num, pct } from "../lib/format";
import { AR6_EDITION_LABEL, FU_LABEL, FUEL_BOUNDARY_LABEL, GRID_LABEL, STAGE_LABEL } from "../lib/labels";
import { FIELD_LABEL, VALUE_LABEL } from "../lib/quality";
import { useAsync } from "../lib/useAsync";
import { clearRecentRuns, readRecentRuns, type RecentRun } from "../lib/recentRuns";
import { EvidenceList, HybridEvidence, RunLimitations } from "./results/HybridEvidence";
import { readSnapshotIds } from "./results/snapshotNavigation";
import { researchProxyHold, scientificRestriction } from "./results/suitability";
import { useRunBundle, type RunBundle } from "./results/useRunBundle";
import "./report.css";

function ReportTable({ title, headings, rows }: { title: string; headings: string[]; rows: ReactNode[][] }) {
  return <div className="report-table">
    <table>
      <caption>{title}</caption>
      <thead><tr>{headings.map((heading, i) => <th key={i} scope="col">{heading}</th>)}</tr></thead>
      <tbody>{rows.map(([label, ...cells], i) => <tr key={i}>
        <th scope="row">{label}</th>{cells.map((cell, j) => <td key={j}>{cell ?? "Unavailable"}</td>)}
      </tr>)}</tbody>
    </table>
  </div>;
}

function Citation({ source, hash }: { source?: SourceRef | null; hash?: string }) {
  if (!source) return "No source supplied";
  const url = publicSourceUrl(source);
  return <span className="report-citation">{[source.title, source.publisher, source.edition, source.citation_key, source.locator, source.licence_code].filter(Boolean).join(" · ")}
    {hash && <><br />Document SHA-256 {hash}</>}
    {url && <><br /><a href={url}>{url}</a></>}
  </span>;
}

function AssessmentReport({ bundle: b, snapshots }: { bundle: RunBundle; snapshots: PublicSnapshot[] }) {
  const { results, comparison, tornado } = b;
  const names = results.map((run) => b.names[run.variant_id]);
  const illustrative = results.some((run) => run.illustrative);
  // A labelled test run on the live API is synthetic test data, not an illustrative mock: name it as the results page does.
  const notMobius = useNotMobiusWord() === "Synthetic" ? "SYNTHETIC TEST DATA" : "DEMO · ILLUSTRATIVE";
  const comparisonRestricted = scientificRestriction(results, comparison, "comparison");
  const breakevenRestricted = comparisonRestricted || scientificRestriction(results, comparison, "breakeven");
  const kg = (n?: number | null) => n == null ? undefined : num(n, 2);
  return <article className="assessment-report">
    <header>
      <p className="eyebrow">MOBIUS · {illustrative ? `${notMobius} · DO NOT QUOTE` : b.cached ? "CACHED · HISTORICAL" : "LIFECYCLE ASSESSMENT"}</p>
      <h2>{names.join(" vs ")}</h2>
      <p>Snapshot datasets {Array.from(new Set(results.map((run) => run.dataset_version))).join(" · ")}</p>
      <p>To reproduce, open MOBIUS Reports and load run IDs {results.map((run) => run.run_id).join(", ")}. Each run replays its pinned snapshot; the SHA-256 below identifies it.</p>
    </header>
    <section>
      <h3>Lifecycle comparison</h3>
      <ReportTable title="Emissions by stage (kg CO2e)" headings={["Lifecycle stage", ...names]} rows={[
        ...STAGES.map((stage) => [STAGE_LABEL[stage], ...results.map((run) =>
          run.hybrid_detail?.missing_stages?.includes(stage) ? "Missing" : kg(run.stages.find((row) => row.stage === stage)?.kg_co2e),
        )]),
        ["Lifecycle total before credits", ...results.map((run) => kg(run.total_kg_co2e))],
        ["Retirement credits (reported separately)", ...results.map((run) => kg(run.eol_credit_kg_co2e))],
      ]} />
      {comparison?.comparable && !comparisonRestricted
        ? <p>EV minus petrol lifecycle emissions {num(comparison.difference_kg_co2e, 2)} kg CO2e.</p>
        : <p>{comparisonRestricted ? "Scientific limitations prevent a definitive vehicle ranking." : "An EV versus petrol comparison is unavailable for these runs."}</p>}
      {comparisonRestricted && researchProxyHold(results, comparison) && <p>Definitive ranking on hold for research-proxy inventories. This inventory relies on research proxies (foreign, generic or unpublished inputs). The API rates it for comparison, but definitive rankings and crossovers for such inventories await the scientific owner's approval. Totals and stage results are shown as calculated.</p>}
      {comparison?.reasons?.length ? <ul>{comparison.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul> : null}
    </section>
    <section>
      <h3>Breakeven analysis</h3>
      {breakevenRestricted ? <p>Scientific limitations prevent a definitive breakeven assessment.</p>
        : comparison?.comparable && comparison.breakeven ? <>
          <p>{outcomeText(comparison.breakeven)}</p>
          {comparison.breakeven.d_star_km != null && <p>Reported crossover {km(comparison.breakeven.d_star_km)} ({comparison.breakeven.within_lifetime === true ? "within the modeled lifetime" : comparison.breakeven.within_lifetime === false ? "outside the modeled lifetime" : "lifetime relation unavailable"}).</p>}
          {!!comparison.breakeven.crossovers_km?.length && <p>Reported crossover distances {comparison.breakeven.crossovers_km.map((distance) => km(distance)).join(", ")}.</p>}
        </> : <p>Breakeven analysis is unavailable for these runs.</p>}
    </section>
    <section>
      <h3>Sensitivity analysis</h3>
      {tornado?.bars.length ? <>
        <p>Reported baseline difference {num(tornado.baseline_difference, 2)} kg CO2e. Each row varies one input at a time.</p>
        {comparisonRestricted && <p>Exploratory sensitivity. Scientific limitations apply to the comparison.</p>}
        <ReportTable title="Sensitivity ranges" headings={["Parameter", "Low input", "High input", "EV − petrol at low (kg CO2e)", "EV − petrol at high (kg CO2e)"]}
          rows={tornado.bars.map((row) => [row.label, `${num(row.low_value)} ${row.unit}`, `${num(row.high_value)} ${row.unit}`, kg(row.low_difference), kg(row.high_difference)])} />
      </> : <p>The API did not return sensitivity ranges for these runs.</p>}
      {!!tornado?.excluded?.length && <ReportTable title="Excluded parameters" headings={["Parameter", "Reason"]}
        rows={tornado.excluded.map((row) => [row.code, row.reason])} />}
      {!!tornado?.limitations?.length && <ul>{tornado.limitations.map((note) => <li key={note}>{note}</li>)}</ul>}
    </section>
    {results.map((run) => {
      const snapshot = snapshots.find((item) => item.run_id === run.run_id)?.snapshot;
      const v = snapshot?.variant ?? b.variants.find((variant) => variant.id === run.variant_id && variant.dataset_version === run.dataset_version);
      const s = run.scenario;
      const catalog = b.variants.find((variant) => variant.id === run.variant_id && variant.dataset_version === run.dataset_version);
      const hashes = new Map(snapshot?.source_documents?.map((doc) => [doc.source_id, doc.sha256]));
      const specRows = Object.entries(snapshot?.specifications ?? {}).map(([code, value]) => {
        const source = snapshot?.spec_sources?.[code];
        const quality = snapshot?.specification_metadata?.[code];
        return [
          code, source?.may_redistribute_values === false ? "Withheld" : value,
          snapshot?.specification_units?.[code],
          [quality?.verification, quality?.evidence_grade, quality?.derivation_status, quality?.source_observation_status].filter(Boolean).join(" · ") || "Unavailable",
          source?.may_redistribute_values === false ? "Withheld" : <Citation source={source} hash={hashes.get(source?.id ?? "")} />,
        ];
      });
      const paramRows = (snapshot?.applicable_parameter_codes ?? []).map((code) => {
        const def = snapshot?.parameter_defs?.[code];
        const source = snapshot?.source_refs?.[code];
        const restricted = def?.source_permissions?.display === false || source?.may_redistribute_values === false;
        return [
          def?.label ?? code,
          restricted ? "Withheld" : snapshot?.parameters?.[code],
          def?.unit,
          def?.verification,
          restricted ? "Withheld" : <Citation source={source} hash={hashes.get(source?.id ?? "")} />,
        ];
      });
      return <section key={run.run_id}>
        <h3>{b.names[run.variant_id]} · run record</h3>
        <h4>Vehicle specifications and scenario</h4>
        <EvidenceList values={{
          "Variant ID": run.variant_id,
          "Powertrain": v?.powertrain_code,
          "Model year": v?.model_year,
          "Kerb mass (kg)": v?.kerb_weight_kg,
          "Specifications on record": catalog?.has_specifications == null ? undefined : catalog.has_specifications ? "Available" : "Incomplete",
          "Functional unit": FU_LABEL[run.functional_unit],
          "Distance": km(s.lifetime_km),
          "Lifetime (years)": s.years,
          "Grid scenario": GRID_LABEL[s.grid_scenario],
          "Fuel blend": s.blend,
          "Full fuel chain requested": s.full_chain ? "Yes" : "No",
          "Occupancy": s.occupancy,
          "Battery replacements": s.battery_replacement,
          "Cell country": s.cell_country,
        }} />
        {specRows.length > 0
          ? <ReportTable title="Vehicle specifications pinned to the run" headings={["Specification", "Value", "Unit", "Evidence", "Citation"]} rows={specRows} />
          : <p>Further pinned vehicle specifications are unavailable for this report.</p>}
        {paramRows.length > 0 && <ReportTable title="Parameters pinned to the run" headings={["Parameter", "Value", "Unit", "Verification", "Citation"]} rows={paramRows} />}
        {Object.keys(s.overrides).length > 0 && <ReportTable title="Snapshot parameter overrides" headings={["Parameter code", "Value", "Basis"]}
          rows={Object.entries(s.overrides).map(([code, value]) => [code, num(value), s.user_assumptions.includes(code) ? "User assumption" : "Scenario override"])} />}
        <h4>Calculation provenance and limitations</h4>
        <EvidenceList values={{
          "Run ID": run.run_id,
          "Snapshot SHA-256": run.snapshot_hash,
          "Dataset version": run.dataset_version,
          "Calculation engine": run.engine,
          "Scenario classification": run.scenario_classification,
          "Characterization method": run.characterisation?.method_id ?? run.hybrid_detail?.characterisation_method ?? run.versions?.method,
          "Method edition": run.characterisation?.edition === "errata_2025" ? "2025 errata" : run.characterisation?.edition ?? undefined,
          "Method version": run.characterisation?.version ?? undefined,
          "Method approval": run.characterisation?.approval_status === "unknown" ? "Unavailable" : run.characterisation?.approval_status,
          "Fuel-cycle boundary": run.fuel_boundary?.mode ? FUEL_BOUNDARY_LABEL[run.fuel_boundary.mode] : undefined,
          "Grid gas factors": run.fuel_boundary?.ar6_edition ? AR6_EDITION_LABEL[run.fuel_boundary.ar6_edition] : undefined,
          ...(run.fuel_boundary ? { "Mixed GWP bases": run.fuel_boundary.mixed_gwp_disclosed ? "Disclosed" : "Not reported" } : {}),
          ...Object.fromEntries(Object.entries(run.versions).map(([key, value]) => [`Version · ${key}`, value])),
        }} />
        <RunLimitations run={run} />
        <HybridEvidence run={run} />
        <h4>Quality and source citations</h4>
        <EvidenceList values={Object.fromEntries(Object.entries(run.quality_shares.by_field).map(([field, shares]) => [
          FIELD_LABEL[field as keyof typeof FIELD_LABEL] ?? field,
          Object.entries(shares).map(([label, share]) => `${VALUE_LABEL[label] ?? label} ${pct(share)}`).join(" · "),
        ]))} />
        {run.inputs.length > 0
          ? <ReportTable title="Evidence linked to calculated inputs" headings={["Input", "Value", "Verification", "Citation and locator"]}
              rows={run.inputs.map((input) => [
                input.label, `${num(input.value, 4)} ${input.unit}`, input.quality.verification,
                <Citation source={input.source} hash={hashes.get(input.source?.id ?? "")} />,
              ])} />
          : <p>The API did not return input citations.</p>}
      </section>;
    })}
  </article>;
}

/** A typed run ID the API rejects or cannot find is an input problem, not an outage: say so. */
export function lookupError(error: Error, typed: boolean): Error {
  if (!typed || !(error instanceof ApiError)) return error;
  if (error.code === "VALIDATION_ERROR") return new ApiError(error.status, error.code, "This is not a valid run ID. Check the ID and try again.");
  if (error.code === "NOT_AVAILABLE") return new ApiError(error.status, error.code, "This database has no run with this ID that this session can open. A run is stored in the database that made it: check the ID, or open the MOBIUS site connected to that database.");
  return error;
}

export function Reports() {
  const { state, stale } = useAssessment();
  const { internalAuthorized, mode } = useData();
  const source = useSource();
  const location = useLocation();
  const [requested, setRequested] = useState<string[] | null>(() => {
    const ids = readSnapshotIds(location.state);
    return ids.length ? ids : null;
  });
  const [entry, setEntry] = useState("");
  const [entryError, setEntryError] = useState<string | null>(null);
  const ids = requested ?? state.runIds;
  const bundle = useRunBundle(ids);
  const b = bundle.data;
  const history = useAsync(async () => source.historicalRuns?.() ?? [], [source]);
  const [forgotten, setForgotten] = useState(0);
  // Re-read after each loaded bundle: opening a run adds it to the list.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const recent = useMemo(() => readRecentRuns(source.mode), [source.mode, bundle.data, forgotten]);
  const addRun = (id: string) => setEntry((prev) => [...new Set([...prev.split(/[\s,]+/).filter(Boolean), id])].join(", "));
  const exportable = b && canExportResults(b.results, mode, internalAuthorized) &&
    ![b.comparison, b.tornado].some((item) => item && restrictedAnalysis(item));
  const allowed = b && !bundle.loading && !bundle.error && exportable;
  const snapshotKey = allowed ? b.results.map((run) => `${run.run_id}:${run.snapshot_hash}`).join(",") : "";
  const snapshotLoad = useAsync(async () => {
    const checks = allowed && source.publicSnapshot ? await Promise.all(b.results.map(async (run) => {
      try {
        const item = await source.publicSnapshot!(run.run_id);
        const matches = item?.run_id === run.run_id && item.snapshot_hash === run.snapshot_hash &&
          item.snapshot?.variant_id === run.variant_id && item.snapshot.dataset_version === run.dataset_version &&
          item.snapshot.disclosure_scope === "public";
        return matches ? { run_id: run.run_id, item } : { run_id: run.run_id, problem: "its stored snapshot does not match this result" };
      } catch (error) {
        const status = error instanceof ApiError ? error.status : 0;
        return { run_id: run.run_id, problem: status === 404 ? "its snapshot was not found"
          : status === 401 || status === 403 ? "access to its snapshot was refused" : "its snapshot could not be read" };
      }
    })) : [];
    const items = checks.flatMap((check) => "item" in check && check.item ? [check.item] : []);
    const failures = checks.flatMap((check) => "problem" in check ? [{ run_id: check.run_id, problem: check.problem }] : []);
    return { key: snapshotKey, source, items, failures };
  }, [source, snapshotKey]);
  const snapshotReady = !source.publicSnapshot || (snapshotLoad.data?.key === snapshotKey && snapshotLoad.data.source === source);
  // Every result needs a matching public snapshot before a scientific report can leave the site.
  const provenanceFailures = snapshotReady && source.publicSnapshot ? snapshotLoad.data?.failures ?? [] : [];
  const provenanceVerified = !source.publicSnapshot ||
    (snapshotReady && provenanceFailures.length === 0 && (snapshotLoad.data?.items.length ?? 0) === (b?.results.length ?? -1));
  const printable = allowed && !b.tornadoPending && snapshotReady && provenanceVerified;
  const snapshots = snapshotReady ? snapshotLoad.data?.items ?? [] : [];
  return <Page title="Reports" crumbs={[{ to: "/", label: "MOBIUS" }, { label: "Reports" }]}>
    <Panel title="Lifecycle assessment report" sub="Print or save a PDF from a completed run.">
      <div className="row">
        <Link className={`btn ${ids.length ? "btn-glass" : "btn-primary"}`} to="/app?step=results">Open simulation results</Link>
        {requested && b && !bundle.loading && !bundle.error && <Link className="btn btn-glass" to="/app/snapshot" state={{ snapshotRunIds: ids }}>View snapshot charts</Link>}
        {allowed && <button className="btn btn-primary" type="button" disabled={!printable} onClick={() => window.print()}><Icon name="download" /> Print or save PDF</button>}
      </div>
      {mode !== "illustrative" && <form className="report-lookup" onSubmit={(event) => {
        event.preventDefault();
        const entered = [...new Set(entry.trim().split(/[\s,]+/).filter(Boolean))];
        if (entered.length > 2) {
          setEntryError(`Enter one or two run IDs. ${entered.length} were entered.`);
          return;
        }
        setEntryError(null);
        setRequested(entered);
      }}>
        <label htmlFor="report-run-ids">Historical run IDs</label>
        <div className="row"><input id="report-run-ids" value={entry} onChange={(event) => { setEntry(event.target.value); setEntryError(null); }}
          placeholder="One or two run IDs" aria-invalid={entryError ? true : undefined} aria-describedby={entryError ? "report-run-ids-error" : undefined} />
          <button className={`btn ${entry.trim() ? "btn-primary" : "btn-glass"}`} type="submit" disabled={!entry.trim()}>Load snapshot</button></div>
        {entryError && <p id="report-run-ids-error" className="field-error" role="alert">{entryError}</p>}
        {requested && state.runIds.length > 0 && <button type="button" className="link-btn" onClick={() => setRequested(null)}>Return to current runs</button>}
        {!!history.data?.length && <label>{mode === "live" ? "Public run on this server" : "Public cached run"}
          <select value="" onChange={(event) => addRun(event.target.value)}>
            <option value="">{mode === "live" ? "Choose a stored run" : "Choose a cached snapshot"}</option>
            {history.data.map((run) => <option key={run.id} value={run.id}>{run.dataset_version} · {run.id}</option>)}
          </select>
        </label>}
        <RecentRuns runs={recent} onAdd={addRun} onForget={() => { clearRecentRuns(source.mode); setForgotten((n) => n + 1); }} />
      </form>}
      {!ids.length && <ReportAnatomy />}
    </Panel>
    {ids.length > 0 && !b && !bundle.error && <p role="status">Loading assessment snapshot…</p>}
    {ids.length > 0 && bundle.error && <ErrorState error={lookupError(bundle.error, Boolean(requested))} onRetry={bundle.reload} />}
    {b?.results.length ? <>
      {!exportable
        ? <Banner tone="warning" title="Report export is restricted">A report requires publicly redistributable results and evidence. Internal research and runs with unknown or restricted disclosure permissions cannot be printed or exported.</Banner>
        : <>
          {stale && !requested && <Banner tone="warning" title="Earlier scenario">This report uses the saved run snapshot. Recent scenario edits apply when you run again.</Banner>}
          {allowed && !snapshotReady && <p role="status">Loading public snapshot evidence…</p>}
          {allowed && provenanceFailures.length > 0 && <Banner tone="warning" title="Print is off: provenance not verified">
            <ul>{provenanceFailures.map((failure) => <li key={failure.run_id}>Run {failure.run_id}: {failure.problem}.</li>)}</ul>
          </Banner>}
          {b.tornadoPending && <p role="status">Calculating sensitivity for the report…</p>}
          <div className="glass report-screen"><AssessmentReport bundle={b} snapshots={snapshots} /></div>
          {printable && createPortal(<div className="assessment-print"><AssessmentReport bundle={b} snapshots={snapshots} /></div>, document.body)}
        </>}
    </> : null}
  </Page>;
}

/**
 * Before there is a run: what a report will contain, as a blank sheet with the report's real section
 * order. No figures are shown, because there are none yet.
 */
const REPORT_PARTS: { title: string; what: string }[] = [
  { title: "Header", what: "Vehicles compared, snapshot datasets and the run IDs that reproduce it. Synthetic or illustrative data is named here." },
  { title: "Lifecycle comparison", what: "Totals and all seven stages per vehicle, with credits reported separately." },
  { title: "Breakeven analysis", what: "Where the lifecycle totals cross, when the evidence supports a definitive answer." },
  { title: "Sensitivity analysis", what: "The parameters that move the EV − petrol difference most, low and high." },
  { title: "Run record, per vehicle", what: "Specifications, scenario, provenance and limitations, the inputs used with their quality and citations (licence-restricted values withheld), and the snapshot SHA-256." },
];

/** Public runs this browser has opened, each with the dataset, engine and method it ran with. */
export function RecentRuns({ runs, onAdd, onForget }: { runs: RecentRun[]; onAdd: (id: string) => void; onForget: () => void }) {
  if (!runs.length) return null;
  return <div className="recent-runs">
    <div className="recent-runs-head">
      <h3>Recent runs in this browser</h3>
      <button type="button" className="link-btn" onClick={onForget}>Forget list</button>
    </div>
    <p className="small ink-3">Public runs opened here, newest first. A run keeps the dataset and engine it ran with. Add one or two to the lookup.</p>
    <div className="table-wrap" role="region" aria-label="Recent runs" tabIndex={0}>
      <table className="table recent-runs-table">
        <thead><tr><th scope="col">Vehicle</th><th scope="col">Dataset</th><th scope="col">Engine</th><th scope="col">Method</th><th scope="col">Opened</th><th scope="col"><span className="sr-only">Add</span></th></tr></thead>
        <tbody>{runs.map((run) => <tr key={run.id}>
          <th scope="row">{run.vehicle}<span className="small ink-3 mono" title={run.id}>{run.id.slice(0, 8)}</span></th>
          <td>{run.dataset_version}</td>
          <td>{run.engine}{run.engine_version && <span className="small ink-3">{run.engine_version}</span>}</td>
          <td>{run.method ?? "—"}</td>
          <td>{run.seen_at.slice(0, 10)}</td>
          <td><button type="button" className="link-btn" aria-label={`Add run ${run.id} (${run.vehicle}) to the lookup`} onClick={() => onAdd(run.id)}>Add</button></td>
        </tr>)}</tbody>
      </table>
    </div>
  </div>;
}

export function ReportAnatomy() {
  return (
    <div className="report-anatomy">
      <div className="report-anatomy-copy">
        <h3>No report yet</h3>
        <p>Run a scenario or open a saved public snapshot to create a report. Each report is built from stored runs, so anyone with the run IDs gets the same pages.</p>
      </div>
      <ol className="report-anatomy-sheet" aria-label="Sections of a report">
        {REPORT_PARTS.map((part, i) => (
          <li key={part.title} style={{ ["--i" as string]: i }}>
            <span className="report-anatomy-n" aria-hidden="true">{String(i + 1).padStart(2, "0")}</span>
            <span>
              <strong>{part.title}</strong>
              <span className="report-anatomy-what">{part.what}</span>
            </span>
            <span className="report-anatomy-lines" aria-hidden="true"><i /><i /><i /></span>
          </li>
        ))}
      </ol>
    </div>
  );
}
