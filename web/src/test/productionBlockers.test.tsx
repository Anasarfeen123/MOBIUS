import { afterEach, describe, expect, it, vi } from "vitest";
import { resolveSource } from "../context/DataContext";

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
});
