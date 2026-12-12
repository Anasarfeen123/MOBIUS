import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Tornado as TornadoData } from "../api/types";
import { placeCallouts, shareLabel } from "../components/charts/LifecycleRibbon";
import { Tornado } from "../components/charts/Tornado";
import { mass, signed, tonnes } from "../lib/format";
import { gapValue } from "../pages/cockpit/ResultsOverview";

describe("numbers", () => {
  it("prints negatives with a true minus sign, never a hyphen", () => {
    expect(mass(-800)).toBe("−800 kg");
    expect(mass(-12_500)).toBe("−12.5 t");
    expect(tonnes(-1200)).toBe("−1.2");
    expect(signed(-3150)).toBe("−3,150 kg");
    expect(mass(800)).toBe("800 kg");
  });
  it("never rounds a stage difference away", () => {
    expect(gapValue(0)).toBe("0 kg");
    expect(gapValue(0.3)).toBe("+<1 kg");
    expect(gapValue(-3)).toBe("−3 kg");
    expect(gapValue(30)).toBe("+30 kg");
    expect(gapValue(80)).toBe("+0.1 t");
    expect(gapValue(-6300)).toBe("−6.3 t");
  });
  it("labels a present stage below half a percent as <1%, never 0%", () => {
    expect(shareLabel(0.0045)).toBe("<1%");
    expect(shareLabel(0.0053)).toBe("1%");
    expect(shareLabel(0.712)).toBe("71%");
    expect(shareLabel(0)).toBe("0%");
  });
});

describe("placeCallouts", () => {
  it("keeps labels at their segment centres when there is room", () => {
    expect(placeCallouts([50, 200], 400)).toEqual([50, 200]);
  });
  it("pushes crowded labels apart, in order, inside the track", () => {
    const at = placeCallouts([100, 102, 104], 400, 34)!;
    expect(at[1] - at[0]).toBeGreaterThanOrEqual(34);
    expect(at[2] - at[1]).toBeGreaterThanOrEqual(34);
    const edge = placeCallouts([395, 398], 400, 34)!;
    expect(edge[1]).toBeLessThanOrEqual(400 - 17);
    expect(edge[0]).toBeLessThanOrEqual(edge[1] - 34);
  });
  it("gives up rather than overlap when the labels cannot fit", () => {
    expect(placeCallouts([10, 20, 30, 40], 100, 34)).toBeNull();
  });
});

const data: TornadoData = {
  baseline_difference: 5557,
  illustrative: true,
  bars: [
    { code: "fe", label: "Petrol fuel economy", unit: "km/L", low_value: 14, high_value: 18, low_difference: -6441, high_difference: 0 },
    { code: "bat", label: "Battery production factor", unit: "kg/kWh", low_value: 60, high_value: 120, low_difference: -3150, high_difference: 3150 },
    // Both ends on one side: neither may hide the other.
    { code: "same", label: "Same-side parameter", unit: "x", low_value: 1, high_value: 2, low_difference: 400, high_difference: 900 },
  ],
};

describe("Tornado", () => {
  it("states its unit, its baseline and what each tone means", () => {
    render(<Tornado data={data} />);
    expect(screen.getByText("Change from baseline, kg CO2e")).toBeInTheDocument();
    expect(screen.getByText(/Baseline gap \+5,557 kg/)).toBeInTheDocument();
    const key = screen.getByRole("list", { name: "Key" });
    expect(within(key).getByText("Parameter at its low bound")).toBeInTheDocument();
    expect(within(key).getByText("At its high bound")).toBeInTheDocument();
  });
  it("draws a bar for each non-zero end and an overlapping end on top, ringed", () => {
    const { container } = render(<Tornado data={data} />);
    const bars = container.querySelectorAll("path.tornado-bar");
    // fe: one (high is zero); bat: two; same: two.
    expect(bars).toHaveLength(5);
    const ringed = [...bars].filter((b) => b.getAttribute("stroke") === "var(--panel-solid)");
    expect(ringed).toHaveLength(1);
  });
  it("gives every bar its exact values by keyboard, and the table lists them", async () => {
    render(<Tornado data={data} />);
    expect(screen.getByLabelText(/Battery production factor: Low bound 60 kg\/kWh −3,150 kg; High bound 120 kg\/kWh \+3,150 kg; Span 6,300 kg/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Table/ }));
    const row = screen.getByRole("row", { name: /Petrol fuel economy/ });
    expect(row).toHaveTextContent("-6,441");
  });
});

describe("result totals", () => {
  it("are printed as their final value at once, never counted up", async () => {
    const src = await import("../pages/cockpit/ResultsCanvas?raw");
    expect(String(src.default)).not.toMatch(/<CountingNumber/);
  });
});
