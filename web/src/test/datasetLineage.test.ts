import { pickDefaultDatasetVersion } from "../context/CatalogContext";
import type { DatasetVersion } from "../api/types";
import { DEMO_DATASET_VERSION, datasetLineage, orderByLineage } from "../lib/datasetLineage";

const v = (label: string, created: string, parent: string | null = null, extra: Partial<DatasetVersion> = {}) =>
  ({ id: label, label, status: "draft", created_at: created, is_synthetic: false, research_reference_only: false, parent_label: parent, variant_count: 2, ...extra }) as DatasetVersion;

const versions = [
  v("mobius-combined-local-20261213", "2026-12-13", null, { variant_count: 79 }),
  v("nexon-research-scenario-20261211-uslci-v3", "2026-12-11", "nexon-research-scenario-20261210-cutoff-v1"),
  v("nexon-research-scenario-20261210-cutoff-v1", "2026-12-10T12", DEMO_DATASET_VERSION),
  v(DEMO_DATASET_VERSION, "2026-12-10", "nexon-research-scenario-20261210-closure-v2"),
  v("nexon-research-scenario-20261210-closure-v2", "2026-12-09T20", "nexon-research-scenario-20261209-open-v4"),
  v("nexon-research-scenario-20261208-v2", "2026-12-08", "nexon-pair-candidate-20261208"),
];

describe("dataset lineage", () => {
  it("opens on the Nexon demo pair when no version is approved for production", () => {
    expect(pickDefaultDatasetVersion(versions)).toBe(DEMO_DATASET_VERSION);
  });

  it("marks earlier Nexon drafts superseded and later ones as later drafts, from the recorded lineage", () => {
    const roles = datasetLineage(versions);
    expect(roles.get(DEMO_DATASET_VERSION)).toBe("demo");
    expect(roles.get("nexon-research-scenario-20261210-closure-v2")).toBe("superseded");
    expect(roles.get("nexon-research-scenario-20261208-v2")).toBe("superseded");
    expect(roles.get("nexon-research-scenario-20261211-uslci-v3")).toBe("later");
    expect(roles.has("mobius-combined-local-20261213")).toBe(false);
  });

  it("keeps every version, demo first and superseded last", () => {
    const ordered = orderByLineage(versions).map((x) => x.label);
    expect(ordered).toHaveLength(versions.length);
    expect(ordered[0]).toBe(DEMO_DATASET_VERSION);
    expect(ordered.slice(-2)).toEqual(["nexon-research-scenario-20261210-closure-v2", "nexon-research-scenario-20261208-v2"]);
  });

  it("labels nothing when the demo pair is not visible", () => {
    expect(datasetLineage(versions.filter((x) => x.label !== DEMO_DATASET_VERSION)).size).toBe(0);
  });
});
