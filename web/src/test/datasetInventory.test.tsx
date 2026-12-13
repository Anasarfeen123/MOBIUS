import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { DatasetVersion } from "../api/types";
import { accessNote, DatasetInventory, datasetKind } from "../pages/database/DatasetInventory";

const v = (over: Partial<DatasetVersion>): DatasetVersion => ({
  id: over.label ?? "x", label: "x", status: "draft", created_at: "2026-12-01T00:00:00Z", published_at: null, ...over,
});

describe("dataset inventory", () => {
  it("labels demo and reference-only versions ahead of their stored status", () => {
    expect(datasetKind(v({ status: "published", is_synthetic: true }))).toBe("synthetic");
    expect(datasetKind(v({ status: "draft", research_reference_only: true }))).toBe("reference");
    expect(datasetKind(v({ status: "retired" }))).toBe("retired");
  });

  it("explains hidden versions without inventing a count", () => {
    const pub = accessNote(false, true);
    expect(pub).toMatch(/hidden.*Sign in for internal research/);
    expect(pub).toMatch(/doesn't say how many/);
    expect(pub).not.toMatch(/\d/);
    expect(accessNote(true, true)).toMatch(/internal session may read/);
    expect(accessNote(false, false)).not.toMatch(/sign in/i);
  });

  it("skips the table when one version would repeat the readiness cards", () => {
    render(<DatasetInventory internalAuthorized={false} internalConfigured={false} selected="a" onSelect={() => {}} versions={[v({ label: "a", status: "published" })]} />);
    expect(screen.getByText("1 version visible")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("lists every version with status, coverage and use, and opens another", async () => {
    const onSelect = vi.fn();
    render(<DatasetInventory internalAuthorized={false} internalConfigured={false} selected="seed-v0.1" onSelect={onSelect} versions={[
      v({ label: "seed-v0.1", status: "published", published_at: "2026-12-05T00:00:00Z", variant_count: 0, pinned_count: 0, public_disclosure_allowed: true,
        inventory_completeness: { status: "NOT_ASSESSED", cutoff_flows: 0, breakeven_suitable: false, comparison_suitable: false } }),
      v({ label: "nexon-draft", status: "draft", variant_count: 2, pinned_count: 1, research_eligible: true, public_disclosure_allowed: false, parent_label: "seed-v0.1" }),
    ]} />);
    expect(screen.getByText("2 versions visible")).toBeInTheDocument();
    expect(screen.getByText("1 published · 1 draft")).toBeInTheDocument();
    const rows = within(screen.getByRole("table")).getAllByRole("row");
    expect(rows[1]).toHaveAttribute("aria-current", "true");
    // An empty published seed is not a complete inventory.
    expect(within(rows[1]).getByText(/Not assessed/)).toBeInTheDocument();
    expect(within(rows[1]).queryByText("Complete")).toBeNull();
    expect(within(rows[2]).getByText("Draft")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Research runs only")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Authorized only")).toBeInTheDocument();
    expect(within(rows[2]).getByText(/from seed-v0.1/)).toBeInTheDocument();
    await userEvent.click(within(rows[2]).getByRole("button", { name: /^Open nexon-draft$/ }));
    expect(onSelect).toHaveBeenCalledWith("nexon-draft");
  });
});
