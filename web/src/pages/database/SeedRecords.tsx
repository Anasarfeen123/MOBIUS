import { useMemo, useState } from "react";
import type { QualityFields } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Empty, QualityBadges } from "../../components/ui";
import seed from "../../data/seedRecords.generated.json";
import { num } from "../../lib/format";
import { labelsFor } from "../../lib/quality";
import "./seed-mix.css";

type SeedRecord = Omit<(typeof seed.records)[number], "range" | "alternatives"> & {
  range: { low: number | null; high: number | null } | null;
  alternatives: { value: number | null; unit: string | null; reason: string | null }[];
};

const GROUP_LABEL: Record<string, string> = {
  energy: "Grid electricity",
  batteries: "Batteries",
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

// ------------------------------------------------------------------ evidence mix
export type Evidence = "verified" | "unverified" | "withheld" | "pending";
const EVIDENCE: { key: Evidence; label: string; said: string }[] = [
  { key: "verified", label: "Value, verified", said: "verified values" },
  { key: "unverified", label: "Value, not yet verified", said: "values not yet verified" },
  { key: "withheld", label: "Withheld by licence", said: "withheld by licence" },
  { key: "pending", label: "Source required", said: "need a source" },
];
/** Where one record's evidence stands, from its own fields. */
export function evidenceOf(r: Pick<SeedRecord, "value" | "withheld" | "quality">): Evidence {
  if (r.withheld) return "withheld";
  if (r.value === null) return "pending";
  return r.quality && labelsFor(r.quality as QualityFields).includes("VERIFIED") ? "verified" : "unverified";
}

/** One bar per category: the share of its records in each evidence state, counted from the records shown. */
function EvidenceMix({ rows, groups }: { rows: SeedRecord[]; groups: string[] }) {
  if (!rows.length) return null;
  const count = (list: SeedRecord[]) => Object.fromEntries(EVIDENCE.map((e) => [e.key, list.filter((r) => evidenceOf(r) === e.key).length])) as Record<Evidence, number>;
  const total = count(rows);
  return (
    <section className="seed-mix" aria-label="Evidence mix of the records shown">
      <ul className="seed-mix-legend">
        {EVIDENCE.map((e) => (
          <li key={e.key} data-e={e.key}>
            <i aria-hidden="true" />
            {e.label} <span className="num">{total[e.key]}</span>
          </li>
        ))}
      </ul>
      <ul className="seed-mix-rows">
        {groups.map((g, gi) => {
          const list = rows.filter((r) => r.group === g);
          const c = count(list);
          const said = EVIDENCE.filter((e) => c[e.key]).map((e) => `${c[e.key]} ${e.said}`).join(", ");
          return (
            <li key={g}>
              <a href={`#seed-${g}`} className="seed-mix-name">{GROUP_LABEL[g] ?? g}</a>
              <span className="seed-mix-bar" role="img" aria-label={`${GROUP_LABEL[g] ?? g}: ${list.length} records, ${said}`} style={{ ["--row" as string]: gi }}>
                {EVIDENCE.filter((e) => c[e.key]).map((e) => (
                  <i key={e.key} data-e={e.key} style={{ flexGrow: c[e.key] }} title={`${e.label}: ${c[e.key]}`} />
                ))}
              </span>
              <span className="seed-mix-n num">{list.length}</span>
            </li>
          );
        })}
      </ul>
    </section>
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
  const filtered = Boolean(needle || who !== "all" || status !== "all");
  const clearFilters = () => { onQuery(""); setWho("all"); setStatus("all"); };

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
          {filtered && (
            <button className="btn btn-ghost btn-sm database-clear" type="button" onClick={clearFilters}>
              <Icon name="x" /> Clear filters
            </button>
          )}
        </div>
      </div>
      <EvidenceMix rows={rows} groups={groups} />
      {groups.length === 0 && (
        <Empty icon="search" title="No matching seed records">
          Try another search or{" "}
          <button type="button" className="link-btn" onClick={clearFilters}>clear the filters</button>.
        </Empty>
      )}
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
