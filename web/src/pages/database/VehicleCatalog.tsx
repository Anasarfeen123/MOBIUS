import { useDeferredValue, useMemo, useState } from "react";
import type { Variant } from "../../api/types";
import { Panel, ErrorState } from "../../components/ui";
import { useCatalog } from "../../context/CatalogContext";
import { useData } from "../../context/DataContext";
import { useAsync } from "../../lib/useAsync";
import { FU_LABEL } from "../../lib/labels";
import { displayName } from "../../lib/names";
import { LiveSource } from "../../data/source";
import { OwnerCatalogue } from "./OwnerCatalogue";
import { CompositionPanel } from "./Composition";

const PAGE_SIZE = 40;
const catalogLabel = (v: Variant) => [v.make, displayName(v), v.variant].filter(Boolean).join(" · ");

export function VehicleCatalog() {
  const cat = useCatalog();
  const { mode, source, productionCalculations, researchCalculations, syntheticCalculations, internalAuthorized } = useData();
  const [query, setQuery] = useState("");
  const needle = useDeferredValue(query.trim().toLowerCase());
  const [filter, setFilter] = useState("all");
  const [order, setOrder] = useState("name");
  const [page, setPage] = useState(0);
  const [coverageVariant, setCoverageVariant] = useState<Variant | null>(null);
  const [compositionVariant, setCompositionVariant] = useState<Variant | null>(null);
  const composition = Boolean(source?.composition);
  const version = cat.versions.find((item) => item.label === cat.selectedVersion);
  const check = useAsync(async () => {
    if (!coverageVariant || coverageVariant.dataset_version !== cat.selectedVersion || !source) return null;
    const coverage = await source.coverage(coverageVariant.id, undefined, cat.selectedVersion ?? undefined);
    if (coverage.dataset_version && coverage.dataset_version !== cat.selectedVersion) {
      throw new Error("Vehicle details belong to another dataset.");
    }
    return { coverage, id: coverageVariant.id };
  }, [source, coverageVariant, cat.selectedVersion]);

  const rows = useMemo(() => {
    const variants = (cat.data?.variants ?? []).filter((v) => !cat.selectedVersion || v.dataset_version === cat.selectedVersion);
    const unique = new Map(variants.map((variant) => [variant.id, variant]));
    return [...unique.values()].filter((v) =>
      `${catalogLabel(v)} ${v.powertrain_code} ${v.model_year ?? ""} ${v.vehicle_identity_id ?? ""}`.toLowerCase().includes(needle) &&
      (filter === "all" || (filter === "linked" ? v.has_product_system === true : v.has_product_system !== true)),
    ).sort((a, b) => order === "year" ? (b.model_year ?? -1) - (a.model_year ?? -1) : catalogLabel(a).localeCompare(catalogLabel(b)));
  }, [cat.data?.variants, cat.selectedVersion, needle, filter, order]);

  const eligible = version && !version.research_reference_only && version.status !== "retired" &&
    (version.is_synthetic ? syntheticCalculations : version.status === "published"
      ? version.production_eligible && productionCalculations
      : version.research_eligible && researchCalculations);
  const offset = Math.min(page, Math.max(0, Math.ceil(rows.length / PAGE_SIZE) - 1)) * PAGE_SIZE;

  return <div className="stack-lg vehicle-catalog">
    {mode === "live" && internalAuthorized && source instanceof LiveSource && <OwnerCatalogue source={source} />}
    <Panel title={mode === "live" ? "Live vehicle catalog" : mode === "cached" ? "Cached vehicle catalog" : "Illustrative vehicle catalog"}>
      <div className="row database-toolbar">
        <label>Search vehicles <input className="input" type="search" value={query} onChange={(event) => { setQuery(event.target.value); setPage(0); }} /></label>
        <label>Coverage <select className="input" value={filter} onChange={(event) => { setFilter(event.target.value); setPage(0); }}>
          <option value="all">All vehicles</option>
          <option value="linked">Linked product systems</option>
          <option value="metadata">Metadata only or unknown</option>
        </select></label>
        <label>Sort <select className="input" value={order} onChange={(event) => { setOrder(event.target.value); setPage(0); }}>
          <option value="name">Vehicle name</option><option value="year">Newest model year</option>
        </select></label>
      </div>
      {cat.loading ? <p role="status">Loading vehicles…</p> : cat.error ? <ErrorState error={cat.error} onRetry={cat.reload} />
        : cat.data?.catalogueError ? <p role="status">{cat.data.catalogueError}</p>
        : !rows.length ? <p>No vehicles match this version and filter.</p> : <>
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Vehicle coverage table">
            <table className="table">
              <thead><tr>{["Vehicle", "Powertrain", "Functional unit", "Specifications", "Coverage", ...(composition ? ["Composition"] : [])].map((col) => <th key={col} scope="col">{col}</th>)}</tr></thead>
              <tbody>{rows.slice(offset, offset + PAGE_SIZE).map((v) => <tr key={v.id} data-vehicle-identity={v.vehicle_identity_id}>
                <th scope="row">{catalogLabel(v)} {v.model_year ?? ""}{v.vehicle_identity_id && <details className="small ink-3"><summary>Vehicle identity</summary><code>{v.vehicle_identity_id}</code></details>}</th>
                <td>{v.powertrain_code}</td><td>{FU_LABEL[v.functional_unit]}</td>
                <td>{v.has_specifications ? "On record" : v.has_specifications === false ? "Incomplete" : "Unknown"}</td>
                <td>{version?.research_reference_only || v.has_product_system === false ? "Metadata only"
                  : v.has_product_system && eligible ? <button className="link-btn" onClick={() => setCoverageVariant(v)}>Check coverage<span className="sr-only"> for {displayName(v)}</span></button>
                  : v.has_product_system ? "Linked · execution unavailable" : "Coverage unavailable"}</td>
                {composition && <td><button className="link-btn" onClick={() => setCompositionVariant(v)}>Composition<span className="sr-only"> of {displayName(v)}</span></button></td>}
              </tr>)}</tbody>
            </table>
          </div>
          <div className="row">
            <p role="status">{offset + 1}–{Math.min(offset + PAGE_SIZE, rows.length)} of {rows.length} vehicles</p>
            <button className="btn btn-glass btn-sm" disabled={offset === 0} onClick={() => setPage(offset / PAGE_SIZE - 1)}>Previous vehicles</button>
            <button className="btn btn-glass btn-sm" disabled={offset + PAGE_SIZE >= rows.length} onClick={() => setPage(offset / PAGE_SIZE + 1)}>Next vehicles</button>
          </div>
        </>}
      {composition && compositionVariant?.dataset_version === cat.selectedVersion && <CompositionPanel key={compositionVariant.id} variant={compositionVariant} />}
      {coverageVariant?.dataset_version === cat.selectedVersion && <section aria-live="polite">
        <h3>{displayName(coverageVariant)} · baseline coverage</h3>
        {check.loading ? <p>Checking coverage…</p> : check.error ? <ErrorState error={check.error} onRetry={check.reload} />
          : check.data?.id === coverageVariant.id && <>
            {check.data.coverage.complete
              ? <p>Calculation-ready for the checked baseline. Scenario changes may introduce additional gaps.</p>
              : <ul>{check.data.coverage.gaps.map((gap) => <li key={gap.code}>{gap.label} · {gap.reason}</li>)}</ul>}
            {check.data.coverage.product_system && <p>Product system: {check.data.coverage.product_system.engine}
              {" · "}{check.data.coverage.product_system.characterisation}</p>}
            {!!check.data.coverage.specifications?.length && <details>
              <summary>Recorded vehicle specifications</summary>
              <dl>{check.data.coverage.specifications.map((spec) => <div key={spec.code}>
                <dt>{spec.code.replaceAll("_", " ")}</dt>
                <dd>{spec.withheld ? "Withheld by source policy" : spec.value === null ? "Unavailable" : `${spec.value} ${spec.unit ?? ""}`}
                  {spec.evidence_grade && ` · ${spec.evidence_grade.replaceAll("_", " ")}`}
                  {spec.locator && ` · ${spec.locator}`}</dd>
              </div>)}</dl>
            </details>}
          </>}
      </section>}
    </Panel>
  </div>;
}
