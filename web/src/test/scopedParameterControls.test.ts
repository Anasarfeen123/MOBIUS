import { describe, expect, it } from "vitest";
import type { Coverage, EffectiveParameterRange, ParameterDef } from "../api/types";
import { scopedParameterControls } from "../pages/cockpit/params";

const parameter: ParameterDef = {
  code: "fe_test", label: "Fuel economy", unit: "km/L", base: 20, low: 1, high: 100,
  step: 0.1, applies_to: [], status: "sourced", why: "", source: { id: "source", citation_key: "fixture", title: "Test source", locator: "test row" },
  quality: null,
};
const range: EffectiveParameterRange = {
  code: "fe_test", unit: "km/L", base: 25, low: 20, high: 30, source_id: "source",
};
const coverage = (id: string, ranges: EffectiveParameterRange[]): Coverage =>
  ({ variant_id: id, complete: true, gaps: [], effective_override_ranges: ranges });

describe("model-scoped parameter controls", () => {
  it("uses effective source ranges instead of dataset-wide ranges", () => {
    expect(scopedParameterControls([parameter], [coverage("truck", [range])])).toEqual([
      { ...parameter, base: 25, low: 20, high: 30 },
    ]);
  });
  it("does not expose unconsumed overrides or unconfirmed ranges", () => {
    expect(scopedParameterControls([parameter], [coverage("bus", [])])).toEqual([]);
    expect(scopedParameterControls([parameter], [])).toEqual([]);
  });
  it("uses the intersection for compatible shared edits", () => {
    expect(scopedParameterControls([parameter], [
      coverage("a", [range]), coverage("b", [{ ...range, low: 22, high: 28 }]),
    ])[0]).toMatchObject({ low: 22, high: 28 });
  });
  it.each([
    { base: 27 }, { unit: "km/kg" }, { source_id: "other" }, { low: 31 },
  ])("does not replace different model defaults or incompatible ranges with a shared input", (patch) => {
    expect(scopedParameterControls([parameter], [
      coverage("a", [range]), coverage("b", [{ ...range, ...patch }]),
    ])).toEqual([]);
  });
});

it("does not share a parameter when a second consuming model's range is withheld", () => {
  expect(scopedParameterControls([parameter], [
    coverage("a", [range]), { ...coverage("b", []), applicable_override_codes: ["fe_test"] },
  ])).toEqual([]);
});
