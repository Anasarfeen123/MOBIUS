import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { DatasetVersion } from "../api/types";
import { DatasetInventory } from "../pages/database/DatasetInventory";

describe("dataset readiness and evidence disposition UI", () => {
  it("renders NOT_APPLICABLE as No product systems instead of Complete", () => {
    const emptySeed: DatasetVersion = {
      id: "ds-1",
      label: "seed-v0.1",
      status: "published",
      created_at: "2026-12-01T00:00:00Z",
      published_at: "2026-12-02T00:00:00Z",
      is_synthetic: false,
      research_reference_only: false,
      variant_count: 0,
      pinned_count: 0,
      cutoff_count: 0,
      public_disclosure_allowed: true,
      production_eligible: false,
      research_eligible: false,
      inventory_completeness: {
        status: "NOT_APPLICABLE",
        cutoff_flows: 0,
        breakeven_suitable: false,
        comparison_suitable: false,
        executable_vehicle_count: 0,
        vehicle_count: 0,
        catalogue_available: false,
        product_systems_available: false,
        reasons: ["Dataset has no vehicles or pinned product systems"],
      },
    };
    const otherDs: DatasetVersion = {
      id: "ds-2",
      label: "draft-v0.2",
      status: "draft",
      created_at: "2026-12-03T00:00:00Z",
      published_at: null,
      is_synthetic: false,
      research_reference_only: false,
      variant_count: 2,
      pinned_count: 2,
      cutoff_count: 0,
      public_disclosure_allowed: false,
      production_eligible: false,
      research_eligible: true,
      inventory_completeness: {
        status: "RESEARCH_PROXY",
        cutoff_flows: 0,
        breakeven_suitable: false,
        comparison_suitable: false,
      },
    };
    render(
      <MemoryRouter>
        <DatasetInventory internalAuthorized={false} internalConfigured={false} versions={[emptySeed, otherDs]} selected="" onSelect={() => undefined} />
      </MemoryRouter>,
    );
    expect(screen.getByText("No product systems")).toBeInTheDocument();
    expect(screen.queryByText("Complete")).not.toBeInTheDocument();
    expect(screen.getByText("Not calculation-ready")).toBeInTheDocument();
  });
});
