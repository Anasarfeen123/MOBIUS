// One interface, three implementations: LIVE (/api/v1), CACHED (/cache/*.json snapshots of
// verified runs), ILLUSTRATIVE (in-browser fixtures). See docs/design/13_Decisions.md.
import type {
  ApiErrorBody,
  Comparison,
  Coverage,
  DataMode,
  DatasetVersion,
  Health,
  Pair,
  ParameterDef,
  Powertrain,
  Run,
  RunCreate,
  RunResult,
  Scenario,
  Segment,
  Tornado,
  Variant,
} from "../api/types";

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
  /** Dataset versions held by the database, newest first (LIVE only). */
  datasetVersions?(): Promise<DatasetVersion[]>;
  coverage(variantId: string, scenario?: Scenario): Promise<Coverage>;
  createRun(body: RunCreate): Promise<Run>;
  rerun?(runId: string): Promise<Run>;
  run(id: string): Promise<Run>;
  result(runId: string): Promise<RunResult>;
  compare(runIds: [string, string]): Promise<Comparison>;
  tornado(runIds: [string, string]): Promise<Tornado>;
  internalSessionStatus?(): Promise<InternalSessionStatus>;
  internalLogin?(token: string): Promise<{ authorized: boolean }>;
  internalLogout?(): Promise<{ authorized: boolean }>;
}

const BASE = import.meta.env.VITE_API_BASE ?? "";
/** Where a second, synthetic-only API answers (the labelled demo dataset), when one is deployed. */
export const DEMO_BASE = import.meta.env.VITE_DEMO_API_BASE ?? "/demo-api";

async function http<T>(path: string, init?: RequestInit, base = BASE): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${base}${path}`, {
      ...init,
      credentials: "same-origin",
      headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "The MOBIUS API could not be reached.");
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as ApiErrorBody | null;
    const code = body?.error?.code ?? (res.status === 404 ? "NOT_AVAILABLE" : "HTTP_ERROR");
    const msg =
      body?.error?.message ??
      (res.status === 404 ? `${path} is not available on this API yet.` : res.statusText || "Request failed");
    throw new ApiError(res.status, code, msg);
  }
  return (await res.json()) as T;
}

export class LiveSource implements DataSource {
  readonly mode = "live" as const;
  /** `base` picks the API: the default one, or the demo API (`DEMO_BASE`) that serves only synthetic data. */
  constructor(readonly base: string = BASE) {}
  private get = <T,>(path: string, init?: RequestInit) => http<T>(path, init, this.base);
  health = () => this.get<Health>("/health");
  segments = () => this.get<Segment[]>("/api/v1/taxonomy/segments");
  powertrains = () => this.get<Powertrain[]>("/api/v1/taxonomy/powertrains");
  pairs = () => this.get<Pair[]>("/api/v1/taxonomy/pairs");
  variants = (sub?: string, datasetVersion?: string) => {
    const q = new URLSearchParams();
    if (sub) q.set("subcategory", sub);
    if (datasetVersion) q.set("dataset_version", datasetVersion);
    const qs = q.toString();
    return this.get<Variant[]>(`/api/v1/variants${qs ? `?${qs}` : ""}`);
  };
  datasetVersions = () => this.get<DatasetVersion[]>("/api/v1/dataset-versions");
  parameters = (version?: string) =>
    this.get<ParameterDef[]>(`/api/v1/parameters${version ? `?dataset_version=${encodeURIComponent(version)}` : ""}`);
  coverage = (id: string, scenario?: Scenario) =>
    this.get<Coverage>(`/api/v1/variants/${encodeURIComponent(id)}/coverage${scenario ? `?scenario=${encodeURIComponent(JSON.stringify(scenario))}` : ""}`);
  createRun = (body: RunCreate) => this.get<Run>("/api/v1/runs", { method: "POST", body: JSON.stringify(body) });
  rerun = (id: string) => this.get<Run>(`/api/v1/runs/${encodeURIComponent(id)}/rerun`, { method: "POST" });
  run = (id: string) => this.get<Run>(`/api/v1/runs/${encodeURIComponent(id)}`);
  result = (id: string) => this.get<RunResult>(`/api/v1/runs/${encodeURIComponent(id)}/results`);
  compare = (ids: [string, string]) =>
    this.get<Comparison>("/api/v1/comparisons", { method: "POST", body: JSON.stringify({ run_ids: ids }) });
  tornado = (ids: [string, string]) =>
    this.get<Tornado>("/api/v1/sensitivity/tornado", { method: "POST", body: JSON.stringify({ run_ids: ids }) });
  internalSessionStatus = () => this.get<InternalSessionStatus>("/api/v1/internal/session");
  internalLogin = (token: string) =>
    this.get<{ authorized: boolean }>("/api/v1/internal/session", { method: "POST", body: JSON.stringify({ token }) });
  internalLogout = () => this.get<{ authorized: boolean }>("/api/v1/internal/session", { method: "DELETE" });
}

/** Read-only replay of verified run snapshots. Never calculates (ADR 0003). */
export interface CacheIndex {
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
      if (!r.ok) throw new ApiError(r.status, "CACHE_EMPTY", "No cached runs are available.");
      return (await r.json()) as CacheIndex;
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
  async coverage(variantId: string): Promise<Coverage> {
    return { variant_id: variantId, complete: true, gaps: [] };
  }
  async createRun(): Promise<Run> {
    throw new ApiError(409, "CACHED_READ_ONLY", "CACHED mode replays stored runs only. New calculations need the LIVE stack.");
  }
  async run(id: string): Promise<Run> {
    const r = (await this.index).runs.find((x) => x.id === id);
    if (!r) throw new ApiError(404, "CACHE_MISS", `Run ${id} is not in the cache.`);
    return r;
  }
  result = (id: string) => this.file<RunResult>(`runs/${id}.json`);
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
