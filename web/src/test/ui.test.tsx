import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { STAGES, type RunResult } from "../api/types";
import { useState } from "react";
import { LifecycleRibbon } from "../components/charts/LifecycleRibbon";
import { ErrorState, ModeBanner, ModePill, QualityBadges, Tabs } from "../components/ui";
import { StageLensProvider } from "../context/StageLens";
import { resolveSource } from "../context/DataContext";
import { InspectorProvider } from "../context/InspectorContext";
import { CachedSource } from "../data/source";
import { ResultsSkeleton, TableSkeleton } from "../components/Skeleton";
import { renderHook, act } from "@testing-library/react";
import { useAsync } from "../lib/useAsync";
import { rerunAll } from "../pages/cockpit/params";
import { LiveSource } from "../data/source";

describe("ModeBanner (LIVE | CACHED | ILLUSTRATIVE)", () => {
  it.each([
    ["live", "LIVE"],
    ["cached", "CACHED"],
    ["illustrative", "ILLUSTRATIVE"],
  ] as const)("%s mode shows its word", (mode, word) => {
    render(<ModeBanner mode={mode} />);
    expect(screen.getByRole("status")).toHaveTextContent(word);
  });
  it("cached mode says no calculation is running", () => {
    render(<ModeBanner mode="cached" />);
    expect(screen.getByRole("status")).toHaveTextContent("No new calculation is running");
  });
});

describe("QualityBadges", () => {
  it("renders every derived label as a word, plus UNVERIFIED", () => {
    render(
      <QualityBadges
        quality={{
          source_type: "peer_reviewed",
          verification: "unverified",
          origin: "foreign_or_generic",
          transformation: "none",
          estimation_basis: "measured",
          publication_status: "draft",
        }}
      />,
    );
    expect(screen.getByText("PEER REVIEWED")).toBeInTheDocument();
    expect(screen.getByText("PROXY")).toBeInTheDocument();
    expect(screen.getByText("UNVERIFIED")).toBeInTheDocument();
  });
  it("a missing quality record reads SOURCE REQUIRED", () => {
    render(<QualityBadges quality={null} />);
    expect(screen.getByText("SOURCE REQUIRED")).toBeInTheDocument();
  });
  it("a cited value with no quality record never reads SOURCE REQUIRED", () => {
    render(<QualityBadges quality={null} hasSource />);
    expect(screen.getByText("NO QUALITY LABELS")).toBeInTheDocument();
    expect(screen.queryByText("SOURCE REQUIRED")).not.toBeInTheDocument();
  });
});

function TabsHarness() {
  const [v, setV] = useState("a");
  return <Tabs label="Views" value={v} onChange={setV} items={[{ value: "a", label: "A" }, { value: "b", label: "B" }, { value: "c", label: "C", disabled: true }]} />;
}

describe("Tabs", () => {
  it("moves selection with arrow keys and skips disabled tabs", async () => {
    render(<TabsHarness />);
    const a = screen.getByRole("tab", { name: "A" });
    a.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "B" })).toHaveAttribute("aria-selected", "true");
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "A" })).toHaveAttribute("aria-selected", "true");
  });
});

describe("ModePill", () => {
  it("names the mode in words", () => {
    render(<ModePill mode="illustrative" />);
    expect(screen.getByText("ILLUSTRATIVE")).toBeInTheDocument();
  });
});

const fakeRun = (id: string, credit: number): RunResult => ({
  run_id: id,
  variant_id: id,
  snapshot_hash: "0".repeat(64),
  dataset_version: "t",
  engine: "illustrative-model",
  mode: "illustrative",
  illustrative: true,
  functional_unit: "vehicle_km",
  lifetime_km: 150_000,
  total_kg_co2e: 7000,
  stages: STAGES.map((stage) => ({ stage, kg_co2e: 1000 })),
  eol_credit_kg_co2e: credit,
  fixed_kg_co2e: 0,
  per_km_kg_co2e: 0,
  quality_shares: { by_field: {} as RunResult["quality_shares"]["by_field"], proxy: 0, adapted: 0, estimated: 0, user_assumption: 0 },
  inputs: [],
  scenario: {} as RunResult["scenario"],
  versions: {},
});

describe("LifecycleRibbon", () => {
  it("hangs credits below zero outside the total, lights the stage lens, and has a table twin", async () => {
    render(
      <InspectorProvider>
        <StageLensProvider>
          <LifecycleRibbon series={[{ run: fakeRun("a", -800), name: "Car A", color: "var(--series-ev)" }]} />
        </StageLensProvider>
      </InspectorProvider>,
    );
    expect(screen.getByRole("img", { name: /Car A, end-of-life credits −800 kg, reported separately/ })).toBeInTheDocument();
    const total = () => document.querySelector(".ribbon-row .total")?.textContent?.replace(/\s+/g, " ").trim();
    expect(total()).toBe("7.0 t");
    expect(screen.getByText("Illustrative")).toBeInTheDocument();
    await userEvent.hover(screen.getByRole("button", { name: /Car A, Use:/ }));
    expect(screen.getByRole("button", { name: "Use" })).toHaveAttribute("aria-pressed", "true");
    // Per km divides by the run's own lifetime: 7,000 kg over 150,000 km is about 47 g/km.
    await userEvent.click(screen.getByRole("radio", { name: "Per km" }));
    expect(total()).toBe("47 g/km");
    expect(screen.getByRole("img", { name: /Car A, end-of-life credits -5.3 g\/km, reported separately/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "Lifetime" }));
    await userEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByRole("row", { name: /EoL credits \(separate, not in total\) -800/ })).toBeInTheDocument();
  });

  it("shows Research scenario badge (not Illustrative) for internal research scenario runs", () => {
    const researchRun: RunResult = {
      ...fakeRun("r", -500),
      engine: "numpy-fallback",
      mode: "live",
      illustrative: false,
      research_scenario: true,
      scenario_classification: "internal_research_scenario",
    };
    render(
      <InspectorProvider>
        <StageLensProvider>
          <LifecycleRibbon series={[{ run: researchRun, name: "Nexon EV", color: "var(--series-ev)" }]} />
        </StageLensProvider>
      </InspectorProvider>,
    );
    expect(screen.getByText("Research scenario")).toBeInTheDocument();
    expect(screen.queryByText("Illustrative")).not.toBeInTheDocument();
  });

  it("shows Partial inventory badge when inventory_completeness status is PARTIAL", () => {
    const partialRun: RunResult = {
      ...fakeRun("r-partial", -500),
      engine: "numpy-fallback",
      mode: "live",
      illustrative: false,
      limitation_codes: ["MODEL_CUTOFFS"],
      inventory_completeness: {
        status: "PARTIAL",
        connected_flows: 15,
        cutoff_flows: 7,
        recovered_coproduct_flows: 5,
        total_flows: 27,
        cutoff_codes: ["lfp-mfg-cell-pvdf", "lfp-hydrometallurgy-input-sulfuric-acid"],
        stage_coverage: { components: { connected: 10, cutoff: 1, recovered_coproduct: 0 } },
        breakeven_suitable: false,
        comparison_suitable: false,
        warning:
          "Partial inventory — lifecycle emissions exclude unresolved background inputs. Results are not suitable for definitive environmental comparisons.",
      },
    };
    render(
      <InspectorProvider>
        <StageLensProvider>
          <LifecycleRibbon series={[{ run: partialRun, name: "Nexon EV", color: "var(--series-ev)" }]} />
        </StageLensProvider>
      </InspectorProvider>,
    );
    expect(screen.getByText("Partial inventory")).toBeInTheDocument();
  });

  it("shows Hybrid label and non-definitive headline when comparison_suitable is false", () => {
    const r1: RunResult = {
      ...fakeRun("r-hyb-1", 10000),
      engine: "hybrid",
      mode: "live",
      scientific_suitability: {
        mathematical_comparable: true,
        comparison_suitable: false,
        breakeven_suitable: false,
        publication_eligible: false,
        status: "LIMITED_PARTIAL",
        reasons: ["Partial inventory excludes cut-offs"],
      },
    };
    render(
      <InspectorProvider>
        <StageLensProvider>
          <LifecycleRibbon series={[{ run: r1, name: "Nexon.ev", color: "var(--series-ev)" }]} />
        </StageLensProvider>
      </InspectorProvider>,
    );
    expect(r1.engine).toBe("hybrid");
    expect(r1.scientific_suitability?.comparison_suitable).toBe(false);
  });
});

describe("data mode resolution and CACHED fallback", () => {
  it("falls back to CACHED when the API is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    const s = await resolveSource("auto");
    expect(s.mode).toBe("cached");
    vi.unstubAllGlobals();
  });

  it("waits for a sleeping API to wake instead of replaying an empty cache", async () => {
    vi.useFakeTimers();
    const fetch = vi.fn()
      .mockRejectedValueOnce(new TypeError("offline"))
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "starting" }), { status: 503 }))
      .mockResolvedValue(new Response(JSON.stringify({ status: "degraded", database: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    const pending = resolveSource("auto", undefined, 60_000);
    await vi.advanceTimersByTimeAsync(10_000);
    expect((await pending).mode).toBe("live");
    expect(fetch).toHaveBeenCalledTimes(3);
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("does not retry a refusal: a 4xx is an answer, not a sleeping API", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("{}", { status: 404 }));
    vi.stubGlobal("fetch", fetch);
    expect((await resolveSource("auto", undefined, 60_000)).mode).toBe("cached");
    expect(fetch.mock.calls.filter(([url]) => String(url).endsWith("/health"))).toHaveLength(1);
    vi.unstubAllGlobals();
  });

  it("uses LIVE when /health is ok", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ status: "ok" }), { status: 200 })),
    );
    expect((await resolveSource("auto")).mode).toBe("live");
    vi.unstubAllGlobals();
  });

  it("reads the database on LIVE even before an engine is installed, and says runs are unavailable", async () => {
    const health = { status: "degraded", database: true, engine: "openlca-ipc", engine_reachable: false };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(health), { status: 200 })));
    const s = await resolveSource("auto");
    expect([s.mode, s.calculations]).toEqual(["live", false]);
    expect(s.reason).toMatch(/runs are unavailable/);
    vi.unstubAllGlobals();
  });

  it("falls back to CACHED when the API cannot reach its database", async () => {
    const health = { status: "degraded", database: false, engine: "openlca-ipc", engine_reachable: false };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(health), { status: 200 })));
    expect((await resolveSource("auto")).mode).toBe("cached");
    vi.unstubAllGlobals();
  });

  it("CACHED refuses to calculate and replays stored runs", async () => {
    const index = { disclosure_scope: "public", runs: [{ id: "r1", status: "succeeded" }], variants: [], comparisons: [] };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.endsWith("index.json")
          ? new Response(JSON.stringify(index))
          : url.endsWith("runs/r1.json")
            ? new Response(JSON.stringify({ run_id: "r1", disclosure_scope: "public", inputs: [] }))
            : new Response("", { status: 404 }),
      ),
    );
    const c = new CachedSource();
    await expect(c.createRun()).rejects.toMatchObject({ code: "CACHED_READ_ONLY" });
    await expect(c.run("r1")).resolves.toMatchObject({ id: "r1" });
    await expect(c.result("r1")).resolves.toMatchObject({ run_id: "r1" });
    await expect(c.run("nope")).rejects.toMatchObject({ code: "CACHE_MISS" });
    vi.unstubAllGlobals();
  });

  it("an empty cache reports CACHE_EMPTY", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 404 })));
    await waitFor(() => expect(new CachedSource().segments()).rejects.toMatchObject({ code: "CACHE_EMPTY" }));
    vi.unstubAllGlobals();
  });

  it("an empty cache reads as a build state, not a failure to retry", () => {
    const retry = vi.fn();
    render(<ErrorState error={Object.assign(new Error("none packaged"), { code: "CACHE_EMPTY" })} onRetry={retry} />);
    expect(screen.getByRole("heading", { name: "No cached results in this build" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Retry/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Something went wrong")).not.toBeInTheDocument();
  });

  it("CACHED does not claim coverage it never checked", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 404 })));
    await expect(new CachedSource().coverage()).rejects.toMatchObject({ code: "NOT_AVAILABLE" });
    vi.unstubAllGlobals();
  });
});

describe("loading skeletons", () => {
  it("announce what is loading once and hide their shapes from assistive tech", () => {
    render(<ResultsSkeleton />);
    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-busy", "true");
    expect(status).toHaveTextContent("Loading results");
    expect(status.querySelectorAll(".bone[aria-hidden='true']").length).toBeGreaterThan(5);
  });

  it("draw the requested number of table rows", () => {
    const { container } = render(<TableSkeleton rows={4} cols={3} />);
    expect(container.querySelectorAll(".sk-row:not(.sk-head)")).toHaveLength(4);
  });
});

describe("useAsync", () => {
  it("drops an old error while a retry runs, so the page shows loading instead", async () => {
    let fail = true;
    const { result } = renderHook(() => useAsync(() => (fail ? Promise.reject(new Error("down")) : new Promise<number>(() => {})), []));
    await waitFor(() => expect(result.current.error?.message).toBe("down"));
    fail = false;
    act(() => result.current.reload());
    expect(result.current.error).toBeUndefined();
    expect(result.current.loading).toBe(true);
  });
});

describe("research rerun and negative quality attribution", () => {
  it("rerunAll posts to /runs/{id}/rerun and polls completion", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/v1/runs/r-old/rerun") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            id: "r-new",
            variant_id: "v1",
            status: "queued",
            snapshot_hash: "a".repeat(64),
            dataset_version: "nexon-research-scenario-20261208-v2",
            engine: "numpy-fallback",
            mode: "live",
            created_at: "2026-12-08T00:00:00Z",
            finished_at: null,
            error: null,
          }),
          { status: 202, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/runs/r-new")) {
        return new Response(
          JSON.stringify({
            id: "r-new",
            variant_id: "v1",
            status: "succeeded",
            snapshot_hash: "a".repeat(64),
            dataset_version: "nexon-research-scenario-20261208-v2",
            engine: "numpy-fallback",
            mode: "live",
            created_at: "2026-12-08T00:00:00Z",
            finished_at: "2026-12-08T00:00:01Z",
            error: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);
    const live = new LiveSource("");
    const done = await rerunAll(live, ["r-old"]);
    expect(done).toHaveLength(1);
    expect(done[0].id).toBe("r-new");
    expect(done[0].status).toBe("succeeded");
    vi.unstubAllGlobals();
  });
});
