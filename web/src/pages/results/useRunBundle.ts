import type { Comparison, RunResult, Tornado, Variant } from "../../api/types";
import { namesById } from "../../lib/names";
import { useCatalog } from "../../context/CatalogContext";
import { useSource } from "../../context/DataContext";
import { useAsync } from "../../lib/useAsync";

export interface RunBundle {
  results: RunResult[];
  variants: Variant[];
  names: Record<string, string>;
  colors: Record<string, string>;
  comparison: Comparison | null;
  tornado: Tornado | null;
  /** True while the sensitivity for this pair is still being calculated (it re-runs every sourced range). */
  tornadoPending: boolean;
}

export const SERIES_COLOR = { ICE: "var(--series-ice)", BEV: "var(--series-ev)" };

/**
 * Load results for the runs and, for an EV/ICE pair, the comparison. Sensitivity loads on its own:
 * it re-runs the pair across every sourced range and can take a minute, so the result shows first
 * and the sensitivity chart fills in when it is ready.
 */
export function useRunBundle(runIds: string[]) {
  const source = useSource();
  const catalog = useCatalog();
  const base = useAsync<Omit<RunBundle, "tornado" | "tornadoPending">>(async () => {
    const results = await Promise.all(runIds.map((id) => source.result(id)));
    const all = catalog.data?.variants ?? (await source.variants());
    // Petrol first, EV second: the reading order of every chart.
    results.sort((a, b) => (all.find((v) => v.id === a.variant_id)?.powertrain_code === "BEV" ? 1 : 0) - (all.find((v) => v.id === b.variant_id)?.powertrain_code === "BEV" ? 1 : 0));
    const variants = results.map((r) => all.find((v) => v.id === r.variant_id)!).filter(Boolean);
    const names = namesById(variants);
    const colors = Object.fromEntries(variants.map((v) => [v.id, v.powertrain_code === "BEV" ? SERIES_COLOR.BEV : SERIES_COLOR.ICE]));
    const pair = results.length === 2 && new Set(variants.map((v) => v.powertrain_code === "BEV")).size === 2;
    const ids = results.map((r) => r.run_id) as [string, string];
    const comparison = pair ? await source.compare(ids).catch(() => null) : null;
    return { results, variants, names, colors, comparison };
  }, [source, runIds.join(","), catalog.data]);

  const pairKey = base.data?.comparison ? base.data.results.map((r) => r.run_id).join(",") : "";
  const sens = useAsync<{ key: string; tornado: Tornado | null }>(
    async () => ({ key: pairKey, tornado: pairKey ? await source.tornado(pairKey.split(",") as [string, string]).catch(() => null) : null }),
    [source, pairKey],
  );
  // Only a sensitivity calculated for exactly these two runs is shown; an older one never stands in.
  const current = sens.data?.key === pairKey ? sens.data.tornado : null;
  const data: RunBundle | undefined = base.data && { ...base.data, tornado: current, tornadoPending: Boolean(pairKey) && sens.data?.key !== pairKey };
  return { ...base, data };
}
