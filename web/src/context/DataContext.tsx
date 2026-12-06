import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { DataMode } from "../api/types";
import { MockSource } from "../data/mockSource";
import { CachedSource, LiveSource, type DataSource } from "../data/source";

type Requested = DataMode | "auto";

interface DataState {
  source: DataSource | null;
  mode: DataMode | null;
  reason: string | null;
  /** False when LIVE reads the database but no calculation engine is installed (runs refused). */
  calculations: boolean;
}

const Ctx = createContext<DataState>({ source: null, mode: null, reason: null, calculations: false });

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
export async function resolveSource(req: Requested): Promise<DataState> {
  if (req === "illustrative") return { source: new MockSource(), mode: "illustrative", reason: "Requested", calculations: true };
  if (req === "cached") return { source: new CachedSource(), mode: "cached", reason: "Requested", calculations: false };
  const live = new LiveSource();
  try {
    const h = await live.health();
    const calculations = h.status === "ok" && h.engine_reachable;
    if (h.status === "ok" || h.database || req === "live") {
      return { source: live, mode: "live", reason: calculations ? null : "No calculation engine is installed yet: the database is live, runs are unavailable.", calculations };
    }
    return { source: new CachedSource(), mode: "cached", reason: "The API cannot reach its database; replaying cached runs.", calculations: false };
  } catch {
    if (req === "live") return { source: live, mode: "live", reason: "API unreachable", calculations: false };
    return { source: new CachedSource(), mode: "cached", reason: "API unreachable; replaying cached runs.", calculations: false };
  }
}

export function DataProvider({ children, source }: { children: ReactNode; source?: DataSource }) {
  const [state, setState] = useState<DataState>(
    source ? { source, mode: source.mode, reason: null, calculations: source.mode !== "cached" } : { source: null, mode: null, reason: null, calculations: false },
  );
  useEffect(() => {
    if (source) return;
    let alive = true;
    void resolveSource(requestedMode()).then((s) => alive && setState(s));
    return () => {
      alive = false;
    };
  }, [source]);
  return <Ctx.Provider value={state}>{children}</Ctx.Provider>;
}

export function useData(): DataState {
  return useContext(Ctx);
}

export function useSource(): DataSource {
  const { source } = useContext(Ctx);
  if (!source) throw new Error("Data source not ready");
  return source;
}
