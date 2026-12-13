import type { Comparison, RunResult } from "../../api/types";

type Purpose = "comparison" | "breakeven";

/**
 * Whether a RESEARCH_PROXY inventory (foreign, generic or unpublished inputs) may be ranked when the
 * API rates it comparison- or breakeven-suitable. Held at false until Track 2 (Adnan) approves the
 * semantics; until then such pairs show totals and stages but no definitive ranking or crossover.
 */
export const RESEARCH_PROXY_RANKING_APPROVED = false;

type Item = RunResult | Comparison;
const isResearchProxy = (item: Item) => item.inventory_completeness?.status === "RESEARCH_PROXY";

/** True when a research-proxy inventory is what holds back the ranking (so the UI can say why). */
export function researchProxyHold(results: RunResult[], comparison: Comparison | null,
  approved = RESEARCH_PROXY_RANKING_APPROVED): boolean {
  return !approved && [...results, ...(comparison ? [comparison] : [])].some(isResearchProxy);
}

export function scientificRestriction(results: RunResult[], comparison: Comparison | null, purpose: Purpose,
  approved = RESEARCH_PROXY_RANKING_APPROVED): boolean {
  return [...results, ...(comparison ? [comparison] : [])].some((item) =>
    item.research_scenario ||
    item.scenario_classification === "internal_research_scenario" ||
    item.scientific_suitability?.[`${purpose}_suitable`] === false ||
    ["INCOMPATIBLE", "BLOCKED"].includes(item.scientific_suitability?.status ?? "") ||
    item.inventory_completeness?.[`${purpose}_suitable`] === false ||
    ["PARTIAL", "BLOCKED"].includes(item.inventory_completeness?.status ?? "") ||
    // RESEARCH_PROXY: held until approved; once approved, follow the API's own verdict for it.
    (isResearchProxy(item) && (!approved || item.inventory_completeness?.[`${purpose}_suitable`] !== true)) ||
    item.limitation_codes?.some((code) => /MIXED|UNHARMON|MODEL_CUTOFFS/.test(code)) ||
    ("engine" in item && item.engine === "hybrid" && !item.hybrid_detail) ||
    ("hybrid_detail" in item && (
      (item.hybrid_detail?.missing_stages?.length ?? 0) > 0 ||
      (item.hybrid_detail?.unharmonized_exchanges?.length ?? 0) > 0
    )),
  ) || (purpose === "breakeven" && (
    comparison?.breakeven_definitive === false ||
    comparison?.breakeven_available === false ||
    comparison?.breakeven?.outcome === "unavailable"
  ));
}
