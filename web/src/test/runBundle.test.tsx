import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Comparison, Tornado, Variant } from "../api/types";
import { CatalogProvider } from "../context/CatalogContext";
import { DataProvider } from "../context/DataContext";
import type { DataSource } from "../data/source";
import { clearSensitivityCache, useRunBundle } from "../pages/results/useRunBundle";

const VARIANTS = [
  { id: "v-petrol", powertrain_code: "ICE_PETROL", make: "Test", model: "Car", variant: "Petrol", subcategory_code: "CAR_COMPACT_SUV", dataset_version: "t" },
  { id: "v-ev", powertrain_code: "BEV", make: "Test", model: "Car", variant: "EV", subcategory_code: "CAR_COMPACT_SUV", dataset_version: "t" },
] as unknown as Variant[];

function fakeSource(tornado: Promise<Tornado>) {
  return {
    mode: "live",
    segments: async () => [],
    powertrains: async () => [],
    pairs: async () => [],
    variants: async () => VARIANTS,
    parameters: async () => [],
    result: async (id: string) => ({ run_id: id, dataset_version: "t", variant_id: id === "run-ev" ? "v-ev" : "v-petrol" }),
    compare: async () => ({ comparable: true }),
    tornado: () => tornado,
  } as unknown as DataSource;
}

describe("run bundle", () => {
  it("shows the result before the sensitivity finishes, then fills it in", async () => {
    let finish!: (t: Tornado) => void;
    const tornado = new Promise<Tornado>((resolve) => (finish = resolve));
    const source = fakeSource(tornado);
    const wrapper = ({ children }: { children: ReactNode }) => (
      <DataProvider source={source}>
        <CatalogProvider>{children}</CatalogProvider>
      </DataProvider>
    );
    const { result } = renderHook(() => useRunBundle(["run-ev", "run-petrol"]), { wrapper });

    await waitFor(() => expect(result.current.data?.results).toHaveLength(2));
    expect(result.current.data?.comparison).toEqual({ comparable: true });
    expect(result.current.data?.tornadoPending).toBe(true);
    expect(result.current.data?.tornado).toBeNull();
    // petrol first, EV second
    expect(result.current.data?.results.map((r) => r.run_id)).toEqual(["run-petrol", "run-ev"]);

    const bars = { baseline_difference: 1, bars: [], illustrative: true } as unknown as Tornado;
    finish(bars);
    await waitFor(() => expect(result.current.data?.tornado).toBe(bars));
    expect(result.current.data?.tornadoPending).toBe(false);
  });

  beforeEach(() => {
    clearSensitivityCache();
  });

  it("deduplicates sensitivity across Reports and HistoricalResults and across returns", async () => {
    const bars = { baseline_difference: 1, bars: [], illustrative: false } as unknown as Tornado;
    const tornadoSpy = vi.fn().mockResolvedValue(bars);
    const source = {
      ...fakeSource(Promise.resolve(bars)),
      result: async (id: string) => ({
        run_id: id,
        dataset_version: "t",
        snapshot_hash: `hash-${id}`,
        variant_id: id.includes("ev") ? "v-ev" : "v-petrol",
        disclosure_scope: "public",
        inputs: [],
      }),
      tornado: tornadoSpy,
    } as unknown as DataSource;
    const wrapper = ({ children }: { children: ReactNode }) => (
      <DataProvider source={source}>
        <CatalogProvider>{children}</CatalogProvider>
      </DataProvider>
    );

    const reports = renderHook(() => useRunBundle(["run-ev-1", "run-petrol-1"]), { wrapper });
    await waitFor(() => expect(reports.result.current.data?.tornado).toBe(bars));
    expect(tornadoSpy).toHaveBeenCalledTimes(1);

    // Navigating to HistoricalResults with the same pair reuses cached result
    const historical = renderHook(() => useRunBundle(["run-ev-1", "run-petrol-1"]), { wrapper });
    await waitFor(() => expect(historical.result.current.data?.tornado).toBe(bars));
    expect(tornadoSpy).toHaveBeenCalledTimes(1);

    // Selecting a different pair triggers a new request
    const other = renderHook(() => useRunBundle(["run-ev-2", "run-petrol-2"]), { wrapper });
    await waitFor(() => expect(other.result.current.data?.tornado).toBe(bars));
    expect(tornadoSpy).toHaveBeenCalledTimes(2);
  });

  it("does not initiate sensitivity for scientifically ineligible comparisons", async () => {
    const tornadoSpy = vi.fn();
    const source = {
      ...fakeSource(new Promise(() => undefined)),
      result: async (id: string) => ({
        run_id: id,
        dataset_version: "t",
        snapshot_hash: `hash-${id}`,
        variant_id: id === "run-ev" ? "v-ev" : "v-petrol",
        disclosure_scope: "public",
        inputs: [],
      }),
      compare: async () =>
        ({
          comparable: true,
          scientific_suitability: {
            mathematical_comparable: true,
            comparison_suitable: false,
            breakeven_suitable: false,
            publication_eligible: false,
            status: "LIMITED_PARTIAL",
            reasons: ["Partial inventory"],
          },
        }) as unknown as Comparison,
      tornado: tornadoSpy,
    } as unknown as DataSource;
    const wrapper = ({ children }: { children: ReactNode }) => (
      <DataProvider source={source}>
        <CatalogProvider>{children}</CatalogProvider>
      </DataProvider>
    );

    const { result } = renderHook(() => useRunBundle(["run-ev", "run-petrol"]), { wrapper });
    await waitFor(() => expect(result.current.data?.comparison?.comparable).toBe(true));
    expect(result.current.data?.tornadoEligible).toBe(false);
    expect(result.current.data?.tornadoPending).toBe(false);
    expect(tornadoSpy).not.toHaveBeenCalled();
  });

  it("does not cache failed sensitivity requests and supports explicit retry", async () => {
    const bars = { baseline_difference: 2, bars: [], illustrative: false } as unknown as Tornado;
    const tornadoSpy = vi
      .fn()
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce(bars);
    const source = {
      ...fakeSource(Promise.resolve(bars)),
      result: async (id: string) => ({
        run_id: id,
        dataset_version: "t",
        snapshot_hash: `hash-${id}`,
        variant_id: id === "run-ev" ? "v-ev" : "v-petrol",
        disclosure_scope: "public",
        inputs: [],
      }),
      tornado: tornadoSpy,
    } as unknown as DataSource;
    const wrapper = ({ children }: { children: ReactNode }) => (
      <DataProvider source={source}>
        <CatalogProvider>{children}</CatalogProvider>
      </DataProvider>
    );

    const { result } = renderHook(() => useRunBundle(["run-ev", "run-petrol"]), { wrapper });
    await waitFor(() => expect(result.current.data?.tornadoError).toBeTruthy());
    expect(result.current.data?.tornado).toBeNull();
    expect(tornadoSpy).toHaveBeenCalledTimes(1);

    act(() => {
      result.current.data?.retryTornado?.();
    });
    await waitFor(() => expect(result.current.data?.tornado).toBe(bars));
    expect(result.current.data?.tornadoError).toBeNull();
    expect(tornadoSpy).toHaveBeenCalledTimes(2);
  });

  it("clears cached sensitivity on cache invalidation", async () => {
    const bars = { baseline_difference: 3, bars: [], illustrative: false } as unknown as Tornado;
    const tornadoSpy = vi.fn().mockResolvedValue(bars);
    const source = {
      ...fakeSource(Promise.resolve(bars)),
      result: async (id: string) => ({
        run_id: id,
        dataset_version: "t",
        snapshot_hash: `hash-${id}`,
        variant_id: id === "run-ev" ? "v-ev" : "v-petrol",
        disclosure_scope: "public",
        inputs: [],
      }),
      tornado: tornadoSpy,
    } as unknown as DataSource;
    const wrapper = ({ children }: { children: ReactNode }) => (
      <DataProvider source={source}>
        <CatalogProvider>{children}</CatalogProvider>
      </DataProvider>
    );

    const first = renderHook(() => useRunBundle(["run-ev", "run-petrol"]), { wrapper });
    await waitFor(() => expect(first.result.current.data?.tornado).toBe(bars));
    expect(tornadoSpy).toHaveBeenCalledTimes(1);

    clearSensitivityCache();
    const second = renderHook(() => useRunBundle(["run-ev", "run-petrol"]), { wrapper });
    await waitFor(() => expect(second.result.current.data?.tornado).toBe(bars));
    expect(tornadoSpy).toHaveBeenCalledTimes(2);
  });
});
