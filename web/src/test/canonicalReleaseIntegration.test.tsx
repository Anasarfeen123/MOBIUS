import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CanonicalReleaseStatus, DatasetVersion, Variant } from "../api/types";
import type { DataSource } from "../data/source";
import { CanonicalReleasePanel, vehicleReadinessLabel } from "../pages/database/CanonicalReleasePanel";

describe("Canonical release frontend integration", () => {
  it("renders all six vehicle categories and toggles category selection", async () => {
    const status: CanonicalReleaseStatus = {
      canonical_release_enabled: true,
      active_release: {
        release_key: "mobius-canonical-v1",
        label: "Canonical v1",
        release_role: "active",
        dataset_version: "canonical-v1",
        categories: {},
      },
      categories: [
        { code: "2W", name: "Two-wheelers", regulatory_codes: ["L1", "L2"], tier: "B", subcategory_count: 4, variant_count: 10, dataset_version: "canonical-v1", dataset_status: "published" },
        { code: "3W", name: "Three-wheelers", regulatory_codes: ["L5"], tier: "C", subcategory_count: 4, variant_count: 4, dataset_version: "canonical-v1", dataset_status: "published" },
        { code: "CAR", name: "Passenger cars", regulatory_codes: ["M1"], tier: "A", subcategory_count: 5, variant_count: 20, dataset_version: "canonical-v1", dataset_status: "published" },
        { code: "BUS", name: "Buses", regulatory_codes: ["M2", "M3"], tier: "C", subcategory_count: 4, variant_count: 5, dataset_version: "canonical-v1", dataset_status: "published" },
        { code: "LGV", name: "Light goods vehicles", regulatory_codes: ["N1"], tier: "C", subcategory_count: 2, variant_count: 3, dataset_version: "canonical-v1", dataset_status: "published" },
        { code: "MHGV", name: "Medium and heavy goods", regulatory_codes: ["N2", "N3"], tier: "C", subcategory_count: 2, variant_count: 2, dataset_version: "canonical-v1", dataset_status: "published" },
      ],
    };
    const onSelect = vi.fn();
    const fakeSource = {
      canonicalRelease: vi.fn().mockResolvedValue(status),
    } as unknown as DataSource;

    render(
      <CanonicalReleasePanel
        source={fakeSource}
        selectedCategory=""
        onSelectCategory={onSelect}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Canonical release: mobius-canonical-v1/)).toBeInTheDocument();
    });
    for (const code of ["2W", "3W", "CAR", "BUS", "LGV", "MHGV"]) {
      expect(screen.getByRole("button", { name: new RegExp(`^${code} ·`) })).toBeInTheDocument();
    }

    fireEvent.click(screen.getByRole("button", { name: /^CAR ·/ }));
    expect(onSelect).toHaveBeenCalledWith("CAR");
  });

  it("distinguishes calculation readiness from strict publication readiness", () => {
    const baseVariant = {
      id: "v1",
      subcategory_code: "CAR_COMPACT_SUV",
      powertrain_code: "ICE_PETROL",
      make: "Tata",
      model: "Nexon",
      variant: "Smart",
      functional_unit: "vehicle_km",
      dataset_version: "v1",
      has_specifications: true,
      has_product_system: true,
      has_compatible_product_system: true,
    } as Variant;

    const draftVersion = {
      id: "d1",
      label: "v1",
      status: "draft",
      created_at: "2026-12-13T00:00:00Z",
      published_at: null,
      research_eligible: true,
    } as DatasetVersion;

    const pubVersion = {
      ...draftVersion,
      status: "published",
      production_eligible: true,
    } as DatasetVersion;

    expect(vehicleReadinessLabel(baseVariant, draftVersion)).toBe("Ready with assumptions");
    expect(vehicleReadinessLabel(baseVariant, pubVersion)).toBe("Strictly publication-ready");
    expect(
      vehicleReadinessLabel({ ...baseVariant, has_product_system: false }, pubVersion),
    ).toBe("Incomplete model");
  });
});
