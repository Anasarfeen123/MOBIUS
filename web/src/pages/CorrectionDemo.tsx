// Correction and version-comparison demo (Track 5). Fixture text only: see data/correctionDemo.ts.
// No fetch, no API, no database. Rendered on the Data review page.
import { useState } from "react";
import { Banner, Panel, Tabs } from "../components/ui";
import { DEMO_FIELDS, DEMO_RECORDS, changedFields } from "../data/correctionDemo";

type View = "before" | "after" | "diff";

function StateTable({ version }: { version: "before" | "after" }) {
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Record</th>
            {DEMO_FIELDS.map(([key, label]) => (
              <th scope="col" key={key}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {DEMO_RECORDS.map((r) => (
            <tr key={r.code}>
              <th scope="row">
                {r.label}
                <div className="hash">{r.code}</div>
              </th>
              {DEMO_FIELDS.map(([key]) => (
                <td key={key} className="small">
                  {r[version][key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Differences() {
  return (
    <div className="stack">
      {DEMO_RECORDS.map((r) => {
        const changes = changedFields(r);
        return (
          <section key={r.code} className="stack">
            <h3>{r.label}</h3>
            <p className="small ink-2">
              <strong>{r.kind}.</strong> {r.reason}
            </p>
            {changes.length === 0 ? (
              <p className="small ink-3">No field changed.</p>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Field</th>
                      <th scope="col">Before</th>
                      <th scope="col">After</th>
                    </tr>
                  </thead>
                  <tbody>
                    {changes.map(([key, label]) => (
                      <tr key={key}>
                        <th scope="row">{label}</th>
                        <td className="small">{r.before[key]}</td>
                        <td className="small">{r.after[key]}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}

export function CorrectionDemo() {
  const [view, setView] = useState<View>("diff");
  return (
    <Panel
      title="Correction and version comparison · DEMO FIXTURE"
      sub="How a correction travels from one dataset version to the next. Illustrative: nothing on this panel is read from or written to the database."
    >
      <Banner tone="info" title="Demo fixture.">
        These three entries are fixed text in the web app, modelled on corrections the project has reviewed. They are not live dataset records, and viewing
        them changes nothing. A published version never changes: a correction appears in the next version, and the earlier value stays in history.
      </Banner>
      <Tabs
        label="Version view"
        value={view}
        onChange={(v) => setView(v as View)}
        items={[
          { value: "before", label: "Before" },
          { value: "after", label: "After" },
          { value: "diff", label: "What changed" },
        ]}
      />
      <div role="tabpanel" aria-label="Demo fixture comparison">
        {view === "diff" ? <Differences /> : <StateTable version={view} />}
      </div>
    </Panel>
  );
}
