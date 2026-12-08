import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import type { Variant } from "../../api/types";
import { Icon, type IconName } from "../../components/Icon";
import { InfoTip } from "../../components/Tip";
import { Banner } from "../../components/ui";
import { useAssessment } from "../../context/AssessmentContext";
import { useCatalog } from "../../context/CatalogContext";
import { useData } from "../../context/DataContext";
import { EXAMPLES } from "../../data/examples";
import { VEHICLE_PHOTOS } from "../../data/vehiclePhotos";
import { CarImage } from "../../components/CarImage";
import { PROVIDER_CREDIT, type CarImageProvider } from "../../lib/carImages";
import { FU_LABEL, POWERTRAIN_SHORT } from "../../lib/labels";
import { displayName } from "../../lib/names";

const TIER_NOTE = { A: "Planned MVP", B: "Stretch goal", C: "Data pending" } as const;
const SEGMENT_ICON: Record<string, IconName> = { "2W": "2W", "3W": "3W", CAR: "CAR", BUS: "BUS", LGV: "LGV", MHGV: "MHGV" };
const SEGMENT_HUE: Record<string, string> = { "2W": "rose", "3W": "fuel", CAR: "green", BUS: "life", LGV: "battery", MHGV: "elec" };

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
      alt={alt}
      width={1200}
      height={675}
      onProvider={onProvider}
    />
  );
}

/** Step 1: segment → subcategory → variant, inline. Only Tier A pairs with variants can be chosen. */
export function VehicleStep() {
  const { mode, productionCalculations, researchCalculations, internalConfigured, internalAuthorized } = useData();
  const { state, setSegment, setSubcategory, toggleVariant, loadExample, reset, updateScenario } = useAssessment();
  const [, setParams] = useSearchParams();
  const { data, versions, selectedVersion, selectVersion, versionsError, authorizeInternal } = useCatalog();
  const [token, setToken] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const lastVersion = useRef<string | null>(null);
  const [providers, setProviders] = useState<Record<string, CarImageProvider | null>>({});
  useEffect(() => {
    if (!selectedVersion) return;
    if (state.scenario.dataset_version !== selectedVersion) updateScenario({ dataset_version: selectedVersion });
    if (lastVersion.current !== selectedVersion && selectedVersion.toLowerCase().includes("nexon-research")) {
      setSegment("CAR");
      setSubcategory("CAR_COMPACT_SUV");
    }
    lastVersion.current = selectedVersion;
  }, [selectedVersion, state.scenario.dataset_version, updateScenario, setSegment, setSubcategory]);
  if (!data) return null;
  const segment = data.segments.find((s) => s.code === state.segment);
  const pairs = data.pairs.filter((p) => p.subcategory_code === state.subcategory);
  const ptName = (c: string) => data.powertrains.find((p) => p.code === c)?.name ?? c;
  const selected = data.variants.filter((v) => state.variantIds.includes(v.id));
  const count = state.variantIds.length;
  const full = count >= 2;
  const clearAll = () => state.variantIds.forEach((id) => toggleVariant(id));

  const available = pairs.filter((p) => data.variants.some((v) => v.subcategory_code === p.subcategory_code && v.powertrain_code === p.powertrain_code));
  const unavailable = pairs.filter((p) => !available.includes(p));
  const cardCount = available.reduce((n, p) => n + data.variants.filter((v) => v.subcategory_code === p.subcategory_code && v.powertrain_code === p.powertrain_code).length, 0);
  // Credit whichever source actually rendered each picture: the bundled photo's own licence, or the provider.
  const shownPhotos = available.filter((p) => (providers[p.powertrain_code] ?? "local") === "local").map((p) => VEHICLE_PHOTOS[p.powertrain_code]).filter(Boolean);
  const shownProviders = [...new Set(Object.values(providers).filter((p): p is Exclude<CarImageProvider, "local"> => !!p && p !== "local"))];
  const selectedDataset = versions.find((v) => v.label === selectedVersion);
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
          <p>Enter the access token provided by the MOBIUS team. It stays in this tab and is not saved in the site bundle or browser storage.</p>
          <div><input id="internal-access-token" type="password" autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} />
            <button type="submit" className="btn btn-primary btn-sm" disabled={authBusy || !token.trim()}>{authBusy ? "Checking…" : "Unlock research data"}</button></div>
          {authError && <span role="alert">{authError}</span>}
          {versionsError && <span role="alert">{versionsError}</span>}
        </form>
      )}
      {versions.length > 0 && (
        <section className="dataset-picker" aria-label="Catalogue dataset">
          <label htmlFor="catalog-dataset">Catalogue dataset</label>
          <select id="catalog-dataset" value={selectedVersion ?? ""} onChange={(event) => selectVersion(event.target.value)}>
            {versions.map((version) => {
              const kind = version.research_reference_only || version.label === "nexon-research-scenario-20261208" ? "Nexon research scenario" :
                version.label === "nexon-pair-candidate-20261208" ? "Exact Nexon candidate" :
                version.label === "2026-04-india-v0.1" ? "Historical dataset" :
                version.label === "track13-scientific-20261207" ? "Vehicle catalogue" : version.status;
              return <option key={version.id} value={version.label}>{kind} · {version.label}</option>;
            })}
          </select>
          <span>{data.variants.length} vehicles in this version{selectedDataset?.status === "draft" ? " · draft, for internal research" : ""}</span>
        </section>
      )}
      {(selectedDataset?.status === "draft" || selectedDataset?.research_reference_only) && (
        <Banner tone="info" title={researchCalculations ? "Authorized internal research mode" : "Draft catalogue: browse only"}>
          {researchCalculations
            ? "Exploratory calculations are labeled as research results. Production calculation readiness remains separate."
            : "Vehicles are visible for review, but this draft is not calculation-ready without authorized research mode."}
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
                className="pill-option"
                aria-checked={state.subcategory === s.code}
                tabIndex={state.subcategory ? (state.subcategory === s.code ? 0 : -1) : i === 0 ? 0 : -1}
                onClick={() => setSubcategory(s.code)}
                onKeyDown={rove}
              >
                {s.name}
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
                  return (
                    <button
                      key={v.id}
                      type="button"
                      role="checkbox"
                      aria-checked={on}
                      className="vcard"
                      style={{ ["--c" as string]: v.powertrain_code === "BEV" ? "var(--series-ev)" : "var(--series-ice)" }}
                      onClick={() => toggleVariant(v.id)}
                    >
                      <span className="vcard-photo">
                        <VehicleThumb v={v} alt={`${v.make} ${displayName(v)} reference photo`} onProvider={(pv) => setProviders((m) => (m[v.powertrain_code] === pv ? m : { ...m, [v.powertrain_code]: pv }))} />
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
                            {v.kerb_weight_kg ? `${v.kerb_weight_kg.toLocaleString("en-GB")} kg` : "To confirm"}
                          </span>
                          <span>
                            <i>Model year</i>
                            {v.model_year ?? "To confirm"}
                          </span>
                        </span>
                        {v.dataset_status === "draft" && <span className="badge badge-neutral">Draft · research</span>}
                        {v.has_specifications === false && <span className="badge badge-neutral">Specifications missing</span>}
                        {v.has_product_system === false && <span className="badge badge-neutral">Product system missing</span>}
                        {v.has_specifications && v.has_product_system && <span className="small">Catalogue available · calculation coverage checked separately</span>}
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
  );
}
