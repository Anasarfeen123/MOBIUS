import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ParameterDef } from "../api/types";
import { AssessmentProvider } from "../context/AssessmentContext";
import { InspectorProvider } from "../context/InspectorContext";
import { ParamRow } from "../pages/cockpit/rows";

// What the API sends for a value on licence hold: no number, no labels, only key and licence.
const held = {
  code: "eta_chg",
  label: "charging_efficiency",
  unit: "fraction",
  base: null,
  low: null,
  high: null,
  step: 0,
  applies_to: [],
  status: "sourced",
  why: "Value withheld by source licence",
  source: { id: "s", citation_key: "icct-bieker-2021-global-lca", title: "", publisher: "", edition: "", locator: "", licence_code: "ICCT-PUBLICATION", url: "" },
  quality: null,
  withheld: "Value withheld: the ICCT-PUBLICATION licence does not allow redistributing values",
} as unknown as ParameterDef;

describe("a parameter on licence hold", () => {
  it("is shown read-only with its reason, not as an empty field with an error", () => {
    render(
      <AssessmentProvider>
        <InspectorProvider>
          <ParamRow p={held} />
        </InspectorProvider>
      </AssessmentProvider>,
    );
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByText("Enter a number.")).toBeNull();
    expect(screen.getByText("WITHHELD · LICENCE")).toBeTruthy();
    expect(screen.getByRole("button", { name: /icct-bieker-2021-global-lca · ICCT-PUBLICATION licence/ })).toBeTruthy();
  });
});
