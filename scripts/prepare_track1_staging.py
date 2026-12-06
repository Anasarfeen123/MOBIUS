"""Build a rights-safe, review-only staging bundle from a private source bundle.

The original Antigravity bundle contains values whose own licence registry disallows
redistribution. Keep that original under gitignored data/private/ and run this script
to regenerate the public candidates. This does not promote records into data/records.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PRIVATE = ROOT / "data/private/antigravity-expansion-original-20261206"
DEFAULT_PUBLIC = ROOT / "data/staging/antigravity-expansion"


def read_yaml(path: Path) -> object:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def write_yaml(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(value, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )


def write_csv(path: Path, fields: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def clean_generated(output: Path) -> None:
    """Remove only files inside the specifically named public staging directory."""
    target = output.resolve()
    expected = (ROOT / "data/staging/antigravity-expansion").resolve()
    if target != expected:
        raise ValueError(f"refusing to clean unexpected output directory: {target}")
    for path in sorted(target.rglob("*"), reverse=True):
        if path.is_file():
            path.unlink()
        elif path.is_dir():
            path.rmdir()


def copy_text_normalized(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-source", type=Path, default=DEFAULT_PRIVATE)
    parser.add_argument("--output", type=Path, default=DEFAULT_PUBLIC)
    args = parser.parse_args()
    source, output = args.private_source.resolve(), args.output.resolve()
    if not source.is_dir() or source == output or output != DEFAULT_PUBLIC.resolve():
        raise ValueError(
            "private source must exist and output must be the public staging directory"
        )

    original_licences = read_yaml(source / "licences_merged.yaml")
    assert isinstance(original_licences, list)
    licences = {item["code"]: item for item in original_licences}
    sources = read_yaml(source / "sources_merged.yaml")
    assert isinstance(sources, list)
    source_by_key = {item["citation_key"]: item for item in sources}
    records = [
        (path, read_yaml(path)) for path in sorted((source / "records").rglob("*.yaml"))
    ]
    variants = [
        (path, read_yaml(path))
        for path in sorted((source / "vehicles/variants").rglob("*.yaml"))
    ]
    if len(records) != 409 or len(variants) != 100:
        raise ValueError("unexpected original bundle size; inspect before regenerating")
    if any(not isinstance(record, dict) for _, record in records + variants):
        raise ValueError("invalid YAML record")

    clean_generated(output)
    for name in (
        "sources_expansion.yaml",
        "licences_expansion.yaml",
        "source_inventory_expansion.csv",
    ):
        copy_text_normalized(source / name, output / name)

    uslci_code = "USLCI-PROCESS-REVIEW-PENDING"
    expansion_sources = read_yaml(source / "sources_expansion.yaml")
    assert isinstance(expansion_sources, list)
    for entry in expansion_sources:
        if entry["citation_key"] == "uslci-fy25-q2":
            entry["licence"] = uslci_code
    write_yaml(output / "sources_expansion.yaml", expansion_sources)
    with (source / "source_inventory_expansion.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
        inventory = list(csv.DictReader(stream))
    for entry in inventory:
        if entry["citation_key"] == "uslci-fy25-q2":
            entry["licence"] = uslci_code
            entry["may_redistribute_values"] = "False"
    write_csv(output / "source_inventory_expansion.csv", list(inventory[0]), inventory)

    # The USLCI package includes external provider datasets. Its 47 matrix-derived
    # numbers have not passed provider-graph or item-level rights review.
    licence_expansion = read_yaml(source / "licences_expansion.yaml")
    assert isinstance(licence_expansion, list)
    expansion_codes = {item["code"] for item in licence_expansion}
    for code in ("OEM-BROCHURE-INDIA", "OEM-WEBSITE-SPEC"):
        if code not in expansion_codes:
            licence_expansion.append(licences[code])
    for item in licence_expansion:
        if item["code"] == "US-FEDERAL-PUBLIC-DOMAIN":
            item["code"] = uslci_code
            item["original_licence"] = (
                "USLCI JSON-LD process-specific terms and NREL use notice; "
                "no universal public-domain conclusion established"
            )
            item["may_redistribute_values"] = False
            item["may_redistribute_documents"] = False
            item["notes"] = (
                "Pending process-level rights and provider-graph review. "
                "Do not publish the 47 derived USLCI results."
            )
    write_yaml(output / "licences_expansion.yaml", licence_expansion)

    counts: Counter[str] = Counter()
    restricted: list[dict[str, object]] = []
    catalogue: list[dict[str, object]] = []
    queue: list[dict[str, object]] = []
    for path, record in records:
        assert isinstance(record, dict)
        key = record["source"]["citation_key"]
        source_entry = source_by_key.get(key)
        if source_entry is None:
            raise ValueError(f"unknown source {key} on {record['code']}")
        original_licence_code = record["source"]["licence"]
        if original_licence_code not in licences:
            raise ValueError(
                f"unknown licence {original_licence_code} on {record['code']}"
            )
        held = licences[original_licence_code]["may_redistribute_values"] is False
        uslci = key == "uslci-fy25-q2"
        licence_code = uslci_code if uslci else original_licence_code
        economic = "USD" in str(record.get("unit", ""))
        status = (
            "private_rights_hold"
            if held
            else "private_provider_audit"
            if uslci
            else "economic_screening"
            if economic
            else "public_draft_candidate"
        )
        counts[status] += 1
        if held or uslci:
            restricted.append(
                {
                    "code": record["code"],
                    "group": record["group"],
                    "source": key,
                    "licence": licence_code,
                    "disposition": status,
                    "review_required": "source-specific permission"
                    if held
                    else "provider graph and source-specific permission",
                }
            )
        else:
            rel = path.relative_to(source / "records")
            if record["code"] in {
                "battery-pack-lfp-peiseler-2024-median",
                "battery-pack-nmc811-peiseler-2024-median",
            }:
                # Peiseler et al. model cell-level distributions. Pack enclosure,
                # electronics, cooling and assembly are not quantified by these values.
                record = dict(record)
                record["code"] = record["code"].replace(
                    "battery-pack-", "battery-cell-"
                )
                record["name"] = (
                    record["name"]
                    .replace("battery cell/pack", "battery cell")
                    .replace("battery cell cradle", "battery cell cradle")
                )
                record["notes"] = (
                    "Cell-level global 5th/50th/95th percentile distribution. "
                    "Pack casing, BMS, cooling and pack assembly are not included; "
                    "not a complete Nexon battery pack factor. GWP uses the study's "
                    "IPCC 2021 100-year basis."
                )
                rel = rel.with_name(rel.name.replace("battery-pack-", "battery-cell-"))
            if key == "epa-ghg-hub-2025" and record["group"] == "end-of-life":
                # Table 9's own note explicitly says AR4, although the Hub's
                # combustion table uses AR5 and our grid/freight recalculations
                # use AR6. Preserve the factor's actual method.
                record = dict(record)
                record["gwp_set"] = "IPCC-AR4-GWP100"
                record["notes"] = (
                    str(record.get("notes") or "").rstrip()
                    + " Source Table 9 uses AR4 GWP; no avoided emissions credit."
                ).strip()
            dest = output / ("economic_screening" if economic else "records") / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if (
                record["code"].startswith("battery-cell-")
                and "peiseler" in record["code"]
            ) or (key == "epa-ghg-hub-2025" and record["group"] == "end-of-life"):
                write_yaml(dest, record)
            else:
                copy_text_normalized(path, dest)
            catalogue.append(
                {
                    "code": record["code"],
                    "group": record["group"],
                    "stage": record.get("stage"),
                    "value": record.get("value"),
                    "unit": record.get("unit"),
                    "boundary": record.get("boundary"),
                    "source": key,
                    "licence": licence_code,
                    "disposition": status,
                }
            )
        queue.append(
            {
                "code": record["code"],
                "source": key,
                "licence": licence_code,
                "disposition": status,
                "verification": "unverified",
                "review_required": "human source, method and applicability check",
            }
        )

    write_csv(
        output / "restricted_metadata.csv",
        ["code", "group", "source", "licence", "disposition", "review_required"],
        restricted,
    )
    write_csv(
        output / "scientific_catalogue_expansion.csv",
        [
            "code",
            "group",
            "stage",
            "value",
            "unit",
            "boundary",
            "source",
            "licence",
            "disposition",
        ],
        catalogue,
    )
    write_csv(
        output / "review_queue.csv",
        ["code", "source", "licence", "disposition", "verification", "review_required"],
        queue,
    )
    approved = sorted(
        row["code"]
        for row in catalogue
        if row["source"] in {"ember-india-2025", "peiseler-natcomm-2024"}
    )
    if len(approved) != 69:
        raise ValueError(
            "approved source-scoped candidate count changed; re-review the allowlist"
        )
    (output / "approved_codes.txt").write_text(
        "# Pinned draft candidates: Ember state generation and Peiseler cell distributions.\n"
        + "\n".join(approved)
        + "\n",
        encoding="utf-8",
    )

    vehicle_rows: list[dict[str, object]] = []
    specification_review: list[dict[str, object]] = []
    for path, variant in variants:
        assert isinstance(variant, dict)
        key = variant["source_citation"]
        source_entry = source_by_key.get(key)
        if source_entry is None:
            raise ValueError(f"unknown vehicle source {key}")
        licence_code = source_entry["licence"]
        if licences[licence_code]["may_redistribute_values"] is not False:
            raise ValueError(
                f"unexpected vehicle rights state for {key}; review individually"
            )
        public = {
            field: variant.get(field)
            for field in (
                "variant_code",
                "variant_uuid",
                "dataset_version",
                "synthetic",
                "subcategory_code",
                "powertrain_code",
                "make",
                "model",
                "variant",
                "model_year",
                "matched_pair_group",
                "source_citation",
            )
        }
        public.update(
            inventory_status="metadata_only_rights_hold",
            calculation_ready=False,
            kerb_weight_kg=None,
            specifications=[],
            composition=[],
            product_system=None,
            quality={"verification": "unverified", "publication_status": "draft"},
            licence=licence_code,
        )
        dest = (
            output
            / "vehicles/variants"
            / path.relative_to(source / "vehicles/variants")
        )
        write_yaml(dest, public)
        vehicle_rows.append(
            {
                "variant_code": variant["variant_code"],
                "make": variant["make"],
                "model": variant["model"],
                "powertrain": variant["powertrain_code"],
                "source": key,
                "licence": licence_code,
                "specification_count_public": 0,
                "composition_count": 0,
                "calculation_ready": False,
                "review_status": "source permission and exact variant evidence pending",
            }
        )
        for specification in variant.get("specifications", []):
            basis = specification.get("quality", {}).get("estimation_basis")
            code = specification["code"]
            evidence_class = (
                "certified_test_claim_unverified"
                if any(marker in code for marker in ("arai", "idc", "wltp", "c75"))
                else "estimated_unverified"
                if basis == "estimated"
                else "manufacturer_declared_unverified"
            )
            specification_review.append(
                {
                    "variant_code": variant["variant_code"],
                    "specification_code": code,
                    "source_citation": specification["source_citation"],
                    "claimed_estimation_basis": basis,
                    "corrected_evidence_class": evidence_class,
                    "source_locator_verified": False,
                    "public_numeric_value": False,
                    "review_status": "source_permission_and_variant_applicability_pending",
                }
            )
    write_csv(
        output / "vehicles/vehicle_coverage_matrix.csv",
        [
            "variant_code",
            "make",
            "model",
            "powertrain",
            "source",
            "licence",
            "specification_count_public",
            "composition_count",
            "calculation_ready",
            "review_status",
        ],
        vehicle_rows,
    )
    if len(specification_review) != 436:
        raise ValueError("unexpected OEM specification review count")
    write_csv(
        output / "vehicles/vehicle_specification_review.csv",
        [
            "variant_code",
            "specification_code",
            "source_citation",
            "claimed_estimation_basis",
            "corrected_evidence_class",
            "source_locator_verified",
            "public_numeric_value",
            "review_status",
        ],
        specification_review,
    )
    stage_requirements = {
        "materials": "variant kerb mass; source-linked mass-balanced material BOM; eligible material providers",
        "components": "variant component BOM; compatible battery pack or engine inventory; pack auxiliaries for EV",
        "assembly": "Nexon plant electricity and thermal energy per vehicle; plant-specific boundary",
        "distribution": "variant logistics route and distance; WTW road/rail factors",
        "use": "variant-specific certified efficiency or consumption; fuel or grid pathway; lifetime",
        "maintenance": "operation-specific events; fluid quantities and densities; tyre mass; eligible factors",
        "end_of_life": "variant material masses; applicable recovery and disposal routes",
    }
    stage_rows = [
        {
            "variant_code": variant_code,
            "stage": stage,
            "required_inputs": requirements,
            "available_complete_inputs": 0,
            "status": "blocked_incomplete_variant_inventory",
        }
        for variant_code in (
            "tata-nexon-petrol-12mt-2026",
            "tata-nexon-ev-45-2026",
        )
        for stage, requirements in stage_requirements.items()
    ]
    write_csv(
        output / "seven_stage_coverage_matrix.csv",
        [
            "variant_code",
            "stage",
            "required_inputs",
            "available_complete_inputs",
            "status",
        ],
        stage_rows,
    )
    (output / "NULL_RECORD_RESOLUTION_ANTIGRAVITY.md").write_text(
        """# Eight proposed null resolutions — corrected audit

All eight exact baseline placeholders remain **null**. The original proxy
candidate files are retained only in ignored private staging because their
source rights, quantities or scientific boundaries remain unresolved.

| Exact placeholder | Outcome |
| --- | --- |
| Nexon plant assembly electricity | Tata company-average electricity is a distinct company proxy; no plant factor approved. |
| Nexon plant assembly thermal energy | Tata company-average fuel energy is a distinct company proxy; no plant factor approved. |
| Road freight WTW CO2e | Combustion-only road CO2 does not resolve WTW CO2e. |
| Rail freight WTW CO2e | Combustion-only rail CO2 does not resolve WTW CO2e. |
| Maintenance fluids | Replacement events, quantities, densities, provider factors and variant applicability are not reconciled. |
| Maintenance tyres | Industrial donor and passenger tyre mass scaling are unverified. |
| Distribution distance | 1000 km is an exploratory scenario, not a measured OEM route or statistical bound. |
| Service interval | Inspection, oil, coolant, brake fluid and transaxle operations need separate schedules. |

The earlier `maintenance-fluids.yaml` versus null-resolution narrative
contradiction is resolved by rejecting that candidate as an exact resolution.
No numerical claim from it is promoted or published.
""",
        encoding="utf-8",
    )
    vehicle_sources = read_yaml(source / "vehicles/vehicle_sources_expansion.yaml")
    assert isinstance(vehicle_sources, list)
    for entry in vehicle_sources:
        if not entry.get("sha256"):
            # A homepage is a discovery route, not evidence for a particular
            # vehicle specification. Keep the candidate key, but remove the
            # misleading document claims until a precise source is located.
            entry["title"] = f"{entry['title']} (unverified source candidate)"
            entry["url"] = None
            entry["file"] = None
    write_yaml(output / "vehicles/vehicle_sources_expansion.yaml", vehicle_sources)
    write_csv(
        output / "vehicles/source_provenance_review.csv",
        [
            "citation_key",
            "document_hash_present",
            "specific_url_present",
            "document_hash_locally_verified",
            "specification_locator_verified",
            "review_status",
        ],
        [
            {
                "citation_key": entry["citation_key"],
                "document_hash_present": bool(entry.get("sha256")),
                "specific_url_present": bool(entry.get("url")),
                "document_hash_locally_verified": False,
                "specification_locator_verified": False,
                "review_status": "document_and_variant_evidence_pending",
            }
            for entry in vehicle_sources
        ],
    )

    manifest = {
        "manifest_version": "2.0",
        "status": "rights_safe_public_draft_staging_not_production",
        "private_original_required_for_full_reproduction": str(
            DEFAULT_PRIVATE.relative_to(ROOT)
        ),
        "original_records": 409,
        "public_physical_draft_candidates": counts["public_draft_candidate"],
        "public_economic_screening_records": counts["economic_screening"],
        "private_rights_hold": counts["private_rights_hold"],
        "private_uslci_provider_audit": counts["private_provider_audit"],
        "public_vehicle_metadata_rows": len(vehicle_rows),
        "public_vehicle_numeric_specifications": 0,
        "calculation_ready_vehicles": 0,
        "original_vehicle_specifications_private": sum(
            len(v.get("specifications", [])) for _, v in variants
        ),
        "generator": "uv run --project api python scripts/prepare_track1_staging.py --private-source data/private/antigravity-expansion-original-20261206",
        "notes": [
            "Source-specific permissions and provider completeness require human review.",
            "Public physical records remain draft and unverified; none is automatically promoted.",
            "Eight baseline null placeholders remain null; original proxy candidates are private.",
        ],
    }
    (output / "integration_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (output / "ingestion_report.md").write_text(
        """# Antigravity expansion — corrected ingestion report

The original private bundle has 409 scientific records and 100 vehicle records.
The public bundle contains 204 physical draft candidates, 44 separate economic
screening factors, 161 metadata-only held scientific entries and 100
metadata-only draft vehicles. The private original retains 436 OEM numerical
specifications. No public vehicle has a complete composition or product system.

`scripts/validate_track1_staging.py` validates the public bundle. The pinned
69-record subset can be loaded only into a dedicated draft using
`scripts/promote_track1_draft.py`; all other public candidates remain staged.
Partial vehicles load through `python -m app.vehicle_partial_ingest`, also into
a dedicated draft. Both commands require a disposable migrated PostgreSQL
database via `MOBIUS_DATABASE_URL`. The loaded draft can be checked with
`scripts/validate_track1_pg.py --version <label>`. These are actual commands;
there is no `validate_staging_bundle.py` or `validate_vehicles_pg.py` script.

The 47 USLCI numerical factors are quarantined pending process-specific rights,
provider graph and characterisation review. Their source-process metadata audit
is reproducible with `scripts/audit_uslci_providers.py` and the original ZIP;
the claimed AR6 matrix transformation is not presently reproducible.

No vehicle is calculation-ready, and no scientific or vehicle draft is
published. See `integration_manifest.json`, `restricted_metadata.csv`,
`review_queue.csv` and `seven_stage_coverage_matrix.csv` for the current
separate counts and missing Nexon inputs.
""",
        encoding="utf-8",
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
