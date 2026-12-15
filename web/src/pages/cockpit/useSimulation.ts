import { useEffect, useState } from "react";
import type { Variant } from "../../api/types";
import { DEFAULT_SCENARIO, runContext, useAssessment } from "../../context/AssessmentContext";
import { useCatalog } from "../../context/CatalogContext";
import { useData, useSource } from "../../context/DataContext";
import type { ApiError } from "../../data/source";
import { namesById } from "../../lib/names";
import { useAsync } from "../../lib/useAsync";
import { rerunAll, runAll, scopedParameterControls, uniqueGaps, useCoverage, useModelRanges } from "./params";

export type TabId = "vehicles" | "scenario" | "data" | "parameters" | "results";
export type TabState = "done" | "attention" | "todo" | "locked";

export const TABS: { id: TabId; n: number; label: string }[] = [
  { id: "vehicles", n: 1, label: "Vehicles" },
  { id: "scenario", n: 2, label: "Scenario" },
  { id: "data", n: 3, label: "Missing data" },
  { id: "parameters", n: 4, label: "Parameters" },
  { id: "results", n: 5, label: "Results" },
];

/** Everything the simulation tabs share: selection, coverage, run gate, run action and status. */
export function useSimulation() {
  const source = useSource();
  const {
    mode, calculations, reason, blockers, researchBlockers,
    productionCalculations, researchCalculations, syntheticCalculations, internalConfigured, internalAuthorized,
  } = useData();
  const catalog = useCatalog();
  const a = useAssessment();
  const { state, setRuns, updateScenario, keepVariants, stale } = a;
  // A selection saved in this browser can come from other data: the built-in example (shown when the
  // API is unreachable) or a database that has since been reloaded. Only vehicles the loaded catalogue
  // has are ever sent: the API refuses IDs it doesn't know (VALIDATION_ERROR or NOT_FOUND).
  const known = catalog.data?.variants;
  const selectedIds = known ? state.variantIds.filter((id) => known.some((v) => v.id === id)) : [];
  const unknownSaved = Boolean(known) && selectedIds.length !== state.variantIds.length;
  useEffect(() => {
    if (unknownSaved) keepVariants(selectedIds);
  }, [unknownSaved, selectedIds.join(","), keepVariants]); // eslint-disable-line react-hooks/exhaustive-deps
  const coverage = useCoverage(selectedIds);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<(Error & { code?: string }) | null>(null);

  const s = state.scenario;
  const illustrativeScenario = mode === "illustrative" || syntheticCalculations;
  const defaultBlend = illustrativeScenario ? DEFAULT_SCENARIO.blend : "E0";
  const variants: Variant[] = (catalog.data?.variants ?? []).filter((v) => state.variantIds.includes(v.id));
  const selectedVersion =
    variants.length > 0 && variants.every((v) => v.dataset_version === variants[0].dataset_version)
      ? variants[0].dataset_version
      : null;
  // LIVE follows the database: the chosen vehicles' version, else the version the database serves.
  const liveVersion = selectedVersion ?? catalog.data?.datasetVersion ?? null;
  // Ask for the version in use; with none readable in LIVE, an unversioned request can only be refused.
  // The catalog has already loaded this version's parameters; reuse them rather than request them again.
  const catalogParameters = catalog.data && liveVersion && catalog.data.datasetVersion === liveVersion
    && !catalog.data.missing.includes("parameters") ? catalog.data.parameters : null;
  const selectedParameters = useAsync(
    async () => mode === "live" && !liveVersion ? [] : catalogParameters ?? source.parameters(liveVersion ?? undefined),
    [source, mode, liveVersion, catalogParameters],
  );
  // Values chosen against one dataset version's evidence do not carry to another: the API refuses
  // overrides for parameters the new version lacks, and would silently apply the rest.
  const [clearedOnSwitch, setClearedOnSwitch] = useState<{ from: string; to: string; codes: string[] } | null>(null);
  useEffect(() => {
    if (mode === "live" && liveVersion && state.scenario.dataset_version !== liveVersion) {
      const from = state.scenario.dataset_version;
      // The built-in default label is not a version the user chose values against.
      const switching = from !== DEFAULT_SCENARIO.dataset_version;
      const overrides = switching ? {} : { ...state.scenario.overrides };
      delete overrides.cast_al_recycled_share;
      const codes = switching ? Object.keys(state.scenario.overrides) : [];
      setClearedOnSwitch(codes.length ? { from, to: liveVersion, codes } : null);
      updateScenario({ dataset_version: liveVersion, overrides, blend: defaultBlend,
        full_chain: false, fuel_boundary_mode: undefined, ar6_edition: undefined,
        validation_mode: undefined, hydrogen_pathway: undefined,
        ...(switching ? { user_assumptions: [], grid_scenario: DEFAULT_SCENARIO.grid_scenario } : {}) });
    }
  }, [mode, liveVersion, state.scenario.dataset_version, state.scenario.overrides, updateScenario, defaultBlend]);
  const names = namesById(variants);
  const pts = new Set(variants.map((v) => v.powertrain_code));
  const hasFcev = pts.has("FCEV");
  const hasNonPassengerFcev = variants.some((v) => v.powertrain_code === "FCEV" && !v.subcategory_code.startsWith("CAR_"));
  useEffect(() => {
    if (known && s.hydrogen_pathway && (!hasFcev || (s.hydrogen_pathway === "blue" && hasNonPassengerFcev))) {
      updateScenario({ hydrogen_pathway: undefined });
    }
  }, [known, hasFcev, hasNonPassengerFcev, s.hydrogen_pathway, updateScenario]);
  const gaps = uniqueGaps(coverage.data).map((x) => ({ ...x, variant: x.scope === "scenario" ? (variants.length === 1 ? names[x.variantId] ?? "Selected vehicle" : "Both vehicles") : (names[x.variantId] ?? "") }));
  const catalogueParams = (mode === "live" ? selectedParameters.data ?? [] : catalog.data?.parameters ?? []).filter(
    (p) => p.applies_to.length === 0 || p.applies_to.some((c) => pts.has(c)),
  );
  const scopedControls = mode === "live" && !syntheticCalculations && selectedIds.length > 0;
  const modelRanges = useModelRanges(selectedIds, scopedControls);
  const scopedReady = scopedControls && Boolean(modelRanges.data?.length === selectedIds.length &&
    modelRanges.data.every((c) => Array.isArray(c.effective_override_ranges) && Array.isArray(c.applicable_override_codes)));
  const params = scopedControls
    ? scopedParameterControls(catalogueParams, scopedReady ? modelRanges.data! : [])
    : catalogueParams;
  // LIVE reads the chosen vehicles' parameters separately; until the first answer the list is empty.
  const paramsLoading = mode === "live" && !selectedParameters.data && !selectedParameters.error;
  const fus = new Set(variants.map((v) => v.functional_unit));

  const switchChanges =
    Number(s.grid_scenario !== DEFAULT_SCENARIO.grid_scenario) +
    Number(s.blend !== defaultBlend) +
    Number(s.full_chain !== DEFAULT_SCENARIO.full_chain) +
    Number(s.battery_replacement !== DEFAULT_SCENARIO.battery_replacement) +
    Number(s.occupancy !== DEFAULT_SCENARIO.occupancy) +
    Number(Boolean(s.validation_mode)) + Number(Boolean(s.hydrogen_pathway));
  const paramChanges =
    Object.keys(s.overrides).filter((k) => !s.user_assumptions.includes(k)).length +
    Number(s.lifetime_km !== DEFAULT_SCENARIO.lifetime_km);
  // Gaps the user filled with an assumption are resolved; everything still open blocks.
  const resolvedAssumptions = s.user_assumptions.length;

  const dataset = catalog.versions.find((version) => version.label === liveVersion);
  const researchScenario = Boolean(researchCalculations && dataset?.status === "draft" && dataset.research_eligible && !dataset.research_reference_only);
  const runBlockers: string[] = [];
  if (mode === "cached") {
    runBlockers.push("Cached mode replays saved results. Start the API and reopen the simulation in Live mode.");
  }
  if (mode === "live") {
    if (catalog.data?.catalogueError) runBlockers.push(catalog.data.catalogueError);
    if (dataset?.research_reference_only) {
      runBlockers.push("This dataset is for reference. Choose a calculation-ready version in Vehicles.");
    } else if (dataset?.status === "retired") {
      runBlockers.push("This dataset is retired. Choose an active version in Vehicles.");
    } else if (!syntheticCalculations && (dataset?.status === "draft" || (internalConfigured && !dataset && !productionCalculations))) {
      if (!internalConfigured) {
        runBlockers.push("Choose an eligible published dataset to calculate in this deployment.");
      } else if (!internalAuthorized) {
        runBlockers.push("Sign in from the sidebar to use research data.");
      } else if (dataset?.pinned_count === 0) {
        runBlockers.push("This draft has no pinned product systems. Choose a calculation-ready version in Vehicles.");
      } else if (researchCalculations && dataset?.research_eligible === false) {
        runBlockers.push("This draft does not meet research calculation requirements. Choose a calculation-ready version in Vehicles.");
      }
      if (internalAuthorized && !researchCalculations) {
        runBlockers.push(...(researchBlockers.length
          ? researchBlockers
          : ["Check the API’s /health response for research readiness."]));
      }
    } else if (dataset?.status === "published" && !syntheticCalculations && dataset.pinned_count === 0) {
      runBlockers.push("This published dataset has no pinned product systems. Choose a calculation-ready version in Vehicles.");
    } else if (!calculations || (dataset?.status === "published" && !syntheticCalculations && !productionCalculations)) {
      runBlockers.push(...(blockers.length ? blockers : [reason ?? "Check the API’s /health response for calculation readiness."]));
    } else if (dataset?.status === "published" && !syntheticCalculations && dataset.production_eligible === false) {
      runBlockers.push("This dataset does not meet production calculation requirements. Choose an eligible version in Vehicles.");
    }
    if (!dataset && catalog.data && !catalog.versionsError && !variants.length && !calculations) {
      runBlockers.push("No calculation-ready vehicle dataset is available. Contact the dataset maintainer.");
    }
  }
  if (fus.size > 1) runBlockers.push("Choose vehicles with the same functional unit (V13).");
  if (variants.length) {
    if (coverage.error) runBlockers.push(`Coverage could not be checked. ${coverage.error.message}`);
    else if (!coverage.loading && gaps.length) {
      const invalid = gaps.some(({ g }) => g.code === "INVALID_OVERRIDE" || /Override parameter is not consumed|Override outside source range|Unknown parameter overrides/i.test(g.reason));
      runBlockers.push(invalid
        ? "Resolve rejected parameter overrides in Missing data before running."
        : `${gaps.length} input${gaps.length === 1 ? "" : "s"} in Missing data still need a source or permitted assumption.`);
    } else if (!coverage.loading && coverage.data?.some((item) => !item.complete)) {
      runBlockers.push("The API reports incomplete coverage for this scenario.");
    }
  }
  const blockReason = runBlockers[0] ?? (!variants.length
    ? "Choose a vehicle in Vehicles."
    : coverage.loading || !coverage.data
      ? "Checking coverage."
      : null);
  const canRun = blockReason === null && !running;
  const canRerun = mode === "live" && calculations && Boolean(source.rerun) && state.runIds.length > 0 && state.ranWith !== null && !stale && !running;
  const runLabel = !variants.length ? "Choose vehicles" : stale || state.runIds.length ? "Re-run" : "Run scenario";

  const run = async (): Promise<boolean> => {
    if (!canRun) return false;
    const requestedContext = runContext(state.scenario, selectedIds);
    setRunning(true);
    setError(null);
    try {
      const done = await runAll(source, selectedIds, state.scenario);
      setRuns(done.map((r) => r.id), requestedContext);
      return true;
    } catch (e) {
      setError(e as ApiError);
      return false;
    } finally {
      setRunning(false);
    }
  };

  const rerun = async (): Promise<boolean> => {
    if (!canRerun || state.ranWith === null) return false;
    const requestedContext = state.ranWith;
    setRunning(true);
    setError(null);
    try {
      const done = await rerunAll(source, state.runIds);
      setRuns(done.map((r) => r.id), requestedContext);
      return true;
    } catch (e) {
      setError(e as ApiError);
      return false;
    } finally {
      setRunning(false);
    }
  };

  const status = running
    ? { cls: "", c: "var(--accent-fill)", text: "Calculating…" }
    : !variants.length
      ? { cls: "", c: "var(--ink-3)", text: "No vehicles chosen" }
      : stale
      ? { cls: "stale", c: "var(--warn)", text: "Inputs changed · re-run" }
      : state.runIds.length
        ? { cls: "", c: "var(--good)", text: `${state.runIds.length} run${state.runIds.length === 1 ? "" : "s"} up to date` }
        : { cls: "", c: "var(--ink-3)", text: "Not run yet" };

  const tabState: Record<TabId, TabState> = {
    vehicles: variants.length ? "done" : "todo",
    scenario: !variants.length ? "locked" : "done",
    data: !variants.length ? "locked" : gaps.length ? "attention" : "done",
    parameters: !variants.length ? "locked" : "done",
    // A run of vehicles that are no longer chosen would only confuse, so Results waits for a selection.
    results: !variants.length || !state.runIds.length ? "locked" : stale ? "attention" : "done",
  };

  return {
    ...a,
    mode,
    catalog,
    datasetLabel: mode === "live" ? liveVersion : state.scenario.dataset_version,
    coverage,
    selectedIds,
    variants,
    names,
    pts,
    defaultBlend,
    illustrativeScenario,
    researchScenario,
    gaps,
    params,
    paramsLoading,
    scopedControls,
    scopedReady,
    switchChanges,
    paramChanges,
    clearedOnSwitch,
    dismissClearedOnSwitch: () => setClearedOnSwitch(null),
    resolvedAssumptions,
    blockReason,
    runBlockers: [...new Set(runBlockers)],
    canRun,
    canRerun,
    runLabel,
    run,
    rerun,
    running,
    error,
    status,
    tabState,
  };
}

export type Simulation = ReturnType<typeof useSimulation>;
