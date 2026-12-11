"""Export a pinned AR6 2025 errata openLCA method from the read-only FLCAC category."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

import olca_schema as schema

API_ROOT = Path(__file__).resolve().parents[1] / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.engine.ar6_method_equivalence import (
    FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID,
    build_pinned_ar6_openlca_method_archive,
    compare_openlca_category_to_ar6_edition,
)
from app.engine.openlca_ipc import OpenLcaEngine
from app.engine.openlca_runner import openlca_factor_set_sha256

EXPECTED_SOURCE_CATEGORY_ID = "a6206006-65bc-395c-8dc9-f12262f45a04"
EXPECTED_SOURCE_METHOD_ID = "00feb6d9-9282-3bcf-9d18-7b040f516935"
EXPECTED_SOURCE_FACTOR_SHA256 = (
    "eb51202ccb46876dd27ee7a352183e8b7cb586308e4908dc7ae0caa50d26e38c"
)
EXPECTED_ERRATA_UPDATES = 17


def export_pinned_method(
    url: str, desktop_version: str, output_dir: Path
) -> dict[str, Any]:
    """Read the reference method/category over IPC and write a deterministic candidate ZIP."""
    client = OpenLcaEngine(
        url=url,
        timeout_s=30.0,
        retries=0,
        server_version=desktop_version,
    ).client()
    source_category = client.get(schema.ImpactCategory, EXPECTED_SOURCE_CATEGORY_ID)
    source_method = client.get(schema.ImpactMethod, EXPECTED_SOURCE_METHOD_ID)
    if source_category is None or source_method is None:
        raise RuntimeError(
            "The pinned FLCAC AR6-100 method/category could not be read from IPC."
        )
    if source_category.name != "AR6-100" or source_method.name != "IPCC":
        raise RuntimeError(
            "The live IPC IDs do not resolve to the pinned AR6-100/IPCC entities."
        )

    source_category_data = source_category.to_dict()
    source_method_data = source_method.to_dict()
    source_factor_sha256 = openlca_factor_set_sha256(
        source_category_data,
        method=source_method_data,
    )
    if source_factor_sha256 != EXPECTED_SOURCE_FACTOR_SHA256:
        raise RuntimeError(
            "The live FLCAC source factor set differs from the reviewed pin; "
            "refusing to generate a drifting candidate."
        )

    comparison_before = compare_openlca_category_to_ar6_edition(
        source_category_data,
        method=source_method_data,
        edition="errata_2025",
    )
    package = build_pinned_ar6_openlca_method_archive(
        source_category_data,
        edition="errata_2025",
        include_fossil_co2_candidate=True,
    )
    comparison_after = compare_openlca_category_to_ar6_edition(
        package["impact_category"],
        method=package["impact_method"],
        edition="errata_2025",
    )
    if package["updated_factor_count"] != EXPECTED_ERRATA_UPDATES:
        raise RuntimeError(
            f"Expected {EXPECTED_ERRATA_UPDATES} errata updates, got "
            f"{package['updated_factor_count']}."
        )
    if package["total_factor_count"] != 135 or not comparison_after["equivalent"]:
        raise RuntimeError(
            "Generated method failed pinned factor-count/equivalence checks."
        )
    fossil_factor = next(
        (
            item
            for item in package["impact_category"]["impactFactors"]
            if (item.get("flow") or {}).get("@id")
            == FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID
        ),
        None,
    )
    if fossil_factor is None or float(fossil_factor["value"]) != 1.0:
        raise RuntimeError(
            "The source-confirmed fossil CO2 flow must have a 1.0 factor."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / "ar6-errata-2025-method.zip"
    manifest_path = output_dir / "ar6-errata-2025-method-manifest.json"
    archive_path.write_bytes(package["archive_bytes"])
    manifest = {
        "schema_version": 1,
        "status": "pinned_research_candidate_not_production_approved",
        "edition": "IPCC-AR6-GWP100-ERRATA-2025",
        "team_edition_decision": "Selected by the team on 2026-12-11",
        "ipcc_source": "IPCC AR6 WGI Chapter 7 Table 7.15, errata version 7 October 2025",
        "openlca_schema_version": 2,
        "source_database": "FLCAC_COMMONS_MERGED",
        "source_desktop_version": desktop_version,
        "source_method_id": EXPECTED_SOURCE_METHOD_ID,
        "source_method_name": source_method.name,
        "source_method_version": source_method.version,
        "source_category_id": EXPECTED_SOURCE_CATEGORY_ID,
        "source_category_name": source_category.name,
        "source_category_version": source_category.version,
        "source_factor_count": len(source_category_data.get("impactFactors", [])),
        "source_factor_set_sha256": source_factor_sha256,
        "impact_method_id": package["impact_method"]["@id"],
        "impact_method_name": package["impact_method"]["name"],
        "impact_method_version": package["impact_method"]["version"],
        "impact_category_id": package["impact_category"]["@id"],
        "impact_category_name": package["impact_category"]["name"],
        "impact_category_version": package["impact_category"]["version"],
        "factor_count": package["total_factor_count"],
        "updated_errata_factor_count": package["updated_factor_count"],
        "fossil_co2_flow_id": FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID,
        "fossil_co2_factor_kg_co2e_per_kg": float(fossil_factor["value"]),
        "source_mismatch_count": comparison_before["mismatch_count"],
        "pinned_candidate_mismatch_count": comparison_after["mismatch_count"],
        "openlca_factor_set_sha256": package["openlca_factor_set_sha256"],
        "archive_sha256": package["archive_sha256"],
        "generated_on": date.today().isoformat(),
        "live_database_modified": False,
        "production_method_attestation_created": False,
        "notes": [
            "The package imports a distinct pinned ImpactMethod and ImpactCategory; it does not overwrite FLCAC AR6-100.",
            "The fossil-specific CO2 factor is included for the A11 source-confirmed research mapping.",
            "Track 1/Track 2 and scientific production approval remain required before production use.",
        ],
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url", default=os.environ.get("MOBIUS_OPENLCA_URL", "http://localhost:8080")
    )
    parser.add_argument(
        "--desktop-version",
        default=os.environ.get("MOBIUS_OPENLCA_SERVER_VERSION"),
        required=os.environ.get("MOBIUS_OPENLCA_SERVER_VERSION") is None,
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data/exports/validation",
    )
    args = parser.parse_args()
    manifest = export_pinned_method(args.url, args.desktop_version, args.output_dir)
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
