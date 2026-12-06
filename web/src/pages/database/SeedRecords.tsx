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
  const pending = r.value === null && !r.withheld;
  return (
    <li className="seed-row" data-open={open} data-pending={pending || undefined}>
      <button type="button" className="seed-row-head" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="seed-name">
          <strong>{r.name}</strong>
          <code>{r.code}</code>
        </span>
        <span className="seed-value num" data-long-unit={!pending && (r.unit ?? "").length > 14 ? true : undefined}>
          {r.withheld ? (
            <span className="badge badge-neutral" title={r.withheld}>
              <i /> WITHHELD · LICENCE
            </span>
          ) : pending ? (
            <span className="badge badge-source_required">
              <i /> SOURCE REQUIRED
            </span>
          ) : (
            <>
              {fmt(r.value)} <small title={r.unit ?? undefined}>{r.unit}</small>
            </>
          )}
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
          {r.withheld && <p className="seed-notes">{r.withheld}. The value, locator and notes stay in the record file for curators.</p>}
          {r.notes && <p className="seed-notes">{r.notes}</p>}
        </div>
      )}
    </li>
  );
}

type Status = "all" | "value" | "pending";
const STATUS_LABEL: Record<Status, string> = { all: "All", value: "With a value", pending: "Source required" };
// A licence-withheld record has a value on record, just not one this page may show.
const statusOf = (r: SeedRecord): Status => (r.value === null && !r.withheld ? "pending" : "value");

/** The curated seed records (data/records), as the tracks wrote them. Read-only; the loader puts them in PostgreSQL. */
export function SeedRecords({ q, onQuery }: { q: string; onQuery: (q: string) => void }) {
  const [who, setWho] = useState("all");
  const [status, setStatus] = useState<Status>("all");
  const tracks = useMemo(() => Array.from(new Set(seed.records.map((r) => track(r.curated_by)))).sort(), []);
  const needle = q.trim().toLowerCase();
  const hit = (r: SeedRecord) => !needle || `${r.name} ${r.code} ${r.source.publisher ?? ""} ${r.source.title ?? ""} ${r.notes ?? ""}`.toLowerCase().includes(needle);
  const byWho = (r: SeedRecord, w: string) => w === "all" || track(r.curated_by) === w;
  const byStatus = (r: SeedRecord, s: Status) => s === "all" || statusOf(r) === s;
  const rows = seed.records.filter((r) => hit(r) && byWho(r, who) && byStatus(r, status));
  const groups = Array.from(new Set(rows.map((r) => r.group)));

  return (
    <div className="seed">
      <div className="seed-toolbar">
        <div className="search-wrap database-search">
          <Icon name="search" />
          <input className="input input-search" type="search" placeholder="Search seed records" aria-label="Search seed records" value={q} onChange={(e) => onQuery(e.target.value)} />
        </div>
        <div className="facets facets-inline" aria-label="Filters">
          <div className="facet" role="group" aria-label="Curated by">
            <span className="facet-label">Curated by</span>
            <div className="facet-chips">
              {["all", ...tracks].map((t) => {
                const n = seed.records.filter((r) => hit(r) && byWho(r, t) && byStatus(r, status)).length;
                return (
                  <button key={t} type="button" className="facet-chip" aria-pressed={who === t} disabled={n === 0 && who !== t} onClick={() => setWho(t)}>
                    {t === "all" ? "All" : t}
                    <span className="n">{n}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="facet" role="group" aria-label="Status">
            <span className="facet-label">Status</span>
            <div className="facet-chips">
              {(["all", "value", "pending"] as Status[]).map((s) => {
                const n = seed.records.filter((r) => hit(r) && byWho(r, who) && byStatus(r, s)).length;
                return (
                  <button key={s} type="button" className="facet-chip" aria-pressed={status === s} disabled={n === 0 && status !== s} onClick={() => setStatus(s)}>
                    {s === "pending" && <i aria-hidden="true" className="facet-dot badge-source_required" />}
                    {STATUS_LABEL[s]}
                    <span className="n">{n}</span>
                  </button>
                );
              })}
            </div>
          </div>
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
