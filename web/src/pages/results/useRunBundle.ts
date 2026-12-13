import { ApiError, LiveSource, type DataSource } from "../../data/source";
import type { Comparison, RunResult, Tornado, Variant } from "../../api/types";
import { publicResult, restrictedAnalysis } from "../../lib/disclosure";
import { namesById } from "../../lib/names";
import { recordRecentRuns } from "../../lib/recentRuns";
import { useCatalog } from "../../context/CatalogContext";
import { useData, useSource } from "../../context/DataContext";
import { useAsync } from "../../lib/useAsync";
import { useState } from "react";

export interface RunBundle {
  results: RunResult[];
  variants: Variant[];
  names: Record<string, string>;
  colors: Record<string, string>;
  comparison: Comparison | null;
  tornado: Tornado | null;
  /** True while the sensitivity for this pair is still being calculated (it re-runs every sourced range). */
  tornadoPending: boolean;
  /** The pair is not scientifically suitable for comparison, so sensitivity waits for an explicit request. */
  sensitivityDeferred?: boolean;
  requestSensitivity?: () => void;
  cached?: boolean;
}

// One sensitivity request per data source, access state and run pair, shared by every view
// (Reports, then the snapshot charts) instead of recalculated by each. Failures are dropped so
// a later view can try again.
const sensitivityRequests = new WeakMap<DataSource, Map<string, Promise<Tornado | null>>>();

export function requestPairSensitivity(source: DataSource, ids: [string, string], internalAuthorized: boolean): Promise<Tornado | null> {
  const bySource = sensitivityRequests.get(source) ?? new Map<string, Promise<Tornado | null>>();
  sensitivityRequests.set(source, bySource);
  const key = `${internalAuthorized ? "internal" : "public"}:${ids.join(",")}`;
  const existing = bySource.get(key);
  if (existing) return existing;
  const request = source.tornado(ids).catch(() => {
    bySource.delete(key);
    return null;
  });
  bySource.set(key, request);
  return request;
}

export function hasPairSensitivity(source: DataSource, ids: string, internalAuthorized: boolean): boolean {
  return sensitivityRequests.get(source)?.has(`${internalAuthorized ? "internal" : "public"}:${ids}`) ?? false;
}

export const SERIES_COLOR = { ICE: "var(--series-ice)", BEV: "var(--series-ev)" };

/**
 * Load results for the runs and, for an EV/ICE pair, the comparison. Sensitivity loads on its own:
 * it re-runs the pair across every sourced range and can take a minute, so the result shows first
 * and the sensitivity chart fills in when it is ready.
 */
export function useRunBundle(runIds: string[]) {
  const source = useSource();
  const { internalAuthorized } = useData();
  const catalog = useCatalog();
  const key = runIds.join(",");
  const currentVariants = catalog.data?.variants;
  const base = useAsync<Omit<RunBundle, "tornado" | "tornadoPending" | "sensitivityDeferred" | "requestSensitivity"> & { key: string; source: DataSource }>(async () => {
    const results = await Promise.all(runIds.map((id) => source.result(id)));
    if (!internalAuthorized && results.some((result) => restrictedAnalysis(result) ||
      (source instanceof LiveSource && !publicResult(result)))) {
      throw new ApiError(403, "INTERNAL_ACCESS_DENIED", "Access to this resource is restricted.");
    }
    if (results.some((result, index) => result.run_id !== runIds[index])) throw new Error("The API returned a different run.");
    const variantVersions = [...new Set(results.map((result) => result.dataset_version))];
    const current = currentVariants ?? [];
    const all = [...current, ...(await Promise.all(variantVersions
      .filter((version) => !results.filter((r) => r.dataset_version === version).every((r) => current.some((v) => v.id === r.variant_id && v.dataset_version === version)))
      .map((version) => source.variants(undefined, version).catch(() => [])))).flat()];
    const variantOf = (r: RunResult) => all.find((v) => v.id === r.variant_id && v.dataset_version === r.dataset_version);
    results.sort((a, b) => Number(variantOf(a)?.powertrain_code === "BEV") - Number(variantOf(b)?.powertrain_code === "BEV"));
    const variants = results.flatMap((r) => variantOf(r) ?? []);
    const names = { ...Object.fromEntries(results.map((r) => [r.variant_id, `Vehicle ${r.variant_id}`])), ...namesById(variants) };
    if (source.mode !== "illustrative") recordRecentRuns(source.mode, results.filter((r) => !r.illustrative), names);
    const colors = Object.fromEntries(results.map((r, i) => [
      r.variant_id,
      (variantOf(r) ? variantOf(r)?.powertrain_code === "BEV" : i === 1) ? SERIES_COLOR.BEV : SERIES_COLOR.ICE,
    ]));
    const powertrains = new Set(variants.map((v) => v.powertrain_code));
    const pair = results.length === 2 && (variants.length < 2 || (powertrains.has("BEV") && powertrains.has("ICE_PETROL")));
    const ids = results.map((r) => r.run_id) as [string, string];
    const comparison = pair ? await source.compare(ids).catch(() => null) : null;
    return {
      key, source, results, variants, names, colors,
      comparison: comparison && (internalAuthorized || !restrictedAnalysis(comparison)) ? comparison : null,
      cached: source.mode === "cached",
    };
  }, [source, key, currentVariants, internalAuthorized]);

  const currentBase = base.data?.key === key && base.data.source === source ? base.data : undefined;
  const [requestedPair, setRequestedPair] = useState("");
  const comparablePair = currentBase?.comparison?.comparable ? currentBase.results.map((r) => r.run_id).join(",") : "";
  // Arithmetic alignment alone is not enough: an unsuitable pair waits for an explicit request.
  const suitable = currentBase?.comparison?.scientific_suitability?.comparison_suitable !== false;
  const pairKey = comparablePair && (suitable || requestedPair === comparablePair ||
    hasPairSensitivity(source, comparablePair, internalAuthorized)) ? comparablePair : "";
  const sens = useAsync(
    async () => {
      const tornado = pairKey ? await requestPairSensitivity(source, pairKey.split(",") as [string, string], internalAuthorized) : null;
      return { source, key: pairKey, tornado: tornado && (internalAuthorized || !restrictedAnalysis(tornado)) ? tornado : null };
    },
    [source, pairKey, internalAuthorized],
  );
  const current = sens.data?.key === pairKey && sens.data.source === source;
  const data: RunBundle | undefined = currentBase && {
    ...currentBase, tornado: current ? sens.data!.tornado : null, tornadoPending: Boolean(pairKey) && !current,
    sensitivityDeferred: Boolean(comparablePair) && !pairKey,
    requestSensitivity: comparablePair && !pairKey ? () => setRequestedPair(comparablePair) : undefined,
  };
  return { ...base, data };
}
