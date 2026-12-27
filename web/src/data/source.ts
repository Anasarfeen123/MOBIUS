import type { OwnerCatalogueData } from "../pages/database/OwnerCatalogue";
// One interface, three implementations: LIVE (/api/v1), CACHED (/cache/*.json snapshots of
// verified runs), ILLUSTRATIVE (in-browser fixtures). See docs/design/13_Decisions.md.
import type {
  ApiErrorBody,
  CanonicalCategorySummary,
  CanonicalReleaseStatus,
  CatalogObservation,
  CatalogPage,
  CatalogProcess,
  Comparison,
  Coverage,
  ValidationMode,
  DataMode,
  CompositionPage,
  CorrectionPage,
  SourceDifferencePage,
  DatasetDifference,
  DatasetVersion,
  Health,
  Pair,
  ParameterDef,
  Powertrain,
  PublicSnapshot,
  Run,
  RunCreate,
  RunResult,
  SourceRef,
  Scenario,
  Segment,
  Tornado,
  Variant,
} from "../api/types";

import { publicResult } from "../lib/disclosure";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface InternalSessionStatus {
  configured: boolean;
  token_required: boolean;
  authorized: boolean;
  research_characterisation_enabled?: boolean;
}

export interface DataSource {
  readonly mode: DataMode;
  health(): Promise<Health>;
  segments(): Promise<Segment[]>;
  powertrains(): Promise<Powertrain[]>;
  pairs(): Promise<Pair[]>;
  variants(subcategory?: string, datasetVersion?: string): Promise<Variant[]>;
  parameters(datasetVersion?: string): Promise<ParameterDef[]>;
  processes?(datasetVersion: string, filters: { q: string; category: string; verification: string; sort: string; cursor: string }): Promise<CatalogPage<CatalogProcess>>;
  observations?(datasetVersion: string, processId: string, cursor: string): Promise<CatalogPage<CatalogObservation>>;
  /** Dataset versions held by the database, newest first (LIVE only). */
  datasetVersions?(): Promise<DatasetVersion[]>;
  /** Composition lines and mass balance of one variant, paginated by cursor (LIVE only). */
  composition?(variantId: string, cursor?: string): Promise<CompositionPage>;
  /** Record counts that differ from the parent version, or from `baseId` (LIVE only). */
  datasetDifferences?(versionId: string, baseId?: string): Promise<DatasetDifference>;
  /** Correction summaries; authorized research only (LIVE only). */
  corrections?(datasetVersion?: string, cursor?: string): Promise<CorrectionPage>;
  /** Stored parameter and exchange changes across a correction's version pair; authorized research only. */
  correctionSourceDifferences?(correctionId: string, cursor?: string): Promise<SourceDifferencePage>;
  coverage(variantId: string, scenario?: Scenario, datasetVersion?: string): Promise<Coverage>;
  createRun(body: RunCreate): Promise<Run>;
  rerun?(runId: string): Promise<Run>;
  run(id: string): Promise<Run>;
  result(runId: string): Promise<RunResult>;
  publicSnapshot?(runId: string): Promise<PublicSnapshot>;
  compare(runIds: [string, string]): Promise<Comparison>;
  tornado(runIds: [string, string]): Promise<Tornado>;
  sourceDetail?(id: string): Promise<SourceRef>;
  historicalRuns?(): Promise<Pick<Run, "id" | "dataset_version">[]>;
  internalSessionStatus?(): Promise<InternalSessionStatus>;
  internalLogin?(token: string): Promise<{ authorized: boolean }>;
  internalLogout?(): Promise<{ authorized: boolean }>;
  canonicalRelease?(): Promise<CanonicalReleaseStatus>;
  categories?(): Promise<CanonicalCategorySummary[]>;
  canonicalAudit?(mode?: ValidationMode): Promise<Record<string, unknown>>;
}

const SAFE_ERRORS: Record<string, string> = {
  RUN_FAILED: "The calculation failed.",
  RUN_NOT_READY: "This run is still pending. Check again shortly.",
  RUN_PENDING: "This run is still pending. Check again shortly.",
  RUN_NOT_FINISHED: "This run has not finished yet.",
  SOURCE_REQUIRED: "Required evidence is missing or its licence restricts disclosure.",
  ENGINE_UNAVAILABLE: "The calculation engine is unavailable.",
  VALIDATION_ERROR: "The API could not validate the request.",
  INTERNAL_ACCESS_DENIED: "This needs internal research access. If you were signed in, your research session has ended.",
};

/** Fired when the API refuses research access, so a session the server no longer accepts is noticed. */
export const RESEARCH_DENIED_EVENT = "mobius:research-denied";

const BASE = import.meta.env.VITE_API_BASE ?? "";
/** Where a second, synthetic-only API answers (the labelled demo dataset), when one is deployed. */
export const DEMO_BASE = import.meta.env.VITE_DEMO_API_BASE ?? "/demo-api";

/** Waits before repeating a read the host dropped (API restarting or waking). */
const RETRY_MS = import.meta.env.MODE === "test" ? [] : [1_500, 4_000, 8_000];

async function http<T>(path: string, init?: RequestInit, base = BASE): Promise<T> {
  // Only reads are repeated: a POST may already have created a run. /health has its own wake-up loop.
  const waits = (init?.method ?? "GET") === "GET" && path !== "/health" ? RETRY_MS : [];
  let res: Response;
  let body: ApiErrorBody | null = null;
  for (let attempt = 0; ; attempt++) {
    try {
      res = await fetch(`${base}${path}`, {
        ...init,
        credentials: init?.credentials ?? "same-origin",
        cache: "no-store",
        headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
      });
    } catch {
      // A reset connection is as brief as a proxy 502; a cancelled request is not repeated.
      if (attempt < waits.length && !init?.signal?.aborted) {
        await new Promise((r) => setTimeout(r, waits[attempt]));
        continue;
      }
      throw new ApiError(0, "NETWORK_ERROR", "The MOBIUS API could not be reached.");
    }
    if (res.ok) break;
    body = (await res.json().catch(() => null)) as ApiErrorBody | null;
    // A 502-504 without a MOBIUS error code comes from the proxy, not from the API's own answer.
    const dropped = res.status >= 502 && res.status <= 504 && !body?.error?.code;
    if (!dropped || attempt >= waits.length || init?.signal?.aborted) break;
    await new Promise((r) => setTimeout(r, waits[attempt]));
  }
  if (!res.ok) {
    const code = body?.error?.code ?? (res.status === 404 ? "NOT_AVAILABLE" : "HTTP_ERROR");
    const safeCode = Object.hasOwn(SAFE_ERRORS, code) || code === "NOT_AVAILABLE" ? code : "HTTP_ERROR";
    if (safeCode === "INTERNAL_ACCESS_DENIED" && typeof window !== "undefined") window.dispatchEvent(new Event(RESEARCH_DENIED_EVENT));
    const msg = safeCode === "INTERNAL_ACCESS_DENIED" ? SAFE_ERRORS[safeCode]
      : res.status === 401 || res.status === 403
      ? "Access to this resource is restricted."
      : SAFE_ERRORS[safeCode] ?? (res.status === 404 ? "This resource is unavailable." : "The MOBIUS API could not complete the request.");
    throw new ApiError(res.status, safeCode, msg);
  }
  return (await res.json()) as T;
}

/** How long one coverage answer is shared between the steps that show it. */
const COVERAGE_TTL_MS = 60_000;

export class LiveSource implements DataSource {
  readonly mode = "live" as const;
  /** `base` picks the API: the default one, or the demo API (`DEMO_BASE`) that serves only synthetic data. */
  constructor(readonly base: string = BASE, private readonly anonymous = false) {}
  private readonly coverageChecks = new Map<string, { at: number; result: Promise<Coverage> }>();
  withSessionCredentials(): LiveSource {
    return this.anonymous ? new LiveSource(this.base) : this;
  }
  private get = <T,>(path: string, init?: RequestInit) => http<T>(path, { ...init, credentials: this.anonymous ? "omit" : "same-origin" }, this.base);
  private getWithDeadline = async <T,>(path: string, timeoutMs: number): Promise<T> => {
    const signal = AbortSignal.timeout(timeoutMs);
    try {
      return await this.get<T>(path, { signal });
    } catch (error) {
      if (signal.aborted) {
        throw new ApiError(0, "REQUEST_TIMEOUT", "The MOBIUS API took too long to respond.");
      }
      throw error;
    }
  };
  private catalogue = <T,>(path: string) => this.getWithDeadline<T>(path, 15_000);
  sourceDetail = (id: string) => this.get<SourceRef>(`/api/v1/sources/${encodeURIComponent(id)}`);
  health = (timeoutMs = 12_000) => this.getWithDeadline<Health>("/health", timeoutMs);
  segments = () => this.catalogue<Segment[]>("/api/v1/taxonomy/segments");
  powertrains = () => this.catalogue<Powertrain[]>("/api/v1/taxonomy/powertrains");
  pairs = () => this.catalogue<Pair[]>("/api/v1/taxonomy/pairs");
  variants = (sub?: string, datasetVersion?: string) => {
    const q = new URLSearchParams();
    if (sub) q.set("subcategory", sub);
    if (datasetVersion) q.set("dataset_version", datasetVersion);
    const qs = q.toString();
    return this.catalogue<Variant[]>(`/api/v1/variants${qs ? `?${qs}` : ""}`);
  };
  datasetVersions = () => this.catalogue<DatasetVersion[]>("/api/v1/dataset-versions");
  composition = (variantId: string, cursor?: string) =>
    this.get<CompositionPage>(`/api/v1/variants/${encodeURIComponent(variantId)}/composition${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
  datasetDifferences = (versionId: string, baseId?: string) =>
    this.get<DatasetDifference>(`/api/v1/dataset-versions/${encodeURIComponent(versionId)}/differences${baseId ? `?base_id=${encodeURIComponent(baseId)}` : ""}`);
  corrections = (datasetVersion?: string, cursor?: string) => {
    const q = new URLSearchParams();
    if (datasetVersion) q.set("dataset_version", datasetVersion);
    if (cursor) q.set("cursor", cursor);
    const qs = q.toString();
    return this.get<CorrectionPage>(`/api/v1/corrections${qs ? `?${qs}` : ""}`);
  };
  correctionSourceDifferences = (correctionId: string, cursor?: string) =>
    this.get<SourceDifferencePage>(`/api/v1/corrections/${encodeURIComponent(correctionId)}/source-differences${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
  processes: NonNullable<DataSource["processes"]> = (version, filters) => {
    const q = new URLSearchParams({ dataset_version: version });
    for (const [key, value] of Object.entries(filters)) if (value) q.set(key, value);
    return this.get<CatalogPage<CatalogProcess>>(`/api/v1/processes?${q}`);
  };
  observations: NonNullable<DataSource["observations"]> = async (version, processId, cursor) => {
    const q = new URLSearchParams({ dataset_version: version, process_id: processId });
    if (cursor) q.set("cursor", cursor);
    const page = await this.get<CatalogPage<CatalogObservation>>(`/api/v1/observations?${q}`);
    return { ...page, items: page.items.filter((row) => row.dataset_version === version && row.process_id === processId).map((row) => {
      if (!row.withheld && row.may_redistribute_values === true && row.source?.may_redistribute_values !== false) return row;
      const s = row.source;
      return { ...row, value: null, withheld: "Source licence restricts redistribution.", source: s && {
        id: s.id, citation_key: s.citation_key, licence_code: s.licence_code, title: "", locator: "",
      } };
    }) };
  };
  parameters = async (version?: string) =>
    (await this.catalogue<ParameterDef[]>(`/api/v1/parameters${version ? `?dataset_version=${encodeURIComponent(version)}` : ""}`))
      .map((p) => {
        const source = p.source;
        if (source?.may_redistribute_values === false) return {
          ...p, withheld: "Licence restricts redistribution", label: p.code, base: null, low: null, high: null,
          why: "Value withheld by source licence", note: undefined, quality: null,
          source: { id: source.id, citation_key: source.citation_key, licence_code: source.licence_code, title: "", locator: "" },
        };
        return p.withheld
          ? { ...p, base: null, low: null, high: null, source: source && { ...source, locator: "" } }
          : p;
      });
  coverage = (id: string, scenario?: Scenario, datasetVersion?: string) => {
    const query = new URLSearchParams();
    if (scenario) query.set("scenario", JSON.stringify(scenario));
    if (datasetVersion) query.set("dataset_version", datasetVersion);
    const path = `/api/v1/variants/${encodeURIComponent(id)}/coverage${query.size ? `?${query}` : ""}`;
    // The steps ask for the same check several times, and each one takes seconds on the server.
    const known = this.coverageChecks.get(path);
    if (known && Date.now() - known.at < COVERAGE_TTL_MS) return known.result;
    const result = this.get<Coverage>(path);
    this.coverageChecks.set(path, { at: Date.now(), result });
    // A failed check is never kept, so Retry asks again.
    result.catch(() => { if (this.coverageChecks.get(path)?.result === result) this.coverageChecks.delete(path); });
    return result;
  };
  createRun = (body: RunCreate) => this.get<Run>("/api/v1/runs", { method: "POST", body: JSON.stringify(body) });
  rerun = (id: string) => this.get<Run>(`/api/v1/runs/${encodeURIComponent(id)}/rerun`, { method: "POST" });
  run = (id: string) => this.get<Run>(`/api/v1/runs/${encodeURIComponent(id)}`);
  historicalRuns = async () => (
    await http<{ items: Pick<Run, "id" | "dataset_version">[] }>(
      "/api/v1/runs?limit=25", { credentials: "omit" }, this.base,
    )
  ).items;
  publicSnapshot = (id: string) => http<PublicSnapshot>(
    `/api/v1/runs/${encodeURIComponent(id)}/snapshot`, { credentials: "omit" }, this.base,
  );
  result = (id: string) => this.get<RunResult>(`/api/v1/runs/${encodeURIComponent(id)}/results`);
  compare = (ids: [string, string]) =>
    this.get<Comparison>("/api/v1/comparisons", { method: "POST", body: JSON.stringify({ run_ids: ids }) });
  tornado = (ids: [string, string]) =>
    this.get<Tornado>("/api/v1/sensitivity/tornado", { method: "POST", body: JSON.stringify({ run_ids: ids }) });
  ownerCatalogue = (token: string) => this.get<OwnerCatalogueData>("/api/v1/internal/owner-catalogue", {
    headers: { "X-Mobius-Owner-Token": token },
  });
  internalSessionStatus = () => this.get<InternalSessionStatus>("/api/v1/internal/session");
  internalLogin = (token: string) =>
    http<{ authorized: boolean }>("/api/v1/internal/session", { method: "POST", body: JSON.stringify({ token }) }, this.base);
  internalLogout = () => http<{ authorized: boolean }>("/api/v1/internal/session", { method: "DELETE" }, this.base);
  canonicalRelease = () => this.catalogue<CanonicalReleaseStatus>("/api/v1/canonical-release");
  categories = () => this.get<CanonicalCategorySummary[]>("/api/v1/categories");
  canonicalAudit = (mode: ValidationMode = "HACKATHON") =>
    this.catalogue<Record<string, unknown>>(`/api/v1/audit/canonical?mode=${encodeURIComponent(mode)}`);
}

/** Read-only replay of verified run snapshots. Never calculates (ADR 0003). */
export interface CacheIndex {
  disclosure_scope: "public";
  generated_at: string;
  dataset_version: string;
  segments: Segment[];
  powertrains: Powertrain[];
  pairs: Pair[];
  variants: Variant[];
  parameters: ParameterDef[];
  runs: Run[];
  comparisons: { run_ids: [string, string]; file: string; tornado_file?: string }[];
}

export class CachedSource implements DataSource {
  readonly mode = "cached" as const;
  private index: Promise<CacheIndex>;

  constructor(base = "/cache") {
    this.base = base;
    this.index = fetch(`${base}/index.json`).then(async (r) => {
      if (!r.ok) throw new ApiError(r.status, "CACHE_EMPTY", "This build has no packaged cached runs. CACHED mode replays verified runs captured from LIVE; none are packaged yet. Use LIVE mode when the API is reachable.");
      const index = await r.json() as CacheIndex;
      if (index.disclosure_scope !== "public") throw new ApiError(403, "CACHE_RESTRICTED", "This cache has no public redistribution approval.");
      return index;
    });
    // Callers see the rejection when they await; avoid an unhandled rejection meanwhile.
    this.index.catch(() => undefined);
  }
  private base: string;

  private async file<T>(name: string): Promise<T> {
    const r = await fetch(`${this.base}/${name}`);
    if (!r.ok) throw new ApiError(r.status, "CACHE_MISS", `Cached file ${name} not found.`);
    return (await r.json()) as T;
  }

  async health(): Promise<Health> {
    return { status: "degraded", version: "cached", database: false, engine: "openlca-ipc", engine_reachable: false };
  }
  segments = async () => (await this.index).segments;
  powertrains = async () => (await this.index).powertrains;
  pairs = async () => (await this.index).pairs;
  variants = async (sub?: string, version?: string) =>
    (await this.index).variants.filter((v) => (!sub || v.subcategory_code === sub) && (!version || v.dataset_version === version));
  parameters = async (version?: string) => {
    const idx = await this.index;
    return version ? idx.parameters.filter((p) => !p.dataset_version || p.dataset_version === version) : idx.parameters;
  };
  // Snapshots store no coverage check; reporting "complete" here would claim what was never checked.
  async coverage(): Promise<Coverage> {
    throw new ApiError(404, "NOT_AVAILABLE", "Coverage checks need the LIVE API. Cached snapshots do not store them.");
  }
  async createRun(): Promise<Run> {
    throw new ApiError(409, "CACHED_READ_ONLY", "CACHED mode replays stored runs only. New calculations need the LIVE stack.");
  }
  async run(id: string): Promise<Run> {
    const r = (await this.index).runs.find((x) => x.id === id);
    if (!r) throw new ApiError(404, "CACHE_MISS", `Run ${id} is not in the cache.`);
    return r;
  }
  historicalRuns = async () => (await this.index).runs.filter((run) => run.status === "succeeded");
  result = async (id: string) => {
    await this.run(id);
    const result = await this.file<RunResult>(`runs/${encodeURIComponent(id)}.json`);
    if (!publicResult(result) || result.illustrative) throw new ApiError(403, "CACHE_RESTRICTED", "This result is unavailable in the public cache.");
    return { ...result, mode: "cached" as const };
  };
  async compare(ids: [string, string]): Promise<Comparison> {
    const c = (await this.index).comparisons.find((x) => x.run_ids.every((r) => ids.includes(r)));
    if (!c) throw new ApiError(404, "CACHE_MISS", "This comparison is not in the cache.");
    return this.file<Comparison>(c.file);
  }
  async tornado(ids: [string, string]): Promise<Tornado> {
    const c = (await this.index).comparisons.find((x) => x.run_ids.every((r) => ids.includes(r)));
    if (!c?.tornado_file) throw new ApiError(404, "CACHE_MISS", "No cached sensitivity for this comparison.");
    return this.file<Tornado>(c.tornado_file);
  }
}
