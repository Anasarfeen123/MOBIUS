import type { QualityFields } from "../api/types";

/** The eight user-facing labels (docs/data-quality.md). Several can apply at once. */
export type QualityLabel =
  | "VERIFIED"
  | "PEER_REVIEWED"
  | "INDUSTRY"
  | "DERIVED"
  | "ADAPTED"
  | "PROXY"
  | "ESTIMATED"
  | "PLACEHOLDER";

export const LABEL_MEANING: Record<QualityLabel, string> = {
  VERIFIED: "Read from the primary source by a curator (team decision, 4 Dec 2026)",
  PEER_REVIEWED: "Paper with stated unit and boundary",
  INDUSTRY: "Industry or analyst report; range kept",
  DERIVED: "Computed from sourced inputs; formula stored",
  ADAPTED: "Foreign or generic origin, with a documented adjustment",
  PROXY: "Foreign or generic origin, with no transformation",
  ESTIMATED: "Team estimate from a stated method",
  PLACEHOLDER: "Never allowed in a published version",
};

/** Derive labels from the six stored fields. Never stored, always computed. */
export function labelsFor(q: QualityFields): QualityLabel[] {
  const out: QualityLabel[] = [];
  if (q.publication_status === "placeholder") out.push("PLACEHOLDER");
  if (q.verification === "verified") out.push("VERIFIED");
  if (q.source_type === "peer_reviewed") out.push("PEER_REVIEWED");
  if (q.source_type === "industry") out.push("INDUSTRY");
  if (q.transformation === "derived") out.push("DERIVED");
  if (q.origin === "foreign_or_generic" && q.transformation === "adapted") out.push("ADAPTED");
  if (q.origin === "foreign_or_generic" && q.transformation === "none") out.push("PROXY");
  if (q.estimation_basis === "estimated") out.push("ESTIMATED");
  return out;
}

export const FIELD_LABEL: Record<keyof QualityFields, string> = {
  source_type: "Source type",
  verification: "Verification",
  origin: "Origin",
  transformation: "Transformation",
  estimation_basis: "Estimation basis",
  publication_status: "Publication status",
};

export const VALUE_LABEL: Record<string, string> = {
  government: "Government",
  peer_reviewed: "Peer-reviewed",
  industry: "Industry",
  manufacturer: "Manufacturer",
  team: "Team",
  verified: "Verified",
  unverified: "Unverified",
  india: "India",
  foreign_or_generic: "Foreign / generic",
  none: "None",
  derived: "Derived",
  adapted: "Adapted",
  measured: "Measured",
  declared: "Declared",
  estimated: "Estimated",
  draft: "Draft",
  reviewed: "Reviewed",
  published: "Published",
  placeholder: "Placeholder",
};
