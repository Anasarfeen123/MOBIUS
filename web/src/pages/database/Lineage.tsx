import { useCallback, useEffect, useRef, useState } from "react";
import type { CorrectionSummary, DatasetDifference, DatasetVersion, RecordCounts, SourceDifference, SourceDifferenceSide } from "../../api/types";
import { ErrorState } from "../../components/ui";
import { useData } from "../../context/DataContext";
import { ApiError } from "../../data/source";
import { useAsync } from "../../lib/useAsync";

/**
 * Empty, unknown and unauthorized stay distinct (database-frontend contract): a 404 means this API
 * does not offer the read or the session cannot see it, a 403 means research access is required.
 */
export function Unavailable({ error, what, onRetry }: { error: Error; what: string; onRetry?: () => void }) {
  if (error instanceof ApiError && (error.status === 404 || error.code === "NOT_AVAILABLE"))
    return <p className="small ink-3">{what} are not available: this API does not provide them, or they are not visible to this session.</p>;
  if (error instanceof ApiError && (error.status === 401 || error.status === 403))
    return <p className="small ink-3">{what} require internal research access.</p>;
  return <ErrorState error={error} onRetry={onRetry} />;
}

const COUNT_KEYS: (keyof RecordCounts)[] = ["added", "removed", "changed", "unchanged"];

function Differences({ difference: d }: { difference: DatasetDifference }) {
  return <>
    <div className="table-wrap lineage-wrap"><table className="table">
      <caption>Records in {d.dataset_version} compared with {d.base_dataset_version}, matched by code</caption>
      <thead><tr><th scope="col">Records</th>{COUNT_KEYS.map((key) => <th key={key} scope="col">{key[0].toUpperCase() + key.slice(1)}</th>)}</tr></thead>
      <tbody>
        {(["processes", "parameters"] as const).map((kind) => <tr key={kind}>
          <th scope="row">{kind === "processes" ? "Processes" : "Parameters"}</th>
          {COUNT_KEYS.map((key) => <td key={key} className="num">{d[kind][key]}</td>)}
        </tr>)}
      </tbody>
    </table></div>
    <p className="small ink-3">A changed process means its metadata changed. Exchange, composition and run changes are not counted here.</p>
  </>;
}

const recordName = (d: SourceDifference) => {
  if (d.kind === "parameter") return d.identity[0];
  const [process, direction, flow, , , provider] = d.identity;
  return `${process} · ${direction} ${flow}${provider ? ` from ${provider}` : ""}`;
};
// A reference flow sets the process's unit quantity: a change there is structural, not a corrected observation.
const recordType = (d: SourceDifference) =>
  d.kind === "parameter" ? "Parameter" : d.identity[3] === "true" ? "Reference flow (structural)" : "Inventory exchange";

/** Decimal places that print a stored number exactly (its shortest round-trip form), capped at 20. */
export function decimalsOf(n: number): number {
  if (!Number.isFinite(n)) return 0;
  const [mantissa, exponent] = String(Math.abs(n)).split("e");
  const fraction = (mantissa.split(".")[1] ?? "").length;
  return Math.min(20, Math.max(0, fraction - Number(exponent ?? 0)));
}

/**
 * Every stored quantity of one compared record, printed at one shared precision: enough decimals that
 * two different stored values never print the same (0.000001 and 0.000002 stay distinct), and the
 * same decimals for value, low and high on both sides so the columns compare digit for digit.
 */
export function sharedDecimals(sides: SourceDifferenceSide[]): number {
  return Math.max(0, ...sides.flatMap((side) => side.withheld ? [] : [side.value, side.low, side.high])
    .filter((v): v is number => v != null).map(decimalsOf));
}

export function exact(n: number, decimals: number): string {
  return new Intl.NumberFormat("en-GB", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(n);
}

function Side({ side, decimals }: { side: SourceDifferenceSide; decimals: number }) {
  const f = (n: number) => exact(n, decimals);
  const value = side.withheld ? `Withheld (licence ${side.licence.code})`
    : side.value == null ? "No value"
    : `${f(side.value)}${side.low != null || side.high != null ? ` (${side.low == null ? "?" : f(side.low)}–${side.high == null ? "?" : f(side.high)})` : ""} ${side.unit ?? ""}`;
  return <>
    <div>{value}</div>
    <div className="small ink-3">
      {side.withheld ? "Source withheld with the value" : side.citation
        ? <><code>{side.citation.citation_key}</code>{side.citation.locator ? ` · ${side.citation.locator}` : ""}</> : "No citation"}
      {" · "}{side.verification}
    </div>
  </>;
}

/** Which stored fields differ. Withheld sides are not compared value by value. */
function changes(a: SourceDifferenceSide, b: SourceDifferenceSide) {
  const out: string[] = [];
  if (a.withheld || b.withheld) out.push("values not comparable (withheld)");
  else {
    if (a.value !== b.value || a.low !== b.low || a.high !== b.high) out.push("value");
    if (a.unit !== b.unit) out.push("unit");
    if (a.citation?.id !== b.citation?.id) out.push("source");
    else if (a.citation?.locator !== b.citation?.locator) out.push("locator");
  }
  if (a.verification !== b.verification) out.push("verification");
  if (a.licence.code !== b.licence.code) out.push("licence");
  return out.length ? out.join(", ") : "other stored fields";
}

interface PagedState<T> {
  key: string;
  items: T[];
  next: string | null;
  /** The first page has arrived for this key. */
  ready: boolean;
  /** A page request is in flight. */
  loading: boolean;
  error: Error | null;
}

/**
 * A cursor-paged list that appends only the page it asked for. One request at a time: while a page
 * is loading, `loadMore` does nothing and `loading` lets the caller disable its button; a cursor is
 * never requested twice, and a reply for an earlier key (a different correction or version) or an earlier mount is dropped.
 */
export function usePagedList<T>(key: string, fetchPage: (cursor?: string) => Promise<{ items: T[]; next_cursor: string | null }>) {
  const empty = (k: string): PagedState<T> => ({ key: k, items: [], next: null, ready: false, loading: true, error: null });
  const [state, setState] = useState<PagedState<T>>(() => empty(key));
  const fetchRef = useRef(fetchPage);
  fetchRef.current = fetchPage;
  // Each reset (a new key, or a remount in StrictMode) starts a new generation; replies from an older one are dropped.
  const generation = useRef(0);
  const inFlight = useRef(false);
  const requested = useRef(new Set<string>());

  const request = useCallback((cursor: string) => {
    if (inFlight.current || requested.current.has(cursor)) return;
    inFlight.current = true;
    requested.current.add(cursor);
    const gen = generation.current;
    setState((prev) => ({ ...prev, loading: true, error: null }));
    fetchRef.current(cursor || undefined).then(
      (page) => {
        if (generation.current !== gen) return;
        inFlight.current = false;
        setState((prev) => ({ ...prev, items: [...prev.items, ...page.items], next: page.next_cursor, ready: true, loading: false }));
      },
      (e: unknown) => {
        if (generation.current !== gen) return;
        inFlight.current = false;
        // A failed cursor may be asked for again by Retry.
        requested.current.delete(cursor);
        setState((prev) => ({ ...prev, loading: false, error: e instanceof Error ? e : new Error(String(e)) }));
      },
    );
  }, []);

  useEffect(() => {
    generation.current += 1;
    inFlight.current = false;
    requested.current = new Set();
    setState(empty(key));
    request("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, request]);

  const current = state.key === key ? state : empty(key);
  return {
    ...current,
    loadMore: () => current.next && request(current.next),
    retry: () => request(current.ready ? current.next ?? "" : ""),
  };
}

function MoreButton({ list, label }: { list: { next: string | null; loading: boolean; ready: boolean; loadMore: () => void }; label: string }) {
  if (!list.ready || !list.next) return null;
  return <button type="button" className="btn btn-glass btn-sm" disabled={list.loading} aria-busy={list.loading || undefined} onClick={list.loadMore}>
    {list.loading ? "Loading…" : label}
  </button>;
}

export function SourceComparison({ correction }: { correction: CorrectionSummary }) {
  const { source } = useData();
  const load = usePagedList<SourceDifference>(correction.id, (cursor) => source!.correctionSourceDifferences!(correction.id, cursor));
  if (load.error && !load.ready) return <Unavailable error={load.error} what="Source value comparisons" onRetry={load.retry} />;
  if (!load.ready) return <p role="status">Comparing stored source values…</p>;
  const caveat = <p className="small ink-3">
    Stored parameters and exchanges matched across the two versions. Additions, deletions and ambiguous matches are not listed.
    Licence rights are today's. A listed change is not proof that this correction caused it.
  </p>;
  if (!load.items.length) return <>
    <p className="small">No matched parameter or exchange differs between {correction.old_dataset_version} and {correction.new_dataset_version}.</p>
    {caveat}
  </>;
  return <>
    <div className="table-wrap lineage-wrap lineage-compare" tabIndex={0} role="region" aria-label={`Source values changed by ${correction.code}`}>
      <table className="table">
        <caption>{correction.old_dataset_version} → {correction.new_dataset_version}</caption>
        <thead><tr><th scope="col">Record</th><th scope="col">Type</th><th scope="col">{correction.old_dataset_version}</th>
          <th scope="col">{correction.new_dataset_version}</th><th scope="col">Changed</th></tr></thead>
        <tbody>{load.items.map((d) => <tr key={`${d.previous.record_id}:${d.successor.record_id}`}>
          <th scope="row"><code>{recordName(d)}</code></th>
          <td>{recordType(d)}</td>
          <td className="num"><Side side={d.previous} decimals={sharedDecimals([d.previous, d.successor])} /></td>
          <td className="num"><Side side={d.successor} decimals={sharedDecimals([d.previous, d.successor])} /></td>
          <td>{changes(d.previous, d.successor)}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {load.error && <Unavailable error={load.error} what="More source value comparisons" onRetry={load.retry} />}
    <MoreButton list={load} label="More changed records" />
    {caveat}
  </>;
}

function CorrectionItem({ item }: { item: CorrectionSummary }) {
  const { source } = useData();
  const [open, setOpen] = useState(false);
  const comparable = Boolean(source?.correctionSourceDifferences &&
    (item.source_comparison === "paired" ||
      (item.source_comparison === undefined && item.old_dataset_version &&
        item.new_dataset_version && item.old_dataset_version !== item.new_dataset_version)));
  return <li>
    <code>{item.code}</code> · found {item.found_on} · {item.old_dataset_version ?? "no earlier version"} → {item.new_dataset_version ?? "not yet corrected in a version"} ·{" "}
    {item.has_resolution ? "resolution recorded" : "no resolution recorded"}
    {comparable && <>{" "}<button type="button" className="link-btn" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
      {open ? "Hide source values" : "Compare source values"}<span className="sr-only"> for {item.code}</span>
    </button></>}
    {item.source_comparison === "not_applicable" && <p className="small">Paired source comparison does not apply to this correction.</p>}
    {item.source_comparison === "unavailable" && <p className="small">Paired source comparison is unavailable for this session.</p>}
    {open && comparable && <SourceComparison correction={item} />}
  </li>;
}

export function Corrections({ version }: { version: string }) {
  const { source } = useData();
  const load = usePagedList<CorrectionSummary>(version, (cursor) => source!.corrections!(version, cursor));
  if (load.error && !load.ready) return <Unavailable error={load.error} what="Correction summaries" onRetry={load.retry} />;
  if (!load.ready) return <p role="status">Loading corrections…</p>;
  if (!load.items.length) return <p className="small">No corrections are recorded for {version}.</p>;
  return <>
    <ul className="lineage-corrections">
      {load.items.map((item) => <CorrectionItem key={item.id} item={item} />)}
    </ul>
    {load.error && <Unavailable error={load.error} what="More correction summaries" onRetry={load.retry} />}
    <MoreButton list={load} label="More corrections" />
  </>;
}

/** Parent link, record differences from the parent, and correction summaries for the selected version. */
export function VersionLineage({ version: v }: { version: DatasetVersion }) {
  const { source, internalAuthorized } = useData();
  const diff = useAsync(async () => v.parent_label && source?.datasetDifferences
    ? { id: v.id, difference: await source.datasetDifferences(v.id) } : null, [source, v.id, v.parent_label]);
  if (v.parent_label === undefined && !source?.corrections) return null;
  return <details className="version-lineage-disclosure">
    <summary>
      <span>Lineage and corrections</span>
      <span className="small ink-3">
        {v.parent_label ? `Derived from ${v.parent_label}` : v.parent_label === null ? "No parent version" : "Parent not provided"}
      </span>
    </summary>
    <section className="version-lineage" aria-label={`Dataset version ${v.label} lineage`}>
      {v.parent_label === undefined ? <p className="small ink-3">Parent version not provided by this API.</p>
        : v.parent_label === null ? <p className="small">No parent version is recorded for {v.label}.</p>
        : <>
          <p className="small">Derived from <code>{v.parent_label}</code>.</p>
          {diff.error ? <Unavailable error={diff.error} what="Differences from the parent version" onRetry={diff.reload} />
            : diff.data?.id === v.id ? <Differences difference={diff.data.difference} /> : <p role="status">Comparing with {v.parent_label}…</p>}
        </>}
      {source?.corrections && (internalAuthorized
        ? <Corrections version={v.label} />
        : <p className="small ink-3">Correction summaries require internal research access.</p>)}
    </section>
  </details>;
}
