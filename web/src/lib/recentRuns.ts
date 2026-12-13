import type { RunResult } from "../api/types";
import { publicResult, restrictedAnalysis } from "./disclosure";

/** A run this browser has opened. Only IDs and labels: results stay behind the API's own access checks. */
export interface RecentRun {
  id: string;
  vehicle: string;
  dataset_version: string;
  engine: string;
  engine_version: string | null;
  method: string | null;
  seen_at: string;
}

const KEY = "mobius.recent-runs.v1";
export const RECENT_RUN_LIMIT = 12;
const keyFor = (mode: string) => `${KEY}:${mode}`;

export function readRecentRuns(mode: string): RecentRun[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(keyFor(mode)) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((r): r is RecentRun => typeof r?.id === "string" && typeof r?.dataset_version === "string") : [];
  } catch {
    return [];
  }
}

/** Remember public runs only; internal research runs are never written to browser storage. */
export function recordRecentRuns(mode: string, results: RunResult[], names: Record<string, string>, now = new Date()): void {
  const fresh: RecentRun[] = results
    .filter((r) => publicResult(r) && !restrictedAnalysis(r))
    .map((r) => ({
      id: r.run_id,
      vehicle: names[r.variant_id] ?? r.variant_id,
      dataset_version: r.dataset_version,
      engine: r.engine,
      engine_version: r.versions?.engine ?? null,
      method: r.versions?.method ?? null,
      seen_at: now.toISOString(),
    }));
  if (!fresh.length) return;
  const ids = new Set(fresh.map((r) => r.id));
  const next = [...fresh, ...readRecentRuns(mode).filter((r) => !ids.has(r.id))].slice(0, RECENT_RUN_LIMIT);
  try {
    window.localStorage.setItem(keyFor(mode), JSON.stringify(next));
  } catch {
    /* storage unavailable: nothing to remember */
  }
}

export function clearRecentRuns(mode: string): void {
  try {
    window.localStorage.removeItem(keyFor(mode));
  } catch {
    /* ignore */
  }
}
