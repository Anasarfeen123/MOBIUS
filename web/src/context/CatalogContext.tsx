import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { DatasetVersion, Pair, ParameterDef, Powertrain, Segment, Variant } from "../api/types";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { useData } from "./DataContext";

export interface Catalog {
  segments: Segment[];
  powertrains: Powertrain[];
  pairs: Pair[];
  variants: Variant[];
  parameters: ParameterDef[];
  /** The dataset version currently loaded, when the source can say; LIVE only. */
  datasetVersion: string | null;
  /** All available dataset versions in LIVE mode (newest first). */
  versions?: DatasetVersion[];
  /** Change the active dataset version in LIVE mode. */
  selectVersion?: (label: string) => void;
  /** Sections that failed to load (e.g. endpoint not implemented on LIVE yet). */
  missing: string[];
}

const VERSION_KEY = "mobius.datasetVersion";
const Ctx = createContext<AsyncState<Catalog> | null>(null);

async function settle<T>(p: Promise<T>, fallback: T, name: string, missing: string[]): Promise<T> {
  try {
    return await p;
  } catch {
    missing.push(name);
    return fallback;
  }
}

function readStoredVersion(): string | null {
  try {
    return window.localStorage.getItem(VERSION_KEY);
  } catch {
    return null;
  }
}

export function pickDefaultDatasetVersion(versions: DatasetVersion[]): string | undefined {
  const nonRetired = versions.filter((v) => v.status !== "retired");
  return (
    nonRetired.find((v) => v.production_eligible)?.label ??
    nonRetired.find((v) => v.research_eligible)?.label ??
    nonRetired.find((v) => (v.variant_count ?? 0) > 0)?.label ??
    nonRetired[0]?.label
  );
}

export function CatalogProvider({ children }: { children: ReactNode }) {
  const { source, mode } = useData();
  const [chosenVersion, setChosenVersion] = useState<string | null>(() => readStoredVersion());

  useEffect(() => {
    setChosenVersion(readStoredVersion());
  }, [source]);

  const selectVersion = (label: string) => {
    setChosenVersion(label);
    try {
      window.localStorage.setItem(VERSION_KEY, label);
    } catch {
      /* ignore storage failure */
    }
  };

  const state = useAsync<Catalog>(async () => {
    // The data source resolves after /health; until then stay loading rather than failing.
    if (!source) return new Promise<Catalog>(() => {});
    const missing: string[] = [];
    const versionsPromise = source.datasetVersions
      ? settle(source.datasetVersions(), [] as DatasetVersion[], "dataset versions", missing)
      : Promise.resolve([] as DatasetVersion[]);
    const [segments, powertrains, pairs, versions] = await Promise.all([
      source.segments(),
      source.powertrains(),
      source.pairs(),
      versionsPromise,
    ]);
    const validChosen =
      chosenVersion && versions.some((v) => v.label === chosenVersion) ? chosenVersion : null;
    const version = validChosen ?? pickDefaultDatasetVersion(versions);
    const variants = await settle(
      source.variants(undefined, mode === "live" ? version : undefined),
      [] as Variant[],
      "variants",
      missing,
    );
    const fromVariants =
      !version &&
      variants.length > 0 &&
      variants.every((v) => v.dataset_version === variants[0].dataset_version)
        ? variants[0].dataset_version
        : undefined;
    const effectiveVersion = version ?? fromVariants;
    const parameters = await settle(
      source.parameters(effectiveVersion),
      [] as ParameterDef[],
      "parameters",
      missing,
    );
    return {
      segments,
      powertrains,
      pairs,
      variants,
      parameters,
      datasetVersion: effectiveVersion ?? null,
      versions,
      selectVersion,
      missing,
    };
  }, [source, mode, chosenVersion]);
  return <Ctx.Provider value={state}>{children}</Ctx.Provider>;
}

export function useCatalog(): AsyncState<Catalog> {
  const v = useContext(Ctx);
  if (!v) throw new Error("useCatalog outside CatalogProvider");
  return v;
}
