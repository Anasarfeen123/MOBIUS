import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CatalogProvider, useCatalog } from "../context/CatalogContext";
import { DataProvider } from "../context/DataContext";
import type { DataSource } from "../data/source";
import { LiveSource } from "../data/source";

function Probe() {
  const catalog = useCatalog();
  return <output>{catalog.data?.datasetVersion ?? "loading"}</output>;
}

describe("dataset-aware catalogue loading", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends the selected dataset version with live vehicle requests", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      expect(input).toBe("/api/api/v1/variants?subcategory=CAR_COMPACT_SUV&dataset_version=draft+%26+history");
      return new Response("[]", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    await new LiveSource("/api").variants("CAR_COMPACT_SUV", "draft & history");
  });

  it("sends internal credentials only from runtime session input", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      expect(input).toBe("/api/api/v1/dataset-versions");
      expect(new Headers(init?.headers).get("X-Mobius-Internal-Token")).toBe("session-only-token");
      return new Response("[]", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    const source = new LiveSource("/api");
    source.setInternalToken?.("session-only-token");
    await source.datasetVersions?.();
    vi.unstubAllGlobals();
  });

  it("resolves versions before requesting matching vehicles and parameters", async () => {
    const order: string[] = [];
    const source = {
      mode: "live",
      datasetVersions: vi.fn(async () => {
        order.push("versions");
        return [
          { id: "1", label: "history", status: "draft", created_at: "", published_at: null },
          { id: "2", label: "nexon-research-scenario-20261208", status: "draft", created_at: "", published_at: null },
        ];
      }),
      segments: async () => [],
      powertrains: async () => [],
      pairs: async () => [],
      variants: vi.fn(async (_subcategory?: string, version?: string) => {
        order.push(`variants:${version}`);
        return [];
      }),
      parameters: vi.fn(async (version?: string) => {
        order.push(`parameters:${version}`);
        return [];
      }),
      coverage: async () => ({ variant_id: "", complete: true, gaps: [] }),
    } as unknown as DataSource;
    render(<DataProvider source={source}><CatalogProvider><Probe /></CatalogProvider></DataProvider>);
    await waitFor(() => expect(screen.getByText("nexon-research-scenario-20261208")).toBeInTheDocument());
    expect(order[0]).toBe("versions");
    expect(order).toContain("variants:nexon-research-scenario-20261208");
    expect(order).toContain("parameters:nexon-research-scenario-20261208");
    expect(source.variants).toHaveBeenCalledWith(undefined, "nexon-research-scenario-20261208");
  });
});
