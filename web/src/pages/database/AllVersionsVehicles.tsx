import { useDeferredValue, useMemo, useState } from "react";
import type { DatasetVersion, Variant } from "../../api/types";
import { Icon } from "../../components/Icon";
import { SkeletonRegion, TableSkeleton } from "../../components/Skeleton";
import { Empty, ErrorState } from "../../components/ui";
import { useCatalog } from "../../context/CatalogContext";
import { useData } from "../../context/DataContext";
import type { DataSource } from "../../data/source";
import { POWERTRAIN_SHORT } from "../../lib/labels";
import { displayName } from "../../lib/names";
import { useAsync } from "../../lib/useAsync";
import { datasetKind, KIND_LABEL } from "./DatasetInventory";
import "./all-versions.css";

const PAGE = 100;
const CONCURRENCY = 4;

export interface VersionRow {
  vehicle: Variant;
  version: DatasetVersion;
  /** Versions newer than this one that hold the same vehicle. */
  newerCopies: number;
}

export interface AllVersionsResult {
  rows: VersionRow[];
  failed: { label: string; message: string }[];
}

/** Same make, model, variant, powertrain and model year: the same vehicle recorded in another version. */
export const vehicleKey = (v: Variant) =>
  [v.make, v.model, v.variant, v.powertrain_code, v.model_year ?? ""].map((part) => String(part).trim().toLowerCase()).join("|");

/**
 * Reads each version's own vehicle list and puts them side by side. Nothing is merged:
 * every row keeps the version it came from, and versions are never mixed inside a run.
 */
export async function loadAllVersions(source: DataSource, versions: DatasetVersion[]): Promise<AllVersionsResult> {
  const wanted = versions.filter((v) => v.variant_count !== 0);
  const perVersion = new Map<string, Variant[]>();
  const failed: AllVersionsResult["failed"] = [];
  let next = 0;
  const worker = async () => {
    while (next < wanted.length) {
      const version = wanted[next++];
      try {
        const list = await source.variants(undefined, version.label);
        perVersion.set(version.label, list.filter((v) => v.dataset_version === version.label));
      } catch (error) {
        failed.push({ label: version.label, message: error instanceof Error ? error.message : "Could not be read" });
      }
    }
  };
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, wanted.length) }, worker));

  // `versions` is newest first, so counting as we go gives each row its newer copies.
  const seen = new Map<string, number>();
  const rows: VersionRow[] = [];
  for (const version of versions) {
    for (const vehicle of perVersion.get(version.label) ?? []) {
      const key = vehicleKey(vehicle);
      rows.push({ vehicle, version, newerCopies: seen.get(key) ?? 0 });
      seen.set(key, (seen.get(key) ?? 0) + 1);
    }
  }
  return { rows, failed };
}

const name = (v: Variant) => [v.make, displayName(v)].filter(Boolean).join(" ");

export function AllVersionsVehicles({ onOpen }: { onOpen: (version: string) => void }) {
  const cat = useCatalog();
  const { source } = useData();
  const versions = cat.versions;
  // The version list arrives after the page: until it does, stay loading rather than report zero.
  const state = useAsync(async () => (source && versions.length ? loadAllVersions(source, versions) : new Promise<AllVersionsResult>(() => {})), [source, versions]);
  const [query, setQuery] = useState("");
  const needle = useDeferredValue(query.trim().toLowerCase());
  const [powertrain, setPowertrain] = useState("all");
  const [newestOnly, setNewestOnly] = useState(false);
  const [limit, setLimit] = useState(PAGE);

  const rows = useMemo(() => state.data?.rows ?? [], [state.data]);
  const powertrains = useMemo(() => [...new Set(rows.map((r) => r.vehicle.powertrain_code))].sort(), [rows]);
  const shown = useMemo(() => rows
    .filter((r) => !newestOnly || r.newerCopies === 0)
    .filter((r) => powertrain === "all" || r.vehicle.powertrain_code === powertrain)
    .filter((r) => !needle || `${name(r.vehicle)} ${r.vehicle.subcategory_code} ${r.version.label}`.toLowerCase().includes(needle))
    .sort((a, b) => name(a.vehicle).localeCompare(name(b.vehicle)) || a.newerCopies - b.newerCopies),
  [rows, newestOnly, powertrain, needle]);
  const distinct = useMemo(() => new Set(rows.map((r) => vehicleKey(r.vehicle))).size, [rows]);
  const readable = versions.filter((v) => v.variant_count !== 0).length;
  const filtered = Boolean(query.trim() || powertrain !== "all" || newestOnly);
  const clearFilters = () => { setQuery(""); setPowertrain("all"); setNewestOnly(false); setLimit(PAGE); };

  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (!state.data) return (
    <SkeletonRegion label="Reading the vehicle list of each version">
      <p role="status" className="allv-status">Reading the vehicle list of each version…</p>
      <TableSkeleton rows={6} />
    </SkeletonRegion>
  );

  return (
    <section className="allv" aria-labelledby="allv-title">
      <header className="allv-head">
        <h3 id="allv-title">All versions</h3>
        <p className="allv-summary">
          <strong>{distinct} vehicles</strong> in <strong>{rows.length} records</strong> across {readable - state.data.failed.length} versions
        </p>
        <p className="allv-note">
          Side by side, not merged: each row keeps its own version, status and evidence. A run always uses one version's pinned model, so open a row's version to simulate it.
        </p>
      </header>
      {state.data.failed.length > 0 && (
        <p role="alert" className="allv-failed">
          {state.data.failed.length} {state.data.failed.length === 1 ? "version" : "versions"} could not be read: {state.data.failed.map((f) => f.label).join(", ")}.
        </p>
      )}
      <div className="allv-toolbar">
        <div className="search-wrap allv-search">
          <Icon name="search" />
          <input className="input input-search" type="search" placeholder="Search vehicle, category or version" aria-label="Search all versions"
            value={query} onChange={(e) => { setQuery(e.target.value); setLimit(PAGE); }} />
        </div>
        <label>
          <span>Powertrain</span>
          <select className="input" value={powertrain} onChange={(e) => { setPowertrain(e.target.value); setLimit(PAGE); }}>
            <option value="all">All</option>
            {powertrains.map((p) => <option key={p} value={p}>{POWERTRAIN_SHORT[p] ?? p}</option>)}
          </select>
        </label>
        <label className="allv-check">
          <input type="checkbox" checked={newestOnly} onChange={(e) => { setNewestOnly(e.target.checked); setLimit(PAGE); }} />
          <span>Newest version of each vehicle only</span>
        </label>
        {filtered && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={clearFilters}>
            <Icon name="x" /> Clear filters
          </button>
        )}
        <span className="allv-count" aria-live="polite">{shown.length} shown</span>
      </div>
      {newestOnly && <p className="allv-note">Newest means most recently created, not best evidenced. Check each version's readiness before relying on it.</p>}
      {shown.length === 0 ? (
        <Empty icon="search" title="No vehicle matches these filters">
          Try another search or{" "}
          <button type="button" className="link-btn" onClick={clearFilters}>clear the filters</button>.
        </Empty>
      ) : (
        <>
          <div className="table-wrap allv-desktop-table">
            <table className="table allv-table">
              <thead>
                <tr>
                  <th scope="col">Vehicle</th>
                  <th scope="col">Powertrain</th>
                  <th scope="col">Category</th>
                  <th scope="col">Dataset version</th>
                  <th scope="col">Model</th>
                  <th scope="col"><span className="sr-only">Open</span></th>
                </tr>
              </thead>
              <tbody>
                {shown.slice(0, limit).map(({ vehicle, version, newerCopies }) => {
                  const kind = datasetKind(version);
                  return (
                    <tr key={`${version.label}:${vehicle.id}`}>
                      <th scope="row">
                        {name(vehicle)}
                        {vehicle.model_year ? <span className="small">{vehicle.model_year}</span> : null}
                      </th>
                      <td>{POWERTRAIN_SHORT[vehicle.powertrain_code] ?? vehicle.powertrain_code}</td>
                      <td>{vehicle.subcategory_code}</td>
                      <td>
                        <span className="allv-version">{version.label}</span>
                        <span className="dataset-kind" data-kind={kind}>{KIND_LABEL[kind]}</span>
                        {newerCopies > 0 && <span className="small">{newerCopies} newer {newerCopies === 1 ? "copy" : "copies"}</span>}
                      </td>
                      <td>{vehicle.has_product_system ? "Pinned" : vehicle.has_product_system === false ? "None" : "Unknown"}</td>
                      <td>
                        <button type="button" className="btn btn-ghost btn-sm" aria-label={`Open ${name(vehicle)} in ${version.label}`}
                          onClick={() => onOpen(version.label)}>Open</button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="allv-mobile-list" aria-label="All versions vehicles">
            {shown.slice(0, limit).map(({ vehicle, version, newerCopies }) => {
              const kind = datasetKind(version);
              return (
                <div className="allv-card" key={`${version.label}:${vehicle.id}:m`}>
                  <div className="allv-card-head">
                    <div>
                      <strong>{name(vehicle)}</strong>
                      <span className="small ink-3">
                        {POWERTRAIN_SHORT[vehicle.powertrain_code] ?? vehicle.powertrain_code} · {vehicle.subcategory_code}
                        {vehicle.model_year ? ` · ${vehicle.model_year}` : ""}
                      </span>
                    </div>
                    <button type="button" className="btn btn-glass btn-sm" onClick={() => onOpen(version.label)}>Open</button>
                  </div>
                  <div className="allv-card-meta">
                    <span className="allv-version">{version.label}</span>
                    <span className="dataset-kind" data-kind={kind}>{KIND_LABEL[kind]}</span>
                    <span className="small ink-3">{vehicle.has_product_system ? "Pinned model" : vehicle.has_product_system === false ? "No model" : "Model unknown"}</span>
                    {newerCopies > 0 && <span className="small ink-3">{newerCopies} newer {newerCopies === 1 ? "copy" : "copies"}</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
      {shown.length > limit && (
        <button type="button" className="btn btn-ghost btn-sm allv-more" onClick={() => setLimit((n) => n + PAGE)}>
          Show {Math.min(PAGE, shown.length - limit)} more of {shown.length - limit}
        </button>
      )}
    </section>
  );
}
