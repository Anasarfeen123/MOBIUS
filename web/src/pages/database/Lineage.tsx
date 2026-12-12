import { useState } from "react";
import type { CorrectionSummary, DatasetDifference, DatasetVersion, RecordCounts, SourceDifference, SourceDifferenceSide } from "../../api/types";
import { ErrorState } from "../../components/ui";
import { useData } from "../../context/DataContext";
import { ApiError } from "../../data/source";
import { num } from "../../lib/format";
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

function Side({ side }: { side: SourceDifferenceSide }) {
  const value = side.withheld ? `Withheld (licence ${side.licence.code})`
    : side.value == null ? "No value"
    : `${num(side.value, 4)}${side.low != null || side.high != null ? ` (${side.low == null ? "?" : num(side.low, 4)}–${side.high == null ? "?" : num(side.high, 4)})` : ""} ${side.unit ?? ""}`;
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

function SourceComparison({ correction }: { correction: CorrectionSummary }) {
  const { source } = useData();
  const [pages, setPages] = useState<string[]>([""]);
  const load = useAsync(async () => {
    const items: SourceDifference[] = [];
    let next: string | null = null;
    for (const cursor of pages) {
      const page = await source!.correctionSourceDifferences!(correction.id, cursor || undefined);
      items.push(...page.items);
      next = page.next_cursor;
    }
    return { items, next };
  }, [source, correction.id, pages.join(",")]);
  if (load.error) return <Unavailable error={load.error} what="Source value comparisons" onRetry={load.reload} />;
  if (!load.data) return <p role="status">Comparing stored source values…</p>;
  const caveat = <p className="small ink-3">
    Stored parameters and exchanges matched across the two versions. Additions, deletions and ambiguous matches are not listed.
    Licence rights are today's. A listed change is not proof that this correction caused it.
  </p>;
  if (!load.data.items.length) return <>
    <p className="small">No matched parameter or exchange differs between {correction.old_dataset_version} and {correction.new_dataset_version}.</p>
    {caveat}
  </>;
  return <>
    <div className="table-wrap lineage-wrap lineage-compare" tabIndex={0} role="region" aria-label={`Source values changed by ${correction.code}`}>
      <table className="table">
        <caption>{correction.old_dataset_version} → {correction.new_dataset_version}</caption>
        <thead><tr><th scope="col">Record</th><th scope="col">Type</th><th scope="col">{correction.old_dataset_version}</th>
          <th scope="col">{correction.new_dataset_version}</th><th scope="col">Changed</th></tr></thead>
        <tbody>{load.data.items.map((d) => <tr key={`${d.previous.record_id}:${d.successor.record_id}`}>
          <th scope="row"><code>{recordName(d)}</code></th>
          <td>{recordType(d)}</td>
          <td><Side side={d.previous} /></td>
          <td><Side side={d.successor} /></td>
          <td>{changes(d.previous, d.successor)}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {load.data.next && <button type="button" className="btn btn-glass btn-sm" onClick={() => setPages((prev) => [...prev, load.data!.next!])}>More changed records</button>}
    {caveat}
  </>;
}

function CorrectionItem({ item }: { item: CorrectionSummary }) {
  const { source } = useData();
  const [open, setOpen] = useState(false);
  const comparable = Boolean(source?.correctionSourceDifferences && item.old_dataset_version && item.new_dataset_version);
  return <li>
    <code>{item.code}</code> · found {item.found_on} · {item.old_dataset_version ?? "no earlier version"} → {item.new_dataset_version ?? "not yet corrected in a version"} ·{" "}
    {item.has_resolution ? "resolution recorded" : "no resolution recorded"}
    {comparable && <>{" "}<button type="button" className="link-btn" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
      {open ? "Hide source values" : "Compare source values"}<span className="sr-only"> for {item.code}</span>
    </button></>}
    {open && <SourceComparison correction={item} />}
  </li>;
}

function Corrections({ version }: { version: string }) {
  const { source } = useData();
  const [pages, setPages] = useState<string[]>([""]);
  const load = useAsync(async () => {
    const all: CorrectionSummary[] = [];
    let next: string | null = null;
    for (const cursor of pages) {
      const page = await source!.corrections!(version, cursor || undefined);
      all.push(...page.items);
      next = page.next_cursor;
    }
    return { version, items: all, next };
  }, [source, version, pages.join(",")]);
  if (load.error) return <Unavailable error={load.error} what="Correction summaries" onRetry={load.reload} />;
  if (!load.data || load.data.version !== version) return <p role="status">Loading corrections…</p>;
  if (!load.data.items.length) return <p className="small">No corrections are recorded for {version}.</p>;
  return <>
    <ul className="lineage-corrections">
      {load.data.items.map((item) => <CorrectionItem key={item.id} item={item} />)}
    </ul>
    {load.data.next && <button type="button" className="btn btn-glass btn-sm" onClick={() => setPages((prev) => [...prev, load.data!.next!])}>More corrections</button>}
  </>;
}

/** Parent link, record differences from the parent, and correction summaries for the selected version. */
export function VersionLineage({ version: v }: { version: DatasetVersion }) {
  const { source, internalAuthorized } = useData();
  const diff = useAsync(async () => v.parent_label && source?.datasetDifferences
    ? { id: v.id, difference: await source.datasetDifferences(v.id) } : null, [source, v.id, v.parent_label]);
  if (v.parent_label === undefined && !source?.corrections) return null;
  return <section className="version-lineage" aria-label={`Dataset version ${v.label} lineage`}>
    <h3>Lineage and corrections</h3>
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
  </section>;
}
