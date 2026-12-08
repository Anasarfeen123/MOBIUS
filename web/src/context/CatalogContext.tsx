import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { DatasetVersion, Pair, ParameterDef, Powertrain, Segment, Variant } from "../api/types";
import { ApiError } from "../data/source";
import { useAsync, type AsyncState } from "../lib/useAsync";
import { useData } from "./DataContext";

export interface Catalog {
  segments: Segment[];
  powertrains: Powertrain[];
  pairs: Pair[];
  variants: Variant[];
  parameters: ParameterDef[];
  datasetVersion: string | null;
  missing: string[];
  catalogueError: string | null;
}

interface CatalogContextValue extends AsyncState<Catalog> {
  versions: DatasetVersion[];
  selectedVersion: string | null;
  selectVersion(version: string): void;
  versionsError: string | null;
  internalConfigured: boolean;
  internalAuthorized: boolean;
  authorizeInternal(token: string): Promise<boolean>;
}

const Ctx = createContext<CatalogContextValue | null>(null);
const PREFERRED_RESEARCH = "nexon-research-scenario-20261208";
const VERSION_KEY = "mobius.catalog-version";

function errorText(error: unknown): string {
  if (error instanceof ApiError && error.status === 403) return "Internal research access is not authorized. Sign in through the MOBIUS deployment to view draft catalogues.";
  return error instanceof Error ? error.message : "The catalogue could not be loaded.";
}

export function CatalogProvider({ children }: { children: ReactNode }) {
  const { source, internalConfigured, internalAuthorized, refreshReadiness } = useData();
  const versionsState = useAsync(async () => source?.datasetVersions ? source.datasetVersions() : [], [source]);
  const versions = useMemo(() => versionsState.data ?? [], [versionsState.data]);
  const [selectedVersion, setSelectedVersion] = useState<string | null>(null);

  useEffect(() => {
    if (!source || versionsState.loading || versionsState.error || !versions.length || selectedVersion) return;
    let remembered: string | null = null;
    try { remembered = window.sessionStorage.getItem(VERSION_KEY); } catch { /* storage is optional */ }
    const selected = versions.some((v) => v.label === remembered) ? remembered! :
      versions.some((v) => v.label === PREFERRED_RESEARCH) ? PREFERRED_RESEARCH :
      versions.find((v) => v.status !== "retired")?.label ?? versions[0].label;
    setSelectedVersion(selected);
  }, [source, versionsState.loading, versionsState.error, versions, selectedVersion]);

  const state = useAsync<Catalog>(async () => {
    if (!source) return new Promise<Catalog>(() => {});
    if (versionsState.error) return { segments: [], powertrains: [], pairs: [], variants: [], parameters: [], datasetVersion: null, missing: ["dataset versions"], catalogueError: errorText(versionsState.error) };
    const version = source.datasetVersions ? selectedVersion : undefined;
    if (source.datasetVersions && versionsState.loading) return new Promise<Catalog>(() => {});
    const [segments, powertrains, pairs] = await Promise.all([source.segments(), source.powertrains(), source.pairs()]);
    if (source.datasetVersions && !version) return { segments, powertrains, pairs, variants: [], parameters: [], datasetVersion: null, missing: [], catalogueError: null };
    const missing: string[] = [];
    let variants: Variant[] = [];
    let parameters: ParameterDef[] = [];
    let catalogueError: string | null = null;
    try { variants = await source.variants(undefined, version ?? undefined); }
    catch (error) { missing.push("variants"); catalogueError = errorText(error); }
    try { parameters = await source.parameters(version ?? undefined); }
    catch (error) { missing.push("parameters"); catalogueError ??= errorText(error); }
    return { segments, powertrains, pairs, variants, parameters, datasetVersion: version ?? variants[0]?.dataset_version ?? null, missing, catalogueError };
  }, [source, selectedVersion, versionsState.loading, versionsState.error]);

  const selectVersion = (version: string) => {
    setSelectedVersion(version);
    try { window.sessionStorage.setItem(VERSION_KEY, version); } catch { /* storage is optional */ }
  };
  const authorizeInternal = async (token: string) => {
    source?.setInternalToken?.(token);
    const authorized = await refreshReadiness();
    versionsState.reload();
    return authorized;
  };
  return <Ctx.Provider value={{ ...state, versions, selectedVersion, selectVersion, versionsError: versionsState.error ? errorText(versionsState.error) : null, internalConfigured, internalAuthorized, authorizeInternal }}>{children}</Ctx.Provider>;
}

export function useCatalog(): CatalogContextValue {
  const value = useContext(Ctx);
  if (!value) throw new Error("useCatalog outside CatalogProvider");
  return value;
}
