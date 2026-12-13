import { useEffect, useMemo, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { DatasetVersion, Variant } from "../../api/types";
import { Icon, type IconName } from "../../components/Icon";
import { InfoTip } from "../../components/Tip";
import { Banner, useNotMobiusWord } from "../../components/ui";
import { useAssessment } from "../../context/AssessmentContext";
import { useCatalog } from "../../context/CatalogContext";
import { useData } from "../../context/DataContext";
import { EXAMPLES } from "../../data/examples";
import { photoForVehicle, type VehiclePhoto } from "../../data/vehiclePhotos";
import { VehicleSketch } from "../../components/VehicleSketch";
import { CarImage } from "../../components/CarImage";
import { PROVIDER_CREDIT, type CarImageProvider } from "../../lib/carImages";
import { LINEAGE_LABEL, datasetLineage, orderByLineage } from "../../lib/datasetLineage";
import { FU_LABEL, POWERTRAIN_SHORT } from "../../lib/labels";
import { displayName } from "../../lib/names";

const TIER_NOTE = { A: "Planned MVP", B: "Stretch goal", C: "Data pending" } as const;
const SEGMENT_ICON: Record<string, IconName> = { "2W": "2W", "3W": "3W", CAR: "CAR", BUS: "BUS", LGV: "LGV", MHGV: "MHGV" };
const SEGMENT_HUE: Record<string, string> = { "2W": "rose", "3W": "fuel", CAR: "green", BUS: "life", LGV: "battery", MHGV: "elec" };

function calculationUnavailable(v: Variant, version?: DatasetVersion): boolean {
  return version?.research_reference_only === true ||
    (v.dataset_status ?? version?.status) === "retired" ||
    v.has_product_system === false ||
    v.has_compatible_product_system === false;
}

/** Arrow keys move between options in a radio group, as the ARIA pattern requires. */
function rove(e: KeyboardEvent<HTMLElement>) {
  const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (step === undefined) return;
  const group = e.currentTarget.parentElement;
  if (!group) return;
  const items = Array.from(group.querySelectorAll<HTMLElement>('button[role="radio"]'));
  if (items.length < 2) return;
  e.preventDefault();
  const i = items.indexOf(e.currentTarget as HTMLElement);
  const next = items[(i + step + items.length) % items.length];
  next.focus();
  next.click();
}

function VehicleThumb({ v, alt, onProvider }: { v: Variant; alt: string; onProvider?: (p: CarImageProvider | null) => void }) {
  return (
    <CarImage
      className="vehicle-photo"
      query={{ make: v.make, model: v.model, year: v.model_year, powertrain: v.powertrain_code, tile: true }}
      subcategory={v.subcategory_code}
      alt={alt}
      width={1200}
      height={675}
      onProvider={onProvider}
    />
  );
}

/** Step 1: segment → subcategory → variant, inline. Only Tier A pairs with variants can be chosen. */
export function VehicleStep() {
  const { mode, productionCalculations, researchCalculations, syntheticCalculations, internalConfigured, internalAuthorized } = useData();
  const notMobiusWord = useNotMobiusWord();
  const { state, setSegment, setSubcategory, toggleVariant, loadExample, reset, updateScenario } = useAssessment();
  const [, setParams] = useSearchParams();
  const { data, versions, selectedVersion, selectVersion, versionsError, authorizeInternal } = useCatalog();
  const [token, setToken] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [providers, setProviders] = useState<Record<string, CarImageProvider | null>>({});
  useEffect(() => {
    if (!selectedVersion) return;
    if (state.scenario.dataset_version !== selectedVersion) updateScenario({ dataset_version: selectedVersion });
  }, [selectedVersion, state.scenario.dataset_version, updateScenario]);
  const lineage = useMemo(() => datasetLineage(versions), [versions]);
  const activeVersion = versions.find((v) => v.label === (selectedVersion ?? data?.datasetVersion));
  useEffect(() => {
    if (!data || state.variantIds.length === 0) return;
    const visibleIds = new Set(data.variants.filter((v) => !calculationUnavailable(v, activeVersion)).map((v) => v.id));
    for (const id of state.variantIds) {
      if (!visibleIds.has(id)) toggleVariant(id);
    }
  }, [data, activeVersion, state.variantIds, toggleVariant]);
  if (!data) return null;
  const segment = data.segments.find((s) => s.code === state.segment);
  const pairs = data.pairs.filter((p) => p.subcategory_code === state.subcategory);
  const ptName = (c: string) => data.powertrains.find((p) => p.code === c)?.name ?? c;
  const selected = data.variants.filter((v) => state.variantIds.includes(v.id));
  const count = state.variantIds.length;
  const full = count >= 2;
  const clearAll = () => state.variantIds.forEach((id) => toggleVariant(id));

  const unavailable = pairs.filter((p) => !data.variants.some((v) => v.subcategory_code === p.subcategory_code && v.powertrain_code === p.powertrain_code));
  const available = pairs.filter((p) => !unavailable.includes(p));
  const cardCount = available.reduce((n, p) => n + data.variants.filter((v) => v.subcategory_code === p.subcategory_code && v.powertrain_code === p.powertrain_code).length, 0);
  // Credit whichever source actually rendered each picture: the bundled photo's own licence, or the provider.
  const cardVariants = data.variants.filter((v) => available.some((p) => v.subcategory_code === p.subcategory_code && v.powertrain_code === p.powertrain_code));
  const shownPhotos = [
    ...new Map(
      cardVariants
        .filter((v) => providers[v.id] === "local")
        .map((v) => photoForVehicle(v))
        .filter((ph): ph is VehiclePhoto => Boolean(ph))
        .map((ph) => [ph.src, ph] as const),
    ).values(),
  ];
  const shownProviders = [...new Set(Object.values(providers).filter((p): p is Exclude<CarImageProvider, "local"> => !!p && p !== "local"))];
  const selectedDataset = activeVersion;
  const illustrativeDemo = selectedDataset?.is_synthetic ?? syntheticCalculations;
  // Labelled test data on the live API is "synthetic", in mock mode "illustrative": the results page uses the same word.
  const demoWord = notMobiusWord === "Synthetic" ? "synthetic test data" : "illustrative demo";
  const submitToken = async (event: FormEvent) => {
    event.preventDefault();
    if (!token.trim()) return;
    setAuthBusy(true);
    setAuthError(null);
    const accepted = await authorizeInternal(token);
    if (accepted) setToken("");
    else setAuthError("That token was not accepted, or internal research mode is disabled on this server.");
    setAuthBusy(false);
  };

  return (
    <div className="vstep">
      {internalConfigured && !internalAuthorized && (
        <form className="internal-access" onSubmit={submitToken}>
          <label htmlFor="internal-access-token">Internal research access</label>
          <p>Enter the access token provided by the MOBIUS team. The server issues an HttpOnly session cookie; the token is cleared after sign-in and never saved in the site bundle or browser storage.</p>
          <div><input id="internal-access-token" type="password" autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} />
            <button type="submit" className="btn btn-primary btn-sm" disabled={authBusy || !token.trim()}>{authBusy ? "Checking…" : "Unlock research data"}</button></div>
          {authError && <span role="alert">{authError}</span>}
          {versionsError && <span role="alert">{versionsError}</span>}
        </form>
      )}
      {/* Sign-in remounts the catalogue and assessment to isolate research state. */}
      <fieldset className="vstep-selection" disabled={authBusy} aria-label="Vehicle and dataset selection">
      <div className="vstep">
      {mode === "live" && versions.length > 0 && (
        <section className="vstep-block" aria-labelledby="dv-label">
          <h3 id="dv-label" className="vstep-label">
            Dataset version
            {activeVersion?.research_eligible && (
              <span className="badge badge-research" style={{ marginLeft: 8 }}>
                <i /> Internal research scenario · non-production
              </span>
            )}
          </h3>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <select
              id="catalog-dataset"
              aria-labelledby="dv-label"
              className="input"
              style={{ maxWidth: 440 }}
              value={selectedVersion ?? data.datasetVersion ?? ""}
              onChange={(e) => {
                clearAll();
                selectVersion(e.target.value);
              }}
            >
              {orderByLineage(versions, lineage).map((dv) => {
                const role = lineage.get(dv.label);
                const tag = role ? `${LINEAGE_LABEL[role]} · ` : "";
                const kind = (dv.is_synthetic ?? syntheticCalculations)
                  ? demoWord.charAt(0).toUpperCase() + demoWord.slice(1)
                  : dv.research_reference_only
                    ? "Reference ledger (browse only)"
                    : dv.production_eligible
                      ? "Published"
                      : dv.research_eligible
                        ? "Internal research scenario (non-production)"
                        : dv.status === "retired" ? "Retired · historical"
                          : dv.status === "published"
                          ? dv.pinned_count ? "Published (model ineligible)" : "Published (no pinned model)"
                          : "Draft (incomplete)";
                return (
                  <option key={dv.id} value={dv.label}>
                    {dv.label} — {tag}{kind}
                  </option>
                );
              })}
            </select>
            <span className="small ink-3">
              {data.variants.length} vehicle{data.variants.length === 1 ? "" : "s"} in this version
              {illustrativeDemo
                ? ` · ${demoWord}, do not quote`
                : selectedDataset?.research_reference_only
                ? " · reference-only"
                : selectedDataset?.status === "draft"
                  ? " · draft, internal research"
                  : ""}
            </span>
            {versions.length > 1 && <Link className="small" to="/app/database?view=all">Find a vehicle in all {versions.length} versions</Link>}
          </div>
        </section>
      )}
      {!illustrativeDemo && (selectedDataset?.status === "draft" || selectedDataset?.research_reference_only) && (
        <Banner
          tone="info"
          title={
            selectedDataset?.research_reference_only
              ? "Reference-only dataset: browse only"
              : researchCalculations && selectedDataset.research_eligible
                ? "Authorized internal research mode"
                : "Draft catalogue: browse only"
          }
        >
          {selectedDataset?.research_reference_only
            ? "Reference-only datasets are browseable for ledger comparison and cannot execute lifecycle calculations."
            : researchCalculations && selectedDataset.research_eligible
              ? "Exploratory calculations are labeled as research results. Production calculation readiness remains separate."
              : "Vehicles are visible for review. Draft calculations require authorized research access and an enabled characterisation method."}
          {productionCalculations && " Strict production calculations are also available for published records."}
        </Banner>
      )}
      {state.runIds.length > 0 && (
        <div className="vstep-resume" role="status">
          <Icon name="refresh" />
          <div className="vstep-starter-text">
            <strong>You have a comparison from before</strong>
            <span>
              {selected.length ? selected.map((v) => `${v.make} ${displayName(v)}`).join(" vs ") : "Your last run"}. Its results stay until you run again.
            </span>
          </div>
          <div className="vstep-resume-actions">
            <button className="btn btn-glass btn-sm" onClick={() => setParams((p) => { const n = new URLSearchParams(p); n.set("step", "results"); return n; })}>
              View results
            </button>
            <button className="btn btn-ghost btn-sm" onClick={reset}>
              Start over
            </button>
          </div>
        </div>
      )}
      {mode === "illustrative" && count === 0 && (
        <div className="vstep-starter">
          <span className="vstep-starter-pair" aria-hidden="true">
            <span data-hue="fuel">
              <Icon name="fuel" />
            </span>
            <span data-hue="elec">
              <Icon name="use" />
            </span>
          </span>
          <div className="vstep-starter-text">
            <strong>New here? Try the Nexon petrol vs Nexon.ev example</strong>
            <span>It walks the whole flow; open inputs come pre-filled as labelled assumptions.</span>
          </div>
          <button className="btn btn-primary btn-sm" onClick={() => loadExample(EXAMPLES[0])}>
            Load example <Icon name="arrowRight" />
          </button>
        </div>
      )}
      {count > 0 && (
        <div className="pair-strip" role="status" aria-live="polite">
          <span className="pair-count">{count} of 2 selected</span>
          <div className="pair-chips">
            {selected.map((v) => (
              <button
                key={v.id}
                type="button"
                className="pair-chip"
                onClick={() => toggleVariant(v.id)}
                aria-label={`Remove ${v.make} ${v.model} from the comparison`}
              >
                {v.make} {displayName(v)}
                <Icon name="x" />
              </button>
            ))}
          </div>
          <span className="small ink-3" style={{ flex: "1 1 200px" }}>
            {count === 1 ? "Add a second vehicle to compare two lifecycles. One vehicle still runs on its own." : "Both vehicles use the assumptions you set in the next step."}
          </span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={clearAll}>
            Clear
          </button>
        </div>
      )}

      <section className="vstep-block" aria-labelledby="seg-label">
        <h3 id="seg-label" className="vstep-label">
          Segment
          <InfoTip label="About segments and tiers" title="Segments and tiers">
            Six segments follow India's L, M and N vehicle categories (the code beside each name). Planned MVP is the pair MOBIUS calculates
            first, and the only one that runs in this build; stretch goal comes next if time allows; data pending is mapped without emission
            data yet.
          </InfoTip>
        </h3>
        <div className="seg-list" role="radiogroup" aria-labelledby="seg-label">
          {data.segments.map((s, i) => (
            <button
              key={s.code}
              type="button"
              role="radio"
              className="seg-row"
              data-hue={SEGMENT_HUE[s.code]}
              data-tier={s.tier}
              aria-checked={state.segment === s.code}
              tabIndex={state.segment ? (state.segment === s.code ? 0 : -1) : i === 0 ? 0 : -1}
              onClick={() => setSegment(s.code)}
              onKeyDown={rove}
            >
              <span className="radio-dot" aria-hidden="true" />
              <Icon name={SEGMENT_ICON[s.code] ?? "CAR"} className="seg-row-icon" />
              <span className="seg-row-name">
                {s.name}
                <span className="seg-row-code">{s.regulatory_codes.join(" · ")}</span>
              </span>
              <span className="seg-row-tier" data-tier={s.tier}>
                <i aria-hidden="true" />
                {TIER_NOTE[s.tier]}
              </span>
            </button>
          ))}
        </div>
      </section>

      {segment && (
        <section className="vstep-block" aria-labelledby="body-label">
          <h3 id="body-label" className="vstep-label">
            Body type
            {state.subcategory && (
              <InfoTip label="How results are expressed" title="Functional unit">
                Results for this body type read per {FU_LABEL[segment.subcategories.find((x) => x.code === state.subcategory)!.functional_unit]}, the
                unit every comparison uses so vehicles are compared fairly.
              </InfoTip>
            )}
          </h3>
          <div className="pill-group" role="radiogroup" aria-labelledby="body-label">
            {segment.subcategories.map((s, i) => (
              <button
                key={s.code}
                type="button"
                role="radio"
                className="pill-option pill-option-body"
                aria-checked={state.subcategory === s.code}
                tabIndex={state.subcategory ? (state.subcategory === s.code ? 0 : -1) : i === 0 ? 0 : -1}
                onClick={() => setSubcategory(s.code)}
                onKeyDown={rove}
              >
                <VehicleSketch subcategory={s.code} className="pill-sketch" />
                <span>{s.name}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {state.subcategory && (
        <section className="vstep-block" aria-labelledby="var-label">
          <h3 id="var-label" className="vstep-label">
            Vehicles
            <span className="vstep-hint">{full ? "Two selected" : count === 1 ? "One selected, add a second" : "Choose up to two"}</span>
          </h3>
          {cardCount === 0 && (
            <Banner tone={versionsError ? "warning" : "info"} title={versionsError ? "Catalogue access failed" : data.missing.includes("variants") ? "Vehicle catalogue request failed" : versions.length === 0 ? "No accessible dataset versions" : data.variants.length === 0 ? "No vehicles in this selected dataset" : "No vehicles in this body type"}>
              {versionsError ?? data.catalogueError ?? (versions.length === 0
                ? "The database has no published catalogue available to this account. Internal draft datasets require authorization."
                : data.variants.length === 0
                  ? `The selected version ${selectedVersion ?? ""} contains no catalogue vehicles.`
                  : "This category has no vehicles in the selected dataset. Choose another body type or dataset.")}
            </Banner>
          )}
          <div className="vcard-grid" role="group" aria-labelledby="var-label" data-pair={full && cardCount === 2 ? true : undefined}>
            {available.flatMap((p) =>
              data.variants
                .filter((v) => v.subcategory_code === p.subcategory_code && v.powertrain_code === p.powertrain_code)
                .map((v) => {
                  const on = state.variantIds.includes(v.id);
                  const unavailableForCalculation = calculationUnavailable(v, activeVersion);
                  return (
                    <button
                      key={v.id}
                      type="button"
                      role="checkbox"
                      aria-checked={on}
                      disabled={unavailableForCalculation}
                      className="vcard"
                      style={{ ["--c" as string]: v.powertrain_code === "BEV" ? "var(--series-ev)" : "var(--series-ice)" }}
                      onClick={() => toggleVariant(v.id)}
                    >
                      <span className="vcard-photo">
                        <VehicleThumb v={v} alt={`${v.make} ${displayName(v)} reference photo`} onProvider={(pv) => setProviders((m) => (m[v.id] === pv ? m : { ...m, [v.id]: pv }))} />
                        <span className="vcard-type">{POWERTRAIN_SHORT[v.powertrain_code]}</span>
                        <span className="tick vcard-check" aria-hidden="true">
                          {on && <Icon name="check" />}
                        </span>
                        {on && <span className="vcard-slot">Vehicle {state.variantIds.indexOf(v.id) + 1}</span>}
                      </span>
                      <span className="vcard-body">
                        <strong className="vcard-name">
                          {v.make} {displayName(v)}
                        </strong>
                        <span className="vcard-spec">{v.variant}</span>
                        <span className="vcard-meta">
                          <span>
                            <i>Kerb weight</i>
                            {v.kerb_weight_kg ? `${v.kerb_weight_kg.toLocaleString("en-GB")} kg` : <ToConfirm />}
                          </span>
                          <span>
                            <i>Model year</i>
                            {v.model_year ?? <ToConfirm />}
                          </span>
                        </span>
                        {v.dataset_status === "draft" && <span className="badge badge-neutral">Draft · research</span>}
                        {v.has_specifications === false && <span className="badge badge-neutral">Specifications missing</span>}
                        {v.has_product_system === false && <span className="badge badge-neutral">Product system missing</span>}
                        {unavailableForCalculation
                          ? <span className="small">Catalogue reference · calculation unavailable</span>
                          : v.has_specifications && v.has_product_system && <span className="small">Calculation coverage checked separately</span>}
                      </span>
                    </button>
                  );
                }),
            )}
            {/* Two vehicles side by side read as a match-up, as in T&E's "compare cars" view. */}
            {full && cardCount === 2 && (
              <span className="vcard-vs" aria-hidden="true">
                vs
              </span>
            )}
          </div>
          {full && cardCount === 2 && <PairSpecs vehicles={state.variantIds.map((id) => data.variants.find((v) => v.id === id)).filter((v): v is Variant => Boolean(v))} />}
          {(shownPhotos.length > 0 || shownProviders.length > 0) && (
            <p className="vstep-credit">
              {shownProviders.length > 0 && (
                <>
                  Images:{" "}
                  {shownProviders.map((pv, i) => (
                    <span key={pv}>
                      {i > 0 && ", "}
                      <a href={PROVIDER_CREDIT[pv].href} target="_blank" rel="noreferrer">
                        {PROVIDER_CREDIT[pv].label}
                      </a>
                    </span>
                  ))}
                  {shownPhotos.length > 0 ? ". " : "."}
                </>
              )}
              {shownPhotos.length > 0 && "Photos: "}
              {shownPhotos.map((ph, i) => (
                <span key={ph.src}>
                  {i > 0 && "; "}
                  <a href={ph.source} target="_blank" rel="noreferrer">
                    {ph.reference}
                  </a>{" "}
                  ({ph.licence})
                </span>
              ))}
              {shownPhotos.length > 0 && "."}
            </p>
          )}
          {unavailable.length > 0 && (
            <details className="vstep-pending">
              <summary>
                <span className="vstep-pending-title">
                  {unavailable.length} more powertrain{unavailable.length === 1 ? "" : "s"} mapped, no emission data yet
                </span>
                <span className="vstep-pending-names">{unavailable.map((p) => ptName(p.powertrain_code)).join(" · ")}</span>
              </summary>
              <ul>
                {unavailable.map((p) => (
                  <li key={p.powertrain_code}>
                    <span>{ptName(p.powertrain_code)}</span>
                    <span className="ink-3">{p.tier === "B" ? "Stretch goal · after the Nexon pair passes V1–V18" : "Framework ready, data pending"}</span>
                    {p.required_inputs && p.required_inputs.length > 0 && (
                      <span className="vstep-pending-needs small ink-3">Missing: {p.required_inputs.join(" · ")}</span>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}
      </div>
      </fieldset>
    </div>
  );
}

/** A catalogue value not yet confirmed from a source: the source-required badge, never plain text. */
function ToConfirm() {
  return (
    <span className="badge badge-source_required vcard-confirm" title="Not yet confirmed from a source">
      <i /> To confirm
    </span>
  );
}

/**
 * The chosen pair side by side, field by field, from the catalogue record only. A missing value stays
 * "To confirm"; nothing is filled in. Calculation coverage is checked separately in Missing data.
 */
export function PairSpecs({ vehicles }: { vehicles: Variant[] }) {
  if (vehicles.length !== 2) return null;
  const status = (v: Variant) =>
    v.has_specifications === false
      ? "Specifications missing"
      : v.has_product_system === false
        ? "Product system missing"
        : v.has_specifications && v.has_product_system
          ? "Catalogue available"
          : "Not reported";
  const rows: { label: string; value: (v: Variant) => ReactNode }[] = [
    { label: "Powertrain", value: (v) => POWERTRAIN_SHORT[v.powertrain_code] ?? v.powertrain_code },
    { label: "Variant", value: (v) => v.variant || <ToConfirm /> },
    { label: "Kerb weight", value: (v) => (v.kerb_weight_kg ? `${v.kerb_weight_kg.toLocaleString("en-GB")} kg` : <ToConfirm />) },
    { label: "Model year", value: (v) => v.model_year ?? <ToConfirm /> },
    { label: "Dataset", value: (v) => <code>{v.dataset_version}</code> },
    { label: "Catalogue", value: status },
  ];
  return (
    <div className="pair-specs table-wrap" role="region" aria-label="The two vehicles side by side" tabIndex={0}>
      <table className="table">
        <caption className="sr-only">Catalogue specifications of the two chosen vehicles</caption>
        <thead>
          <tr>
            <th scope="col">
              <span className="sr-only">Field</span>
            </th>
            {vehicles.map((v) => (
              <th key={v.id} scope="col">
                <span
                  className="pair-swatch"
                  aria-hidden="true"
                  style={{ ["--c" as string]: v.powertrain_code === "BEV" ? "var(--series-ev)" : "var(--series-ice)" }}
                />
                {v.make} {displayName(v)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <th scope="row">{r.label}</th>
              {vehicles.map((v) => (
                <td key={v.id}>{r.value(v)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
