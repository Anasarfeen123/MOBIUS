import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { DataMode } from "../api/types";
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
  /** What a real run still needs, from the API's health check; empty when runs can go ahead. */
  blockers: string[];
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
}

const Ctx = createContext<DataContextValue>({
  source: null,
  mode: null,
  reason: null,
  calculations: false,
  blockers: [],
  dataset: "real",
  demoAvailable: false,
  setDataset: () => undefined,
});

function readDataset(): DatasetChoice {
  try {
    return window.localStorage.getItem(DATASET_KEY) === "demo" ? "demo" : "real";
  } catch {
    return "real";
  }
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
  if (req === "illustrative") return { source: new MockSource(), mode: "illustrative", reason: "Requested", calculations: true, blockers: [] };
  if (req === "cached") return { source: new CachedSource(), mode: "cached", reason: "Requested", calculations: false, blockers: [] };
  const live = new LiveSource(base);
  try {
    const h = await live.health();
    // A ready engine is not enough: the API may still lack a published dataset or a pinned vehicle.
    const blockers = h.production_blockers ?? [];
    const prodCalculations = h.status === "ok" && h.engine_reachable && blockers.length === 0;
    const internalResearchReady =
      h.internal_calculation_executable === true && (h.internal_blockers ?? []).length === 0;
    const calculations = prodCalculations || internalResearchReady;
    if (h.status === "ok" || h.database || req === "live") {
      const reason = prodCalculations
        ? null
        : internalResearchReady
          ? "Internal research execution active (non-production, mixed-GWP draft)."
          : blockers.length
            ? `Real runs need: ${blockers.join("; ")}.`
            : "No calculation engine is installed yet: the database is live, runs are unavailable.";
      return {
        source: live,
        mode: "live",
        reason,
        calculations,
        blockers,
        internalResearchReady,
        productionReady: Boolean(h.production_executable),
      };
    }
    return { source: new CachedSource(), mode: "cached", reason: "The API cannot reach its database; replaying cached runs.", calculations: false, blockers: [] };
  } catch {
    if (req === "live") return { source: live, mode: "live", reason: "API unreachable", calculations: false, blockers: [] };
    return { source: new CachedSource(), mode: "cached", reason: "API unreachable; replaying cached runs.", calculations: false, blockers: [] };
  }
}

export function DataProvider({ children, source }: { children: ReactNode; source?: DataSource }) {
  const [state, setState] = useState<DataState>(
    source ? { source, mode: source.mode, reason: null, calculations: source.mode !== "cached", blockers: [] } : { source: null, mode: null, reason: null, calculations: false, blockers: [] },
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
    setState({ source: null, mode: null, reason: null, calculations: false, blockers: [] });
    void resolveSource(requestedMode(), dataset === "demo" ? DEMO_BASE : undefined).then((s) => alive && setState(s));
    return () => {
      alive = false;
    };
  }, [source, probed, dataset]);

  const value = useMemo<DataContextValue>(
    () => ({
      ...state,
      dataset,
      demoAvailable,
      setDataset: (next: DatasetChoice) => {
        setChoice(next);
        try {
          window.localStorage.setItem(DATASET_KEY, next);
        } catch {
          // Private mode: the choice lasts for this visit only.
        }
      },
    }),
    [state, dataset, demoAvailable],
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
