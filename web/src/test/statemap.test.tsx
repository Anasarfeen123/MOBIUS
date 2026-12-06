import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import type { ParameterDef } from "../api/types";
import StateMap from "../pages/cockpit/StateMap";
import { relativeSpread } from "../pages/database/Insights";
import { INDIA_REGIONS } from "../data/indiaStates";

function Harness({ initial = null as string | null }) {
  const [v, setV] = useState<string | null>(initial);
  return (
    <>
      <StateMap value={v} onChange={setV} gridScenario="constant" />
      <output data-testid="value">{v ?? "none"}</output>
    </>
  );
}

describe("India state map", () => {
  it("lists all 28 states and 8 union territories, each on a regional grid", () => {
    expect(INDIA_REGIONS).toHaveLength(36);
    expect(INDIA_REGIONS.filter((r) => r.kind === "ut")).toHaveLength(8);
    expect(INDIA_REGIONS.find((r) => r.name === "Ladakh")?.grid).toBe("northern");
    expect(INDIA_REGIONS.filter((r) => r.grid === "islands").map((r) => r.name).sort()).toEqual(["Andaman and Nicobar Islands", "Lakshadweep"]);
  });

  it("chooses a state from the select and says the factor stays all-India", async () => {
    render(<Harness />);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /State or union territory/ }), "Maharashtra");
    expect(screen.getByTestId("value")).toHaveTextContent("Maharashtra");
    expect(screen.getByText("Regional grid").nextElementSibling).toHaveTextContent("Western grid");
    expect(screen.getByText("Not sourced yet")).toBeInTheDocument();
    expect(screen.getByText(/All-India · Constant/)).toBeInTheDocument();
  });

  it("chooses a state by clicking the map, and clicking it again clears it", async () => {
    const { container } = render(<Harness />);
    const kerala = Array.from(container.querySelectorAll("path.statemap-region")).find((p) => p.querySelector("title")?.textContent === "Kerala")!;
    await userEvent.click(kerala);
    expect(screen.getByTestId("value")).toHaveTextContent("Kerala");
    await userEvent.click(container.querySelector('path.statemap-region[data-on]')!);
    expect(screen.getByTestId("value")).toHaveTextContent("none");
  });

  it("warns that island territories are off the national grid", () => {
    render(<Harness initial="Lakshadweep" />);
    expect(screen.getByText("Not on the national grid.")).toBeInTheDocument();
  });
});

describe("database range analysis", () => {
  const p = (over: Partial<ParameterDef>): ParameterDef =>
    ({ code: "x", label: "x", unit: "u", base: 10, low: 8, high: 12, step: 1, applies_to: [], status: "sourced", why: "", source: null, quality: null, ...over }) as ParameterDef;

  it("measures a sourced range as a share of its base value", () => {
    expect(relativeSpread(p({}))).toBeCloseTo(0.4);
  });

  it("gives no spread for single values, missing bases or withheld values", () => {
    expect(relativeSpread(p({ low: 10, high: 10 }))).toBeNull();
    expect(relativeSpread(p({ base: null }))).toBeNull();
    expect(relativeSpread(p({ withheld: "licence" }))).toBeNull();
  });
});
