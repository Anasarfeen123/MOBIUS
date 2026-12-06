import { useMemo, useState } from "react";
import type { QualityFields } from "../../api/types";
import { Icon } from "../../components/Icon";
import { QualityBadges } from "../../components/ui";
import seed from "../../data/seedRecords.generated.json";
import { num } from "../../lib/format";

type SeedRecord = Omit<(typeof seed.records)[number], "range" | "alternatives"> & {
  range: { low: number | null; high: number | null } | null;
  alternatives: { value: number | null; unit: string | null; reason: string | null }[];
};

const GROUP_LABEL: Record<string, string> = {
  energy: "Grid electricity",
  metals: "Metals",
  glass: "Glass",
  parameters: "Parameters",
  "assembly-logistics": "Assembly, logistics and maintenance",
  "end-of-life": "End of life",
};

const fmt = (v: number | string | null) => (v === null ? "—" : typeof v === "number" ? num(v) : v);
const track = (by: string | null) => (by ? by.split("(")[0].trim() : "Unattributed");

function Row({ r }: { r: SeedRecord }) {
  const [open, setOpen] = useState(false);
  const pending = r.value === null;
  return (
    <li className="seed-row" data-open={open} data-pending={pending || undefined}>
      <button type="button" className="seed-row-head" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="seed-name">
          <strong>{r.name}</strong>
          <code>{r.code}</code>
        </span>
        <span className="seed-value num">
          {pending ? <span className="badge badge-source_required"><i /> SOURCE REQUIRED</span> : <>{fmt(r.value)} <small>{r.unit}</small></>}
        </span>
        <span className="seed-quality">{r.quality ? <QualityBadges quality={r.quality as QualityFields} /> : null}</span>
        <span className="seed-source">{r.source.publisher ?? r.source.citation_key ?? "—"}</span>
        <Icon name="chevron" className="seed-chevron" />
      </button>
      {open && (
        <div className="seed-detail">
          <dl className="kv">
            {r.source.title && (
              <>
                <dt>Source</dt>
                <dd>
                  {r.source.url ? (
                    <a href={r.source.url} target="_blank" rel="noreferrer">
                      {r.source.title}
                    </a>
                  ) : (
                    r.source.title
                  )}
                  {r.source.edition && <span className="ink-3"> · {r.source.edition}</span>}
                </dd>
              </>
            )}
            {r.source.citation_key && !r.source.title && (
              <>
                <dt>Citation</dt>
                <dd className="mono">{r.source.citation_key}</dd>
              </>
            )}
            {r.source.locator && (
              <>
                <dt>Where</dt>
                <dd>{r.source.locator}</dd>
              </>
            )}
            {r.range && (
              <>
                <dt>Range</dt>
                <dd className="num">
                  {fmt(r.range.low)} – {fmt(r.range.high)} {r.unit}
                </dd>
              </>
            )}
            {r.boundary && (
              <>
                <dt>Boundary</dt>
                <dd className="mono">{r.boundary}</dd>
              </>
            )}
            {r.period && (
              <>
                <dt>Period</dt>
                <dd>{r.period}</dd>
              </>
            )}
            {r.transformation_note && (
              <>
                <dt>Transformation</dt>
                <dd>{r.transformation_note}</dd>
              </>
            )}
            {r.source.licence && (
              <>
                <dt>Licence</dt>
                <dd className="mono">{r.source.licence}</dd>
              </>
            )}
            {r.source.sha256 && (
              <>
                <dt>Document</dt>
                <dd className="mono" title={r.source.sha256}>
                  sha256 {r.source.sha256.slice(0, 12)}…
                </dd>
              </>
            )}
            <dt>Curated by</dt>
            <dd>{r.curated_by ?? "—"}</dd>
            <dt>File</dt>
            <dd className="mono">{r.file}</dd>
          </dl>
          {r.alternatives.length > 0 && (
            <div className="seed-alts">
              <span className="seed-sub">Alternatives on record</span>
              <ul>
                {r.alternatives.map((a, i) => (
                  <li key={i}>
                    <span className="num">
                      {fmt(a.value)} {a.unit}
                    </span>
                    <span>{a.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {r.notes && <p className="seed-notes">{r.notes}</p>}
        </div>
      )}
    </li>
  );
}

/** The curated seed records (data/records), as the tracks wrote them. Read-only; the loader puts them in PostgreSQL. */
export function SeedRecords() {
  const [q, setQ] = useState("");
  const [who, setWho] = useState("all");
  const tracks = useMemo(() => Array.from(new Set(seed.records.map((r) => track(r.curated_by)))).sort(), []);
  const rows = useMemo(() => {
    const needle = q.toLowerCase();
    return seed.records.filter(
      (r) =>
        (who === "all" || track(r.curated_by) === who) &&
        (!needle || `${r.name} ${r.code} ${r.source.publisher ?? ""} ${r.source.title ?? ""} ${r.notes ?? ""}`.toLowerCase().includes(needle)),
    );
  }, [q, who]);
  const groups = Array.from(new Set(rows.map((r) => r.group)));

  return (
    <div className="seed">
      <div className="seed-toolbar">
        <div className="search-wrap database-search">
          <Icon name="search" />
          <input className="input input-search" type="search" placeholder="Search seed records" aria-label="Search seed records" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="pill-group" role="radiogroup" aria-label="Curated by">
          {["all", ...tracks].map((t) => (
            <button key={t} type="button" role="radio" aria-checked={who === t} className="pill-option" onClick={() => setWho(t)}>
              {t === "all" ? `All · ${seed.records.length}` : `${t} · ${seed.records.filter((r) => track(r.curated_by) === t).length}`}
            </button>
          ))}
        </div>
      </div>
      {groups.length === 0 && <p className="ink-3">No records match.</p>}
      {groups.map((g) => (
        <section key={g} className="seed-group" aria-labelledby={`seed-${g}`}>
          <h3 id={`seed-${g}`}>
            {GROUP_LABEL[g] ?? g}
            <span>{rows.filter((r) => r.group === g).length}</span>
          </h3>
          <ul className="seed-list">
            {rows
              .filter((r) => r.group === g)
              .map((r) => (
                <Row key={r.code} r={r} />
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
