import { afterEach, describe, expect, it, vi } from "vitest";
import type { Scenario } from "../api/types";
import { DEFAULT_SCENARIO } from "../context/AssessmentContext";
import { LiveSource } from "../data/source";

describe("explicit hydrogen scenario transport", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each(["green", "grey", "blue"] as const)("sends the selected %s pathway to coverage and submission", async (pathway) => {
    const calls: { url: string; body: string | undefined }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, body: typeof init?.body === "string" ? init.body : undefined });
      return { ok: true, json: async () => ({}) };
    }));
    const source = new LiveSource("");
    const scenario: Scenario = {
      ...DEFAULT_SCENARIO,
      dataset_version: "mobius-canonical-candidate-v1",
      validation_mode: "HACKATHON",
      hydrogen_pathway: pathway,
    };
    await source.coverage("test-fcev", scenario);
    await source.createRun({ variant_id: "test-fcev", scenario });
    const coverageScenario = new URL(calls[0].url, "http://localhost").searchParams.get("scenario");
    expect(JSON.parse(coverageScenario!)).toEqual(scenario);
    expect(JSON.parse(calls[1].body!)).toEqual({ variant_id: "test-fcev", scenario });
  });

  it("does not silently select a hydrogen pathway by default", () => {
    expect(DEFAULT_SCENARIO.hydrogen_pathway).toBeUndefined();
    expect(JSON.parse(JSON.stringify(DEFAULT_SCENARIO))).not.toHaveProperty("hydrogen_pathway");
  });
});
