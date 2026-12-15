import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ReactNode } from "react";
import {
  ASSESSMENT_STORAGE_KEY, AssessmentProvider, DEFAULT_SCENARIO, runContext, useAssessment,
} from "../context/AssessmentContext";

const cars = ["glanza", "c3"];
const scooters = ["activa", "s1-pro"];
const scenario = { ...DEFAULT_SCENARIO, dataset_version: "canonical" };
const originalRuns = ["car-run-a", "car-run-b"];
const originalContext = runContext(scenario, cars);
const initial = { variantIds: cars, scenario, runIds: originalRuns, ranWith: originalContext };
const wrapper = ({ children }: { children: ReactNode }) =>
  <AssessmentProvider initial={initial} persist={false}>{children}</AssessmentProvider>;

describe("cockpit run selection identity", () => {
  it.each(["segment", "subcategory", "toggle", "replace", "dataset"])(
    "drops unrelated run references when %s changes",
    (change) => {
      const { result } = renderHook(useAssessment, { wrapper });
      act(() => {
        switch (change) {
          case "segment": result.current.setSegment("2W"); break;
          case "subcategory": result.current.setSubcategory("2W_SCOOTER"); break;
          case "toggle": result.current.toggleVariant("activa"); break;
          case "replace": result.current.setVariants(scooters); break;
          case "dataset": result.current.updateScenario({ dataset_version: "another" }); break;
        }
      });
      expect(result.current.state.runIds).toEqual([]);
      expect(result.current.state.ranWith).toBeNull();
      expect(result.current.stale).toBe(false);
    },
  );

  it("keeps same-vehicle results stale after a scenario change, including a no-op selection", () => {
    const { result } = renderHook(useAssessment, { wrapper });
    act(() => result.current.setVariants([...cars]));
    act(() => result.current.updateScenario({ grid_scenario: "high_ambition" }));
    expect(result.current.state.runIds).toEqual(originalRuns);
    expect(result.current.stale).toBe(true);
  });

  it("does not attach an old asynchronous calculation to a newer selection", () => {
    const { result } = renderHook(useAssessment, { wrapper });
    act(() => result.current.setVariants(scooters));
    act(() => result.current.setRuns(originalRuns, originalContext));
    expect(result.current.state.runIds).toEqual([]);
    const context = runContext(result.current.state.scenario, scooters);
    act(() => result.current.setRuns(["scooter-run-a", "scooter-run-b"], context));
    expect(result.current.state.runIds).toEqual(["scooter-run-a", "scooter-run-b"]);
    expect(result.current.stale).toBe(false);
  });

  it("does not relabel a completed snapshot with an edited scenario", () => {
    const { result } = renderHook(useAssessment, { wrapper });
    act(() => result.current.updateScenario({ years: 20 }));
    act(() => result.current.setRuns(["replayed-a", "replayed-b"], originalContext));
    expect(result.current.state.runIds).toEqual(originalRuns);
    expect(result.current.state.ranWith).toBe(originalContext);
    expect(result.current.stale).toBe(true);
  });

  it("repairs saved cross-vehicle associations without deleting the selection", () => {
    const key = `${ASSESSMENT_STORAGE_KEY}:identity-regression`;
    localStorage.setItem(key, JSON.stringify({ ...initial, variantIds: scooters }));
    try {
      const { result, unmount } = renderHook(useAssessment, {
        wrapper: ({ children }) => <AssessmentProvider scope="identity-regression">{children}</AssessmentProvider>,
      });
      expect(result.current.state.variantIds).toEqual(scooters);
      expect(result.current.state.runIds).toEqual([]);
      expect(result.current.state.ranWith).toBeNull();
      unmount();
    } finally {
      localStorage.removeItem(key);
    }
  });
});


it("resets model-specific overrides on vehicle changes without changing general scenario choices", () => {
  const { result } = renderHook(useAssessment, { wrapper });
  act(() => result.current.updateScenario({ grid_scenario: "high_ambition" }));
  act(() => result.current.setOverride("fe_test", 40));
  act(() => result.current.setAssumption("battery_kwh", 3));
  act(() => result.current.setVariants([...cars]));
  expect(result.current.state.scenario.overrides).toEqual({ fe_test: 40, battery_kwh: 3 });
  act(() => result.current.setVariants(scooters));
  expect(result.current.state.scenario.overrides).toEqual({});
  expect(result.current.state.scenario.user_assumptions).toEqual([]);
  expect(result.current.state.scenario.grid_scenario).toBe("high_ambition");
  expect(result.current.state.clearedOverrides).toEqual(["fe_test", "battery_kwh"]);
});
