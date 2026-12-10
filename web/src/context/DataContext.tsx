import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { DataMode, Health } from "../api/types";
import { MockSource } from "../data/mockSource";
import { CachedSource, DEMO_BASE, LiveSource, type DataSource } from "../data/source";

type Requested = DataMode | "auto";

/** Which database the app reads: the real one, or the labelled synthetic demo dataset. */
export type DatasetChoice = "real" | "demo";
const DATASET_KEY = "mobius.dataset";

interface DataState {
  source: DataSource | null;
  mode: DataMode | null;
  reason: string | null;
  /** False when LIVE reads the database but no calculation engine is installed (runs refused). */
  calculations: boolean;
  /** Strict production readiness and authorized internal research readiness stay separate. */
  productionCalculations: boolean;
  researchCalculations: boolean;
  syntheticCalculations: boolean;
  internalConfigured: boolean;
  internalAuthorized: boolean;
  /** What a real run still needs, from the API's health check; empty when runs can go ahead. */
  blockers: string[];
  researchBlockers: string[];
  /** True when authorized internal research execution is active (non-production). */
  internalResearchReady?: boolean;
  /** True when strict production execution is active. */
  productionReady?: boolean;
}

interface DataContextValue extends DataState {
  /** The dataset being shown. "demo" only while a demo API answers. */
  dataset: DatasetChoice;
  /** True when a synthetic-only demo API is deployed beside the real one. */
  demoAvailable: boolean;
  setDataset(choice: DatasetChoice): void;
  refreshReadiness(): Promise<boolean>;
}

const Ctx = createContext<DataContextValue>({
  source: null,
  mode: null,
  reason: null,
  calculations: false,
  productionCalculations: false,
  researchCalculations: false,
  syntheticCalculations: false,
  internalConfigured: false,
  internalAuthorized: false,
  blockers: [],
  researchBlockers: [],
  dataset: "real",
  demoAvailable: false,
  setDataset: () => undefined,
  refreshReadiness: async () => false,
});

function readDataset(): DatasetChoice {
  try {
    return window.localStorage.getItem(DATASET_KEY) === "demo" ? "demo" : "real";
  } catch {
    return "real";
  }
}

function summarizeHealth(h: Health) {
  const blockers = h.production_blockers ?? [];
  const researchBlockers = h.internal_blockers ?? [];
  const productionCalculations =
    (h.production_executable ?? (h.status === "ok" && h.engine_reachable && h.method_approved === true)) &&
    blockers.length === 0;
  const researchCalculations = h.internal_calculation_executable === true && researchBlockers.length === 0;
  const syntheticCalculations = h.synthetic_executable === true;
  const calculations = syntheticCalculations || productionCalculations || researchCalculations;
  const internalConfigured = h.internal_calculation_configured === true;
  const internalAuthorized = h.internal_access_authorized === true;
  const reason = productionCalculations
    ? null
    : h.synthetic_executable === true
      ? null
      : researchCalculations
        ? "Internal research execution active (non-production, mixed-GWP draft)."
        : blockers.length
          ? `Real runs need: ${blockers.join("; ")}.`
          : "No calculation engine is installed yet: the database is live, runs are unavailable.";
  return {
    reason,
    calculations,
    productionCalculations,
    researchCalculations,
    syntheticCalculations,
    internalConfigured,
    internalAuthorized,
    blockers,
    researchBlockers,
    internalResearchReady: researchCalculations,
    productionReady: Boolean(h.production_executable),
  };
}

/**
 * A demo API counts only when it answers as one: healthy, and able to run synthetic data only. On a
 * deployment without it, /demo-api falls through to the site and is not JSON, so this says false.
 */
export async function probeDemo(base = DEMO_BASE): Promise<boolean> {
  try {
    const h = await new LiveSource(base).health();
    return h.status === "ok" && h.synthetic_executable === true && h.production_executable !== true;
  } catch {
    return false;
  }
}

export function requestedMode(): Requested {
  const env = (import.meta.env.VITE_DATA_MODE as string | undefined) ?? "auto";
  if (import.meta.env.DEV && typeof window !== "undefined") {
    const q = new URLSearchParams(window.location.search).get("data");
    if (q === "illustrative" || q === "live" || q === "cached") return q;
  }
  if (env === "mock" || env === "illustrative") return "illustrative";
  if (env === "live" || env === "cached") return env;
  return "auto";
}

/**
 * LIVE whenever the API reaches its database, otherwise CACHED. The database is the catalogue, so
 * it is read even before a calculation engine is installed; runs are then refused by the API and
 * the app says so (`calculations: false`). ILLUSTRATIVE only when asked for explicitly.
 */
export async function resolveSource(req: Requested, base?: string): Promise<DataState> {
  const emptyFlags = {
    productionCalculations: false,
    researchCalculations: false,
    syntheticCalculations: false,
    internalConfigured: false,
    internalAuthorized: false,
    blockers: [] as string[],
    researchBlockers: [] as string[],
  };
  if (req === "illustrative") return { source: new MockSource(), mode: "illustrative", reason: "Requested", calculations: true, ...emptyFlags };
  if (req === "cached") return { source: new CachedSource(), mode: "cached", reason: "Requested", calculations: false, ...emptyFlags };
  const live = new LiveSource(base);
  try {
    const h = await live.health();
    if (h.status === "ok" || h.database || req === "live") {
      return { source: live, mode: "live", ...summarizeHealth(h) };
    }
    return { source: new CachedSource(), mode: "cached", reason: "The API cannot reach its database; replaying cached runs.", calculations: false, ...emptyFlags };
  } catch {
    if (req === "live") return { source: live, mode: "live", reason: "API unreachable", calculations: false, ...emptyFlags };
    return { source: new CachedSource(), mode: "cached", reason: "API unreachable; replaying cached runs.", calculations: false, ...emptyFlags };
  }
}

export function DataProvider({ children, source }: { children: ReactNode; source?: DataSource }) {
  const [state, setState] = useState<DataState>(
    source
      ? {
          source,
          mode: source.mode,
          reason: null,
          calculations: source.mode !== "cached",
          productionCalculations: false,
          researchCalculations: false,
          syntheticCalculations: false,
          internalConfigured: false,
          internalAuthorized: false,
          blockers: [],
          researchBlockers: [],
        }
      : {
          source: null,
          mode: null,
          reason: null,
          calculations: false,
          productionCalculations: false,
          researchCalculations: false,
          syntheticCalculations: false,
          internalConfigured: false,
          internalAuthorized: false,
          blockers: [],
          researchBlockers: [],
        },
  );
  // The switch is offered only for an automatic or LIVE source; an injected source (tests) has none.
  const switchable = !source && (requestedMode() === "auto" || requestedMode() === "live");
  const [choice, setChoice] = useState<DatasetChoice>(() => (switchable ? readDataset() : "real"));
  const [demoAvailable, setDemoAvailable] = useState(false);
  const [probed, setProbed] = useState(!switchable);

  useEffect(() => {
    if (!switchable) return;
    let alive = true;
    void probeDemo().then((ok) => {
      if (!alive) return;
      setDemoAvailable(ok);
      setProbed(true);
    });
    return () => {
      alive = false;
    };
  }, [switchable]);

  // Demo only while a demo API answers; otherwise the real dataset, whatever was stored.
  const dataset: DatasetChoice = choice === "demo" && demoAvailable ? "demo" : "real";

  useEffect(() => {
    if (source || !probed) return;
    let alive = true;
    setState({
      source: null,
      mode: null,
      reason: null,
      calculations: false,
      productionCalculations: false,
      researchCalculations: false,
      syntheticCalculations: false,
      internalConfigured: false,
      internalAuthorized: false,
      blockers: [],
      researchBlockers: [],
    });
    void resolveSource(requestedMode(), dataset === "demo" ? DEMO_BASE : undefined).then((s) => alive && setState(s));
    return () => {
      alive = false;
    };
  }, [source, probed, dataset]);

  const refreshReadiness = useCallback(async () => {
    if (!state.source || state.source.mode !== "live") return false;
    try {
      const h = await state.source.health();
      const summary = summarizeHealth(h);
      setState((current) => current.source === state.source ? { ...current, ...summary } : current);
      return summary.internalAuthorized;
    } catch {
      setState((current) => current.source === state.source ? {
        ...current,
        calculations: current.productionCalculations || current.syntheticCalculations,
        researchCalculations: false,
        internalAuthorized: false,
        internalResearchReady: false,
      } : current);
      return false;
    }
  }, [state.source]);

  const value = useMemo<DataContextValue>(
    () => ({
      ...state,
      dataset,
      demoAvailable,
      refreshReadiness,
      setDataset: (next: DatasetChoice) => {
        setChoice(next);
        try {
          window.localStorage.setItem(DATASET_KEY, next);
        } catch {
          // Private mode: the choice lasts for this visit only.
        }
      },
    }),
    [state, dataset, demoAvailable, refreshReadiness],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useData(): DataContextValue {
  return useContext(Ctx);
}

export function useSource(): DataSource {
  const { source } = useContext(Ctx);
  if (!source) throw new Error("Data source not ready");
  return source;
}
