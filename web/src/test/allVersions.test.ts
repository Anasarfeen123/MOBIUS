import { describe, expect, it } from "vitest";
import type { DatasetVersion, Variant } from "../api/types";
import type { DataSource } from "../data/source";
import { loadAllVersions } from "../pages/database/AllVersionsVehicles";

const version = (label: string, variant_count: number | undefined = 1): DatasetVersion =>
  ({ id: label, label, status: "draft", variant_count } as DatasetVersion);
const car = (id: string, dataset_version: string, model = "Nexon"): Variant =>
  ({ id, make: "Tata", model, variant: "XZ", powertrain_code: "BEV", subcategory_code: "M1_SUV", sub_type: null,
     model_year: 2024, kerb_weight_kg: null, functional_unit: "vehicle_km", dataset_version } as Variant);

function sourceOf(byVersion: Record<string, Variant[] | Error>, calls: string[] = []): DataSource {
  return {
    variants: async (_sub?: string, v?: string) => {
      calls.push(v ?? "");
      const out = byVersion[v ?? ""];
      if (out instanceof Error) throw out;
      return out ?? [];
    },
  } as unknown as DataSource;
}

describe("all versions vehicle list", () => {
  it("keeps every row with its own version and counts newer copies", async () => {
    const src = sourceOf({ new: [car("a2", "new")], old: [car("a1", "old"), car("b1", "old", "Punch")] });
    const { rows, failed } = await loadAllVersions(src, [version("new"), version("old")]);
    expect(failed).toEqual([]);
    expect(rows.map((r) => [r.vehicle.id, r.version.label, r.newerCopies])).toEqual([
      ["a2", "new", 0], ["a1", "old", 1], ["b1", "old", 0],
    ]);
  });

  it("drops rows the API returns for another version", async () => {
    const { rows } = await loadAllVersions(sourceOf({ v1: [car("x", "v2")] }), [version("v1")]);
    expect(rows).toEqual([]);
  });

  it("reports unreadable versions instead of hiding them", async () => {
    const { rows, failed } = await loadAllVersions(sourceOf({ ok: [car("a", "ok")], locked: new Error("403") }), [version("ok"), version("locked")]);
    expect(rows).toHaveLength(1);
    expect(failed).toEqual([{ label: "locked", message: "403" }]);
  });

  it("skips versions that report zero vehicles", async () => {
    const calls: string[] = [];
    await loadAllVersions(sourceOf({}, calls), [version("empty", 0), version("unknown", undefined)]);
    expect(calls).toEqual(["unknown"]);
  });
});
