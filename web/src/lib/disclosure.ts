import type { Comparison, RunResult, SourceRef, Tornado } from "../api/types";

/** Stored API run metadata distinguishes a synthetic calculation from the browser model. */
export function isSyntheticApiRun(run: RunResult): boolean {
  return run.mode === "live" && (run.illustrative || run.scenario_classification === "illustrative_synthetic");
}

export function restrictedAnalysis(item: RunResult | Comparison | Tornado): boolean {
  return item.disclosure_scope === "internal_educational" || item.research_scenario === true ||
    item.scenario_classification === "internal_research_scenario";
}

export function publicResult(run: RunResult): boolean {
  return run.disclosure_scope === "public" && !restrictedAnalysis(run) &&
    !run.inputs.some(({ source }) => source?.may_redistribute_values === false);
}

export function canExportResults(results: RunResult[], mode: string | null, internal: boolean): boolean {
  return !internal && results.length > 0 && results.every((run) =>
    publicResult(run) || (
      mode === "illustrative" && run.illustrative && run.engine === "illustrative-model" &&
      run.disclosure_scope == null && !run.research_scenario &&
      !run.inputs.some(({ source }) => source?.may_redistribute_values === false)
    ),
  );
}

export function publicSourceUrl(source: Pick<SourceRef, "url">): string | null {
  try {
    const url = new URL(source.url ?? "");
    if ((url.protocol === "https:" || url.protocol === "http:") && !url.username && !url.password) return url.href;
  } catch {
    // The source has no valid public web URL.
  }
  return null;
}
