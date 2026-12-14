import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CatalogProvider, pickDefaultDatasetVersion, useCatalog } from "../context/CatalogContext";
import type { DatasetVersion } from "../api/types";
import { DataProvider } from "../context/DataContext";
import type { DataSource } from "../data/source";
import { LiveSource } from "../data/source";

function Probe() {
  const catalog = useCatalog();
  return <output>{catalog.data?.datasetVersion ?? "loading"}</output>;
}

describe("dataset-aware catalogue loading", () => {
  afterEach(() => vi.unstubAllGlobals());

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

  it("reports a stalled live catalogue request as a timeout", async () => {
    const controller = new AbortController();
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValueOnce(controller.signal);
    vi.stubGlobal("fetch", vi.fn((_input: RequestInfo | URL, init?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(init.signal?.reason), { once: true });
      }),
    ));
    try {
      const pending = new LiveSource().datasetVersions();
      expect(timeout).toHaveBeenCalledWith(15_000);
      controller.abort();
      await expect(pending).rejects.toMatchObject({ code: "REQUEST_TIMEOUT" });
    } finally {
      timeout.mockRestore();
    }
  });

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
});
