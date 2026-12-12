import { Link, useLocation } from "react-router-dom";
import { Page } from "../../components/AppShell";
import { Empty, Panel } from "../../components/ui";
import { StageLensProvider } from "../../context/StageLens";
import { readSnapshotIds } from "./snapshotNavigation";
import { ResultsCanvas } from "../cockpit/ResultsCanvas";

export function HistoricalResults() {
  const { state } = useLocation();
  const ids = readSnapshotIds(state);
  return <Page title="Historical results" crumbs={[{ to: "/app/reports", label: "Reports" }, { label: "Historical results" }]}>
    {ids.length === 0 ? (
      <Panel label="Saved lifecycle results">
        <Empty icon="chart" title="No historical snapshot selected"
          action={<Link className="btn btn-primary" to="/app/reports">Choose a snapshot in Reports</Link>}>
          Open a saved snapshot to see its lifecycle charts.
        </Empty>
      </Panel>
    ) :
      <StageLensProvider>
        <ResultsCanvas snapshotRunIds={ids} hasVehicles running={false} canRun={false} onRun={() => undefined} />
      </StageLensProvider>}
  </Page>;
}
