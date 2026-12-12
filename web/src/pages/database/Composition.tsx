import { Link } from "react-router-dom";
import { useState } from "react";
import type { CompositionLine, CompositionPage, Variant } from "../../api/types";
import { useData } from "../../context/DataContext";
import { useInspector } from "../../context/InspectorContext";
import { num, pct } from "../../lib/format";
import { displayName } from "../../lib/names";
import { useAsync } from "../../lib/useAsync";
import { Unavailable } from "./Lineage";

const kg = (value: number | null) => value == null ? null : `${num(value, 1)} kg`;

function massCell(line: CompositionLine) {
  if (line.withheld) return "Withheld";
  if (line.mass_kg == null) return "Not recorded";
  const range = line.mass_low_kg != null && line.mass_high_kg != null ? ` (${num(line.mass_low_kg, 1)}–${num(line.mass_high_kg, 1)})` : "";
  return `${num(line.mass_kg, 1)} kg${range}`;
}

/** The mass balance exactly as the API states it. Null stays unknown and is never shown as zero. */
function Balance({ page: p }: { page: CompositionPage }) {
  const withheld = p.items.some((line) => line.withheld);
  const cutoff = p.unresolved_material_cutoff == null ? "Unknown"
    : p.unresolved_material_cutoff ? `Yes${p.unresolved_material_kg != null ? ` · ${num(p.unresolved_material_kg, 1)} kg` : ""}`
    : "No marker on the database root (not a completeness check of the whole graph)";
  return <dl className="version-readiness" aria-label="Mass balance">
    <div><dt>Kerb weight</dt><dd>{kg(p.kerb_weight_kg) ?? "Not recorded"}</dd></div>
    <div><dt>Composition total</dt><dd>{kg(p.composition_kg) ?? (withheld ? "Unavailable: a component mass is withheld" : p.total ? "Unavailable: a component mass is missing or its licence does not allow it to be summed" : "No composition lines")}</dd></div>
    {/* The API needs a composition total and permission to transform the kerb mass to compare them. */}
    <div><dt>Mass balance</dt><dd>{p.relative_error == null ? "Not evaluated: a total or a permitted kerb mass is unavailable"
      : `${pct(p.relative_error, 1)} difference · ${p.within_tolerance == null ? "tolerance unknown" : p.within_tolerance ? "within the 3% tolerance" : "outside the 3% tolerance"}`}</dd></div>
    <div><dt>Unresolved material cut-off</dt><dd>{cutoff}</dd></div>
  </dl>;
}

export function CompositionPanel({ variant }: { variant: Variant }) {
  const { source } = useData();
  const { inspect } = useInspector();
  const [cursors, setCursors] = useState<string[]>([""]);
  const load = useAsync(async () => {
    const pages: CompositionPage[] = [];
    for (const cursor of cursors) pages.push(await source!.composition!(variant.id, cursor || undefined));
    return { id: variant.id, first: pages[0], items: pages.flatMap((page) => page.items), next: pages.at(-1)!.next_cursor };
  }, [source, variant.id, cursors.join(",")]);
  const name = displayName(variant);
  return <section aria-live="polite" aria-label={`${name} composition`} className="stack">
    <h3>{name} · composition and mass balance</h3>
    {load.error ? <Unavailable error={load.error} what="Composition records" onRetry={load.reload} />
      : !load.data || load.data.id !== variant.id ? <p role="status">Loading composition…</p>
      : <>
        <Balance page={{ ...load.data.first, items: load.data.items }} />
        {load.data.items.length === 0 ? <p className="small">No composition lines are recorded for this vehicle in {load.data.first.dataset_version}.</p>
          : <div className="table-wrap" tabIndex={0} role="region" aria-label={`${name} composition lines`}>
            <table className="table">
              <thead><tr>{["Component", "Material", "Mass", "Basis", "Origin", "Locator", "Evidence"].map((col) => <th key={col} scope="col">{col}</th>)}</tr></thead>
              <tbody>{load.data.items.map((line) => <tr key={line.id}>
                <th scope="row">{line.component}</th>
                <td><Link to={`/app/database?view=processes&process=${encodeURIComponent(line.material_code)}`}>{line.material_name}</Link> <code className="small">{line.material_code}</code></td>
                <td className="num">{massCell(line)}</td>
                <td>{line.basis}</td><td>{line.origin}</td>
                <td>{line.withheld ? "Withheld" : line.locator ?? "None recorded"}</td>
                <td><button type="button" className="link-btn" onClick={() => inspect({ kind: "composition", line, datasetVersion: load.data!.first.dataset_version, variantName: name })}>
                  Inspect<span className="sr-only"> {line.component}</span></button></td>
              </tr>)}</tbody>
            </table>
          </div>}
        <p role="status" className="small ink-3">{load.data.items.length} of {load.data.first.total} composition lines</p>
        {load.data.next && <button type="button" className="btn btn-glass btn-sm" onClick={() => setCursors((prev) => [...prev, load.data!.next!])}>More composition lines</button>}
      </>}
  </section>;
}
