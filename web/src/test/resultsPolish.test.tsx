import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

describe("seed evidence mix", () => {
  it("classifies a record from its own fields", async () => {
    const { evidenceOf: raw } = await import("../pages/database/SeedRecords");
    const evidenceOf = raw as (r: { value: number | null; withheld: string | null; quality: unknown }) => string;
    const verified = { verification: "verified" } as never;
    expect(evidenceOf({ value: 1, withheld: null, quality: verified })).toBe("verified");
    expect(evidenceOf({ value: 1, withheld: null, quality: { verification: "unverified" } as never })).toBe("unverified");
    expect(evidenceOf({ value: null, withheld: null, quality: verified })).toBe("pending");
    expect(evidenceOf({ value: null, withheld: "Licence forbids redistribution", quality: null })).toBe("withheld");
  });
});

describe("BreakevenWithheld", () => {
  it("lists every reason and shows each run's fixed and per-km emissions, with no crossover", async () => {
    const { BreakevenWithheld } = await import("../pages/cockpit/ResultsCanvas");
    const r = (id: string, fixed: number, perKm: number) =>
      ({ run_id: `run-${id}`, variant_id: id, fixed_kg_co2e: fixed, per_km_kg_co2e: perKm }) as unknown as RunResult;
    const b = { results: [r("ice", 4100, 0.112), r("ev", 5500, 0.088)], names: { ice: "Petrol", ev: "EV" }, colors: { ice: "red", ev: "blue" } } as never;
    render(<BreakevenWithheld b={b} reasons={["Inventory is a research proxy", "Method not approved", "Boundary mismatch"]} />);
    const [mainReasons] = screen.getAllByRole("list");
    expect(within(mainReasons).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Inventory is a research proxy", "Method not approved"]);
    const more = screen.getByText("More calculation details (1)");
    expect(screen.getByText("Boundary mismatch")).not.toBeVisible();
    await userEvent.click(more);
    expect(screen.getByText("Boundary mismatch")).toBeVisible();
    expect(screen.getByText("Petrol").closest(".be-card")).toHaveTextContent("4.1 t CO2e");
    expect(screen.getByText("EV").closest(".be-card")).toHaveTextContent("88 g CO2e/km");
    expect(screen.queryByText(/\d[\d,]* km\b/)).toBeNull();
  });
});
