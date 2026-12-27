import { LINEAGE_LABEL, datasetLineage, orderByLineage } from "../lib/datasetLineage";
import { useMemo, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { DatasetVersion, ParameterDef } from "../api/types";
import { POWERTRAIN_HUE } from "../lib/names";
import { Page } from "../components/AppShell";
import { Icon } from "../components/Icon";
import { SignInPrompt } from "../components/SignIn";
import { InfoTip } from "../components/Tip";
import { ChipsSkeleton, SkeletonRegion, StatCardsSkeleton, TableSkeleton } from "../components/Skeleton";
import { Empty, ErrorState, Panel, ParamStatusBadge, QualityBadges, Tabs } from "../components/ui";
import { useData } from "../context/DataContext";
import { publicSourceUrl } from "../lib/disclosure";
import { ProcessCatalog } from "./database/ProcessCatalog";
import { VehicleCatalog } from "./database/VehicleCatalog";
import { VersionLineage } from "./database/Lineage";
import { DatasetInventory } from "./database/DatasetInventory";
import { AllVersionsVehicles } from "./database/AllVersionsVehicles";
import { useCatalog } from "../context/CatalogContext";
import { useInspector } from "../context/InspectorContext";
import { downloadText, toCsv } from "../lib/csv";
import { num } from "../lib/format";
import { POWERTRAIN_SHORT } from "../lib/labels";
import { LABEL_MEANING, labelsFor, type QualityLabel } from "../lib/quality";
import seed from "../data/seedRecords.generated.json";
import { SeedRecords } from "./database/SeedRecords";
import { Insights, RangeGlyph, relativeSpread } from "./database/Insights";
import { CountingNumber, Reveal } from "../components/animate/primitives";
import type { IconName } from "../components/Icon";

/** One overview figure. Pressing a card applies its filter to the table below. */
function StatCard({ icon, value, label, note, tone, active, onClick }: { icon: IconName; value: number; label: string; note: string; tone: "ink" | "good" | "warn" | "bad"; active?: boolean; onClick: () => void }) {
  return (
    <button type="button" className="db-stat dither-dots" data-tone={tone} aria-pressed={active} onClick={onClick}>
      <span className="db-stat-icon" aria-hidden="true">
        <Icon name={icon} />
      </span>
      <span className="db-stat-value">
        <CountingNumber value={value} />
      </span>
      <span className="db-stat-label">{label}</span>
      <span className="db-stat-note">{note}</span>
    </button>
  );
}

/*
  Filters follow the faceted pattern of LCA catalogues (openLCA Nexus, Climatiq): every option shows
  how many records it would return under the other active filters, options that would return nothing
  are disabled, and the whole view lives in the URL so a filtered list can be shared.
*/
type Quality = "ALL" | QualityLabel | "UNVERIFIED" | "SOURCE_REQUIRED" | "WITHHELD";
const QUALITY_ORDER: Quality[] = ["VERIFIED", "UNVERIFIED", "PEER_REVIEWED", "INDUSTRY", "DERIVED", "ADAPTED", "PROXY", "ESTIMATED", "SOURCE_REQUIRED", "WITHHELD"];
const QUALITY_NAME: Record<Quality, string> = {
  ALL: "All",
  VERIFIED: "Verified",
  UNVERIFIED: "Unverified",
  PEER_REVIEWED: "Peer reviewed",
  INDUSTRY: "Industry",
  DERIVED: "Derived",
  ADAPTED: "Adapted",
  PROXY: "Proxy",
  ESTIMATED: "Estimated",
  PLACEHOLDER: "Placeholder",
  SOURCE_REQUIRED: "Source required",
  WITHHELD: "Licence hold",
};
const QUALITY_TIP: Partial<Record<Quality, string>> = {
  ...LABEL_MEANING,
  UNVERIFIED: "Not yet read from the primary source by a curator",
  SOURCE_REQUIRED: "No source on record yet; blocks official runs",
  WITHHELD: "The source's licence does not allow showing the value; its details and labels stay with the curators",
};
const QUALITY_BADGE: Partial<Record<Quality, string>> = { UNVERIFIED: "badge-neutral", WITHHELD: "badge-neutral" };

const hasQuality = (p: ParameterDef, f: Quality) =>
  f === "ALL"
    ? true
    : f === "WITHHELD"
      ? !!p.withheld
      : f === "SOURCE_REQUIRED"
      ? p.status === "source_required"
      : f === "UNVERIFIED"
        ? p.quality?.verification === "unverified"
        : p.quality
          ? labelsFor(p.quality).includes(f)
          : false;
/** "Used by" includes inputs every vehicle reads, so a powertrain filter lists all the inputs its runs take. */
const usedBy = (p: ParameterDef, u: string) => u === "all" || p.applies_to.length === 0 || p.applies_to.includes(u);
const matches = (p: ParameterDef, needle: string) =>
  !needle || `${p.label} ${p.code} ${p.source?.title ?? ""} ${p.source?.publisher ?? ""}`.toLowerCase().includes(needle);
const sourceText = (p: ParameterDef) => {
  if (!p.source) return "";
  const name = p.source.publisher || p.source.title;
  // A licence hold can keep the publisher and title back too: the citation key and licence remain.
  if (!name) return p.withheld ? `${p.source.citation_key} · ${p.source.licence_code ?? "?"} licence` : "";
  return `${name}${p.source.edition ? ` · ${p.source.edition}` : ""}`;
};

/** Quality labels, or why there are none: a licence hold keeps the labels back with the value. */
function QualityCell({ p }: { p: ParameterDef }) {
  if (p.withheld && !p.quality)
    return (
      <span className="badge-row">
        <span className="badge badge-neutral" title={p.withheld}>
          <i /> LICENCE HOLD
        </span>
      </span>
    );
  return p.status === "sourced" ? <QualityBadges quality={p.quality} hasSource /> : <ParamStatusBadge status={p.status} />;
}
const rangeText = (p: ParameterDef, sep = "–") => (p.low !== null && p.high !== null && p.low !== p.high ? `${num(p.low)}${sep}${num(p.high)}` : null);
/** Most solid first: verified, then unverified, then no source. */
const qualityRank = (p: ParameterDef) => (p.status === "source_required" ? 3 : p.withheld && !p.quality ? 2 : p.quality?.verification === "verified" ? 0 : 1);
const PT_HUE = POWERTRAIN_HUE;

type SortKey = "label" | "used" | "quality" | "source" | "range";
const SORTERS: Record<SortKey, (a: ParameterDef, b: ParameterDef) => number> = {
  label: (a, b) => a.label.localeCompare(b.label),
  used: (a, b) => (a.applies_to.join() || "~").localeCompare(b.applies_to.join() || "~"),
  quality: (a, b) => qualityRank(a) - qualityRank(b),
  source: (a, b) => (sourceText(a) || "~").localeCompare(sourceText(b) || "~"),
  // widest range first; parameters without a range go last
  range: (a, b) => (relativeSpread(b) ?? -1) - (relativeSpread(a) ?? -1),
};

function SortHeader({ k, label, sort, onSort, className }: { k: SortKey; label: string; sort: string; onSort: (k: SortKey) => void; className?: string }) {
  const dir = sort === k ? "ascending" : sort === `-${k}` ? "descending" : "none";
  return (
    <th scope="col" className={className} aria-sort={dir}>
      <button type="button" className="th-sort" onClick={() => onSort(k)}>
        {label}
        <Icon name="chevron" className="th-sort-mark" data-dir={dir} />
      </button>
    </th>
  );
}

function UsedBy({ p }: { p: ParameterDef }) {
  if (p.applies_to.length === 0) return <span className="pt-chip">All vehicles</span>;
  return (
    <span className="pt-chips">
      {p.applies_to.map((c) => (
        <span key={c} className="pt-chip" data-hue={PT_HUE[c]}>
          {POWERTRAIN_SHORT[c] ?? c}
        </span>
      ))}
    </span>
  );
}

const INVENTORY_LABEL: Record<string, string> = {
  COMPLETE: "Complete",
  PARTIAL: "Partial: unresolved inputs cut off",
  RESEARCH_PROXY: "Research proxy: foreign, generic or unpublished inputs",
  NOT_APPLICABLE: "No pinned product systems",
  BLOCKED: "Blocked",
  NOT_ASSESSED: "Not assessed: no vehicles or pinned product systems",
};

/** What the API says about the selected version: status, vehicles, inventory and what it can calculate. */
/** A qualifier on its own line; the hidden separator keeps the sentence whole for screen readers and copy. */
function Sub({ sep, children }: { sep: string; children: ReactNode }) {
  return <><span className="sr-only">{sep}</span><small>{children}</small></>;
}

type Tone = "good" | "warn" | "bad" | "neutral";
const INVENTORY_TONE: Record<string, Tone> = { COMPLETE: "good", PARTIAL: "warn", RESEARCH_PROXY: "warn", NOT_APPLICABLE: "neutral", NOT_ASSESSED: "neutral", BLOCKED: "bad" };

/**
 * What the API says about the selected version: status, vehicles, inventory and what it can calculate.
 * A readout strip: each cell's state carries a tone dot, and always its words; the tone never stands alone.
 */
function VersionReadiness({ version: v }: { version: DatasetVersion }) {
  const inventory = v.inventory_completeness;
  const calculation = v.research_reference_only ? "Reference only: not for calculation"
    : v.production_eligible ? "Production runs" : v.research_eligible ? "Authorized research runs only" : "Not calculation-ready";
  const calculationTone: Tone = v.research_reference_only ? "neutral" : v.production_eligible ? "good" : "warn";
  const statusTone: Tone = v.is_synthetic ? "neutral" : v.status === "published" ? "good" : "neutral";
  const cell = (term: string, value: ReactNode, tone: Tone = "neutral") => (
    <div data-tone={tone}><dt>{term}</dt><dd>{tone !== "neutral" && <i className="tone-dot" aria-hidden="true" />}{value}</dd></div>
  );
  return <dl className="version-readiness" aria-label={`Dataset version ${v.label} readiness`}>
    {cell("Status", <>{v.is_synthetic ? "Synthetic demo · " : ""}{v.status}<Sub sep=" · ">{v.published_at ? `published ${v.published_at.slice(0, 10)}` : `created ${v.created_at.slice(0, 10)}`}</Sub></>, statusTone)}
    {cell("Vehicles", <>{v.variant_count ?? "Unavailable"}{v.pinned_count != null && <Sub sep=" · ">{v.pinned_count} with a pinned product system</Sub>}</>)}
    {cell("Inventory", inventory ? <>{INVENTORY_LABEL[inventory.status] ?? inventory.status}{inventory.cutoff_flows ? <Sub sep=" · ">{inventory.cutoff_flows} dataset-wide cut-off flows</Sub> : null}</> : "Unavailable",
      inventory ? INVENTORY_TONE[inventory.status] ?? "neutral" : "neutral")}
    {cell("Calculation", calculation, calculationTone)}
    {/* Dataset access only: publication eligibility of a result comes from that run's scientific_suitability. */}
    {v.public_disclosure_allowed !== undefined && cell("Public catalogue access",
      v.public_disclosure_allowed ? <>Allowed<Sub sep=" ">(not a publication approval for results)</Sub></> : <>Not allowed<Sub sep=": ">authorized sessions only</Sub></>,
      v.public_disclosure_allowed ? "good" : "warn")}
  </dl>;
}

/** Catalogue of the parameters the simulation reads, and the curated seed records behind them. */
export function Database() {
  const cat = useCatalog();
  const { mode, internalAuthorized } = useData();
  const { inspect, close } = useInspector();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "seed" ? "seed" : params.get("view") === "vehicles" ? "vehicles" : params.get("view") === "all" && mode === "live" ? "all" : params.get("view") === "processes" ? "processes" : "inputs";
  const q = params.get("q") ?? "";
  const needle = q.trim().toLowerCase();
  const all = useMemo(() => cat.data?.parameters ?? [], [cat.data]);
  // The version the parameters came from: the database's on LIVE, the bundled draft otherwise.
  const datasetVersion = cat.data?.datasetVersion ?? "Unavailable";
  const paramsFailed = cat.data?.missing.includes("parameters") ?? false;
  const selected = cat.versions.find((version) => version.label === cat.selectedVersion);
  const lineage = datasetLineage(cat.versions);
  // LIVE with no version this session may read: nothing was loaded, so zero counts would misstate the database.
  const noDataset = mode === "live" && !cat.loading && !cat.error && !cat.versionsError && cat.versions.length === 0;
  const used = params.get("used") ?? "all";
  const f = (QUALITY_ORDER as string[]).includes(params.get("quality") ?? "") ? (params.get("quality") as Quality) : "ALL";
  const sort = params.get("sort") ?? "";

  /** Set or clear URL keys. Typing replaces the history entry; choosing a filter adds one. */
  const set = (next: Record<string, string | null>, replace = false) =>
    setParams(
      (prev) => {
        const n = new URLSearchParams(prev);
        if (!("page" in next)) n.delete("page");
        for (const [k, v] of Object.entries(next)) {
          if (v) n.set(k, v);
          else n.delete(k);
        }
        return n;
      },
      { replace },
    );
  const setF = (x: Quality) => set({ quality: x === "ALL" ? null : x });
  const onSort = (k: SortKey) => set({ sort: sort === k ? `-${k}` : sort === `-${k}` ? null : k }, true);

  const powertrains = useMemo(() => Array.from(new Set(all.flatMap((p) => p.applies_to))), [all]);
  const rows = useMemo(() => {
    const out = all.filter((p) => matches(p, needle) && usedBy(p, used) && hasQuality(p, f));
    const key = sort.replace(/^-/, "") as SortKey;
    if (SORTERS[key]) {
      out.sort(SORTERS[key]);
      if (sort.startsWith("-")) out.reverse();
    }
    return out;
  }, [all, needle, used, f, sort]);
  // Context-aware counts: each facet counts under the search and the other facet.
  const qualityCount = (x: Quality) => all.filter((p) => matches(p, needle) && usedBy(p, used) && hasQuality(p, x)).length;
  const usedCount = (u: string) => all.filter((p) => matches(p, needle) && usedBy(p, u) && hasQuality(p, f)).length;
  const qualityOptions = QUALITY_ORDER.filter((x) => all.some((p) => hasQuality(p, x)));

  const count = (x: Quality) => all.filter((p) => hasQuality(p, x)).length;
  const sourcedCount = all.filter((p) => p.status === "sourced").length;
  const sourceRequiredCount = count("SOURCE_REQUIRED");
  const otherCount = Math.max(0, all.length - sourcedCount - sourceRequiredCount);
  // Sourced, but on licence hold: counted apart so the shown figures add up.
  const withheldCount = all.filter((p) => p.status === "sourced" && p.withheld).length;
  const shownCount = sourcedCount - withheldCount;
  const filtered = !!needle || used !== "all" || f !== "ALL";

  const allowCsv = !internalAuthorized && !cat.loading && !cat.error && !paramsFailed &&
    !cat.versions.some((v) => v.label === cat.data?.datasetVersion && (v.research_reference_only || (v.status !== "published" && !v.is_synthetic)));
  const pageSize = 60;
  const page = Math.max(0, Math.min(Number(params.get("page")) || 0, Math.ceil(rows.length / pageSize) - 1));
  const visibleRows = rows.slice(page * pageSize, (page + 1) * pageSize);
  const openRecord = (parameter: ParameterDef) => inspect({ kind: "parameter", parameter });
  const exportCsv = () => {
    if (!allowCsv) return;
    const header = ["code", "parameter", "used_by", "base", "unit", "low", "high", "status", "quality_labels", "verification", "source_type", "origin", "transformation", "estimation_basis", "publication_status", "source_title", "source_publisher", "source_edition", "source_locator", "source_url", "licence", "withheld", "dataset_version"];
    const body = rows.map((p) => [
      p.code,
      p.label,
      p.applies_to.length ? p.applies_to.join(" ") : "all",
      p.withheld || p.source?.may_redistribute_values === false ? null : p.base,
      p.unit,
      p.withheld || p.source?.may_redistribute_values === false ? null : p.low,
      p.withheld || p.source?.may_redistribute_values === false ? null : p.high,
      p.status,
      p.quality ? labelsFor(p.quality).join(" ") : "",
      p.quality?.verification,
      p.quality?.source_type,
      p.quality?.origin,
      p.quality?.transformation,
      p.quality?.estimation_basis,
      p.quality?.publication_status,
      p.source?.title,
      p.source?.publisher,
      p.source?.edition,
      p.withheld || p.source?.may_redistribute_values === false ? null : p.source?.locator,
      (!p.withheld && p.source?.may_redistribute_values !== false && p.source) ? publicSourceUrl(p.source) : null,
      p.source?.licence_code,
      p.withheld ?? "",
      datasetVersion,
    ]);
    downloadText(`mobius-parameters-${datasetVersion.split(" ")[0]}${filtered ? "-filtered" : ""}.csv`, toCsv(header, body));
  };

  return (
    <Page title="Lifecycle database" crumbs={[{ to: "/", label: "MOBIUS" }, { label: "Database" }]}>
      <div className="db-views">
        <Tabs
          label="Database view"
          value={view}
          onChange={(v) => { close(); set({ view: v === "inputs" ? null : v, q: null, used: null, quality: null, sort: null }); }}
          items={[
            { value: "inputs", label: cat.data && !noDataset ? `Simulation inputs · ${all.length}` : "Simulation inputs" },
            { value: "vehicles", label: "Vehicles & coverage" },
            ...(mode === "live" && cat.versions.length > 1 ? [{ value: "all", label: `All versions · ${cat.versions.length}` }] : []),
            { value: "processes", label: "Processes & observations" },
            { value: "seed", label: `Bundled seed records · ${seed.records.length}` },
          ]}
        />
      </div>
      {mode === "live" && !cat.versionsError && cat.versions.length > 0 && view !== "seed" && view !== "all" && <Panel className="version-panel" title="Dataset inventory"
        sub="Selected dataset version, coverage and calculation eligibility."
        actions={<label className="version-picker"><span>Catalog dataset version</span> <select className="input" value={cat.selectedVersion ?? ""} onChange={(event) => { close(); cat.selectVersion(event.target.value); }}>
          {orderByLineage(cat.versions, lineage).map((version) => <option key={version.id} value={version.label}>
            {version.label} · {lineage.get(version.label) ? `${LINEAGE_LABEL[lineage.get(version.label)!]} · ` : ""}{version.is_synthetic ? "Demo" : version.research_reference_only ? "Reference only" : version.status}
          </option>)}
        </select></label>}>
        {selected && <VersionReadiness version={selected} />}
        <div className="version-disclosures">
          <details className="version-inventory-disclosure">
            <summary>
              <span>Browse all {cat.versions.length} {cat.versions.length === 1 ? "version" : "versions"}</span>
              <span className="version-disclosure-meta">Compare status, vehicles &amp; public access</span>
            </summary>
            <div className="version-inventory-body">
              <DatasetInventory versions={cat.versions} selected={cat.selectedVersion} internalAuthorized={internalAuthorized}
                internalConfigured={cat.internalConfigured} onSelect={(label) => { close(); cat.selectVersion(label); }} />
            </div>
          </details>
          {selected && <VersionLineage key={selected.id} version={selected} />}
        </div>
      </Panel>}
      {noDataset && view !== "seed" ? (
        <Panel className="db-panel">
          <Empty icon="database" title="No dataset version is available to this session">
            {cat.internalConfigured && !internalAuthorized ? <>
              No dataset version is published yet. Draft and research versions need internal research access:{" "}
              <Link to="/app">sign in under Simulation › Vehicles</Link>. The bundled seed records stay browsable.
            </> : "The API lists no dataset version this session may read. The bundled seed records stay browsable."}
          </Empty>
        </Panel>
      ) : view === "processes" ? <ProcessCatalog /> : view === "vehicles" ? <VehicleCatalog key={cat.selectedVersion} /> : view === "all" ? (
        <Panel className="db-panel"><AllVersionsVehicles onOpen={(label) => { close(); cat.selectVersion(label); set({ view: "vehicles", q: null, used: null, quality: null, sort: null }); }} /></Panel>
      ) : view === "seed" ? (
        <Panel
          title="Bundled seed records"
          sub={
            <>
              Repository snapshot with source and quality fields. The other tabs show the selected dataset.
              <InfoTip label="About the seed records" title="Seed records">
                Every number as the tracks entered it, with its source document, page and quality fields. Open a row for the locator, range,
                alternatives and notes.
              </InfoTip>
            </>
          }
        >
          <SeedRecords q={q} onQuery={(v) => set({ q: v || null }, true)} />
        </Panel>
      ) : (
        <>
          {!cat.data && !cat.error && (
            <SkeletonRegion label="Loading dataset overview" className="db-overview">
              <StatCardsSkeleton />
            </SkeletonRegion>
          )}
          {cat.data && (
            <Reveal onMount className="db-overview" aria-label="Dataset overview">
              <div className="db-stats">
                <StatCard icon="database" value={all.length} label="Parameters" note="Inputs the simulation reads" tone="ink" active={f === "ALL"} onClick={() => setF("ALL")} />
                <StatCard icon="check" value={count("VERIFIED")} label="Verified" note="Primary source checked" tone="good" active={f === "VERIFIED"} onClick={() => setF("VERIFIED")} />
                <StatCard icon="info" value={count("UNVERIFIED")} label="Unverified" note="Primary read pending" tone="warn" active={f === "UNVERIFIED"} onClick={() => setF("UNVERIFIED")} />
                <StatCard icon="alert" value={sourceRequiredCount} label="Source required" note="Blocks official runs" tone="bad" active={f === "SOURCE_REQUIRED"} onClick={() => setF("SOURCE_REQUIRED")} />
              </div>
              <div
                className="db-coverage"
                role="img"
                aria-label={`${sourcedCount} of ${all.length} parameters have a source${withheldCount ? `, ${withheldCount} of them on licence hold` : ""}; ${sourceRequiredCount} still need one.`}
              >
                <span className="db-coverage-bar">
                  <i data-k="sourced" style={{ flex: shownCount }} />
                  {withheldCount > 0 && <i data-k="withheld" style={{ flex: withheldCount }} />}
                  <i data-k="other" style={{ flex: otherCount }} />
                  <i data-k="required" style={{ flex: sourceRequiredCount }} />
                </span>
                <span className="db-coverage-legend">
                  <span><i data-k="sourced" /> {shownCount} with a source{withheldCount > 0 ? ", shown" : ""}</span>
                  {withheldCount > 0 && (
                    <span title={QUALITY_TIP.WITHHELD}>
                      <i data-k="withheld" /> {withheldCount} on licence hold
                    </span>
                  )}
                  {otherCount > 0 && <span><i data-k="other" /> {otherCount} default or assumed</span>}
                  <span><i data-k="required" /> {sourceRequiredCount} need a source</span>
                </span>
              </div>
            </Reveal>
          )}
          {cat.data && !paramsFailed && all.length > 0 && (
            <Insights
              all={all}
              quality={qualityOptions.map((x) => ({ key: x, name: QUALITY_NAME[x], n: count(x), cls: QUALITY_BADGE[x] ?? `badge-${x.toLowerCase()}` }))}
              activeQuality={f}
              onQuality={(k) => setF(k as Quality)}
              onSearch={(text) => set({ q: text, quality: null, used: null })}
              onOpen={openRecord}
            />
          )}
          <Panel
            className="db-panel"
            title={!cat.data ? "Parameters" : filtered ? `${rows.length} of ${all.length} parameters` : `${all.length} parameters`}
            sub={
              <>
                Open a parameter to see its source and review status.
                <InfoTip label="About this dataset" title="A working dataset">
                  Review status is shown on every record. Values marked unverified still need primary-source review.
                </InfoTip>
              </>
            }
            actions={
              <div className="database-toolbar">
                <div className="search-wrap database-search">
                  <Icon name="search" />
                  <input className="input input-search" type="search" placeholder="Search parameters or sources" aria-label="Search the database" value={q} onChange={(e) => set({ q: e.target.value || null }, true)} />
                </div>
                <button type="button" className="btn btn-glass btn-sm" onClick={exportCsv} disabled={!allowCsv || rows.length === 0} title={allowCsv ? "Download all filtered rows" : "CSV export is unavailable for this catalog or session"}>
                  <Icon name="download" /> CSV
                </button>
              </div>
            }
          >
            {cat.data && (
              <div className="facets" aria-label="Filters">
                <div className="facet" role="group" aria-label="Used by">
                  <span className="facet-label">Used by</span>
                  <div className="facet-chips">
                    {["all", ...powertrains].map((u) => {
                      const n = usedCount(u);
                      return (
                        <button key={u} type="button" className="facet-chip" data-hue={PT_HUE[u]} aria-pressed={used === u} disabled={n === 0 && used !== u} onClick={() => set({ used: u === "all" ? null : u })}>
                          {u !== "all" && <i aria-hidden="true" />}
                          {u === "all" ? "All" : (POWERTRAIN_SHORT[u] ?? u)}
                          <span className="n">{n}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div className="facet" role="group" aria-label="Quality">
                  <span className="facet-label">Quality</span>
                  <div className="facet-chips">
                    {(["ALL", ...qualityOptions] as Quality[]).map((x) => {
                      const n = qualityCount(x);
                      return (
                        <button key={x} type="button" className="facet-chip" aria-pressed={f === x} disabled={n === 0 && f !== x} title={QUALITY_TIP[x]} onClick={() => setF(f === x ? "ALL" : x)}>
                          {x !== "ALL" && <i aria-hidden="true" className={`facet-dot ${QUALITY_BADGE[x] ?? `badge-${x.toLowerCase()}`}`} />}
                          {QUALITY_NAME[x]}
                          <span className="n">{n}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
                {filtered && (
                  <button className="btn btn-ghost btn-sm database-clear" type="button" onClick={() => set({ q: null, used: null, quality: null })}>
                    <Icon name="x" /> Clear filters
                  </button>
                )}
              </div>
            )}
            {cat.error ? (
              cat.needsSignIn ? <SignInPrompt /> : <ErrorState error={cat.error} onRetry={cat.reload} />
            ) : !cat.data ? (
              <SkeletonRegion label="Loading parameters">
                <ChipsSkeleton />
                <TableSkeleton rows={6} />
              </SkeletonRegion>
            ) : paramsFailed ? (
              <Empty icon="alert" title="Parameters could not be loaded">
                The API answered, but its parameter list failed. Other sections still show what loaded.{" "}
                <button className="link" type="button" onClick={cat.reload}>
                  Try again
                </button>
              </Empty>
            ) : rows.length === 0 ? (
              <Empty icon="search" title="No matching parameters">
                Try another search or clear the filters.
              </Empty>
            ) : (
              <>
                <div className="table-wrap database-desktop-table">
                  <table className="table db-table">
                    <colgroup>
                      <col style={{ width: "26%" }} />
                      <col style={{ width: 108 }} />
                      <col style={{ width: 156 }} />
                      <col style={{ width: 136 }} />
                      <col />
                      <col style={{ width: "21%" }} />
                      <col style={{ width: 36 }} />
                    </colgroup>
                    <thead>
                      <tr>
                        <SortHeader k="label" label="Parameter" sort={sort} onSort={onSort} />
                        <SortHeader k="used" label="Used by" sort={sort} onSort={onSort} />
                        <th scope="col" className="r">Base value</th>
                        <SortHeader k="range" label="Sourced range" sort={sort} onSort={onSort} className="r" />
                        <SortHeader k="quality" label="Quality" sort={sort} onSort={onSort} />
                        <SortHeader k="source" label="Source" sort={sort} onSort={onSort} />
                        <th scope="col">
                          <span className="sr-only">Open</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleRows.map((p) => (
                        <tr
                          key={p.code}
                          className="clickable"
                          tabIndex={0}
                          aria-label={`Inspect ${p.label}`}
                          onClick={() => openRecord(p)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              openRecord(p);
                            }
                          }}
                        >
                          <th scope="row">
                            {p.label}
                            <div className="hash">{p.code}</div>
                          </th>
                          <td>
                            <UsedBy p={p} />
                          </td>
                          <td className="r">
                            {p.withheld ? (
                              <span className="badge badge-neutral" title={p.withheld}>
                                <i /> WITHHELD · LICENCE
                              </span>
                            ) : p.base === null ? (
                              <span className="ink-3">—</span>
                            ) : (
                              <span className="db-val" data-long-unit={p.unit.length > 10 ? "true" : undefined}>
                                <strong className="num">{num(p.base)}</strong> <small>{p.unit}</small>
                              </span>
                            )}
                          </td>
                          <td className="r num ink-2 nowrap">
                            {rangeText(p) ? (
                              <span className="db-range">
                                {rangeText(p)}
                                <RangeGlyph p={p} />
                              </span>
                            ) : (
                              <span className="ink-3">—</span>
                            )}
                          </td>
                          <td>
                            <QualityCell p={p} />
                          </td>
                          <td className="ink-2 small">
                            <span className="db-source" title={p.source ? `${p.source.title}${p.source.locator ? ` · ${p.source.locator}` : ""}` : undefined}>
                              {sourceText(p) || <span className="ink-3">No source yet</span>}
                            </span>
                          </td>
                          <td className="db-open" aria-hidden="true">
                            <Icon name="arrowRight" />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="database-mobile-list" aria-label="Database records">
                  {visibleRows.map((p) => (
                    <button type="button" className="db-record" key={p.code} onClick={() => openRecord(p)}>
                      <span className="db-record-head">
                        <span>
                          <strong>{p.label}</strong>
                          <span className="hash">{p.code}</span>
                        </span>
                        <Icon name="arrowRight" />
                      </span>
                      <span className="db-record-value">{p.withheld ? "Value withheld (licence)" : p.base === null ? "No base value" : `${num(p.base)} ${p.unit}`}</span>
                      <span className="db-record-detail">
                        <UsedBy p={p} />
                        {rangeText(p) ? <span className="num"> · Range {rangeText(p)}</span> : ""}
                      </span>
                      <span className="db-record-quality">
                        <QualityCell p={p} />
                      </span>
                      <span className="db-record-source">{sourceText(p) || "No source attached"}</span>
                    </button>
                  ))}
                </div>
                <div className="row db-foot small ink-3">
                  <span role="status">{rows.length ? `${page * pageSize + 1}–${page * pageSize + visibleRows.length}` : "0"} of {rows.length} parameters · {datasetVersion}</span>
                  {rows.length > pageSize && <>
                    <button className="btn btn-glass btn-sm" disabled={page === 0} onClick={() => set({ page: String(page - 1) }, true)}>Previous parameters</button>
                    <button className="btn btn-glass btn-sm" disabled={(page + 1) * pageSize >= rows.length} onClick={() => set({ page: String(page + 1) }, true)}>Next parameters</button>
                  </>}
                  {!allowCsv && !cat.loading && <span>CSV unavailable for this catalog or session.</span>}
                </div>
              </>
            )}
          </Panel>
        </>
      )}
    </Page>
  );
}
