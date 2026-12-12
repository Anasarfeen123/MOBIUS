import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CoverageGap } from "../api/types";
import { AssessmentProvider } from "../context/AssessmentContext";
import { InspectorProvider } from "../context/InspectorContext";
import { GapRow } from "../pages/cockpit/rows";

// Gap shapes as the coverage endpoint sends them; the values are test inputs, not MOBIUS data.
const kerb = {
  code: "kerb_weight_kg", label: "Petrol kerb weight", stage: "parameter", unit: "kg",
  reason: "No sourced kerb weight for this variant", assumable: true, hint: "Use the homologated figure.",
} as CoverageGap;
const occupancy = { code: "SOURCE_REQUIRED", label: "Scenario", stage: "scenario", reason: "Occupancy scaling is unavailable", assumable: false } as CoverageGap;
const fullChain = { code: "SOURCE_REQUIRED", label: "Scenario", stage: "scenario", reason: "Full-chain factors are not available", assumable: false } as CoverageGap;

const wrap = (children: React.ReactNode) => render(<AssessmentProvider><InspectorProvider>{children}</InspectorProvider></AssessmentProvider>);

describe("missing-data rows", () => {
  it("keeps the input's name and describes it with unit, status and reason", () => {
    wrap(<GapRow g={kerb} variant="Petrol" />);
    const input = screen.getByRole("textbox", { name: "Assumption for Petrol kerb weight" });
    expect(input).toHaveAccessibleDescription(/^kg .*SOURCE REQUIRED.*No sourced kerb weight for this variant\. Use the homologated figure\.$/);
    expect(input).toHaveAttribute("aria-invalid", "false");
  });

  it("adds the validation message to the description while the value is invalid", () => {
    wrap(<GapRow g={kerb} variant="Petrol" />);
    const input = screen.getByRole("textbox", { name: "Assumption for Petrol kerb weight" });
    fireEvent.change(input, { target: { value: "abc" } });
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription(/Enter a number\./);
    fireEvent.change(input, { target: { value: "1250" } });
    expect(input).toHaveAttribute("aria-invalid", "false");
    expect(input).not.toHaveAccessibleDescription(/Enter a number\./);
    expect(input).toHaveAccessibleDescription(/USER ASSUMPTION/i);
  });

  it("gives every row its own ids, so the same gap on two vehicles stays separately labelled", () => {
    wrap(<>
      <GapRow g={kerb} variant="Petrol" />
      <GapRow g={kerb} variant="EV" />
    </>);
    const inputs = screen.getAllByRole("textbox", { name: "Assumption for Petrol kerb weight" });
    expect(inputs).toHaveLength(2);
    expect(inputs[0].id).not.toBe(inputs[1].id);
    expect(document.querySelectorAll(`label[for="${inputs[0].id}"]`)).toHaveLength(1);
  });

  it("describes each scenario fix with its own reason, even when the gaps share a code", () => {
    wrap(<>
      <GapRow g={occupancy} variant="Both vehicles" />
      <GapRow g={fullChain} variant="Both vehicles" />
    </>);
    expect(screen.getByRole("button", { name: "Set occupancy to 1" })).toHaveAccessibleDescription(/^Occupancy scaling is unavailable\./);
    const others = screen.getAllByRole("button").filter((b) => b.textContent !== "Set occupancy to 1");
    expect(others[0]).toHaveAccessibleDescription(/^Full-chain factors are not available\./);
  });
});
