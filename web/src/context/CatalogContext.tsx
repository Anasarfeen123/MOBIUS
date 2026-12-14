import { DEMO_DATASET_VERSION } from "../lib/datasetLineage";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { DatasetVersion, Pair, ParameterDef, Powertrain, Segment, Variant } from "../api/types";
import { ApiError, LiveSource } from "../data/source";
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
  catalogueError: string | null;
}

export interface CatalogContextValue extends AsyncState<Catalog> {
  versions: DatasetVersion[];
  selectedVersion: string | null;
  selectVersion(version: string): void;
  versionsError: string | null;
  internalConfigured: boolean;
  internalAuthorized: boolean;
  authorizeInternal(token: string): Promise<boolean>;
  /** True while the server is confirming a sign-in; selection stays disabled meanwhile. */
  signingIn: boolean;
  logoutInternal(): Promise<void>;
}

const Ctx = createContext<CatalogContextValue | null>(null);
const VERSION_KEY = "mobius.catalog-version";

function errorText(error: unknown): string {
  if (error instanceof ApiError && error.status === 403) {
    return "Research access is not authorized. Sign in from the sidebar to view draft catalogues.";
  }
  return error instanceof Error ? error.message : "The catalogue could not be loaded.";
}

function readStoredVersion(): string | null {
  try {
    return window.sessionStorage.getItem(VERSION_KEY);
  } catch {
    return null;
  }
}

export function pickDefaultDatasetVersion(versions: DatasetVersion[]): string | undefined {
  const active = versions.filter((v) => v.status !== "retired");
  const nonSynthetic = active.filter((v) => !v.is_synthetic);
  const candidates = nonSynthetic.length ? nonSynthetic : active;
  return (
    candidates.find((v) => v.production_eligible && !v.research_reference_only)?.label ??
    // No approved production version yet: open on the Nexon pair the team presents.
    candidates.find((v) => v.label === DEMO_DATASET_VERSION)?.label ??
    candidates.find((v) => v.research_eligible && !v.research_reference_only)?.label ??
    candidates.find((v) => !v.research_reference_only && (v.variant_count ?? 0) > 0)?.label ??
    candidates.find((v) => !v.research_reference_only)?.label ??
    candidates[0]?.label
  );
}

export function CatalogProvider({ children }: { children: ReactNode }) {
  const { source, mode, internalConfigured, internalAuthorized, refreshReadiness, lockResearch } = useData();
  const versionsState = useAsync(async () => source?.datasetVersions?.(), [source]);
  const versions = useMemo(() => (versionsState.data ?? []).filter((version) =>
    internalAuthorized || !(source instanceof LiveSource) ||
    (!version.research_reference_only && (version.is_synthetic || version.status !== "draft")),
  ), [source, internalAuthorized, versionsState.data]);
  const [chosenVersion, setChosenVersion] = useState<string | null>(() => readStoredVersion());

  useEffect(() => {
    setChosenVersion(readStoredVersion());
  }, [source]);

  const selectedVersion = useMemo(() => {
    if (!versions.length) return null;
    if (chosenVersion && versions.some((v) => v.label === chosenVersion)) return chosenVersion;
    return pickDefaultDatasetVersion(versions) ?? null;
  }, [versions, chosenVersion]);

  const selectVersion = (version: string) => {
    setChosenVersion(version);
    if (internalAuthorized || versions.find((item) => item.label === version)?.status === "draft") return;
    try {
      window.sessionStorage.setItem(VERSION_KEY, version);
    } catch {
      /* storage is optional */
    }
  };

  const state = useAsync<Catalog>(async () => {
    // The data source resolves after /health; until then stay loading rather than failing.
    if (!source) return new Promise<Catalog>(() => {});
    if (source.datasetVersions && (versionsState.loading || (!versionsState.data && !versionsState.error))) {
      return new Promise<Catalog>(() => {});
    }
    if (versionsState.error) throw new Error(errorText(versionsState.error));
    const version = source.datasetVersions ? selectedVersion : undefined;
    const taxonomy = Promise.all([source.segments(), source.powertrains(), source.pairs()]);
    if (source.datasetVersions && !version) {
      const [segments, powertrains, pairs] = await taxonomy;
      return {
        segments,
        powertrains,
        pairs,
        variants: [],
        parameters: [],
        datasetVersion: null,
        versions,
        selectVersion,
        missing: [],
        catalogueError: null,
      };
    }
    const missing: string[] = [];
    let catalogueError: string | null = null;
    const reqVersion = mode === "live" || source.datasetVersions ? (version ?? undefined) : undefined;
    const variantsRequest = source.variants(undefined, reqVersion);
    // Versioned sources can request both lists together. Other sources may infer the
    // parameter version from the returned vehicles.
    const loadVersionedLists = async () => {
      if (version) {
        const [variants, parameters] = await Promise.allSettled([variantsRequest, source.parameters(version)]);
        return { variants, parameters, effectiveVersion: version };
      }
      const [variants] = await Promise.allSettled([variantsRequest]);
      const vehicles = variants.status === "fulfilled" ? variants.value : [];
      const effectiveVersion = vehicles.length > 0 && vehicles.every((v) => v.dataset_version === vehicles[0].dataset_version)
        ? vehicles[0].dataset_version
        : undefined;
      const [parameters] = await Promise.allSettled([source.parameters(effectiveVersion)]);
      return { variants, parameters, effectiveVersion };
    };
    const [[segments, powertrains, pairs], lists] = await Promise.all([taxonomy, loadVersionedLists()]);
    let variants: Variant[] = [];
    if (lists.variants.status === "fulfilled") {
      variants = reqVersion ? lists.variants.value.filter((variant) => variant.dataset_version === reqVersion) : lists.variants.value;
    } else {
      missing.push("variants");
      catalogueError = errorText(lists.variants.reason);
    }
    let parameters: ParameterDef[] = [];
    if (lists.parameters.status === "fulfilled") {
      parameters = lists.parameters.value;
    } else {
      missing.push("parameters");
      catalogueError ??= errorText(lists.parameters.reason);
    }
    return {
      segments,
      powertrains,
      pairs,
      variants,
      parameters,
      datasetVersion: lists.effectiveVersion ?? null,
      versions,
      selectVersion,
      missing,
      catalogueError,
    };
  }, [source, mode, selectedVersion, versions, versionsState.loading, versionsState.error]);

  const [signingIn, setSigningIn] = useState(false);
  const authorizeInternal = async (token: string) => {
    if (!source) return false;
    setSigningIn(true);
    try {
      if (source.internalLogin) {
        try {
          const res = await source.internalLogin(token);
          if (!res.authorized) return false;
        } catch {
          return false;
        }
      }
      const authorized = await refreshReadiness();
      if (authorized) versionsState.reload();
      return authorized;
    } finally {
      setSigningIn(false);
    }
  };

  const logoutInternal = async () => {
    await lockResearch();

  };

  return (
    <Ctx.Provider
      value={{
        ...state,
        ...(source?.datasetVersions && state.data && state.data.datasetVersion !== selectedVersion && !state.data.catalogueError
          ? { data: undefined, loading: true }
          : {}),
        versions,
        selectedVersion,
        selectVersion,
        versionsError: versionsState.error ? errorText(versionsState.error) : null,
        reload: versionsState.error ? versionsState.reload : state.reload,
        internalConfigured,
        internalAuthorized,
        authorizeInternal,
        signingIn,
        logoutInternal,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useCatalog(): CatalogContextValue {
  const value = useContext(Ctx);
  if (!value) throw new Error("useCatalog outside CatalogProvider");
  return value;
}
