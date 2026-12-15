import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { Scenario } from "../api/types";
import type { ExampleAssessment } from "../data/examples";
import { canonicalJson } from "../lib/hash";

export const DEFAULT_SCENARIO: Scenario = {
  dataset_version: "seed-v0.1 (draft)",
  lifetime_km: 150_000,
  years: 15, // Track 1 record lifetime_km: 150,000 km over 15 years (TERI 2026)
  grid_scenario: "constant",
  blend: "E20",
  full_chain: false,
  occupancy: 1,
  battery_replacement: 0,
  cell_country: "IN",
  overrides: {},
  user_assumptions: [],
};

export interface AssessmentState {
  segment: string | null;
  subcategory: string | null;
  variantIds: string[];
  scenario: Scenario;
  runIds: string[];
  /** Canonical scenario the current runs were made with (for the "stale" state). */
  ranWith: string | null;
  /**
   * The state or union territory the vehicles are driven in, by name. Kept beside the scenario,
   * not in it: no state-level input is sourced yet, so it changes no run and is not sent to the API.
   */
  region: string | null;
  /** Notice of model-specific adjustments discarded when the selection changes. */
  clearedOverrides?: string[];
  clearedOnDatasetSwitch?: { from: string; to: string; codes: string[] };
}

const INITIAL: AssessmentState = {
  segment: null,
  subcategory: null,
  variantIds: [],
  scenario: DEFAULT_SCENARIO,
  runIds: [],
  ranWith: null,
  region: null,
};

export const ASSESSMENT_STORAGE_KEY = "mobius.assessment.v2"; // v2: 15-year default life

export function runContext(scenario: Scenario, variantIds: string[]) {
  return canonicalJson({ scenario, variantIds });
}

const sameSelection = (a: string[], b: string[]) => a.length === b.length && a.every((id, i) => id === b[i]);

/** Drop only the cockpit association, never the persisted calculation or historical report. */
function withoutRuns(state: AssessmentState): AssessmentState {
  return { ...state, runIds: [], ranWith: null };
}

function withVariants(state: AssessmentState, variantIds: string[]): AssessmentState {
  if (sameSelection(state.variantIds, variantIds)) return state;
  const cleared = Object.keys(state.scenario.overrides);
  return withoutRuns({
    ...state,
    variantIds,
    // Effective source ranges belong to the selected model, even within a dataset.
    // Keep general scenario choices but never carry model-specific numerical edits.
    scenario: { ...state.scenario, overrides: {}, user_assumptions: [] },
    clearedOverrides: [...new Set([...(state.clearedOverrides ?? []), ...cleared])],
  });
}

/** A browser saved by an older build may already contain an unrelated pair of run IDs. */
function reconcileSavedRuns(state: AssessmentState): AssessmentState {
  if (!state.runIds.length) return state.ranWith === null ? state : withoutRuns(state);
  try {
    const origin = JSON.parse(state.ranWith ?? "null") as { variantIds?: string[]; scenario?: Scenario } | null;
    if (origin && Array.isArray(origin.variantIds) &&
        sameSelection(origin.variantIds, state.variantIds) &&
        origin.scenario?.dataset_version === state.scenario.dataset_version) return state;
  } catch {
    // Missing or malformed provenance is not proof that the results belong to this selection.
  }
  return withoutRuns(state);
}

function load(key: string): AssessmentState {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return INITIAL;
    const parsed = JSON.parse(raw) as Partial<AssessmentState>;
    return reconcileSavedRuns({ ...INITIAL, ...parsed, scenario: { ...DEFAULT_SCENARIO, ...(parsed.scenario ?? {}) } });
  } catch {
    return INITIAL;
  }
}

interface Api {
  state: AssessmentState;
  setSegment(code: string): void;
  setSubcategory(code: string): void;
  toggleVariant(id: string): void;
  setVariants(ids: string[]): void;
  updateScenario(patch: Partial<Scenario>): void;
  setOverride(code: string, value: number | null): void;
  setAssumption(code: string, value: number | null): void;
  /** Attach completed runs only to the exact request context that created them. */
  setRuns(ids: string[], requestedContext: string): void;
  setRegion(name: string | null): void;
  dismissClearedOverrides(): void;
  dismissClearedOnDatasetSwitch(): void;
  /** Keep only these vehicles and drop every run: for a saved selection the loaded data doesn't have. */
  keepVariants(ids: string[]): void;
  loadExample(e: ExampleAssessment): void;
  reset(): void;
  stale: boolean;
}

const Ctx = createContext<Api | null>(null);

/**
 * `scope` keeps one saved comparison per dataset: vehicle and run IDs belong to the API that made them,
 * so the demo dataset's comparison is stored apart from the real one's.
 */
export function AssessmentProvider({ children, initial, scope, persist = true, defaultBlend = DEFAULT_SCENARIO.blend }: { children: ReactNode; initial?: Partial<AssessmentState>; scope?: string; persist?: boolean; defaultBlend?: Scenario["blend"] }) {
  const key = scope ? `${ASSESSMENT_STORAGE_KEY}:${scope}` : ASSESSMENT_STORAGE_KEY;
  const defaultState = useMemo(() => ({ ...INITIAL, scenario: { ...DEFAULT_SCENARIO, blend: defaultBlend } }), [defaultBlend]);
  const [state, setState] = useState<AssessmentState>(() => ({ ...(persist ? load(key) : defaultState), ...initial }));

  useEffect(() => {
    if (!persist) return;
    try {
      window.localStorage.setItem(key, JSON.stringify(state));
    } catch {
      /* storage unavailable: state still works for this tab */
    }
  }, [key, state, persist]);

  const setSegment = useCallback(
    (code: string) =>
      setState((s) => (s.segment === code ? s : { ...withVariants(s, []), segment: code, subcategory: null })),
    [],
  );
  const setSubcategory = useCallback(
    (code: string) => setState((s) => (s.subcategory === code ? s : { ...withVariants(s, []), subcategory: code })),
    [],
  );
  const toggleVariant = useCallback(
    (id: string) =>
      setState((s) => {
        const has = s.variantIds.includes(id);
        const next = has ? s.variantIds.filter((v) => v !== id) : [...s.variantIds, id].slice(-2);
        return withVariants(s, next);
      }),
    [],
  );
  const setVariants = useCallback((ids: string[]) => setState((s) => withVariants(s, ids.slice(0, 2))), []);
  const updateScenario = useCallback(
    (patch: Partial<Scenario>) => setState((s) => {
      const next = { ...s, scenario: { ...s.scenario, ...patch } };
      if (next.scenario.dataset_version === s.scenario.dataset_version) return next;
      const switching = s.scenario.dataset_version !== DEFAULT_SCENARIO.dataset_version;
      const codes = switching ? Object.keys(s.scenario.overrides) : [];
      const overrides = switching ? {} : { ...next.scenario.overrides };
      delete overrides.cast_al_recycled_share;
      return withoutRuns({ ...next,
        clearedOnDatasetSwitch: codes.length ? { from: s.scenario.dataset_version, to: next.scenario.dataset_version, codes } : undefined,
        scenario: { ...next.scenario, overrides, blend: defaultBlend, full_chain: false, fuel_boundary_mode: undefined,
          ar6_edition: undefined, validation_mode: undefined, hydrogen_pathway: undefined,
          ...(switching ? { user_assumptions: [], grid_scenario: DEFAULT_SCENARIO.grid_scenario } : {}) },
      });
    }),
    [defaultBlend],
  );
  const setOverride = useCallback(
    (code: string, value: number | null) =>
      setState((s) => {
        const overrides = { ...s.scenario.overrides };
        // NaN would serialise to null and fail the API's validation; treat it as "no override".
        if (value === null || !Number.isFinite(value)) delete overrides[code];
        else overrides[code] = value;
        return { ...s, scenario: { ...s.scenario, overrides, user_assumptions: s.scenario.user_assumptions.filter((c) => c !== code) } };
      }),
    [],
  );
  const setAssumption = useCallback(
    (code: string, value: number | null) =>
      setState((s) => {
        const overrides = { ...s.scenario.overrides };
        let ua = s.scenario.user_assumptions.filter((c) => c !== code);
        if (value === null || Number.isNaN(value)) delete overrides[code];
        else {
          overrides[code] = value;
          ua = [...ua, code];
        }
        return { ...s, scenario: { ...s.scenario, overrides, user_assumptions: ua.sort() } };
      }),
    [],
  );
  const setRuns = useCallback(
    (ids: string[], requestedContext: string) => setState((s) =>
      requestedContext === runContext(s.scenario, s.variantIds)
        ? { ...s, runIds: ids, ranWith: requestedContext }
        : s),
    [],
  );
  const setRegion = useCallback((name: string | null) => setState((s) => (s.region === name ? s : { ...s, region: name })), []);
  const reset = useCallback(() => setState(defaultState), [defaultState]);
  const keepVariants = useCallback((ids: string[]) => setState((s) => withoutRuns(withVariants(s, ids))), []);
  const dismissClearedOverrides = useCallback(() => setState((s) => ({ ...s, clearedOverrides: [] })), []);
  const dismissClearedOnDatasetSwitch = useCallback(() => setState((s) => ({ ...s, clearedOnDatasetSwitch: undefined })), []);
  const loadExample = useCallback(
    (e: ExampleAssessment) =>
      setState({
        ...INITIAL,
        segment: e.segment,
        subcategory: e.subcategory,
        variantIds: e.variantIds,
        scenario: { ...DEFAULT_SCENARIO, ...e.scenario },
      }),
    [],
  );

  const stale = state.ranWith !== null && state.ranWith !== runContext(state.scenario, state.variantIds);

  const api = useMemo<Api>(
    () => ({
      state,
      setSegment,
      setSubcategory,
      toggleVariant,
      setVariants,
      updateScenario,
      setOverride,
      setAssumption,
      setRuns,
      setRegion,
      keepVariants,
      dismissClearedOverrides,
      dismissClearedOnDatasetSwitch,
      loadExample,
      reset,
      stale,
    }),
    [state, setSegment, setSubcategory, toggleVariant, setVariants, updateScenario, setOverride, setAssumption, setRuns, setRegion, keepVariants, dismissClearedOverrides, dismissClearedOnDatasetSwitch, loadExample, reset, stale],
  );
  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}

export function useAssessment(): Api {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAssessment outside AssessmentProvider");
  return v;
}
