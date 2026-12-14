import { useEffect, useState } from "react";
import type { CanonicalReleaseStatus, DatasetVersion, Variant } from "../../api/types";
import type { DataSource } from "../../data/source";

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
  source,
  selectedCategory,
  onSelectCategory,
}: {
  source: DataSource;
  selectedCategory: string;
  onSelectCategory: (code: string) => void;
}) {
  const [status, setStatus] = useState<CanonicalReleaseStatus | null>(null);

  useEffect(() => {
    let active = true;
    if (!source.canonicalRelease) return;
    source
      .canonicalRelease()
      .then((res) => {
        if (active) setStatus(res);
      })
      .catch(() => {
        if (active) setStatus(null);
      });
    return () => {
      active = false;
    };
  }, [source]);

  if (!status || status.categories.length === 0) return null;

  return (
    <div className="catalog-canonical-bar" role="region" aria-label="Canonical vehicle categories" style={{ marginBottom: 12 }}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <span className="small ink-2">
          {status.active_release
            ? `${status.active_release.is_active === false ? "Canonical candidate (not yet active)" : "Canonical release"}: ${status.active_release.release_key} (${status.active_release.dataset_version})`
            : "Vehicle categories"}
        </span>
        <button
          type="button"
          className="catalog-control"
          aria-pressed={selectedCategory === ""}
          onClick={() => onSelectCategory("")}
        >
          All categories
        </button>
        {status.categories.map((c) => (
          <button
            key={c.code}
            type="button"
            className="catalog-control"
            aria-pressed={selectedCategory === c.code}
            onClick={() => onSelectCategory(selectedCategory === c.code ? "" : c.code)}
          >
            {c.code} · {c.name} ({c.variant_count})
          </button>
        ))}
      </div>
    </div>
  );
}
