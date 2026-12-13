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
  const versionsState = useAsync(async () => (source?.datasetVersions ? source.datasetVersions() : []), [source]);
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
    if (source.datasetVersions && versionsState.loading) return new Promise<Catalog>(() => {});
    if (versionsState.error) {
      return {
        segments: [],
        powertrains: [],
        pairs: [],
        variants: [],
        parameters: [],
        datasetVersion: null,
        versions: [],
        selectVersion,
        missing: ["dataset versions"],
        catalogueError: errorText(versionsState.error),
      };
    }
    const version = source.datasetVersions ? selectedVersion : undefined;
    const [segments, powertrains, pairs] = await Promise.all([
      source.segments(),
      source.powertrains(),
      source.pairs(),
    ]);
    if (source.datasetVersions && !version) {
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
    let variants: Variant[] = [];
    let parameters: ParameterDef[] = [];
    let catalogueError: string | null = null;
    const reqVersion = mode === "live" || source.datasetVersions ? (version ?? undefined) : undefined;
    try {
      variants = await source.variants(undefined, reqVersion);
      if (reqVersion) variants = variants.filter((variant) => variant.dataset_version === reqVersion);
    } catch (error) {
      missing.push("variants");
      catalogueError = errorText(error);
    }
    const fromVariants =
      !version &&
      variants.length > 0 &&
      variants.every((v) => v.dataset_version === variants[0].dataset_version)
        ? variants[0].dataset_version
        : undefined;
    const effectiveVersion = version ?? fromVariants;
    try {
      parameters = await source.parameters(effectiveVersion);
    } catch (error) {
      missing.push("parameters");
      catalogueError ??= errorText(error);
    }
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
