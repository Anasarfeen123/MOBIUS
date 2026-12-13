import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { STAGES, type RunResult } from "../api/types";
import { LifecycleRibbon } from "../components/charts/LifecycleRibbon";
import { InspectorProvider } from "../context/InspectorContext";
import { StageLensProvider } from "../context/StageLens";

const run = (state: "partial" | "complete" | "absent"): RunResult => ({
  run_id: "r", variant_id: "v", snapshot_hash: "0".repeat(64), dataset_version: "t", engine: "numpy-fallback", mode: "live", illustrative: false,
  functional_unit: "vehicle_km", lifetime_km: 150_000, total_kg_co2e: 7000, stages: STAGES.map((stage) => ({ stage, kg_co2e: 1000 })),
  eol_credit_kg_co2e: 0, fixed_kg_co2e: 0, per_km_kg_co2e: 0,
  quality_shares: { by_field: {} as RunResult["quality_shares"]["by_field"], proxy: 0, adapted: 0, estimated: 0, user_assumption: 0 },
  inputs: [], scenario: {} as RunResult["scenario"], versions: {},
  inventory_completeness: state === "absent" ? undefined : { status: state === "partial" ? "PARTIAL" : "COMPLETE", cutoff_flows: state === "partial" ? 2 : 0,
    breakeven_suitable: state !== "partial", comparison_suitable: state !== "partial" } as RunResult["inventory_completeness"],
});

async function tip(state: "partial" | "complete" | "absent") {
  render(<InspectorProvider><StageLensProvider>
    <LifecycleRibbon series={[{ run: run(state), name: "Car", color: "var(--series-ev)" }]} />
  </StageLensProvider></InspectorProvider>);
  await userEvent.click(screen.getByRole("button", { name: "How to read the ribbon" }));
  return document.body.textContent ?? "";
}

describe("lifecycle ribbon reading note", () => {
  it("does not call a partial inventory cradle to grave", async () => {
    const text = await tip("partial");
    expect(text).toMatch(/Unresolved cut-off flows are left out/);
    expect(text).not.toMatch(/Seven stages, cradle to grave\./);
  });
  it("keeps the full description for complete inventories", async () => {
    expect(await tip("complete")).toMatch(/Seven stages, cradle to grave\./);
  });
  it("treats absent completeness metadata as unknown, not complete", async () => {
    const text = await tip("absent");
    expect(text).toMatch(/does not report its inventory completeness/);
    expect(text).not.toMatch(/Seven stages, cradle to grave\./);
  });
});
