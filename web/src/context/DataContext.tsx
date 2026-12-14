import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { DataMode, Health } from "../api/types";
import { MockSource } from "../data/mockSource";
import { CachedSource, DEMO_BASE, LiveSource, RESEARCH_DENIED_EVENT, type DataSource } from "../data/source";

import { clearSensitivityCache } from "../pages/results/useRunBundle";
import { ASSESSMENT_STORAGE_KEY } from "./AssessmentContext";

const LOCK_KEY = "mobius.research-locked";

function researchLocked() {
  try {
    return localStorage.getItem(LOCK_KEY) === "1";
  } catch {
    return false;
  }
}

function setResearchLock(locked: boolean) {
  try {
    if (locked) localStorage.setItem(LOCK_KEY, "1");
    else localStorage.removeItem(LOCK_KEY);
    localStorage.removeItem(ASSESSMENT_STORAGE_KEY);
    sessionStorage.removeItem("mobius.catalog-version");
  } catch {
    // Storage can be disabled by the browser.
  }
}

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
  lockResearch(): Promise<void>;
  logoutError: string | null;
  /** Set when the API stopped accepting a research session this page still showed as signed in. */
  researchEnded: string | null;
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
  lockResearch: async () => undefined,
  logoutError: null,
  researchEnded: null,
});

function readDataset(): DatasetChoice {
  try {
    return window.localStorage.getItem(DATASET_KEY) === "demo" ? "demo" : "real";
  } catch {
    return "real";
  }
}

function summarizeHealth(h: Health) {
  // The API can repeat a reason (one per engine check); show each reason once.
  const blockers = [...new Set(h.production_blockers ?? [])];
  const researchBlockers = [...new Set(h.internal_blockers ?? [])];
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
        ? "Authorized research calculation is available."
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
    const h = await new LiveSource(base, true).health(4_000);
    return h.status === "ok" && h.synthetic_executable === true && h.production_executable !== true;
  } catch {
    return false;
  }
}

export function requestedMode(): Requested {
  const env = (import.meta.env.VITE_DATA_MODE as string | undefined) ?? "auto";
  if (import.meta.env.DEV && typeof window !== "undefined") {
    const q = new URLSearchParams(window.location.search).get("data");
    if (q === "illustrative" || q === "live" || q === "cached" || q === "auto") return q;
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
/** How long to keep asking a sleeping API before replaying the cache. A free-plan host wakes in under a minute. */
const WAKE_MS = import.meta.env.MODE === "test" ? 0 : 90_000;

/** /health, asked again every few seconds while the API is starting (unreachable or 5xx), up to `wakeMs`. */
async function healthWhileWaking(live: LiveSource, wakeMs: number) {
  const until = Date.now() + wakeMs;
  for (let wait = 2_000; ; wait = Math.min(wait * 1.5, 8_000)) {
    try {
      return await live.health(wakeMs ? Math.max(1, Math.min(12_000, until - Date.now())) : undefined);
    } catch (e) {
      const status = (e as { status?: number }).status;
      const starting = status === undefined || status === 0 || status >= 500;
      if (!starting || Date.now() + wait > until) throw e;
      await new Promise((r) => setTimeout(r, wait));
    }
  }
}

export async function resolveSource(req: Requested, base?: string, wakeMs = WAKE_MS): Promise<DataState> {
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
  const live = new LiveSource(base, Boolean(base) || researchLocked());
  try {
    const h = await healthWhileWaking(live, wakeMs);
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
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const [researchEnded, setResearchEnded] = useState<string | null>(null);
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
  const [requested] = useState(requestedMode);
  const switchable = !source && (requested === "auto" || requested === "live");
  const [choice, setChoice] = useState<DatasetChoice>(() => (switchable ? readDataset() : "real"));
  const [demoAvailable, setDemoAvailable] = useState(false);
  const [resolvedDataset, setResolvedDataset] = useState<DatasetChoice>("real");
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

  // The real catalogue can start while the optional demo API is being checked.
  const dataset: DatasetChoice = choice === "demo" && demoAvailable ? "demo" : "real";

  const checkingSelectedDemo = choice === "demo" && !probed;

  useEffect(() => {
    if (source || checkingSelectedDemo) return;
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
    void resolveSource(requested, dataset === "demo" ? DEMO_BASE : undefined).then((s) => {
      if (!alive) return;
      setState(s);
      setResolvedDataset(dataset);
    });
    return () => {
      alive = false;
    };
  }, [source, checkingSelectedDemo, dataset, requested]);

  const refreshReadiness = useCallback(async () => {
    if (!state.source || state.source.mode !== "live") return false;
    try {
      const active = state.source instanceof LiveSource && dataset === "real"
        ? state.source.withSessionCredentials()
        : state.source;
      const h = await active.health();
      const summary = summarizeHealth(h);
      setState((current) => current.source === state.source ? { ...current, ...summary, source: active } : current);
      if (summary.internalAuthorized) {
        setResearchLock(false);
        setLogoutError(null);
        setResearchEnded(null);
      }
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
  }, [state.source, dataset]);

  const clearResearch = useCallback(() => {
    clearSensitivityCache();
    setResearchLock(true);
    setState((current) => ({
      ...current,
      source: current.source instanceof LiveSource ? new LiveSource(current.source.base, true) : current.source,
      internalAuthorized: false,
      researchCalculations: false,
      internalResearchReady: false,
      calculations: current.productionCalculations || current.syntheticCalculations,
    }));
  }, []);

  const lockResearch = useCallback(async () => {
    clearResearch();
    try {
      const response = await state.source?.internalLogout?.();
      if (response?.authorized) throw new Error();
      setLogoutError(null);
    } catch {
      setLogoutError("Research is locked locally. The server did not confirm logout.");
    }
  }, [clearResearch, state.source]);

  useEffect(() => {
    const onRestore = () => {
      if (state.internalAuthorized && researchLocked()) clearResearch();
    };
    const onLock = (event: StorageEvent) => {
      if (event.key === LOCK_KEY && event.newValue === "1") clearResearch();
    };
    window.addEventListener("storage", onLock);
    window.addEventListener("pageshow", onRestore);
    return () => {
      window.removeEventListener("storage", onLock);
      window.removeEventListener("pageshow", onRestore);
    };
  }, [clearResearch, state.internalAuthorized]);

  // A refused research read while signed in: ask /health whether the session still holds.
  useEffect(() => {
    if (!state.internalAuthorized) return;
    const onDenied = () => {
      void refreshReadiness().then((stillAuthorized) => {
        if (!stillAuthorized) setResearchEnded("Your research session has ended. Sign in again from the sidebar to see research data.");
      });
    };
    window.addEventListener(RESEARCH_DENIED_EVENT, onDenied);
    return () => window.removeEventListener(RESEARCH_DENIED_EVENT, onDenied);
  }, [state.internalAuthorized, refreshReadiness]);

  const value = useMemo<DataContextValue>(
    () => ({
      ...state,
      ...(resolvedDataset !== dataset ? {
        source: null, mode: null, reason: null, calculations: false,
        internalAuthorized: false, researchCalculations: false,
      } : {}),
      dataset,
      demoAvailable,
      refreshReadiness,
      lockResearch,
      logoutError,
      researchEnded,
      setDataset: (next: DatasetChoice) => {
        setChoice(next);
        try {
          window.localStorage.setItem(DATASET_KEY, next);
        } catch {
          // Private mode: the choice lasts for this visit only.
        }
      },
    }),
    [state, dataset, resolvedDataset, demoAvailable, refreshReadiness, lockResearch, logoutError, researchEnded],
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
