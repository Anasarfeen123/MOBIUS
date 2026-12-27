import { useDeferredValue, useEffect, useId, useMemo, useRef, useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import type { Coverage, Variant } from "../../api/types";
import { SkeletonRegion, TableSkeleton } from "../../components/Skeleton";
import { SignInPrompt } from "../../components/SignIn";
import { Empty, ErrorState } from "../../components/ui";
import { useCatalog } from "../../context/CatalogContext";
import { useData } from "../../context/DataContext";
import { photoForVehicle, VEHICLE_PHOTOS, type VehiclePhoto } from "../../data/vehiclePhotos";
import { VehicleSketch } from "../../components/VehicleSketch";
import { FU_LABEL, POWERTRAIN_SHORT } from "../../lib/labels";
import { displayName } from "../../lib/names";
import { useAsync } from "../../lib/useAsync";
import { LiveSource } from "../../data/source";
import { OwnerCatalogue } from "./OwnerCatalogue";
import { CompositionPanel } from "./Composition";
import { CanonicalReleasePanel, vehicleReadinessLabel } from "./CanonicalReleasePanel";
import "./vehicle-catalog.css";

const PAGE_SIZE = 40;
const vehicleName = (v: Variant) => [v.make, displayName(v)].filter(Boolean).join(" ");
const powertrainName = (code: string) => POWERTRAIN_SHORT[code] ?? code;
const specificationStatus = (v: Variant) =>
  v.has_specifications ? "On record" : v.has_specifications === false ? "Incomplete" : "Unknown";

/** The evidence gate's verdict; a source grade alone never makes a value verified. */
const DISPOSITION: Record<string, string> = {
  verified: "Verified",
  internal_research_permitted: "Internal research only",
  unverified: "Not verified",
  unsourced: "No source",
  licence_restricted: "Licence restricts use",
};

type RecordView = "profile" | "coverage" | "composition";
type Selection = { vehicle: Variant; view: RecordView };
type OpenRecord = (event: MouseEvent<HTMLButtonElement>, vehicle: Variant, view?: RecordView) => void;

/** The bundled images depict the named model family. They can show a different trim or year. */
function referencePhoto(v: Variant): VehiclePhoto | undefined {
  if (v.make.trim().toLowerCase() !== "tata") return;
  const model = v.model.trim().toLowerCase();
  if (model === "nexon" && v.powertrain_code === "ICE_PETROL") return VEHICLE_PHOTOS.ICE_PETROL;
  if (["nexon.ev", "nexon ev"].includes(model) && v.powertrain_code === "BEV") return VEHICLE_PHOTOS.BEV;
}

function Powertrain({ code }: { code: string }) {
  return <span className="catalog-powertrain" data-powertrain={code}>{powertrainName(code)}</span>;
}

/** A row's picture: the model family's photo when one is checked, otherwise a drawing of the body type. */
function VehicleThumb({ v }: { v: Variant }) {
  const photo = photoForVehicle(v);
  return (
    <span className="catalog-thumb vehicle-plate" data-kind={photo ? "photo" : "sketch"} aria-hidden="true">
      {photo ? <img src={photo.tile} alt="" width={1200} height={675} loading="lazy" decoding="async" data-cutout={photo.cutout || undefined} /> : <VehicleSketch subcategory={v.subcategory_code} />}
    </span>
  );
}

/** The record's picture, or the drawing labelled for what it is. */
function RecordPicture({ v }: { v: Variant }) {
  const photo = photoForVehicle(v);
  return (
    <figure className="catalog-record-picture">
      <div className="vehicle-plate">
        {photo ? <img src={photo.tile} alt={`${photo.label}, model family photo`} width={1200} height={675} decoding="async" data-cutout={photo.cutout || undefined} />
          : <VehicleSketch subcategory={v.subcategory_code} />}
      </div>
      <figcaption>
        {photo ? <>{photo.label} · model family photo, not the exact trim or year</>
          : "Body-type drawing · this record names no single model, so no photograph is shown"}
      </figcaption>
    </figure>
  );
}

function ReferenceVehicles({ vehicles, onOpen }: { vehicles: Variant[]; onOpen: OpenRecord }) {
  return (
    <div className="catalog-plates" aria-label="Nexon reference photographs">
      {vehicles.map((vehicle) => {
        const photo = referencePhoto(vehicle)!;
        return (
          <figure key={vehicle.id} className="catalog-plate">
            <img src={photo.tile} width={1200} height={675} alt={photo.label} data-cutout={photo.cutout || undefined} />
            <figcaption>
              <Powertrain code={vehicle.powertrain_code} />
              <button type="button" className="catalog-record-link" onClick={(event) => onOpen(event, vehicle)}>
                <span>{vehicleName(vehicle)}</span><span aria-hidden="true">↗</span>
              </button>
              <span className="catalog-credit">Model family photo, not the exact trim</span>
            </figcaption>
          </figure>
        );
      })}
    </div>
  );
}

const DISPOSITION_LABEL: Record<string, string> = {
  verified_exact_declaration: "Verified exact declaration",
  verified_estimate: "Verified estimate",
  research_proxy: "Research proxy",
  unverified_declaration: "Unverified declaration (failed verification gate)",
  missing_mandatory_evidence: "Missing mandatory evidence",
  restricted_evidence: "Restricted evidence",
  legacy_exemption: "Legacy exemption",
  rejected_unsuitable: "Rejected / scientifically unsuitable",
  synthetic_fixture: "Synthetic fixture",
};

function specDispositionLabel(spec: NonNullable<Coverage["specifications"]>[number]): string | null {
  if (spec.effective_disposition) {
    return DISPOSITION_LABEL[spec.effective_disposition] ?? spec.effective_disposition.replaceAll("_", " ");
  }
  if (spec.evidence_disposition) {
    return DISPOSITION[spec.evidence_disposition] ?? spec.evidence_disposition;
  }
  return spec.evidence_grade ? spec.evidence_grade.replaceAll("_", " ") : null;
}

function BaselineCoverage({ vehicle, datasetVersion }: { vehicle: Variant; datasetVersion: string }) {
  const { source } = useData();
  const check = useAsync(async () => {
    if (!source || vehicle.dataset_version !== datasetVersion) return null;
    const coverage = await source.coverage(vehicle.id, undefined, datasetVersion);
    if (coverage.dataset_version && coverage.dataset_version !== datasetVersion) {
      throw new Error("Vehicle details belong to another dataset.");
    }
    return coverage;
  }, [source, vehicle.id, vehicle.dataset_version, datasetVersion]);
  return (
    <section className="catalog-record-evidence" aria-live="polite">
      <h4>{displayName(vehicle)} · baseline coverage</h4>
      {check.error ? <ErrorState error={check.error} onRetry={check.reload} />
        : !check.data ? <p role="status">Checking coverage…</p>
        : check.data?.complete === true ? <p><strong>Complete</strong> for the checked baseline · required inputs reported complete. Scenario changes may introduce gaps.</p>
        : check.data?.gaps.length ? <>
          <p><strong>Incomplete</strong> for the checked baseline · {check.data.gaps.length} {check.data.gaps.length === 1 ? "gap" : "gaps"} listed</p>
          <ul>{check.data.gaps.map((gap) => <li key={gap.code}>{gap.label} · {gap.reason}</li>)}</ul>
        </>
        : check.data && <p><strong>Incomplete</strong> for the checked baseline · the check reported no specific gaps.</p>}
      {check.data?.product_system && <p>Product system: {check.data.product_system.engine}
        {" · "}{check.data.product_system.characterisation}</p>}
      {!!check.data?.specifications?.length && <details>
        <summary>Recorded vehicle specifications</summary>
        <dl>{check.data.specifications.map((spec) => <div key={spec.code}>
          <dt>{spec.code.replaceAll("_", " ")}</dt>
          <dd>{spec.withheld ? "Withheld by source policy" : spec.value === null ? "Unavailable" : `${spec.value} ${spec.unit ?? ""}`}
            {specDispositionLabel(spec) && ` · ${specDispositionLabel(spec)}`}
            {spec.effective_disposition && spec.evidence_grade && spec.verification_passed && ` (raw grade: ${spec.evidence_grade.replaceAll("_", " ")})`}
            {spec.disposition_reason && ` · ${spec.disposition_reason}`}
            {spec.locator && ` · ${spec.locator}`}</dd>
        </div>)}</dl>
      </details>}
    </section>
  );
}

export function VehicleCatalog() {
  const cat = useCatalog();
  const { mode, source, productionCalculations, researchCalculations, syntheticCalculations, internalAuthorized } = useData();
  const [query, setQuery] = useState("");
  const needle = useDeferredValue(query.trim().toLowerCase());
  const [filter, setFilter] = useState("all");
  const [powertrain, setPowertrain] = useState("");
  const [order, setOrder] = useState("name");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(0);
  const [selection, setSelection] = useState<Selection | null>(null);
  const titleId = useId();
  const recordId = useId();
  const recordHeading = useRef<HTMLHeadingElement>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const focusRecord = useRef(false);
  const search = useRef<HTMLInputElement>(null);
  const composition = Boolean(source?.composition);
  const version = cat.versions.find((item) => item.label === cat.selectedVersion);
  const datasetLabel = cat.selectedVersion ?? cat.data?.datasetVersion;
  const modeLabel = mode === "live" ? "Live" : mode === "cached" ? "Cached" : "Illustrative";

  const vehicles = useMemo(() => {
    const variants = (cat.data?.variants ?? []).filter((v) => !cat.selectedVersion || v.dataset_version === cat.selectedVersion);
    return [...new Map(variants.map((v) => [v.id, v])).values()];
  }, [cat.data?.variants, cat.selectedVersion]);
  const powertrains = [...new Set(vehicles.map((v) => v.powertrain_code))]
    .sort((a, b) => powertrainName(a).localeCompare(powertrainName(b)));
  const rows = useMemo(() => vehicles.filter((v) =>
    `${vehicleName(v)} ${v.variant} ${powertrainName(v.powertrain_code)} ${v.powertrain_code} ${v.model_year ?? ""} ${v.vehicle_identity_id ?? ""}`.toLowerCase().includes(needle) &&
    (!powertrain || v.powertrain_code === powertrain) &&
    (!category || v.subcategory_code.startsWith(`${category}_`)) &&
    (filter === "all" || (filter === "linked" ? v.has_product_system === true : v.has_product_system !== true)),
  ).sort((a, b) => order === "year"
    ? (b.model_year ?? -1) - (a.model_year ?? -1)
    : vehicleName(a).localeCompare(vehicleName(b)) || a.variant.localeCompare(b.variant)), [vehicles, needle, filter, order, powertrain, category]);

  const eligible = version && !version.research_reference_only && version.status !== "retired" &&
    (version.is_synthetic ? syntheticCalculations : version.status === "published"
      ? version.production_eligible && productionCalculations
      : version.research_eligible && researchCalculations);
  const metadataOnly = (v: Variant) => version?.research_reference_only || v.has_product_system === false;
  const canCheck = (v: Variant) => !metadataOnly(v) && v.has_product_system === true && Boolean(eligible);
  const linkage = (v: Variant) =>
    v.has_product_system === true ? "Linked" : v.has_product_system === false ? "Not linked · metadata only" : "Unknown";
  const baselineAccess = (v: Variant) => version?.research_reference_only ? "Not available · reference-only dataset"
    : metadataOnly(v) ? "Not available · metadata only"
    : canCheck(v) ? "Check available"
    : v.has_product_system ? "Unavailable · execution not enabled" : "Coverage unavailable · linkage unknown";
  const offset = Math.min(page, Math.max(0, Math.ceil(rows.length / PAGE_SIZE) - 1)) * PAGE_SIZE;
  const filtered = Boolean(query.trim() || powertrain || filter !== "all");
  const shownVersion = cat.versions.find((v) => v.label === cat.selectedVersion);
  const emptyVersion = mode === "live" && shownVersion?.variant_count === 0 ? shownVersion.label : null;
  const references = [
    vehicles.find((v) => v.powertrain_code === "ICE_PETROL" && referencePhoto(v)),
    vehicles.find((v) => v.powertrain_code === "BEV" && referencePhoto(v)),
  ].filter((v): v is Variant => Boolean(v));
  const picked = selection && vehicles.find((v) => v.id === selection.vehicle.id);
  const openRecord: OpenRecord = (event, vehicle, view = "profile") => {
    trigger.current = event.currentTarget;
    focusRecord.current = true;
    setSelection({ vehicle, view });
  };

  useEffect(() => {
    if (focusRecord.current) {
      focusRecord.current = false;
      recordHeading.current?.focus();
    }
  }, [selection]);

  function closeRecord() {
    setSelection(null);
    const origin = trigger.current;
    if (origin?.isConnected) origin.focus();
    else search.current?.focus();
  }

  function clearFilters() {
    setQuery("");
    setPowertrain("");
    setFilter("all");
    setPage(0);
    search.current?.focus();
  }

  return (
    <>
    <section className="editorial-surface vehicle-register" aria-labelledby={titleId}>
      {mode === "live" && internalAuthorized && source instanceof LiveSource && <OwnerCatalogue source={source} />}
      {cat.canonicalStatus && <CanonicalReleasePanel status={cat.canonicalStatus} selectedCategory={category} onSelectCategory={(c) => { setCategory(c); setPage(0); }} />}
      <header className="catalog-masthead">
        <div>
          <h2 className="catalog-title" id={titleId}>{modeLabel} vehicle <em>catalog</em></h2>
          {datasetLabel && <p className="catalog-edition">Dataset <code>{datasetLabel}</code></p>}
        </div>
        <Link to="/app?step=vehicles" className="catalog-studio">Choose vehicles in Simulation <span aria-hidden="true">↗</span></Link>
      </header>
      <div className="catalog-tools" role="search" aria-label="Filter vehicles">
        <label className="catalog-search">Search vehicles
          <input ref={search} className="catalog-control" type="search" value={query} placeholder="Make, model or variant"
            onChange={(event) => { setQuery(event.target.value); setPage(0); }} />
        </label>
        <label>Powertrain
          <select className="catalog-control" value={powertrain} onChange={(event) => { setPowertrain(event.target.value); setPage(0); }}>
            <option value="">All powertrains</option>
            {powertrains.map((code) => <option key={code} value={code}>{powertrainName(code)}</option>)}
          </select>
        </label>
        <label>Product system
          <select className="catalog-control" value={filter} onChange={(event) => { setFilter(event.target.value); setPage(0); }}>
            <option value="all">All vehicles</option>
            <option value="linked">Linked product systems</option>
            <option value="metadata">Metadata only or unknown</option>
          </select>
        </label>
        <label>Sort
          <select className="catalog-control" value={order} onChange={(event) => { setOrder(event.target.value); setPage(0); }}>
            <option value="name">Vehicle name</option>
            <option value="year">Newest model year</option>
          </select>
        </label>
      </div>
      {!cat.loading && !cat.error && !cat.data?.catalogueError && references.length === 2 &&
        <ReferenceVehicles vehicles={references} onOpen={openRecord} />}
      {cat.loading ? (
        <div className="catalog-state">
          <SkeletonRegion label="Loading vehicles">
            <p role="status" className="small ink-3">Loading vehicles…</p>
            <TableSkeleton rows={5} />
          </SkeletonRegion>
        </div>
      )
        : cat.error ? <div className="catalog-state">{cat.needsSignIn ? <SignInPrompt /> : <ErrorState error={cat.error} onRetry={cat.reload} />}</div>
        : cat.data?.catalogueError ? <p className="catalog-state" role="status">{cat.data.catalogueError}</p>
        : !rows.length ? (
          <div className="catalog-state">
            <Empty icon="search" title={!filtered && emptyVersion ? `${emptyVersion} has no vehicles.` : "No vehicles match this version and filter."}>
              {!filtered && emptyVersion ? (
                internalAuthorized
                  ? "Pick another version in the dataset inventory above."
                  : "Vehicle inventories may be in draft or research versions, which this session can't see. The dataset inventory above explains what is listed."
              ) : filtered ? (
                <button className="catalog-record-link" type="button" onClick={clearFilters}>Clear vehicle filters</button>
              ) : null}
            </Empty>
          </div>
        )
        : <>
          <div className="catalog-count">
            <p role="status">{offset + 1}–{Math.min(offset + PAGE_SIZE, rows.length)} of {rows.length} vehicles</p>
            {filtered && <button type="button" className="catalog-record-link" onClick={clearFilters}>Clear vehicle filters</button>}
          </div>
          <div className="catalog-table-region" role="region" aria-label="Vehicle coverage table">
            <table className="catalog-table" role="table">
              <thead role="rowgroup"><tr role="row">
                {["Vehicle", "Powertrain", "Functional unit", "Specifications", "Product system", "Baseline coverage", ...(composition ? ["Composition"] : [])]
                  .map((label) => <th key={label} role="columnheader" scope="col">{label}</th>)}
              </tr></thead>
              <tbody role="rowgroup">{rows.slice(offset, offset + PAGE_SIZE).map((v) => <tr key={v.id} role="row"
                data-vehicle-identity={v.vehicle_identity_id} data-selected={picked?.id === v.id || undefined}>
                <th role="rowheader" scope="row">
                  <VehicleThumb v={v} />
                  <button type="button" className="catalog-record-link" onClick={(event) => openRecord(event, v)}
                    aria-controls={picked?.id === v.id ? recordId : undefined} aria-expanded={picked?.id === v.id}>
                    <span>{vehicleName(v)}</span><span aria-hidden="true">↗</span>
                  </button>
                  <span className="catalog-variant">{[v.variant, v.model_year].filter((value) => value != null && value !== "").join(" · ")}</span>
                  {v.vehicle_identity_id && <details className="catalog-identity"><summary>Vehicle identity</summary><code>{v.vehicle_identity_id}</code></details>}
                </th>
                <td role="cell"><span className="catalog-mobile-label" aria-hidden="true">Powertrain</span><Powertrain code={v.powertrain_code} /></td>
                <td role="cell"><span className="catalog-mobile-label" aria-hidden="true">Functional unit</span>{FU_LABEL[v.functional_unit]}</td>
                <td role="cell"><span className="catalog-mobile-label" aria-hidden="true">Specifications</span>{specificationStatus(v)}</td>
                <td role="cell"><span className="catalog-mobile-label" aria-hidden="true">Product system</span>{linkage(v)}</td>
                <td role="cell"><span className="catalog-mobile-label" aria-hidden="true">Baseline coverage</span>
                  {canCheck(v) ? <button type="button" className="catalog-record-link" onClick={(event) => openRecord(event, v, "coverage")}>
                      Check baseline coverage<span className="sr-only"> for {displayName(v)}</span></button>
                    : baselineAccess(v)}</td>
                {composition && <td role="cell"><span className="catalog-mobile-label" aria-hidden="true">Composition</span>
                  <button type="button" className="catalog-record-link" onClick={(event) => openRecord(event, v, "composition")}>
                    Composition<span className="sr-only"> of {displayName(v)}</span></button></td>}
              </tr>)}</tbody>
            </table>
          </div>
          {(offset > 0 || rows.length > PAGE_SIZE) && <nav className="catalog-pagination" aria-label="Vehicle pages">
            <button className="catalog-control" type="button" disabled={offset === 0} onClick={() => setPage(offset / PAGE_SIZE - 1)}>Previous vehicles</button>
            <button className="catalog-control" type="button" disabled={offset + PAGE_SIZE >= rows.length} onClick={() => setPage(offset / PAGE_SIZE + 1)}>Next vehicles</button>
          </nav>}
        </>}
      {picked && selection && <section className="catalog-record" id={recordId} aria-labelledby={`${recordId}-title`}
        onKeyDown={(event) => { if (event.key === "Escape") closeRecord(); }}>
        <header>
          <div>
            <Powertrain code={picked.powertrain_code} />
            <h3 ref={recordHeading} tabIndex={-1} id={`${recordId}-title`}>{vehicleName(picked)}</h3>
            {picked.variant && <p className="catalog-variant">{picked.variant}</p>}
          </div>
          <button type="button" className="catalog-control" onClick={closeRecord}>Close vehicle record</button>
        </header>
        <RecordPicture v={picked} />
        <dl className="catalog-facts">
          <div><dt>Model year</dt><dd>{picked.model_year ?? "Not recorded"}</dd></div>
          <div><dt>Functional unit</dt><dd>{FU_LABEL[picked.functional_unit]}</dd></div>
          <div><dt>Specifications</dt><dd>{specificationStatus(picked)}</dd></div>
          <div><dt>Product system</dt><dd>{linkage(picked)}</dd></div>
          <div><dt>Baseline coverage</dt><dd>{canCheck(picked) && selection.view === "coverage" ? "See check result below" : baselineAccess(picked)}</dd></div>
          <div><dt>Readiness</dt><dd>{vehicleReadinessLabel(picked, version)}</dd></div>
          <div><dt>Dataset version</dt><dd><code>{picked.dataset_version}</code></dd></div>
        </dl>
        <div className="catalog-record-actions">
          {canCheck(picked) && <button type="button" className="catalog-control" aria-pressed={selection.view === "coverage"}
            onClick={() => setSelection({ vehicle: picked, view: "coverage" })}>Baseline coverage</button>}
          {composition && <button type="button" className="catalog-control" aria-pressed={selection.view === "composition"}
            onClick={() => setSelection({ vehicle: picked, view: "composition" })}>Composition and mass balance</button>}
        </div>
        {selection.view === "coverage" && canCheck(picked) && <BaselineCoverage
          key={`${picked.id}:${picked.dataset_version}`} vehicle={picked} datasetVersion={picked.dataset_version} />}
        {selection.view === "composition" && composition && <CompositionPanel key={picked.id} variant={picked} />}
      </section>}
    </section>
    </>
  );
}
