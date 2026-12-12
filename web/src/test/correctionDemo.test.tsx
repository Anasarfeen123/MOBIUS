import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DEMO_RECORDS, changedFields } from "../data/correctionDemo";
import { CorrectionDemo } from "../pages/CorrectionDemo";

afterEach(() => vi.unstubAllGlobals());

describe("CorrectionDemo (fixture only)", () => {
  it("is labelled as a demo fixture and says nothing is written", () => {
    render(<CorrectionDemo />);
    expect(screen.getAllByText(/demo fixture/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/changes nothing/i)).toBeInTheDocument();
  });

  it("makes no network request, whichever view is opened", async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    render(<CorrectionDemo />);
    await userEvent.click(screen.getByRole("tab", { name: "Before" }));
    await userEvent.click(screen.getByRole("tab", { name: "After" }));
    await userEvent.click(screen.getByRole("tab", { name: "What changed" }));
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("opens on what changed, with the reason for each correction", () => {
    render(<CorrectionDemo />);
    expect(screen.getByRole("tab", { name: "What changed" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getAllByText(/4669/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Withdrawn after an amendment/)).toBeInTheDocument();
  });

  it("shows the earlier value under Before and the withdrawal under After", async () => {
    render(<CorrectionDemo />);
    await userEvent.click(screen.getByRole("tab", { name: "Before" }));
    expect(screen.getByText("90 % of battery dry weight")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "After" }));
    expect(screen.getByText("No value (withdrawn)")).toBeInTheDocument();
    expect(screen.queryByText("90 % of battery dry weight")).not.toBeInTheDocument();
  });

  it("changedFields reports only the fields that differ", () => {
    const byCode = Object.fromEntries(DEMO_RECORDS.map((r) => [r.code, r]));
    expect(changedFields(byCode["demo-elv-steel-2025-26"]).map(([k]) => k)).toEqual(["value"]);
    expect(changedFields(byCode["demo-bwm-ev-recycled-content-2030-31"]).map(([k]) => k)).toEqual(["source", "locator"]);
    expect(changedFields(byCode["demo-bwm-ev-recovery"]).length).toBe(4);
  });

  it("uses only demo- codes, so no fixture can be mistaken for a dataset record", () => {
    for (const r of DEMO_RECORDS) expect(r.code.startsWith("demo-")).toBe(true);
  });
});
