import type { CanonicalReleaseStatus, DatasetVersion, Variant } from "../../api/types";

export function vehicleReadinessLabel(
  v: Variant,
  version: DatasetVersion | undefined,
): "Ready for calculation" | "Ready with assumptions" | "Incomplete model" | "Strictly publication-ready" {
  if (!v.has_product_system || v.has_specifications === false) {
    return "Incomplete model";
  }
  if (version?.status === "published" && version.production_eligible && !version.research_reference_only) {
    return "Strictly publication-ready";
  }
  if (v.has_compatible_product_system === false) {
    return "Incomplete model";
  }
  if (version?.research_eligible || version?.status === "draft") {
    return "Ready with assumptions";
  }
  return "Ready for calculation";
}

export function CanonicalReleasePanel({
  status,
  selectedCategory,
  onSelectCategory,
}: {
  status: CanonicalReleaseStatus | null;
  selectedCategory: string;
  onSelectCategory: (code: string) => void;
}) {
  if (!status || status.categories.length === 0) return null;

  return (
    <div className="catalog-canonical-bar" role="region" aria-label="Canonical vehicle categories">
      <div className="catalog-canonical-row">
        <span className="catalog-canonical-label">
          {status.active_release
            ? `${status.active_release.is_active === false ? "Canonical candidate (not yet active)" : "Canonical release"}: ${status.active_release.release_key} (${status.active_release.dataset_version})`
            : "Vehicle categories"}
        </span>
        <div className="catalog-canonical-chips">
          <button
            type="button"
            className="catalog-cat-chip"
            aria-pressed={selectedCategory === ""}
            onClick={() => onSelectCategory("")}
          >
            All categories
          </button>
          {status.categories.map((c) => (
            <button
              key={c.code}
              type="button"
              className="catalog-cat-chip"
              aria-pressed={selectedCategory === c.code}
              onClick={() => onSelectCategory(selectedCategory === c.code ? "" : c.code)}
            >
              {c.code} · {c.name} <span className="n">{c.variant_count}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
