import { afterEach, describe, expect, it, vi } from "vitest";
import { resolveSource } from "../context/DataContext";
import { pickDefaultDatasetVersion } from "../context/CatalogContext";

function health(body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }));
}

describe("production blockers", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("names what a real run still needs when the database is live", async () => {
    vi.stubGlobal(
      "fetch",
      health({
        status: "degraded",
        database: true,
        engine: "numpy-fallback",
        engine_reachable: false,
        production_executable: false,
        production_blockers: ["No dataset version is published", "No characterisation method is approved"],
      }),
    );
    const state = await resolveSource("auto");
    expect(state.mode).toBe("live");
    expect(state.calculations).toBe(false);
    expect(state.blockers).toEqual(["No dataset version is published", "No characterisation method is approved"]);
    expect(state.reason).toContain("No dataset version is published");
  });

  it("keeps runs blocked when the engine is ready but the data is not", async () => {
    vi.stubGlobal("fetch", health({ status: "ok", database: true, engine: "numpy-fallback", engine_reachable: true, production_executable: true, production_blockers: ["No dataset version is published"] }));
    const state = await resolveSource("auto");
    expect(state.calculations).toBe(false);
    expect(state.blockers).toEqual(["No dataset version is published"]);
  });

  it("has no blockers once real runs can go ahead", async () => {
    vi.stubGlobal("fetch", health({ status: "ok", database: true, engine: "numpy-fallback", engine_reachable: true, production_executable: true, production_blockers: [] }));
    const state = await resolveSource("auto");
    expect(state.calculations).toBe(true);
    expect(state.blockers).toEqual([]);
    expect(state.reason).toBeNull();
  });

  it("allows internal research calculations when authorized even while production_executable is false", async () => {
    vi.stubGlobal(
      "fetch",
      health({
        status: "ok",
        database: true,
        engine: "numpy-fallback",
        engine_reachable: true,
        production_executable: false,
        internal_calculation_executable: true,
        production_blockers: ["characterisation method is still proposed"],
      }),
    );
    const state = await resolveSource("auto");
    expect(state.mode).toBe("live");
    expect(state.calculations).toBe(true);
    expect(state.internalResearchReady).toBe(true);
    expect(state.productionReady).toBe(false);
    expect(state.blockers).toEqual(["characterisation method is still proposed"]);
    expect(state.reason).toContain("Authorized research calculation is available");
  });

  it("lists a repeated blocker reason once", async () => {
    const repeated = "No enabled characterisation method matches RESEARCH-SCENARIO-MIXED-GWP100";
    vi.stubGlobal(
      "fetch",
      health({
        status: "degraded",
        database: true,
        engine: "numpy-fallback",
        production_executable: false,
        production_blockers: ["No characterisation method is approved", "No characterisation method is approved"],
        internal_blockers: ["Internal research is disabled", repeated, repeated, repeated],
      }),
    );
    const state = await resolveSource("auto");
    expect(state.blockers).toEqual(["No characterisation method is approved"]);
    expect(state.researchBlockers).toEqual(["Internal research is disabled", repeated]);
  });

  it("picks production-eligible version first, then research-eligible non-retired version", () => {
    const chosen = pickDefaultDatasetVersion([
      { id: "v1", created_at: "2026-12-01T00:00:00Z", published_at: null, label: "old-retired", status: "retired", production_eligible: false, research_eligible: true, variant_count: 2 },
      { id: "v2", created_at: "2026-12-02T00:00:00Z", published_at: null, label: "empty-draft", status: "draft", production_eligible: false, research_eligible: false, variant_count: 0 },
      { id: "v3", created_at: "2026-12-03T00:00:00Z", published_at: null, label: "nexon-research-v2", status: "draft", production_eligible: false, research_eligible: true, variant_count: 2 },
    ]);
    expect(chosen).toBe("nexon-research-v2");
  });
});
