import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, LiveSource, type DataSource } from "../../data/source";
import type { Comparison, RunResult, Tornado, Variant } from "../../api/types";
import { publicResult, restrictedAnalysis } from "../../lib/disclosure";
import { namesById } from "../../lib/names";
import { recordRecentRuns } from "../../lib/recentRuns";
import { useCatalog } from "../../context/CatalogContext";
import { useData, useSource } from "../../context/DataContext";
import { useAsync } from "../../lib/useAsync";
import { scientificRestriction } from "./suitability";

export interface RunBundle {
  results: RunResult[];
  variants: Variant[];
  names: Record<string, string>;
  colors: Record<string, string>;
  comparison: Comparison | null;
  tornado: Tornado | null;
  /** True while the sensitivity for this pair is still being calculated (it re-runs every sourced range). */
  tornadoPending: boolean;
  tornadoError?: unknown | null;
  tornadoEligible?: boolean;
  retryTornado?: () => void;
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

const MAX_TORNADO_CACHE_ENTRIES = 32;
let tornadoCache = new WeakMap<DataSource, Map<string, Tornado>>();
let tornadoInFlight = new WeakMap<DataSource, Map<string, Promise<Tornado>>>();

/** Clear cached and in-flight sensitivity results (e.g. on logout or authorization loss). */
export function clearSensitivityCache(): void {
  tornadoCache = new WeakMap<DataSource, Map<string, Tornado>>();
  tornadoInFlight = new WeakMap<DataSource, Map<string, Promise<Tornado>>>();
}

function loadTornadoShared(
  source: DataSource,
  ids: [string, string],
  cacheKey: string,
): Promise<Tornado> {
  let cacheMap = tornadoCache.get(source);
  if (!cacheMap) {
    cacheMap = new Map();
    tornadoCache.set(source, cacheMap);
  }
  const cached = cacheMap.get(cacheKey);
  if (cached !== undefined) return Promise.resolve(cached);

  let inFlightMap = tornadoInFlight.get(source);
  if (!inFlightMap) {
    inFlightMap = new Map();
    tornadoInFlight.set(source, inFlightMap);
  }
  const existing = inFlightMap.get(cacheKey);
  if (existing) return existing;

  const promise = source.tornado(ids).then(
    (result) => {
      inFlightMap!.delete(cacheKey);
      if (cacheMap!.size >= MAX_TORNADO_CACHE_ENTRIES) {
        const oldest = cacheMap!.keys().next().value;
        if (oldest !== undefined) cacheMap!.delete(oldest);
      }
      cacheMap!.set(cacheKey, result);
      return result;
    },
    (err) => {
      inFlightMap!.delete(cacheKey);
      throw err;
    },
  );
  inFlightMap.set(cacheKey, promise);
  return promise;
}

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
  // Reuse a loaded catalogue where possible. The versioned lookup below handles
  // a catalogue that is still loading without restarting verification of the run.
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
    const powertrains = new Set(variants.map((v) => v.powertrain_code));
    const distinctBev = results.length === 2 && variants.filter((v) => v.powertrain_code === "BEV").length === 1;
    const colors = Object.fromEntries(results.map((r, i) => [
      r.variant_id,
      (distinctBev || results.length === 1
        ? variantOf(r)?.powertrain_code === "BEV"
        : i === 1) ? SERIES_COLOR.BEV : SERIES_COLOR.ICE,
    ]));
    // Real runs use the API's taxonomy and boundary checks. The built-in illustrative
    // calculator remains deliberately limited to its original EV/petrol fixture.
    const pair = results.length === 2 && results[0].run_id !== results[1].run_id &&
      (source.mode !== "illustrative" || variants.length < 2 ||
        (powertrains.has("BEV") && powertrains.has("ICE_PETROL")));
    const ids = results.map((r) => r.run_id) as [string, string];
    const comparison = pair ? await source.compare(ids).catch(() => null) : null;
    return {
      key, source, results, variants, names, colors,
      comparison: comparison && (internalAuthorized || !restrictedAnalysis(comparison)) ? comparison : null,
      cached: source.mode === "cached",
    };
  }, [source, key, internalAuthorized]);

  const prevAuth = useRef(internalAuthorized);
  useEffect(() => {
    if (prevAuth.current && !internalAuthorized) clearSensitivityCache();
    prevAuth.current = internalAuthorized;
  }, [internalAuthorized]);

  const [retryNonce, setRetryNonce] = useState(0);
  const currentBase = base.data?.key === key && base.data.source === source ? base.data : undefined;
  const [requestedPair, setRequestedPair] = useState("");
  const comparablePair = currentBase?.comparison?.comparable ? currentBase.results.map((r) => r.run_id).join(",") : "";
  const sensitivityEligible = Boolean(
    currentBase?.comparison?.comparable &&
    currentBase.comparison.scientific_suitability?.comparison_suitable !== false &&
    !scientificRestriction(currentBase.results, currentBase.comparison, "comparison"),
  );
  const explicitlyRequested = Boolean(comparablePair && requestedPair === comparablePair);
  const shouldLoadSensitivity = sensitivityEligible || explicitlyRequested;
  const authScope = internalAuthorized ? "internal" : "public";
  const sensitivityKey = shouldLoadSensitivity && currentBase
    ? [
        authScope,
        currentBase.results.map((r) => `${r.run_id}:${r.snapshot_hash ?? ""}`).join(","),
        currentBase.results.map((r) => JSON.stringify([r.scenario ?? null, r.fuel_boundary ?? null])).join("|"),
      ].join("::")
    : "";
  const pairIds = shouldLoadSensitivity && currentBase
    ? (currentBase.comparison?.run_ids ?? currentBase.results.map((r) => r.run_id) as [string, string])
    : null;

  const retryTornado = useCallback(() => {
    if (sensitivityKey) {
      tornadoCache.get(source)?.delete(sensitivityKey);
      tornadoInFlight.get(source)?.delete(sensitivityKey);
    }
    setRetryNonce((n) => n + 1);
  }, [source, sensitivityKey]);

  const sens = useAsync(
    async () => {
      if (!sensitivityKey || !pairIds) {
        return { source, key: "", auth: authScope, tornado: null as Tornado | null, error: null as unknown };
      }
      try {
        const tornado = await loadTornadoShared(source, pairIds, sensitivityKey);
        return {
          source,
          key: sensitivityKey,
          auth: authScope,
          tornado: tornado && (internalAuthorized || !restrictedAnalysis(tornado)) ? tornado : null,
          error: null as unknown,
        };
      } catch (err) {
        return { source, key: sensitivityKey, auth: authScope, tornado: null as Tornado | null, error: err };
      }
    },
    [source, sensitivityKey, authScope, internalAuthorized, retryNonce],
  );
  const current = Boolean(
    sensitivityKey &&
    sens.data?.key === sensitivityKey &&
    sens.data.source === source &&
    sens.data.auth === authScope,
  );
  const data: RunBundle | undefined = currentBase && {
    ...currentBase,
    tornado: current ? sens.data!.tornado : null,
    tornadoPending: Boolean(sensitivityKey) && !current,
    tornadoError: current ? sens.data!.error : null,
    tornadoEligible: sensitivityEligible,
    retryTornado,
    sensitivityDeferred: Boolean(comparablePair) && !shouldLoadSensitivity,
    requestSensitivity: comparablePair && !shouldLoadSensitivity ? () => setRequestedPair(comparablePair) : undefined,
  };
  return { ...base, data };
}
