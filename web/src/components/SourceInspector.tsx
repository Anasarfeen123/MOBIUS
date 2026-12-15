// Source Inspector drawer. Owner: Track 5 (Siddharth). Track 4 provides the trigger contract
// (context/InspectorContext.tsx) and this first rendering from real fixture/API metadata.
// The source link is built from the registry URL (data/records/sources.yaml) and the record's locator.
import { useEffect, useRef } from "react";
import type { CatalogObservation, QualityFields, SourceRef } from "../api/types";
import { ApiError } from "../data/source";
import { useData } from "../context/DataContext";
import { publicSourceUrl } from "../lib/disclosure";
import { isReferenceFlow } from "../lib/observation";
import { useAsync } from "../lib/useAsync";
import { useInspector, type InspectTarget } from "../context/InspectorContext";
import { mass, num, pct } from "../lib/format";
import { STAGE_LABEL } from "../lib/labels";
import { FIELD_LABEL, VALUE_LABEL } from "../lib/quality";
import { Icon } from "./Icon";
import { Banner, QualityBadges } from "./ui";

/**
 * Link to the source, opened at the page the locator names where the document is a PDF
 * ("PDF page 59" → #page=59, the fragment every browser PDF viewer understands).
 */
export function sourceHref(source: Pick<SourceRef, "url" | "locator">): string | null {
  const href = publicSourceUrl(source);
  if (!href) return null;
  const page = /PDF page\s+(\d+)/i.exec(source.locator ?? "") ?? /\bpage\s+(\d+)/i.exec(source.locator ?? "");
  return /pdf/i.test(href) && page && !href.includes("#") ? `${href}#page=${page[1]}` : href;
}

/** "Value withheld: the X licence …" → "The X licence …", for use under a "Value withheld." title. */
const withheldReason = (reason: string) => {
  const rest = reason.replace(/^Value withheld:\s*/i, "");
  return rest.charAt(0).toUpperCase() + rest.slice(1);
};

function SourceLink({ source }: { source: SourceRef }) {
  const href = sourceHref(source);
  if (!href) return <span className="small ink-3">No link on record yet: the curator still has to add this source's URL.</span>;
  return (
    <a className="btn btn-ghost btn-sm" href={href} target="_blank" rel="noreferrer">
      <Icon name="external" /> Open the source{href.includes("#page=") ? ` at page ${href.split("#page=")[1]}` : ""}
    </a>
  );
}

function SourceBlock({ source: embedded, withheld, verification, citationStatus, referenceFlow }: {
  source: SourceRef | null; withheld?: boolean; verification?: string;
  /** Observation citation state from the API (#103); undefined on older APIs. */
  citationStatus?: CatalogObservation["citation_status"]; referenceFlow?: boolean;
}) {
  const { source: api } = useData();
  const details = useAsync(async () => !withheld && embedded?.id && api?.sourceDetail
    ? api.sourceDetail(embedded.id) : null, [api, embedded?.id, withheld]);
  const source = embedded && !withheld && details.data?.id === embedded.id ? { ...embedded!, ...details.data, locator: embedded!.locator || details.data?.locator || "" } : embedded;
  // 403/404 on the detail endpoint means this session may not read the source record (publication
  // and licence gates), not that the request failed: retrying cannot help, and "unknown" would mislead.
  const undisclosed = details.error instanceof ApiError && (details.error.status === 403 || details.error.status === 404);
  if (!source && referenceFlow)
    return (
      <Banner tone="info" title="Reference flow: no citation.">
        This flow sets the unit quantity the process is expressed in. It is part of the model's structure, not a
        measured inventory value, so the API links no citation to it. Its recorded verification is shown above.
      </Banner>
    );
  if (!source && citationStatus === "withheld")
    return <Banner tone="info" title="Citation withheld.">The licence of this value's source does not allow its citation to be shown here.</Banner>;
  if (!source && citationStatus === "missing")
    return (
      <Banner tone="warning" title="Citation missing.">
        The API reports no source linked to this inventory value{verification === "verified"
          ? ". Its process is recorded as verified, but the citation for this value cannot be shown." : "."}
      </Banner>
    );
  if (!source)
    // The API can label a value verified without attaching its citation (e.g. a process reference flow).
    // Say exactly that rather than calling a verified value an unverified gap.
    return verification === "verified" ? (
      <Banner tone="warning" title="No source attached.">
        The API marks this value verified but sends no citation for it, so its source cannot be shown here.
      </Banner>
    ) : (
      <Banner tone="warning" title="No source on record.">
        This value is a team estimate or a gap. It cannot be marked VERIFIED until a curator has read it from a primary source.
      </Banner>
    );
  return (
    <>
    {referenceFlow && <p className="small ink-3 structural-inherited">This citation is linked to the process's reference definition. It is not evidence of a measurement of this flow.</p>}
    <dl className="kv">
      <dt>Source</dt>
      <dd>{source.title || <span className="ink-3">{withheld ? "Withheld with the value (licence)" : "—"}</span>}</dd>
      {!withheld && source.publisher && (
        <>
          <dt>Publisher</dt>
          <dd>{source.publisher}</dd>
        </>
      )}
      {!withheld && source.edition && (
        <>
          <dt>Edition</dt>
          <dd>{source.edition}</dd>
        </>
      )}
      {!withheld && source.published_on && <><dt>Published</dt><dd>{source.published_on}</dd></>}
      <dt>Locator</dt>
      <dd>{withheld ? <span className="ink-3">Withheld with the value (licence)</span> : source.locator || <span className="ink-3">—</span>}</dd>
      <dt>Citation key</dt>
      <dd className="mono">{source.citation_key}</dd>
      <dt>Licence</dt>
      <dd className="mono">{source.licence_code ?? "—"}</dd>
      {!withheld && source.licence_attribution && <><dt>Attribution</dt><dd>{source.licence_attribution}</dd></>}
      {!withheld && <>
        <dt>Document SHA-256</dt><dd className="mono">{source.document_sha256 ?? "Unavailable"}</dd>
        <dt>Licence permissions</dt>
        <dd>{undisclosed ? <span className="ink-3">Not disclosed to this session</span> : [
          ["Store", source.may_store_values],
          ["Transform", source.may_transform_values],
          ["Redistribute", source.may_redistribute_values],
          ...(source.may_redistribute_documents === undefined ? [] : [["Redistribute documents", source.may_redistribute_documents]]),
        ].map(([label, allowed]) => `${label}: ${allowed === true ? "allowed" : allowed === false ? "restricted" : "unknown"}`).join(" · ")}</dd>
        {undisclosed && <dd className="small ink-3 source-undisclosed">The API did not return this source's full record to this session, usually because the source is not cleared for public release. The citation above comes with the calculation itself.</dd>}
        <dt>Source history</dt><dd>{source.history?.length
          ? <ul>{source.history.map((entry, index) => <li key={index}>{entry.version} {entry.date} {entry.note}</li>)}</ul>
          : embedded?.id && api?.sourceDetail && details.loading ? "Loading history…"
            : undisclosed ? <span className="ink-3">Not disclosed to this session</span>
            : details.error ? <button className="link-btn" onClick={details.reload}>Retry source details</button>
              : "No history supplied"}</dd>
      </>}
      <dt>Document</dt>
      <dd>
        {withheld ? "Withheld (licence)" : source.url ? <SourceLink source={source} /> : "Unavailable"}
      </dd>
    </dl>
    </>
  );
}

function FieldsBlock({ q }: { q: QualityFields | null }) {
  if (!q) return null;
  return (
    <dl className="kv">
      {(Object.keys(FIELD_LABEL) as (keyof QualityFields)[]).map((k) => (
        <div key={k} style={{ display: "contents" }}>
          <dt>{FIELD_LABEL[k]}</dt>
          <dd>{VALUE_LABEL[q[k]] ?? q[k]}</dd>
        </div>
      ))}
    </dl>
  );
}

function Body({ t }: { t: InspectTarget }) {
  switch (t.kind) {
    case "composition": {
      const line = t.line;
      // The line carries only a source UUID and locator; the source metadata comes from GET /sources/{id}.
      const source = line.source_id ? { id: line.source_id, citation_key: "", title: "", locator: line.locator ?? "" } : null;
      return <>
        <div className="stack">
          <p className="small ink-3">{t.datasetVersion} · {t.variantName} · {line.material_code}</p>
          {line.withheld
            ? <Banner tone="info" title="Mass withheld.">The licence of this line's source does not allow its value or source to be shown here.</Banner>
            : <div className="figure">{line.mass_kg == null ? "—" : num(line.mass_kg)}<small>kg</small></div>}
          {!line.withheld && line.mass_kg == null && <p>No mass is recorded for this line.</p>}
          <dl className="kv">
            <dt>Material</dt><dd>{line.material_name}</dd>
            <dt>Range</dt><dd>{line.mass_low_kg != null && line.mass_high_kg != null ? `${num(line.mass_low_kg)}–${num(line.mass_high_kg)} kg` : "None recorded"}</dd>
            <dt>Basis</dt><dd>{line.basis}</dd>
            <dt>Origin</dt><dd>{line.origin}</dd>
          </dl>
        </div>
        <section className="stack"><h3>Source</h3>{line.withheld
          ? <Banner tone="info" title="Source withheld.">Withheld with the value (licence).</Banner>
          : <SourceBlock key={line.id} source={source} />}</section>
      </>;
    }
    case "observation": {
      const row = t.observation;
      return <>
        <div className="stack">
          <p className="small ink-3">{row.dataset_version} · {row.process_code}</p>
          {row.withheld
            ? <Banner tone="info" title="Value withheld.">{withheldReason(row.withheld)}</Banner>
            : <div className="figure">{row.value == null ? "—" : num(row.value)}<small>{row.unit}</small></div>}
          {row.derivation_status === "cutoff" && <p>Cut-off flow. Its amount is an inventory entry. The calculation excludes its associated emissions.</p>}
          {isReferenceFlow(row) ? <>
            <p className="structural-note">
              <span className="badge badge-structural">Reference flow · structural</span>{" "}
              It defines the process's unit quantity. It is part of the model's structure, not a measured inventory observation,
              and has no independent evidence of its own.
            </p>
            <div>
              <p className="small ink-3 structural-inherited">Labels as recorded; they may be inherited from the process record and do not describe a measurement of this flow.</p>
              <QualityBadges quality={row.quality} hasSource={Boolean(row.source)} />
            </div>
          </> : <QualityBadges quality={row.quality} hasSource={Boolean(row.source)} />}
        </div>
        <section className="stack"><h3>Source</h3><SourceBlock key={row.id} source={row.source} withheld={Boolean(row.withheld)} verification={row.quality?.verification}
          citationStatus={row.citation_status} referenceFlow={isReferenceFlow(row)} /></section>
        <section className="stack"><h3>{isReferenceFlow(row) ? "Quality fields (as recorded, may be the process's)" : "Quality fields"}</h3><FieldsBlock q={row.quality} /></section>
      </>;
    }
    case "parameter": {
      const p = t.parameter;
      return (
        <>
          <div className="stack">
                        {p.withheld ? (
              <Banner tone="info" title="Value withheld.">
                {withheldReason(p.withheld)}.{" "}
                {p.source?.title
                  ? "The citation and licence are shown below."
                  : "Its source details and quality labels are held back with it; the citation key and licence are below."}
              </Banner>
            ) : (
              <div className="figure">
                {(() => {
                  const v = t.value ?? p.base;
                  return v === null || v === undefined ? "—" : num(v);
                })()}
                <small>{p.unit}</small>
              </div>
            )}
            {!(p.withheld && !p.quality) && <QualityBadges quality={p.quality} hasSource={p.status === "sourced" || Boolean(p.source)} userAssumption={t.userAssumption} />}
            <p className="ink-2">{p.why}</p>
            {p.note && <p className="small ink-3">{p.note}</p>}
          </div>
          <section className="stack">
            <h3>Source</h3>
            <SourceBlock source={p.source} withheld={!!p.withheld} verification={p.status === "sourced" ? p.quality?.verification : undefined} />
          </section>
          <section className="stack">
            <h3>Quality fields</h3>
            <FieldsBlock q={p.quality} />
          </section>
        </>
      );
    }
    case "input":
      return (
        <>
          <div className="stack">
            <span className="small ink-3">{STAGE_LABEL[t.input.stage]}</span>
            <div className="figure">
              {mass(t.input.value)}
              <small>{pct(t.input.share_of_total)} of total</small>
            </div>
            <QualityBadges quality={t.input.quality} hasSource={Boolean(t.input.source)} />
          </div>
          <section className="stack">
            <h3>Source</h3>
            <SourceBlock source={t.input.source} verification={t.input.quality?.verification} />
          </section>
          <section className="stack">
            <h3>Quality fields</h3>
            <FieldsBlock q={t.input.quality} />
          </section>
          <section className="stack">
            <h3>Calculation context</h3>
            <dl className="kv">
              <dt>Run</dt>
              <dd className="mono">{t.run.run_id}</dd>
              <dt>Dataset version</dt>
              <dd>{t.run.dataset_version}</dd>
              <dt>Engine</dt>
              <dd>{t.run.engine}</dd>
            </dl>
          </section>
        </>
      );
    case "stage": {
      const inputs = t.run.inputs.filter((i) => i.stage === t.stage.stage);
      return (
        <>
          <div className="stack">
            <span className="small ink-3">{t.variantName}</span>
            <div className="figure">
              {mass(t.stage.kg_co2e)}
              <small>{pct(t.stage.kg_co2e / t.run.total_kg_co2e)} of total</small>
            </div>
          </div>
          <section className="stack">
            <h3>Inputs in this stage</h3>
            {inputs.map((i) => (
              <div key={i.code} className="inset stack" style={{ gap: 8 }}>
                <div className="row between">
                  <strong className="small">{i.label}</strong>
                  <span className="num">{num(i.value, 0)} {i.unit}</span>
                </div>
                <QualityBadges quality={i.quality} hasSource={Boolean(i.source)} />
                <span className="small ink-3">
                  {i.source ? `${i.source.publisher ?? i.source.title} · ${i.source.locator}` : "No source on record"}
                </span>
              </div>
            ))}
          </section>
        </>
      );
    }
    case "run":
      return (
        <dl className="kv">
          <dt>Run</dt>
          <dd className="mono">{t.run.run_id}</dd>
          <dt>Snapshot SHA-256</dt>
          <dd className="mono">{t.run.snapshot_hash}</dd>
          <dt>Dataset version</dt>
          <dd>{t.run.dataset_version}</dd>
          <dt>Engine</dt>
          <dd>{t.run.engine}</dd>
          {Object.entries(t.run.versions).map(([k, v]) => (
            <div key={k} style={{ display: "contents" }}>
              <dt>{k}</dt>
              <dd className="mono">{v}</dd>
            </div>
          ))}
        </dl>
      );
  }
}

function titleOf(t: InspectTarget): string {
  switch (t.kind) {
    case "observation":
      return t.observation.label;
    case "composition":
      return `${t.line.component} · ${t.line.material_name}`;
    case "parameter":
      return t.parameter.label;
    case "input":
      return t.input.label;
    case "stage":
      return STAGE_LABEL[t.stage.stage];
    case "run":
      return `Reproducibility · ${t.variantName}`;
  }
}

const FOCUSABLE =
  'a[href], area[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), summary, iframe, [contenteditable="true"], [tabindex]:not([tabindex="-1"])';

/** Focusable elements inside `root`, in tab order, skipping hidden ones. */
function focusables(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (el) => !el.closest("[inert], [hidden]") && getComputedStyle(el).visibility !== "hidden" && getComputedStyle(el).display !== "none",
  );
}

/**
 * While the dialog is open, everything outside it is inert: each sibling of the dialog and of each of
 * its ancestors, up to <body>. Returns a function that restores every element's previous state.
 */
function inertOutside(dialog: HTMLElement): () => void {
  const changed: HTMLElement[] = [];
  for (let node: HTMLElement | null = dialog; node && node !== document.body; node = node.parentElement) {
    const parent: HTMLElement | null = node.parentElement;
    if (!parent) break;
    for (const sibling of Array.from(parent.children) as HTMLElement[]) {
      if (sibling === node || sibling.hasAttribute("inert") || sibling.classList.contains("scrim")) continue;
      sibling.setAttribute("inert", "");
      changed.push(sibling);
    }
  }
  return () => changed.forEach((el) => el.removeAttribute("inert"));
}

export function SourceInspector() {
  const { target, close } = useInspector();
  const closeRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const open = target !== null;

  // Opening: remember the trigger, make the page behind inert, and move focus into the dialog.
  // Closing: restore the page and return focus to the trigger. Retargeting an open dialog keeps both.
  useEffect(() => {
    if (!open) return;
    const active = document.activeElement;
    opener.current = active instanceof HTMLElement && active !== document.body ? active : null;
    const restore = dialogRef.current ? inertOutside(dialogRef.current) : () => {};
    closeRef.current?.focus();
    return () => {
      restore();
      const trigger = opener.current;
      if (trigger?.isConnected) trigger.focus();
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        close();
        return;
      }
      const dialog = dialogRef.current;
      if (e.key !== "Tab" || !dialog) return;
      // Contain Tab and Shift+Tab: wrap at either end, and pull focus back in if it ever escaped.
      const items = focusables(dialog);
      if (items.length === 0) {
        e.preventDefault();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      const current = document.activeElement as HTMLElement | null;
      if (!current || !dialog.contains(current)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      } else if (e.shiftKey && current === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && current === last) {
        e.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, close]);

  if (!target) return null;
  return (
    <>
      <div className="scrim" onClick={close} />
      <aside ref={dialogRef} className="glass glass-raised drawer" role="dialog" aria-modal="true" aria-label={`Source Inspector: ${titleOf(target)}`}>
        <header>
          <div>
            <h2>{titleOf(target)}</h2>
            <p className="small ink-3" style={{ marginTop: 2 }}>
              Source Inspector
            </p>
          </div>
          <button ref={closeRef} className="btn btn-ghost btn-icon" onClick={close} aria-label="Close inspector">
            <Icon name="x" />
          </button>
        </header>
        <div className="drawer-body">
          <Body t={target} />
        </div>
      </aside>
    </>
  );
}
