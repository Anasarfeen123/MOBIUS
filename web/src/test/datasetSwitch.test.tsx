import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ModePill } from "../components/ui";
import { probeDemo } from "../context/DataContext";

function answer(body: unknown, ok = true) {
  return vi.fn(async () => ({
    ok,
    status: ok ? 200 : 404,
    statusText: "",
    json: async () => {
      if (typeof body === "string") throw new SyntaxError("not JSON");
      return body;
    },
  }));
}

describe("dataset switch", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("offers the demo dataset only when a synthetic-only API answers", async () => {
    vi.stubGlobal("fetch", answer({ status: "ok", database: true, engine_reachable: true, synthetic_executable: true, production_executable: false }));
    expect(await probeDemo("/demo-api")).toBe(true);
  });

  it("ignores a site without a demo API and a real API mounted there by mistake", async () => {
    vi.stubGlobal("fetch", answer("<!doctype html>"));
    expect(await probeDemo("/demo-api")).toBe(false);
    vi.stubGlobal("fetch", answer({ status: "ok", synthetic_executable: false, production_executable: true }));
    expect(await probeDemo("/demo-api")).toBe(false);
    vi.stubGlobal("fetch", answer({}, false));
    expect(await probeDemo("/demo-api")).toBe(false);
  });

  it("labels the demo dataset DEMO instead of LIVE", () => {
    const { rerender } = render(<ModePill mode="live" demo />);
    expect(screen.getByText("DEMO")).toBeInTheDocument();
    rerender(<ModePill mode="live" />);
    expect(screen.getByText("LIVE")).toBeInTheDocument();
  });

  it("says LIVE · SYNTHETIC when a live API can run only synthetic data", () => {
    const { rerender } = render(<ModePill mode="live" synthetic />);
    expect(screen.getByText("LIVE · SYNTHETIC")).toBeInTheDocument();
    expect(screen.queryByText("LIVE")).not.toBeInTheDocument();
    // Offline, the bundled example keeps its own word.
    rerender(<ModePill mode="illustrative" synthetic />);
    expect(screen.getByText("ILLUSTRATIVE")).toBeInTheDocument();
  });
});
