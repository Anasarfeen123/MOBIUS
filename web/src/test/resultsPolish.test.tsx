import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { RunResult } from "../api/types";
import { HeroScale } from "../pages/cockpit/ResultsCanvas";
import { ReportAnatomy } from "../pages/Reports";

// Test inputs only, not MOBIUS results.
const run = (stages: [string, number][]) =>
  ({ stages: stages.map(([stage, kg_co2e]) => ({ stage, kg_co2e })) }) as unknown as RunResult;

describe("HeroScale", () => {
  it("draws each positive stage as a share of the largest total, from zero", () => {
    const { container } = render(<HeroScale r={run([["materials", 2000], ["use", 6000], ["assembly", 0]])} max={16000} order={0} />);
    const segs = container.querySelectorAll(".hero-scale i");
    expect(segs).toHaveLength(2);
    expect((segs[0] as HTMLElement).style.width).toBe("12.5%");
    expect((segs[1] as HTMLElement).style.width).toBe("37.5%");
    expect(container.querySelector(".hero-scale")).toHaveAttribute("aria-hidden", "true");
  });
  it("draws nothing when a stage is negative or there is no scale", () => {
    expect(render(<HeroScale r={run([["use", 5000], ["end_of_life", -10]])} max={5000} order={0} />).container).toBeEmptyDOMElement();
    expect(render(<HeroScale r={run([["use", 0]])} max={0} order={0} />).container).toBeEmptyDOMElement();
  });
});

describe("ReportAnatomy", () => {
  it("lists the report's sections in order, with no figures", () => {
    render(<ReportAnatomy />);
    const items = within(screen.getByRole("list", { name: "Sections of a report" })).getAllByRole("listitem");
    expect(items.map((li) => li.querySelector("strong")?.textContent)).toEqual([
      "Header", "Lifecycle comparison", "Breakeven analysis", "Sensitivity analysis", "Run record, per vehicle",
    ]);
    expect(screen.getByRole("heading", { name: "No report yet" })).toBeInTheDocument();
    expect(screen.queryByText(/\d+(\.\d+)? t\b/)).toBeNull();
  });
});
