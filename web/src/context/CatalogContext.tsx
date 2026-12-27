import { DEMO_DATASET_VERSION } from "../lib/datasetLineage";
import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import type { CanonicalReleaseStatus, DatasetVersion, Pair, ParameterDef, Powertrain, Segment, Variant } from "../api/types";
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
  canonicalStatus?: CanonicalReleaseStatus | null;
  internalConfigured: boolean;
  internalAuthorized: boolean;
  /** The catalogue is only closed to this visitor until they sign in; nothing failed. */
  needsSignIn?: boolean;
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

export interface DatasetSelectionResult {
  selectedVersion: string | null;
  error: string | null;
}

export function resolveDatasetSelection({
  versions,
  chosenVersion,
  storedVersion,
  canonicalStatus,
  canonicalError,
  internalAuthorized,
  isLiveSource,
}: {
  versions: DatasetVersion[];
  chosenVersion: string | null;
  storedVersion: string | null;
  canonicalStatus: CanonicalReleaseStatus | null;
  canonicalError: string | null;
  internalAuthorized: boolean;
  isLiveSource: boolean;
}): DatasetSelectionResult {
  const hasVersion = (label: string | null | undefined) =>
    Boolean(label && versions.some((v) => v.label === label));

  if (canonicalError) return { selectedVersion: null, error: canonicalError };

  if (canonicalStatus?.canonical_release_enabled) {
    const active = canonicalStatus.active_release;
    if (!active) {
      if (hasVersion(chosenVersion)) {
        return { selectedVersion: chosenVersion, error: null };
      }
      return {
        selectedVersion: null,
        error:
          !internalAuthorized && isLiveSource
            ? "Canonical release requires authorized research sign-in. Sign in from the sidebar."
            : "Canonical release mode is enabled, but no canonical release is configured.",
      };
    }

    if (hasVersion(chosenVersion)) {
      return { selectedVersion: chosenVersion, error: null };
    }

    if (!hasVersion(active.dataset_version)) {
      return {
        selectedVersion: null,
        error:
          !internalAuthorized && isLiveSource
            ? "Research access is required to view the configured canonical candidate. Sign in from the sidebar."
            : `Configured canonical dataset '${active.dataset_version}' is not available in the authorized catalogue.`,
      };
    }

    const categoryEntries = Object.values(active.categories ?? {});
    if (categoryEntries.some((c) => !c.dataset_version || !hasVersion(c.dataset_version))) {
      return {
        selectedVersion: null,
        error: `Canonical release '${active.release_key}' has an inconsistent category mapping.`,
      };
    }

    return { selectedVersion: active.dataset_version, error: null };
  }

  if (!versions.length) return { selectedVersion: null, error: null };
  const preferred = chosenVersion ?? storedVersion;
  if (hasVersion(preferred)) {
    return { selectedVersion: preferred, error: null };
  }
  return { selectedVersion: pickDefaultDatasetVersion(versions) ?? null, error: null };
}

// useAsync keeps its previous result across dependency changes. Catalogue data must
// be scoped to the exact request, including during the render before effects run.
function useCatalogueRequest<T>(key: object | null, load: () => Promise<T>): AsyncState<T> {
  const [attempt, setAttempt] = useState(0);
  const request = useMemo(() => ({ key, attempt }), [key, attempt]);
  const state = useAsync(async () => {
    if (!request.key) return;
    try {
      return { request, data: await load(), error: undefined };
    } catch (error) {
      return { request, data: undefined, error: error instanceof Error ? error : new Error(String(error)) };
    }
  }, [request]);
  const result = state.data?.request === request ? state.data : undefined;

  return {
    data: result?.data,
    error: result?.error,
    loading: Boolean(key && !result),
    reload: () => setAttempt((current) => current + 1),
  };
}

export function CatalogProvider({
  children,
  operationalOnly = false,
}: {
  children: ReactNode;
  operationalOnly?: boolean;
}) {
  const { source, internalConfigured, internalAuthorized, refreshReadiness, lockResearch } = useData();
  const session = useMemo(() => source ? { source, internalAuthorized } : null, [source, internalAuthorized]);
  const metadata = useCatalogueRequest(session, async () => {
    const loadCanonical = async () => {
      try {
        return (await source?.canonicalRelease?.()) ?? null;
      } catch (error) {
        if (error instanceof ApiError && (error.status === 404 || error.status === 501)) return null;
        throw error;
      }
    };
    const [versions, canonical] = await Promise.allSettled([source?.datasetVersions?.(), loadCanonical()]);
    return { versions, canonical };
  });
  const versionResult = metadata.data?.versions;
  const canonicalResult = metadata.data?.canonical;
  const versionsError = versionResult?.status === "rejected" ? errorText(versionResult.reason) : null;
  const canonicalStatus = canonicalResult?.status === "fulfilled" ? canonicalResult.value : null;
  const versions = useMemo(() => (
    versionResult?.status === "fulfilled" ? versionResult.value ?? [] : []
  ).filter((version) =>
    internalAuthorized || !(source instanceof LiveSource) ||
    (!version.research_reference_only && (version.is_synthetic || version.status !== "draft")),
  ), [source, internalAuthorized, versionResult]);
  const [choice, setChoice] = useState<{ session: typeof session; version: string } | null>(null);
  const storedVersion = useMemo(() => session ? readStoredVersion() : null, [session]);

  const canonicalOperation = operationalOnly && canonicalStatus?.canonical_release_enabled;
  const selection = metadata.data && !versionsError
    ? resolveDatasetSelection({
        versions,
        chosenVersion: !canonicalOperation && choice?.session === session ? choice?.version ?? null : null,
        storedVersion,
        canonicalStatus,
        canonicalError: canonicalResult?.status === "rejected" ? errorText(canonicalResult.reason) : null,
        internalAuthorized,
        isLiveSource: source instanceof LiveSource,
      })
    : { selectedVersion: null, error: null };
  const selectedVersion = selection.selectedVersion;
  const offeredVersions = canonicalOperation
    ? versions.filter((version) => version.label === selectedVersion)
    : versions;
  const metadataError = versionsError ?? selection.error ?? metadata.error?.message;

  const selectVersion = (version: string) => {
    const selected = offeredVersions.find((item) => item.label === version);
    if (!selected) return;
    setChoice({ session, version });
    if (canonicalStatus?.canonical_release_enabled || internalAuthorized || selected.status === "draft") return;
    try {
      window.sessionStorage.setItem(VERSION_KEY, version);
    } catch {
      /* storage is optional */
    }
  };

  const catalogueKey = useMemo(
    () => session && metadata.data && !metadataError ? { session, metadata: metadata.data, selectedVersion } : null,
    [session, metadata.data, metadataError, selectedVersion],
  );
  const state = useCatalogueRequest<Catalog>(catalogueKey, async () => {
    if (!catalogueKey) throw new Error("The catalogue is unavailable.");
    const { source } = catalogueKey.session;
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
    const reqVersion = version ?? undefined;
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
      variants = reqVersion
        ? lists.variants.value.filter((variant) => variant.dataset_version === reqVersion)
        : lists.variants.value;
      if (variants.length === 0 && lists.variants.value.length > 0) {
        missing.push("variants");
        catalogueError = "The vehicle catalogue returned a different dataset version.";
      }
    } else {
      missing.push("variants");
      catalogueError = errorText(lists.variants.reason);
    }
    let parameters: ParameterDef[] = [];
    if (lists.parameters.status === "fulfilled") {
      if (reqVersion && lists.parameters.value.some(
        (parameter) => parameter.dataset_version !== undefined && parameter.dataset_version !== reqVersion,
      )) {
        missing.push("parameters");
        catalogueError ??= "The parameter catalogue returned a different dataset version.";
      } else {
        parameters = lists.parameters.value;
      }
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
  });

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
      return await refreshReadiness();
    } finally {
      setSigningIn(false);
    }
  };

  return (
    <Ctx.Provider
      value={{
        ...state,
        error: metadataError ? new Error(metadataError) : state.error,
        loading: !source || metadata.loading || state.loading,
        versions: offeredVersions,
        selectedVersion,
        selectVersion,
        versionsError,
        canonicalStatus,
        reload: metadataError ? metadata.reload : state.reload,
        internalConfigured,
        internalAuthorized,
        needsSignIn: internalConfigured && !internalAuthorized && !versionsError && Boolean(selection.error) && canonicalResult?.status === "fulfilled",
        authorizeInternal,
        signingIn,
        logoutInternal: lockResearch,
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
