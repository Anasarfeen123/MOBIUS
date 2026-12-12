import type { CatalogObservation } from "../api/types";

/**
 * A reference flow sets a process's unit quantity: model structure, not a measured inventory value.
 * #103 APIs send `observation_kind`; older ones only `is_reference`.
 */
export const isReferenceFlow = (row: Pick<CatalogObservation, "observation_kind" | "is_reference">) =>
  row.observation_kind === "reference_flow" || (row.observation_kind === undefined && row.is_reference === true);
