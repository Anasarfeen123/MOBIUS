import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import type { CoverageGap } from "../api/types";
import { AssessmentProvider, DEFAULT_SCENARIO, useAssessment } from "../context/AssessmentContext";
import { InspectorProvider } from "../context/InspectorContext";
import { GapRow } from "../pages/cockpit/rows";
import { needsHydrogenPathway, scenarioFix } from "../pages/cockpit/scenarioGaps";
import { uniqueGaps } from "../pages/cockpit/params";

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

const overrideGap: CoverageGap = {
  code: "INVALID_OVERRIDE", label: "Parameter overrides", stage: "scenario",
  reason: "Override parameter is not consumed by this production model", assumable: false,
  override_codes: ["battery_ef"],
};

function OverridesProbe() {
  const { state } = useAssessment();
  return <output data-testid="overrides">{JSON.stringify(state.scenario.overrides)}|{JSON.stringify(state.scenario.user_assumptions)}</output>;
}

describe("invalid parameter overrides", () => {
  it("removes only the rejected adjustment and its assumption marker", () => {
    render(
      <AssessmentProvider persist={false} initial={{ scenario: {
        ...DEFAULT_SCENARIO, overrides: { battery_ef: 80, grid_ef: 0.6 },
        user_assumptions: ["battery_ef"],
      } }}>
        <InspectorProvider>
          <GapRow g={overrideGap} variant="Both vehicles" />
          <OverridesProbe />
        </InspectorProvider>
      </AssessmentProvider>,
    );
    expect(screen.getByText("INVALID OVERRIDE")).toBeTruthy();
    expect(screen.getByText(/Rejected inputs: battery_ef/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove rejected overrides" }));
    expect(screen.getByTestId("overrides").textContent).toBe('{"grid_ef":0.6}|[]');
  });

  it("offers an explicit reset when an older backend omits override codes", () => {
    render(
      <AssessmentProvider persist={false} initial={{ scenario: {
        ...DEFAULT_SCENARIO, overrides: { battery_ef: 80, grid_ef: 0.6 }, user_assumptions: ["battery_ef"],
      } }}>
        <InspectorProvider>
          <GapRow g={{ ...overrideGap, code: "VALIDATION_ERROR", override_codes: undefined }} variant="Both vehicles" />
          <OverridesProbe />
        </InspectorProvider>
      </AssessmentProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Reset all overrides" }));
    expect(screen.getByTestId("overrides").textContent).toBe('{}|[]');
  });

  it("unions rejected codes across the compared models", () => {
    const rows = uniqueGaps([
      { variant_id: "a", complete: false, gaps: [overrideGap] },
      { variant_id: "b", complete: false, gaps: [{ ...overrideGap, override_codes: ["ncv"] }] },
    ]);
    expect(rows).toHaveLength(1);
    expect(rows[0].g.override_codes).toEqual(["battery_ef", "ncv"]);
  });
});


describe("hydrogen pathway recovery", () => {
  const reason = "Hydrogen WTT pathway evidence is missing for a fresh FCEV calculation; supply h2_wtt_kg_co2e_per_kg or choose a pathway.";
  it("distinguishes missing hydrogen pathway from the full-chain restriction", () => {
    expect(needsHydrogenPathway(reason)).toBe(true);
    expect(scenarioFix(reason)).toBeNull();
    expect(scenarioFix("Full-chain comparative mode is not applicable to FCEV (FCEV already models h2_wtt_kg_co2e_per_kg)")).toMatchObject({ action: "Turn full chain off" });
  });
  it("offers a route to the explicit hydrogen selector, not a misleading reset", () => {
    render(
      <MemoryRouter>
        <AssessmentProvider persist={false}>
          <InspectorProvider>
            <GapRow g={{ code: "HYDROGEN_PATHWAY_REQUIRED", label: "Hydrogen supply pathway", stage: "scenario", reason, assumable: false }} variant="Starbus H2" />
          </InspectorProvider>
        </AssessmentProvider>
      </MemoryRouter>,
    );
    expect(screen.getByText("PATHWAY REQUIRED")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Choose hydrogen pathway" })).toHaveAttribute("href", "/app?step=scenario");
    expect(screen.queryByRole("button", { name: "Turn full chain off" })).toBeNull();
  });
});
