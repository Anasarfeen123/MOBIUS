import type { Comparison, RunResult } from "../../api/types";

type Purpose = "comparison" | "breakeven";

export function scientificRestriction(results: RunResult[], comparison: Comparison | null, purpose: Purpose): boolean {
  return [...results, ...(comparison ? [comparison] : [])].some((item) =>
    item.research_scenario ||
    item.scenario_classification === "internal_research_scenario" ||
    item.scientific_suitability?.[`${purpose}_suitable`] === false ||
    ["INCOMPATIBLE", "BLOCKED"].includes(item.scientific_suitability?.status ?? "") ||
    item.inventory_completeness?.[`${purpose}_suitable`] === false ||
    ["PARTIAL", "BLOCKED"].includes(item.inventory_completeness?.status ?? "") ||
    // RESEARCH_PROXY marks foreign or generic proxies. The API still rates such an inventory for
    // comparison and breakeven, so only treat it as restricting when it gives no verdict of its own.
    (item.inventory_completeness?.status === "RESEARCH_PROXY" && item.inventory_completeness[`${purpose}_suitable`] !== true) ||
    item.limitation_codes?.some((code) => /MIXED|UNHARMON|MODEL_CUTOFFS/.test(code)) ||
    ("engine" in item && item.engine === "hybrid" && !item.hybrid_detail) ||
    ("hybrid_detail" in item && (
      (item.hybrid_detail?.missing_stages?.length ?? 0) > 0 ||
      (item.hybrid_detail?.unharmonized_exchanges?.length ?? 0) > 0
    )),
  ) || (purpose === "breakeven" && comparison?.breakeven_definitive === false);
}
