import { Link } from "react-router-dom";
import { CorrectionDemo } from "./CorrectionDemo";
import { Page } from "../components/AppShell";
import { Icon } from "../components/Icon";
import { SignInPrompt } from "../components/SignIn";
import { Panel, ErrorState } from "../components/ui";
import { CountingNumber, Reveal } from "../components/animate/primitives";
import { useCatalog } from "../context/CatalogContext";
import { useData } from "../context/DataContext";
import seed from "../data/seedRecords.generated.json";

type SeedRecord = (typeof seed.records)[number];

/** Team decision of 4 Dec (Track 1, migration 0004): one curator reads the primary source; no second-person review. */
const STEPS = [
  { n: "1", title: "Attach the primary source", text: "The publication, edition and the exact page, table or dataset location for each value, with its licence." },
  { n: "2", title: "Record how the value was handled", text: "Units, range, transformation and any estimate or adaptation stay visible beside the source." },
  { n: "3", title: "Curator reads the primary source", text: "The curator checks the value against the document itself, then marks the record verified." },
];

const GROUP_LABEL: Record<string, string> = {
  energy: "Energy",
  parameters: "Parameters",
  metals: "Materials",
  "assembly-logistics": "Assembly & logistics",
  maintenance: "Maintenance",
  "end-of-life": "End of life",
};
const groupLabel = (g: string) => GROUP_LABEL[g] ?? g.replace(/-/g, " ").replace(/^\w/, (c) => c.toUpperCase());

const verified = (r: SeedRecord) => r.quality?.verification === "verified";

/** Review status read straight from data/records (via seedRecords.generated.json); nothing here is typed by hand. */
export function CuratorReview() {
  const catalog = useCatalog();
  const { mode, internalAuthorized } = useData();
  const parameters = catalog.data?.parameters ?? [];
  const liveCounts = [
    { label: "Verified", count: parameters.filter((p) => p.quality?.verification === "verified").length },
    { label: "Unverified", count: parameters.filter((p) => p.quality?.verification === "unverified").length },
    { label: "Verification undisclosed", count: parameters.filter((p) => !p.quality).length },
  ];
  const records = seed.records as SeedRecord[];
  const done = records.filter(verified).length;
  // A licence-withheld record has a value on record; this public page just may not show it.
  const noValue = records.filter((r) => r.value === null && !r.withheld).length;
  const waiting = records.filter((r) => !verified(r));
  const pending = waiting.length - waiting.filter((r) => r.value === null && !r.withheld).length;
  const share = records.length ? done / records.length : 0;
  const C = 2 * Math.PI * 52;

  return (
    <Page title="Data review" crumbs={[{ to: "/", label: "MOBIUS" }, { label: "Data review" }]}>
      {mode === "live" && <Panel
        className="review-live"
        title="Live parameter review"
        sub={internalAuthorized ? "Authorized research session · Read-only" : "Public catalogue · Read-only"}
        actions={<Link className="btn btn-glass" to="/app/database"><Icon name="database" /> Open database explorer</Link>}
      >
        {catalog.loading ? <p role="status">Loading review status…</p> : catalog.error
          ? catalog.needsSignIn ? <SignInPrompt /> : <ErrorState error={catalog.error} onRetry={catalog.reload} />
          : catalog.data?.catalogueError ? <p>{catalog.data.catalogueError}</p>
          : parameters.length === 0 ? <p>No parameter observations are available for review.</p>
          : <dl className="review-live-counts">
            {liveCounts.map(({ label, count }) => (
              <div key={label}><dt>{label}</dt><dd className="num">{count}</dd></div>
            ))}
          </dl>}
        <p className="review-live-note">Open a parameter in the database to inspect its evidence. See Lineage and corrections for recorded changes between versions.</p>
      </Panel>}
      <section className="review-intro glass dither-dots">
        <div className="review-copy">
          <span className="eyebrow">
            <span className="review-dot" /> {seed.dataset_version}
          </span>
          <h2>Bundled seed review</h2>
          <p>
            Each record shows its source and six quality fields. A curator verifies it by checking the value in the primary source. Until then, it stays labelled unverified.
          </p>
          <div className="row review-actions">
            <Link className="btn btn-primary" to="/app/database">
              <Icon name="database" /> Browse dataset
            </Link>
            <Link className="btn btn-glass" to="/app/methodology">
              Review the method <Icon name="arrowRight" />
            </Link>
          </div>
        </div>
        <Reveal onMount className="review-meter" aria-label={`${done} of ${records.length} seed records verified`}>
          <span className="review-ring" aria-hidden="true">
            <svg viewBox="0 0 120 120">
              <circle cx="60" cy="60" r="52" className="track" />
              <circle cx="60" cy="60" r="52" className="fill" strokeDasharray={C} strokeDashoffset={C * (1 - share)} />
            </svg>
            <span className="review-ring-value">
              <CountingNumber value={Math.round(share * 100)} />%
            </span>
          </span>
          <dl className="review-counts">
            <div data-k="done">
              <dt>Verified</dt>
              <dd className="num">{done}</dd>
            </div>
            <div data-k="pending">
              <dt>Value awaiting verification</dt>
              <dd className="num">{pending}</dd>
            </div>
            <div data-k="empty">
              <dt>No value yet</dt>
              <dd className="num">{noValue}</dd>
            </div>
          </dl>
        </Reveal>
      </section>

      <Panel title={`Waiting for review · ${waiting.length}`} sub="Unverified bundled records. A curator fills a missing value after checking the primary source.">
        {waiting.length === 0 ? (
          <p className="small ink-2">Every seed record is verified.</p>
        ) : (
          <div className="table-wrap" role="region" aria-label="Seed review queue" tabIndex={0}>
            <table className="table review-queue">
              <thead>
                <tr>
                  <th scope="col">Record</th>
                  <th scope="col">Group</th>
                  <th scope="col" className="r">
                    Value
                  </th>
                  <th scope="col">Source</th>
                  <th scope="col">Curator</th>
                </tr>
              </thead>
              <tbody>
                {waiting.map((r) => (
                  <tr key={r.code}>
                    <th scope="row">
                      {r.name}
                      <div className="hash">{r.code}</div>
                    </th>
                    <td className="ink-2">{groupLabel(r.group)}</td>
                    <td className="r">{r.withheld ? <span className="badge badge-neutral" title={r.withheld}><i /> WITHHELD · LICENCE</span> : r.value === null ? <span className="badge badge-source_required"><i /> NO VALUE</span> : `${r.value} ${r.unit}`}</td>
                    <td className="ink-2 small">{r.source?.publisher ?? r.source?.title ?? r.source?.citation_key ?? "Not yet attached"}</td>
                    <td className="ink-2 small">{r.curated_by ?? "Unassigned"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel title="How a record reaches verified status" sub="The review standard keeps a value connected to the evidence behind it." className="review-panel">
        <div className="review-steps">
          {STEPS.map((step) => (
            <article key={step.n} className="review-step">
              <span className="review-step-number">{step.n}</span>
              <div>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </div>
            </article>
          ))}
        </div>
      </Panel>
      <CorrectionDemo />
    </Page>
  );
}
