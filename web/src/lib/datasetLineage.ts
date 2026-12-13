import type { DatasetVersion } from "../api/types";

/**
 * The Nexon pair the team presents: petrol and Nexon.ev with a full set of stored research runs.
 * Earlier Nexon drafts led up to it; later drafts are built on it but have few or no succeeded runs.
 * Labels only: every version stays listed and selectable.
 */
export const DEMO_DATASET_VERSION = "nexon-research-scenario-20261210-closure-v3";

const NEXON_FAMILY = /^nexon-(research-scenario|pair-candidate)-/;

export type LineageRole = "demo" | "superseded" | "later";

/** Short label for each role, shown beside the version name. */
export const LINEAGE_LABEL: Record<LineageRole, string> = {
  demo: "Demo pair",
  superseded: "Superseded by closure-v3",
  later: "Later draft · not the demo pair",
};

/**
 * Where each Nexon version sits relative to the demo pair. Uses the recorded parent lineage when the
 * session can see it, and creation time otherwise. Versions outside the Nexon family get no role.
 */
export function datasetLineage(versions: DatasetVersion[]): Map<string, LineageRole> {
  const out = new Map<string, LineageRole>();
  const demo = versions.find((v) => v.label === DEMO_DATASET_VERSION && !v.is_synthetic);
  if (!demo) return out;
  const byLabel = new Map(versions.map((v) => [v.label, v]));
  const ancestorsOf = (label: string) => {
    const seen = new Set<string>();
    for (let p = byLabel.get(label)?.parent_label; p && !seen.has(p); p = byLabel.get(p)?.parent_label) seen.add(p);
    return seen;
  };
  const demoAncestors = ancestorsOf(demo.label);
  out.set(demo.label, "demo");
  for (const v of versions) {
    if (v.label === demo.label || v.is_synthetic || !NEXON_FAMILY.test(v.label)) continue;
    if (demoAncestors.has(v.label)) out.set(v.label, "superseded");
    else if (ancestorsOf(v.label).has(demo.label)) out.set(v.label, "later");
    else out.set(v.label, v.created_at < demo.created_at ? "superseded" : "later");
  }
  return out;
}

/** The demo pair first, superseded versions last; otherwise the order given. */
export function orderByLineage(versions: DatasetVersion[], roles = datasetLineage(versions)): DatasetVersion[] {
  const rank = (v: DatasetVersion) => (roles.get(v.label) === "demo" ? 0 : roles.get(v.label) === "superseded" ? 2 : 1);
  return versions.map((v, i) => ({ v, i })).sort((a, b) => rank(a.v) - rank(b.v) || a.i - b.i).map(({ v }) => v);
}
