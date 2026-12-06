import { createContext, useContext, type ReactNode } from "react";
import type { Pair, ParameterDef, Powertrain, Segment, Variant } from "../api/types";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { useData } from "./DataContext";

export interface Catalog {
  segments: Segment[];
  powertrains: Powertrain[];
  pairs: Pair[];
  variants: Variant[];
  parameters: ParameterDef[];
  /** The dataset version the database serves (newest), when the source can say; LIVE only. */
  datasetVersion: string | null;
  /** Sections that failed to load (e.g. endpoint not implemented on LIVE yet). */
  missing: string[];
}

const Ctx = createContext<AsyncState<Catalog> | null>(null);

async function settle<T>(p: Promise<T>, fallback: T, name: string, missing: string[]): Promise<T> {
  try {
    return await p;
  } catch {
    missing.push(name);
    return fallback;
  }
}

export function CatalogProvider({ children }: { children: ReactNode }) {
  const { source } = useData();
  const state = useAsync<Catalog>(async () => {
    // The data source resolves after /health; until then stay loading rather than failing.
    if (!source) return new Promise<Catalog>(() => {});
    const missing: string[] = [];
    const [segments, powertrains, pairs, variants] = await Promise.all([
      source.segments(),
      source.powertrains(),
      source.pairs(),
      settle(source.variants(), [] as Variant[], "variants", missing),
    ]);
    const fromVariants = variants.length > 0 && variants.every((v) => v.dataset_version === variants[0].dataset_version)
      ? variants[0].dataset_version
      : undefined;
    // With no vehicles in the database yet, the newest dataset version is the one /parameters serves.
    const versions = source.datasetVersions ? await settle(source.datasetVersions(), [], "dataset versions", missing) : [];
    const version = fromVariants ?? versions.find((v) => v.status !== "retired")?.label;
    const parameters = await settle(source.parameters(version), [] as ParameterDef[], "parameters", missing);
    return { segments, powertrains, pairs, variants, parameters, datasetVersion: version ?? null, missing };
  }, [source]);
  return <Ctx.Provider value={state}>{children}</Ctx.Provider>;
}

export function useCatalog(): AsyncState<Catalog> {
  const v = useContext(Ctx);
  if (!v) throw new Error("useCatalog outside CatalogProvider");
  return v;
}

