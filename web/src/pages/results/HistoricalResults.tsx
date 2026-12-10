import { Link, useLocation } from "react-router-dom";
import { Page } from "../../components/AppShell";
import { StageLensProvider } from "../../context/StageLens";
import { readSnapshotIds } from "./snapshotNavigation";
import { ResultsCanvas } from "../cockpit/ResultsCanvas";

export function HistoricalResults() {
  const { state } = useLocation();
  const ids = readSnapshotIds(state);
  return <Page title="Historical results" crumbs={[{ to: "/app/reports", label: "Reports" }, { label: "Historical results" }]}>
    {ids.length === 0 ? <p><Link to="/app/reports">Choose a snapshot in Reports</Link> to see its lifecycle charts.</p> :
      <StageLensProvider>
        <ResultsCanvas snapshotRunIds={ids} hasVehicles running={false} canRun={false} onRun={() => undefined} />
      </StageLensProvider>}
  </Page>;
}
