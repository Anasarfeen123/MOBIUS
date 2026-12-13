import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { STAGES, type RunResult } from "../api/types";
import { RECENT_RUN_LIMIT, clearRecentRuns, readRecentRuns, recordRecentRuns } from "../lib/recentRuns";
import { RecentRuns } from "../pages/Reports";

const run = (id: string, over: Partial<RunResult> = {}): RunResult => ({
  run_id: id, variant_id: `v-${id}`, snapshot_hash: "0".repeat(64), dataset_version: "seed-v0.1", engine: "numpy-fallback", mode: "live", illustrative: false,
  disclosure_scope: "public", functional_unit: "vehicle_km", lifetime_km: 150_000, total_kg_co2e: 1, stages: STAGES.map((stage) => ({ stage, kg_co2e: 0 })),
  eol_credit_kg_co2e: 0, fixed_kg_co2e: 0, per_km_kg_co2e: 0,
  quality_shares: { by_field: {} as RunResult["quality_shares"]["by_field"], proxy: 0, adapted: 0, estimated: 0, user_assumption: 0 },
  inputs: [], scenario: {} as RunResult["scenario"], versions: { engine: "numpy-2.5.5", method: "IPCC-AR6-GWP100" }, ...over,
});

describe("recent runs", () => {
  beforeEach(() => localStorage.clear());

  it("keeps the dataset, engine and method each run used, newest first", () => {
    recordRecentRuns("live", [run("a")], { "v-a": "Nexon petrol" }, new Date("2026-12-10T00:00:00Z"));
    recordRecentRuns("live", [run("b", { dataset_version: "seed-v0.2" })], {}, new Date("2026-12-11T00:00:00Z"));
    const list = readRecentRuns("live");
    expect(list.map((r) => r.id)).toEqual(["b", "a"]);
    expect(list[1]).toMatchObject({ vehicle: "Nexon petrol", dataset_version: "seed-v0.1", engine: "numpy-fallback", engine_version: "numpy-2.5.5", method: "IPCC-AR6-GWP100" });
    expect(list[0].vehicle).toBe("v-b");
  });

  it("never stores internal research runs", () => {
    recordRecentRuns("live", [run("r", { disclosure_scope: "internal_educational" }), run("s", { research_scenario: true })], {});
    expect(readRecentRuns("live")).toEqual([]);
  });

  it("de-duplicates, caps the list and keeps modes apart", () => {
    for (let i = 0; i < RECENT_RUN_LIMIT + 3; i++) recordRecentRuns("live", [run(`r${i}`)], {});
    recordRecentRuns("live", [run("r0")], {});
    const list = readRecentRuns("live");
    expect(list).toHaveLength(RECENT_RUN_LIMIT);
    expect(list[0].id).toBe("r0");
    expect(new Set(list.map((r) => r.id)).size).toBe(list.length);
    expect(readRecentRuns("cached")).toEqual([]);
    clearRecentRuns("live");
    expect(readRecentRuns("live")).toEqual([]);
  });

  it("ignores corrupt storage", () => {
    localStorage.setItem("mobius.recent-runs.v1:live", "{not json");
    expect(readRecentRuns("live")).toEqual([]);
  });

  it("lists runs and adds one to the lookup", async () => {
    recordRecentRuns("live", [run("abc")], { "v-abc": "Nexon.ev" });
    const onAdd = vi.fn(), onForget = vi.fn();
    render(<RecentRuns runs={readRecentRuns("live")} onAdd={onAdd} onForget={onForget} />);
    expect(screen.getByRole("region", { name: "Recent runs" })).toHaveTextContent(/Nexon\.ev.*abc.*seed-v0\.1.*numpy-fallback.*numpy-2\.5\.5.*IPCC-AR6-GWP100/);
    await userEvent.click(screen.getByRole("button", { name: "Add run abc (Nexon.ev) to the lookup" }));
    expect(onAdd).toHaveBeenCalledWith("abc");
    await userEvent.click(screen.getByRole("button", { name: "Forget list" }));
    expect(onForget).toHaveBeenCalled();
  });

  it("renders nothing without runs", () => {
    const { container } = render(<RecentRuns runs={[]} onAdd={() => {}} onForget={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("historical run lookup errors", () => {
  it("says a missing run is absent from this site's database", async () => {
    const { lookupError } = await import("../pages/Reports");
    const { ApiError } = await import("../data/source");
    const e = lookupError(new ApiError(404, "NOT_AVAILABLE", "Run does not exist"), true);
    expect(e.message).toMatch(/This database has no run with this ID/);
    expect(e.message).toMatch(/connected to that database/);
    const other = new ApiError(403, "INTERNAL_ACCESS_DENIED", "denied");
    expect(lookupError(other, true)).toBe(other);
    expect(lookupError(new ApiError(404, "NOT_AVAILABLE", "x"), false).message).toBe("x");
  });
});
