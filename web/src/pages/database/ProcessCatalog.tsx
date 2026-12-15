import { useDeferredValue, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { STAGES, type CatalogObservation, type CatalogProcess } from "../../api/types";
import { Icon } from "../../components/Icon";
import { SkeletonRegion, TableSkeleton } from "../../components/Skeleton";
import { Empty, ErrorState, Panel, QualityBadges } from "../../components/ui";
import { useCatalog } from "../../context/CatalogContext";
import { useData } from "../../context/DataContext";
import { useInspector } from "../../context/InspectorContext";
import type { DataSource } from "../../data/source";
import { num } from "../../lib/format";
import { STAGE_LABEL, UNRESOLVED_MASS_FLOW } from "../../lib/labels";
import { isReferenceFlow } from "../../lib/observation";
import { labelsFor } from "../../lib/quality";
import { useAsync } from "../../lib/useAsync";
import "./evidence.css";

function CatalogPager({ total, cursors, next, setCursors }: {
  total: number; cursors: string[]; next: string | null; setCursors: (value: string[]) => void;
}) {
  return <div className="proc-pager small ink-3">
    <span role="status">{total} {total === 1 ? "match" : "matches"} · Page {cursors.length}</span>
    <div className="proc-pager-actions">
      <button type="button" className="btn btn-glass btn-sm" disabled={cursors.length === 1}
        onClick={() => setCursors(cursors.slice(0, -1))}>Previous page</button>
      <button type="button" className="btn btn-glass btn-sm" disabled={!next}
        onClick={() => next && setCursors([...cursors, next])}>Next page</button>
    </div>
  </div>;
}

type ObservationLoader = NonNullable<DataSource["observations"]>;
type ProcessLoader = NonNullable<DataSource["processes"]>;

const unresolvedMass = (code: string, unit: string, derivation: string) =>
  derivation === "cutoff" && unit === "kg" && code === UNRESOLVED_MASS_FLOW;

export type CitationState = "available" | "missing" | "withheld" | "structural";

/**
 * Where an observation's evidence stands, from what the API sends. #103's citation_status wins; older
 * APIs fall back to the embedded source. A reference flow without a citation is structural, not a gap.
 */
export function citationOf(row: CatalogObservation): CitationState {
  if (isReferenceFlow(row) && !row.source) return "structural";
  if (row.citation_status) return row.citation_status;
  return row.source ? "available" : "missing";
}

function CitationBadge({ row }: { row: CatalogObservation }) {
  const state = citationOf(row);
  if (state === "structural") return <span className="small ink-3">Not applicable · structural</span>;
  if (state === "withheld")
    return <span className="badge badge-neutral" title="The source's licence does not allow its citation to be shown here"><i /> Citation withheld</span>;
  if (state === "missing")
    return <span className="badge badge-source_required" title="The API links no source to this value"><i /> Citation missing</span>;
  return <span className="evidence-cited">
    <span className="badge badge-sourced"><i /> Cited</span>
    {row.source?.publisher && <span className="small ink-3">{row.source.publisher}</span>}
  </span>;
}

/** Counts for the rows on screen only: the API pages observations, so nothing here is a dataset total. */
export function evidenceCounts(rows: CatalogObservation[]) {
  const inventory = rows.filter((row) => !isReferenceFlow(row));
  const count = (test: (row: CatalogObservation) => boolean) => inventory.filter(test).length;
  return {
    inventory: inventory.length,
    reference: rows.length - inventory.length,
    cited: count((row) => citationOf(row) === "available"),
    missing: count((row) => citationOf(row) === "missing"),
    withheld: count((row) => citationOf(row) === "withheld"),
    verified: count((row) => row.quality.verification === "verified"),
    estimated: count((row) => row.quality.estimation_basis === "estimated"),
    proxy: count((row) => labelsFor(row.quality).some((label) => label === "PROXY" || label === "ADAPTED")),
    cutoff: count((row) => row.derivation_status === "cutoff"),
  };
}

/** Needs evidence: no visible citation, not yet verified by a curator, or a team estimate. */
export const needsEvidence = (row: CatalogObservation) =>
  !isReferenceFlow(row) && (citationOf(row) !== "available" || row.quality.verification !== "verified"
    || row.quality.estimation_basis === "estimated");

function EvidenceSummary({ rows, total }: { rows: CatalogObservation[]; total: number }) {
  const c = evidenceCounts(rows);
  const items: [string, number, string][] = [
    ["Cited", c.cited, "ok"], ["Citation missing", c.missing, "gap"], ["Citation withheld", c.withheld, "muted"],
    ["Verified", c.verified, "ok"], ["Estimated", c.estimated, "warn"], ["Foreign or generic origin", c.proxy, "warn"],
    ["Cut off", c.cutoff, "muted"],
  ];
  return <section className="evidence-summary" aria-label="Evidence on this page">
    <p className="evidence-summary-scope">
      Evidence on this page · {c.inventory} inventory {c.inventory === 1 ? "value" : "values"}
      {c.reference > 0 && <> and {c.reference} reference {c.reference === 1 ? "flow" : "flows"}</>} of {total}
    </p>
    <dl>{items.map(([label, n, tone]) => <div key={label} data-tone={n ? tone : "none"}>
      <dt>{label}</dt><dd>{n}</dd>
    </div>)}</dl>
  </section>;
}

function VerificationBadge({ value }: { value: CatalogProcess["verification"] }) {
  return value === "verified"
    ? <span className="badge badge-verified"><i /> Verified</span>
    : <span className="badge badge-unverified" title="Not yet read from the primary source by a curator"><i /> Unverified</span>;
}

function Observations({ process, load }: { process: CatalogProcess; load: ObservationLoader }) {
  const [cursors, setCursors] = useState([""]);
  const cursor = cursors.at(-1)!;
  const { inspect, close } = useInspector();
  const [gapsOnly, setGapsOnly] = useState(false);
  const { data, loading, error, reload } = useAsync(() => load(process.dataset_version, process.id, cursor), [load, process, cursor]);
  const rows = data ? (gapsOnly ? data.items.filter(needsEvidence) : data.items) : [];
  return <Panel title={`Observations · ${process.name}`} sub="Evidence for each value: quality labels, citation and treatment.">
    {loading ? (
      <SkeletonRegion label="Loading observations">
        <p role="status" className="small ink-3">Loading observations…</p>
        <TableSkeleton rows={5} />
      </SkeletonRegion>
    ) : error ? <ErrorState error={error} onRetry={reload} />
      : !data?.items.length ? <Empty icon="database" title="No observations available">No observations are recorded for this process.</Empty> : <>
        <EvidenceSummary rows={data.items} total={data.total} />
        <label className="evidence-filter">
          <input type="checkbox" checked={gapsOnly} onChange={(e) => setGapsOnly(e.target.checked)} />
          Only values that still need evidence (this page): citation missing or withheld, unverified, or estimated
        </label>
        {!rows.length ? <p role="status">Every inventory value on this page is cited, verified and not estimated.</p> :
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Process observations">
          <table className="table evidence-table">
            <thead><tr><th scope="col">Flow</th><th scope="col">Value</th><th scope="col">Treatment</th><th scope="col">Quality</th><th scope="col">Citation</th><th scope="col">Evidence</th></tr></thead>
            <tbody>{rows.map((row) => { const reference = isReferenceFlow(row); return <tr key={row.id} className={reference ? "obs-reference" : undefined}>
              <th scope="row">{unresolvedMass(row.code, row.unit, row.derivation_status)
                ? "Unresolved composition mass" : row.code}
                {reference && <span className="badge badge-structural" title="Defines the process's unit quantity; structural, not a measured observation" style={{ marginLeft: 8 }}>Reference flow</span>}</th>
              <td>{row.withheld ? "Withheld (licence)" : row.value == null ? "—" : `${num(row.value, 3)} ${row.unit}`}{reference && <span className="obs-reference-unit"> · the unit the process is expressed in</span>}</td>
              <td>{reference
                // A reference flow's recorded status is the process's, not evidence of a measurement of this flow.
                ? <>Structural · not an observation<span className="small ink-3 obs-inherited">Process record: {row.derivation_status}, {row.quality.verification}</span></>
                : row.derivation_status === "cutoff" ? "Cut off · emissions excluded" : row.derivation_status}</td>
              <td>{reference ? <span className="small ink-3">Process record</span> : <QualityBadges quality={row.quality} hasSource={Boolean(row.source)} />}</td>
              <td><CitationBadge row={row} /></td>
              <td><button className="link-btn" onClick={() => inspect({ kind: "observation", observation: row })}>
                Inspect<span className="sr-only"> {row.code}</span>
              </button></td>
            </tr>; })}</tbody>
          </table>
        </div>}
        <CatalogPager total={data.total} cursors={cursors} next={data.next_cursor} setCursors={(value) => { close(); setCursors(value); }} />
      </>}
  </Panel>;
}

function LiveProcessCatalog({ version, load, observations }: { version: string; load: ProcessLoader; observations: ObservationLoader }) {
  // ?process=<code> arrives from a composition line: search for that process and open its observations.
  const [params] = useSearchParams();
  const linked = params.get("process") ?? "";
  const [query, setQuery] = useState(linked);
  const [opened, setOpened] = useState(false);
  const q = useDeferredValue(query.trim());
  const [category, setCategory] = useState("");
  const [verification, setVerification] = useState("");
  const [sort, setSort] = useState("code");
  const [cursors, setCursors] = useState([""]);
  const [process, setProcess] = useState<CatalogProcess | null>(null);
  const { close } = useInspector();
  const cursor = cursors.at(-1)!;
  const { data, loading, error, reload } = useAsync(async () => {
    const page = await load(version, { q, category, verification, sort, cursor });
    return { ...page, items: page.items.filter((item) => item.dataset_version === version) };
  }, [load, version, q, category, verification, sort, cursor]);
  const goTo = (value: string[]) => { close(); setProcess(null); setCursors(value); };
  useEffect(() => {
    if (opened || !linked || !data) return;
    setOpened(true);
    const match = data.items.find((item) => item.code === linked);
    if (match) setProcess(match);
  }, [opened, linked, data]);

  const filtered = Boolean(query.trim() || category || verification || sort !== "code");
  const clearFilters = () => { setQuery(""); setCategory(""); setVerification(""); setSort("code"); goTo([""]); };

  return <div className="stack-lg">
    <Panel title="Lifecycle processes" sub={version}>
      <div className="proc-toolbar">
        <div className="search-wrap proc-search">
          <Icon name="search" />
          <input className="input input-search" type="search" placeholder="Search processes" aria-label="Search processes"
            value={query} onChange={(e) => { setQuery(e.target.value); goTo([""]); }} />
        </div>
        <label className="proc-field"><span>Stage</span><select className="input" value={category} onChange={(e) => { setCategory(e.target.value); goTo([""]); }}>
          <option value="">All stages</option>
          {STAGES.map((stage) => <option key={stage} value={stage}>{STAGE_LABEL[stage]}</option>)}
        </select></label>
        <label className="proc-field"><span>Verification</span><select className="input" value={verification} onChange={(e) => { setVerification(e.target.value); goTo([""]); }}>
          <option value="">All records</option><option value="verified">Verified</option><option value="unverified">Unverified</option>
        </select></label>
        <label className="proc-field"><span>Sort</span><select className="input" value={sort} onChange={(e) => { setSort(e.target.value); goTo([""]); }}>
          <option value="code">Process code</option><option value="name">Name</option><option value="stage">Stage</option>
          <option value="verification">Verification</option>
        </select></label>
        {filtered && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={clearFilters}>
            <Icon name="x" /> Clear filters
          </button>
        )}
      </div>
      {loading || q !== query.trim() ? (
        <SkeletonRegion label="Loading processes">
          <p role="status" className="small ink-3">Loading processes…</p>
          <TableSkeleton rows={6} />
        </SkeletonRegion>
      ) : error ? <ErrorState error={error} onRetry={reload} />
        : !data?.items.length ? (
          <Empty icon="search" title="No processes match this version and filter">
            {filtered ? <>Try another search or <button type="button" className="link-btn" onClick={clearFilters}>clear the filters</button>.</> : "No processes are listed for this dataset version."}
          </Empty>
        ) : <>
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Lifecycle processes table">
            <table className="table proc-table">
              <thead><tr><th scope="col">Process</th><th scope="col">Stage</th><th scope="col">Verification</th><th scope="col">GWP basis</th><th scope="col">Boundary</th><th scope="col">Inventory</th></tr></thead>
              <tbody>{data.items.map((item) => <tr key={item.id} data-selected={item.id === process?.id || undefined}>
                <th scope="row">{item.name}<span className="proc-code" title={item.code}>{item.code}</span></th>
                <td className="nowrap">{item.stage ? STAGE_LABEL[item.stage] : "—"}</td>
                <td className="nowrap"><VerificationBadge value={item.verification} /></td>
                <td className="proc-gwp">{item.gwp_set || "—"}</td>
                <td className="nowrap">{item.boundary.replaceAll("_", " ")}</td>
                <td className="nowrap"><button type="button" className="btn btn-glass btn-sm" aria-expanded={item.id === process?.id}
                  onClick={() => { close(); setProcess(item.id === process?.id ? null : item); }}>
                  {item.id === process?.id ? "Hide observations" : "View observations"}<span className="sr-only"> for {item.name}</span>
                </button></td>
              </tr>)}</tbody>
            </table>
          </div>
          <CatalogPager total={data.total} cursors={cursors} next={data.next_cursor} setCursors={goTo} />
        </>}
    </Panel>
    {process && <Observations key={process.id} process={process} load={observations} />}
  </div>;
}

export function ProcessCatalog() {
  const { selectedVersion, loading, versionsError } = useCatalog();
  const { source, mode } = useData();
  if (versionsError) return <Panel title="Lifecycle processes"><p>{versionsError}</p></Panel>;
  if (source?.processes && source.observations && selectedVersion)
    return <LiveProcessCatalog key={selectedVersion} version={selectedVersion} load={source.processes} observations={source.observations} />;
  return <Panel title="Lifecycle processes">
    {loading ? <p role="status">Loading datasets…</p> : <p>{mode === "live"
      ? "Choose an available dataset version to browse processes."
      : "The process and observation catalog requires a live API."}</p>}
  </Panel>;
}
