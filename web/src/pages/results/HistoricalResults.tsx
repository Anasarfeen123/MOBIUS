import { Link, useLocation } from "react-router-dom";
import { Page } from "../../components/AppShell";
import { Banner, Empty, Panel } from "../../components/ui";
import { StageLensProvider } from "../../context/StageLens";
import { readSnapshotIds } from "./snapshotNavigation";
import { ResultsCanvas } from "../cockpit/ResultsCanvas";

export function HistoricalResults() {
  const { state } = useLocation();
  const ids = readSnapshotIds(state);
  return <Page title="Historical results" crumbs={[{ to: "/app/reports", label: "Reports" }, { label: "Historical results" }]}>
    {ids.length === 0 ? <Panel>
      <Empty icon="chart" title="No snapshot chosen" action={<Link className="btn btn-primary" to="/app/reports">Choose a snapshot in Reports</Link>}>
        Historical results replay a saved run snapshot. Choose one in Reports to see its lifecycle charts.
      </Empty>
    </Panel> :
      <StageLensProvider>
        <Banner tone="info" title="Stored runs, replayed.">
          Totals and stage results are read from each run's pinned snapshot, with the dataset version shown below;
          nothing is recalculated with today's inputs. Sensitivity is computed from the same snapshots and pinned engine.{" "}
          {ids.length === 1 ? "Run" : "Runs"} <span className="mono">{ids.join(", ")}</span>.
        </Banner>
        <ResultsCanvas snapshotRunIds={ids} hasVehicles running={false} canRun={false} onRun={() => undefined} />
      </StageLensProvider>}
  </Page>;
}
