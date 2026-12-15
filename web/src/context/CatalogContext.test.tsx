import { describe, expect, it } from "vitest";
import type { CanonicalReleaseStatus, DatasetVersion } from "../api/types";
import { resolveDatasetSelection } from "./CatalogContext";

function makeVersion(
  label: string,
  overrides: Partial<DatasetVersion> = {},
): DatasetVersion {
  return {
    id: `id-${label}`,
    label,
    status: "published",
    is_synthetic: false,
    production_eligible: false,
    research_eligible: true,
    research_reference_only: false,
    variant_count: 10,
    created_at: "2026-12-01T00:00:00Z",
    published_at: null,
    ...overrides,
  };
}

function makeCanonicalStatus(
  datasetVersion: string,
  overrides: Partial<CanonicalReleaseStatus> = {},
): CanonicalReleaseStatus {
  return {
    canonical_release_enabled: true,
    active_release: {
      release_key: "canon-2026-v1",
      label: "Canonical Candidate v1",
      release_role: "candidate",
      is_active: false,
      dataset_version: datasetVersion,
      categories: {
        CAR: {
          segment_code: "CAR",
          segment_name: "Cars",
          dataset_version: datasetVersion,
          dataset_status: "draft",
        },
      },
    },
    categories: [],
    ...overrides,
  };
}

describe("resolveDatasetSelection", () => {
  const seed = makeVersion("seed-v0.1", { status: "published" });
  const canon = makeVersion("mobius-canonical-candidate-v1", {
    status: "draft",
    variant_count: 100,
  });
  const historical = makeVersion("hist-2026-11", { status: "published" });
  const synthetic = makeVersion("synth-fixture-v1", {
    status: "published",
    is_synthetic: true,
  });

  it("selects the configured canonical release on initial authorized load", () => {
    const res = resolveDatasetSelection({
      versions: [seed, canon],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1"),
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(res).toEqual({
      selectedVersion: "mobius-canonical-candidate-v1",
      error: null,
    });
  });

  it("ignores stale seed-v0.1 sessionStorage when canonical mode is enabled", () => {
    const res = resolveDatasetSelection({
      versions: [seed, canon],
      chosenVersion: null,
      storedVersion: "seed-v0.1",
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1"),
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(res).toEqual({
      selectedVersion: "mobius-canonical-candidate-v1",
      error: null,
    });
  });

  it("requires sign-in instead of falling back when canonical candidate is unauthorized", () => {
    const res = resolveDatasetSelection({
      versions: [seed],
      chosenVersion: null,
      storedVersion: "seed-v0.1",
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1"),
      canonicalError: null,
      internalAuthorized: false,
      isLiveSource: true,
    });
    expect(res.selectedVersion).toBeNull();
    expect(res.error).toContain("Sign in");
  });

  it("re-evaluates from unauthorized error to canonical selection after sign-in and clears on logout", () => {
    const beforeLogin = resolveDatasetSelection({
      versions: [seed],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1"),
      canonicalError: null,
      internalAuthorized: false,
      isLiveSource: true,
    });
    expect(beforeLogin.selectedVersion).toBeNull();

    const afterLogin = resolveDatasetSelection({
      versions: [seed, canon],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1"),
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(afterLogin).toEqual({
      selectedVersion: "mobius-canonical-candidate-v1",
      error: null,
    });

    const afterLogout = resolveDatasetSelection({
      versions: [seed],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1"),
      canonicalError: null,
      internalAuthorized: false,
      isLiveSource: true,
    });
    expect(afterLogout.selectedVersion).toBeNull();
    expect(afterLogout.error).toContain("Sign in");
  });

  it("fails explicitly when canonical mode is enabled with no active release", () => {
    const res = resolveDatasetSelection({
      versions: [seed, canon],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1", {
        active_release: null,
      }),
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(res.selectedVersion).toBeNull();
    expect(res.error).toContain("no canonical release is configured");
  });

  it("fails explicitly when category mappings are inconsistent", () => {
    const status = makeCanonicalStatus("mobius-canonical-candidate-v1");
    status.active_release!.categories.BUS = {
      segment_code: "BUS",
      segment_name: "Buses",
      dataset_version: "missing-bus-dataset",
      dataset_status: "draft",
    };
    const res = resolveDatasetSelection({
      versions: [seed, canon],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: status,
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(res.selectedVersion).toBeNull();
    expect(res.error).toContain("inconsistent category mapping");
  });

  it("surfaces canonical endpoint errors instead of falling back to seed-v0.1", () => {
    const res = resolveDatasetSelection({
      versions: [seed, canon],
      chosenVersion: null,
      storedVersion: "seed-v0.1",
      canonicalStatus: null,
      canonicalError: "503 Canonical release unavailable",
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(res).toEqual({
      selectedVersion: null,
      error: "503 Canonical release unavailable",
    });
  });

  it("preserves legacy behavior when canonical endpoint is absent or feature flag is disabled", () => {
    const legacy = resolveDatasetSelection({
      versions: [seed, historical],
      chosenVersion: null,
      storedVersion: "hist-2026-11",
      canonicalStatus: null,
      canonicalError: null,
      internalAuthorized: false,
      isLiveSource: true,
    });
    expect(legacy).toEqual({ selectedVersion: "hist-2026-11", error: null });

    const disabled = resolveDatasetSelection({
      versions: [seed, canon],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1", {
        canonical_release_enabled: false,
      }),
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(disabled).toEqual({ selectedVersion: "seed-v0.1", error: null });
  });

  it("allows explicit historical snapshot navigation and handles synthetic/illustrative modes", () => {
    const hist = resolveDatasetSelection({
      versions: [seed, canon, historical],
      chosenVersion: "hist-2026-11",
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-candidate-v1"),
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(hist).toEqual({ selectedVersion: "hist-2026-11", error: null });

    const synth = resolveDatasetSelection({
      versions: [synthetic],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: null,
      canonicalError: null,
      internalAuthorized: false,
      isLiveSource: false,
    });
    expect(synth).toEqual({ selectedVersion: "synth-fixture-v1", error: null });
  });

  it("switches cleanly when the configured canonical release changes", () => {
    const canonV2 = makeVersion("mobius-canonical-v2", { status: "published" });
    const res = resolveDatasetSelection({
      versions: [seed, canon, canonV2],
      chosenVersion: null,
      storedVersion: null,
      canonicalStatus: makeCanonicalStatus("mobius-canonical-v2"),
      canonicalError: null,
      internalAuthorized: true,
      isLiveSource: true,
    });
    expect(res).toEqual({
      selectedVersion: "mobius-canonical-v2",
      error: null,
    });
  });
});
