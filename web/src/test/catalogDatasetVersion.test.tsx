import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CatalogProvider, pickDefaultDatasetVersion, useCatalog } from "../context/CatalogContext";
import type { CanonicalReleaseStatus, DatasetVersion, ParameterDef, Variant } from "../api/types";
import { DataProvider } from "../context/DataContext";
import type { DataSource } from "../data/source";
import { ApiError, LiveSource } from "../data/source";

function Probe() {
  const catalog = useCatalog();
  return <output>{catalog.data?.datasetVersion ?? "loading"}</output>;
}

function RetryProbe() {
  const catalogue = useCatalog();
  return <>
    <output>{catalogue.error?.message ?? catalogue.data?.catalogueError ?? catalogue.data?.datasetVersion ?? "loading"}</output>
    <output>{catalogue.data?.parameters.map((parameter) => parameter.code).join(",")}</output>
    <button onClick={catalogue.reload}>Retry</button>
    <button onClick={() => catalogue.selectVersion("history")}>History</button>
  </>;
}

function version(label: string): DatasetVersion {
  return { id: label, label, created_at: "", published_at: null, status: "published" };
}

const canonical: CanonicalReleaseStatus = {
  canonical_release_enabled: true,
  active_release: {
    release_key: "canon-test",
    label: "Canonical",
    release_role: "candidate",
    is_active: false,
    dataset_version: "canonical",
    categories: {},
  },
  categories: [],
};

function catalogueSource() {
  return {
    ...new LiveSource(),
    mode: "live",
    datasetVersions: vi.fn(async () => [version("seed-v0.1"), version("history"), version("canonical")]),
    canonicalRelease: vi.fn(async () => canonical),
    segments: vi.fn(async () => []),
    powertrains: vi.fn(async () => []),
    pairs: vi.fn(async () => []),
    variants: vi.fn<DataSource["variants"]>(async () => []),
    parameters: vi.fn<DataSource["parameters"]>(async () => []),
  } satisfies DataSource;
}

describe("dataset-aware catalogue loading", () => {
  afterEach(() => {
    sessionStorage.removeItem("mobius.catalog-version");
    vi.unstubAllGlobals();
  });

  it("prefers current vehicle data to synthetic fixtures and retired versions", () => {
    const base = { created_at: "", published_at: null, status: "draft" } as const;
    const versions: DatasetVersion[] = [
      { ...base, id: "1", label: "fixture", is_synthetic: true, variant_count: 2, research_eligible: true },
      { ...base, id: "2", label: "archived", status: "retired", production_eligible: true },
      { ...base, id: "3", label: "vehicle-reference", variant_count: 1 },
    ];

    expect(pickDefaultDatasetVersion(versions)).toBe("vehicle-reference");
    expect(pickDefaultDatasetVersion(versions.slice(0, 1))).toBe("fixture");
  });

  it("sends the selected dataset version with live vehicle requests", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      expect(input).toBe("/api/api/v1/variants?subcategory=CAR_COMPACT_SUV&dataset_version=draft+%26+history");
      return new Response("[]", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    await new LiveSource("/api").variants("CAR_COMPACT_SUV", "draft & history");
  });

  it.each(["datasetVersions", "canonicalRelease", "canonicalAudit"] as const)(
    "applies the catalogue timeout to %s", async (endpoint) => {
      const controller = new AbortController();
      const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValueOnce(controller.signal);
      vi.stubGlobal("fetch", vi.fn((_input: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => reject(init.signal?.reason), { once: true });
        }),
      ));
      try {
        const pending = new LiveSource()[endpoint]();
        expect(timeout).toHaveBeenCalledWith(15_000);
        controller.abort();
        await expect(pending).rejects.toMatchObject({ code: "REQUEST_TIMEOUT" });
      } finally {
        timeout.mockRestore();
      }
    },
  );

  it("submits internal token through HttpOnly session login without long-lived headers", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      expect(input).toBe("/api/api/v1/internal/session");
      expect(init?.method).toBe("POST");
      expect(init?.credentials).toBe("same-origin");
      expect(init?.body).toBe(JSON.stringify({ token: "session-only-token" }));
      expect(new Headers(init?.headers).get("X-Mobius-Internal-Token")).toBeNull();
      return new Response(JSON.stringify({ authorized: true }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    const source = new LiveSource("/api");
    const login = await source.internalLogin?.("session-only-token");
    expect(login?.authorized).toBe(true);
    vi.unstubAllGlobals();
  });

  it("resolves versions before requesting matching vehicles and parameters", async () => {
    const order: string[] = [];
    let finishVehicles!: (variants: []) => void;
    const pendingVehicles = new Promise<[]>((resolve) => { finishVehicles = resolve; });
    const source = {
      mode: "live",
      datasetVersions: vi.fn(async () => {
        order.push("versions");
        return [
          { id: "1", label: "history", status: "draft", created_at: "", published_at: null },
          { id: "2", label: "authorized-research-fixture", research_eligible: true, status: "draft", created_at: "", published_at: null },
        ];
      }),
      segments: async () => [],
      powertrains: async () => [],
      pairs: async () => [],
      variants: vi.fn(async (_subcategory?: string, version?: string) => {
        order.push(`variants:${version}`);
        return pendingVehicles;
      }),
      parameters: vi.fn(async (version?: string) => {
        order.push(`parameters:${version}`);
        return [];
      }),
      coverage: async () => ({ variant_id: "", complete: true, gaps: [] }),
    } as unknown as DataSource;
    render(<DataProvider source={source}><CatalogProvider><Probe /></CatalogProvider></DataProvider>);
    await waitFor(() => expect(source.parameters).toHaveBeenCalledWith("authorized-research-fixture"));
    expect(screen.getByText("loading")).toBeInTheDocument();
    finishVehicles([]);
    await screen.findByText("authorized-research-fixture");
    expect(order[0]).toBe("versions");
    expect(order).toContain("variants:authorized-research-fixture");
    expect(order).toContain("parameters:authorized-research-fixture");
    expect(source.variants).toHaveBeenCalledWith(undefined, "authorized-research-fixture");
  });
  it.each(["datasetVersions", "canonicalRelease"] as const)(
    "recovers from a %s timeout without issuing fallback requests", async (endpoint) => {
      sessionStorage.setItem("mobius.catalog-version", "seed-v0.1");
      const source = catalogueSource();
      source[endpoint].mockRejectedValueOnce(new ApiError(0, "REQUEST_TIMEOUT", "The catalogue timed out."));
      render(<DataProvider source={source}><CatalogProvider><RetryProbe /></CatalogProvider></DataProvider>);
      await screen.findByText("The catalogue timed out.");
      expect(source.variants).not.toHaveBeenCalled();
      expect(source.parameters).not.toHaveBeenCalled();
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
      await screen.findByText("canonical");
      expect(source.variants).toHaveBeenCalledExactlyOnceWith(undefined, "canonical");
      expect(source.parameters).toHaveBeenCalledExactlyOnceWith("canonical");
    },
  );

  it("waits for canonical configuration and ignores a late response after a dataset switch", async () => {
    const source = catalogueSource();
    let finishCanonical!: (status: CanonicalReleaseStatus) => void;
    let finishVehicles!: (vehicles: Variant[]) => void;
    source.canonicalRelease.mockReturnValueOnce(new Promise((resolve) => { finishCanonical = resolve; }));
    source.variants.mockReturnValueOnce(new Promise((resolve) => { finishVehicles = resolve; }));
    render(<DataProvider source={source}><CatalogProvider><RetryProbe /></CatalogProvider></DataProvider>);
    await waitFor(() => expect(source.datasetVersions).toHaveBeenCalled());
    expect(source.variants).not.toHaveBeenCalled();

    await act(async () => finishCanonical(canonical));
    await waitFor(() => expect(source.parameters).toHaveBeenCalledWith("canonical"));
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    await screen.findByText("history");
    await act(async () => finishVehicles([]));
    expect(screen.getByText("history")).toBeInTheDocument();
  });

  it("rejects parameters from a different dataset and retries the selected catalogue", async () => {
    const source = catalogueSource();
    source.parameters.mockResolvedValueOnce([{ code: "stale", dataset_version: "seed-v0.1" } as ParameterDef]);
    render(<DataProvider source={source}><CatalogProvider><RetryProbe /></CatalogProvider></DataProvider>);
    await screen.findByText("The parameter catalogue returned a different dataset version.");
    expect(screen.queryByText("stale")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByText("canonical");
    expect(source.parameters.mock.calls).toEqual([["canonical"], ["canonical"]]);
  });

  it("offers only the canonical dataset in the operation and preserves historical browsing", async () => {
    const source = catalogueSource();
    const browse = (operationalOnly: boolean) => (
      <DataProvider source={source}>
        <CatalogProvider operationalOnly={operationalOnly}><RetryProbe /></CatalogProvider>
      </DataProvider>
    );
    const { rerender } = render(browse(false));
    await screen.findByText("canonical");
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    await screen.findByText("history");

    rerender(browse(true));
    await screen.findByText("canonical");
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(screen.getByText("canonical")).toBeInTheDocument();

    rerender(browse(false));
    await screen.findByText("history");
  });

});
