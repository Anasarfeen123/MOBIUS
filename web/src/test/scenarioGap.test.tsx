import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CoverageGap } from "../api/types";
import { AssessmentProvider, useAssessment } from "../context/AssessmentContext";
import { InspectorProvider } from "../context/InspectorContext";
import { GapRow } from "../pages/cockpit/rows";
import { scenarioFix } from "../pages/cockpit/scenarioGaps";

// What the coverage endpoint sends when the scenario's occupancy is above 1 (api/app/routers/catalog.py).
const occupancy = { code: "SOURCE_REQUIRED", label: "Scenario", stage: "scenario", reason: "Occupancy scaling is unavailable", assumable: false } as CoverageGap;

function Occupancy() {
  const { state, updateScenario } = useAssessment();
  return (
    <>
      <output>occupancy {state.scenario.occupancy}</output>
      <button onClick={() => updateScenario({ occupancy: 3 })}>three aboard</button>
    </>
  );
}

describe("a refused scenario setting", () => {
  it("names the setting, ends its reason as a sentence and offers the fix", () => {
    render(
      <AssessmentProvider>
        <InspectorProvider>
          <GapRow g={occupancy} variant="Both vehicles" />
          <Occupancy />
        </InspectorProvider>
      </AssessmentProvider>,
    );
    expect(screen.getByText(/Scenario: Occupancy/)).toBeTruthy();
    expect(screen.getByText(/^Occupancy scaling is unavailable\. /)).toBeTruthy();
    expect(screen.queryByText(/full-chain/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "three aboard" }));
    expect(screen.getByText("occupancy 3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Set occupancy to 1" }));
    expect(screen.getByText("occupancy 1")).toBeTruthy();
  });

  it("maps every refusal the API can raise to its own setting", () => {
    const reasons = [
      "Full-chain factors are not available",
      "Battery replacement inventory is unavailable",
      "Cell manufacturing country inventory is unavailable",
      "Occupancy scaling is unavailable",
      "Fuel-economy blend basis and E20 penalty are unverified",
      "Evidence-backed annual grid trajectory is unavailable",
    ];
    const labels = reasons.map((r) => scenarioFix(r)?.label);
    expect(labels).toEqual(["Full chain", "Battery replacement", "Cell manufacturing country", "Occupancy", "Fuel blend", "Grid scenario"]);
  });
});
