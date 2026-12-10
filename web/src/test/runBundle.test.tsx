import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import type { Tornado, Variant } from "../api/types";
import { CatalogProvider } from "../context/CatalogContext";
import { DataProvider } from "../context/DataContext";
import type { DataSource } from "../data/source";
import { useRunBundle } from "../pages/results/useRunBundle";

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
});
