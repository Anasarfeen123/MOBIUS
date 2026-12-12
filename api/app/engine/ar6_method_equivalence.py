"""AR6 edition verification, openLCA factor-set comparison, and pinned method builder.

Supports:
- A03: Verifying ``IPCC-AR6-GWP100-2021`` and ``IPCC-AR6-GWP100-ERRATA-2025`` in
  ``characterisation.toml`` (including Table 7.15 vs Table 7.SM.7 separation and
  disjoint ``accepts_co2e_gwp_sets``).
- A04: Building a deterministic, compatible pinned openLCA JSON-LD ``ImpactMethod`` and
  ``ImpactCategory`` package for ``IPCC-AR6-GWP100-ERRATA-2025`` (or ``2021``) from a
  reference openLCA category such as ``FLCAC_COMMONS_MERGED`` ``AR6-100``, without
  mutating the live openLCA database or issuing an unapproved production attestation.
"""

from __future__ import annotations

import hashlib
import io
import json
import tomllib
import zipfile
from collections.abc import Mapping, Sequence
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from app.engine.openlca_runner import openlca_factor_set_sha256

CHARACTERISATION_TOML_PATH = Path(__file__).with_name("characterisation.toml")

Ar6MethodName = Literal[
    "IPCC-AR6-GWP100",
    "IPCC-AR6-GWP100-2021",
    "IPCC-AR6-GWP100-ERRATA-2025",
]

EXPECTED_AR6_CORE_FACTORS: dict[str, dict[str, float]] = {
    "IPCC-AR6-GWP100-2021": {
        "co2_fossil_air": 1.0,
        "ch4_fossil_air": 29.8,
        "ch4_nonfossil_air": 27.0,
        "ch4_generic_air": 27.9,
        "n2o_air": 273.0,
        "ghg_co2e_air": 1.0,
    },
    "IPCC-AR6-GWP100-ERRATA-2025": {
        "co2_fossil_air": 1.0,
        "ch4_fossil_air": 28.1,
        "ch4_nonfossil_air": 25.3,
        "ch4_generic_air": 26.2,
        "n2o_air": 267.0,
        "ghg_co2e_air": 1.0,
    },
}

# Known FLCAC_COMMONS_MERGED elementary flow UUIDs for core climate gases.
FLCAC_CO2_GENERIC_FLOW_ID = "b6f010fb-a764-3063-af2d-bcb8309a97b7"
FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID = "349b29d1-3e58-4c66-98b9-9d1a076efd2e"

ERRATA_2025_FLOW_UPDATES: dict[str, float] = {
    # Fossil CH4 (29.8 -> 28.1)
    "1f96ace5-cd65-3075-9d18-0db2fff6163f": 28.1,
    "aab83476-ec6c-3742-af85-15d320b7ce80": 28.1,
    "492f8145-f4fc-39a1-83e5-c3d0c67e9b4d": 28.1,
    "b0d0c60e-2add-3607-999c-04db866b8c3a": 28.1,
    "a81e5ff3-ddea-3521-854e-3d0ec0912182": 28.1,
    "fb3d727a-5156-32e0-8f62-da4e00e6ace8": 28.1,
    # Non-fossil / biogenic CH4 (27.0 -> 25.3)
    "eeb36263-bf18-3ccb-b8ba-765c07a9e4bf": 25.3,
    "1bf773fb-3667-397a-a946-3e72283bcd09": 25.3,
    "eb3e2d34-c8f5-3f82-8e0f-a4fd28a3b7b0": 25.3,
    # Nitrous oxide (273.0 -> 267.0)
    "c4234aa4-9b80-3763-98c0-8c68854d5ed0": 267.0,
    "cfee0524-7ad6-300b-b050-6249135a2492": 267.0,
    "9ac081ca-5449-3ffa-9bc8-2af8b115f263": 267.0,
    "cc3f5214-382f-3bfd-8a4b-f1cae05306a6": 267.0,
    "a6714cfd-aed0-35f6-b441-2e9fcf12d899": 267.0,
    # HFC-134a (1530.0 -> 1470.0 per AR6 WG1 Table 7.15 7 Oct 2025 errata p.3)
    "0b0c04d0-e2cc-3075-a058-bc225448326b": 1470.0,
    "4fd60c2c-8625-3b10-8618-e3eacc121bbb": 1470.0,
    "83910ba3-988f-330c-aa07-afa1a2787805": 1470.0,
}


def _det_uuid(seed: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"mobius:ar6-method:{seed}"))


def verify_ar6_edition_configs(
    *,
    path: Path = CHARACTERISATION_TOML_PATH,
) -> dict[str, Any]:
    """Verify both AR6 editions in characterisation.toml and their non-mixing boundaries."""
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    methods = cfg.get("methods", {})
    results: dict[str, Any] = {}

    for method_name, expected in EXPECTED_AR6_CORE_FACTORS.items():
        if method_name not in methods:
            raise ValueError(f"Missing AR6 method {method_name!r} in {path}")
        entry = methods[method_name]
        factors = entry.get("factors", {})
        actual: dict[str, float] = {}
        for gas_code, exp_val in expected.items():
            if gas_code not in factors:
                raise ValueError(f"Missing factor {gas_code!r} in {method_name!r}")
            actual_val = float(factors[gas_code]["factor"])
            if actual_val != exp_val:
                raise ValueError(
                    f"Factor mismatch for {method_name}.{gas_code}: "
                    f"expected {exp_val}, got {actual_val}"
                )
            actual[gas_code] = actual_val
        results[method_name] = {
            "status": entry.get("status"),
            "version": entry.get("version"),
            "accepts_co2e_gwp_sets": list(entry.get("accepts_co2e_gwp_sets", [])),
            "factors": actual,
        }

    # Ensure 2025 errata does not accept 2021 or EF 3.1 pre-characterized CO2e.
    errata_accepts = set(results["IPCC-AR6-GWP100-ERRATA-2025"]["accepts_co2e_gwp_sets"])
    forbidden_for_errata = {"IPCC-AR6-GWP100", "IPCC-AR6-GWP100-2021", "EF 3.1 (IPCC 2021 / AR6)"}
    overlap = errata_accepts & forbidden_for_errata
    if overlap:
        raise ValueError(
            f"IPCC-AR6-GWP100-ERRATA-2025 must not accept 2021/EF3.1 bases: {sorted(overlap)}"
        )
    return results


def compare_openlca_category_to_ar6_edition(
    category: Mapping[str, Any],
    *,
    method: Mapping[str, Any] | None = None,
    edition: Literal["2021", "errata_2025"] = "errata_2025",
) -> dict[str, Any]:
    """Compare an openLCA ImpactCategory's factors against an AR6 edition."""
    factors_raw = category.get("impactFactors") or []
    by_flow_id: dict[str, dict[str, Any]] = {}
    for item in factors_raw:
        if not isinstance(item, Mapping):
            continue
        flow = item.get("flow") or {}
        fid = str(flow.get("@id") or flow.get("id") or "")
        if fid:
            by_flow_id[fid] = {
                "flow_name": flow.get("name"),
                "value": float(item["value"]),
                "unit": (item.get("unit") or {}).get("name"),
            }

    target_ch4_fossil = 28.1 if edition == "errata_2025" else 29.8
    target_ch4_nonfossil = 25.3 if edition == "errata_2025" else 27.0
    target_n2o = 267.0 if edition == "errata_2025" else 273.0
    target_hfc134a = 1470.0 if edition == "errata_2025" else 1526.0

    mismatches: list[dict[str, Any]] = []
    for fid, info in sorted(by_flow_id.items()):
        name = str(info["flow_name"] or "")
        val = info["value"]
        lname = name.lower()
        expected: float | None = None
        if lname == "methane" or "methane, fossil" in lname:
            expected = target_ch4_fossil
        elif "methane, biogenic" in lname or "methane, non-fossil" in lname:
            expected = target_ch4_nonfossil
        elif lname.startswith("nitrous oxide"):
            expected = target_n2o
        elif lname == "hfc-134a":
            expected = target_hfc134a
        if expected is not None and abs(val - expected) > 1e-9:
            mismatches.append(
                {
                    "flow_id": fid,
                    "flow_name": name,
                    "openlca_value": val,
                    "expected_value": expected,
                }
            )

    return {
        "edition": edition,
        "category_id": str(category.get("@id") or category.get("id") or ""),
        "category_name": category.get("name"),
        "factor_count": len(factors_raw),
        "openlca_factor_set_sha256": openlca_factor_set_sha256(category, method=method),
        "has_generic_co2": FLCAC_CO2_GENERIC_FLOW_ID in by_flow_id,
        "has_fossil_co2_unspecified": FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID in by_flow_id,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "equivalent": len(mismatches) == 0,
    }


def build_pinned_ar6_openlca_method_package(
    base_category: Mapping[str, Any],
    *,
    edition: Literal["errata_2025", "2021"] = "errata_2025",
    include_fossil_co2_candidate: bool = True,
) -> dict[str, Any]:
    """Build a deterministic pinned openLCA JSON-LD ImpactMethod + ImpactCategory.

    Clones the factor list from ``base_category`` (e.g. FLCAC ``AR6-100``), applies the
    7 October 2025 IPCC Table 7.15 errata updates when ``edition == "errata_2025"``, and
    optionally adds ``Carbon dioxide, fossil`` (349b29d1-...) at factor 1.0 kg CO2e/kg.
    """
    method_label = (
        "IPCC-AR6-GWP100-ERRATA-2025" if edition == "errata_2025" else "IPCC-AR6-GWP100-2021"
    )
    method_id = _det_uuid(f"method:{method_label}")
    category_id = _det_uuid(f"category:{method_label}")

    factors_out: list[dict[str, Any]] = []
    seen_flow_ids: set[str] = set()
    updated_count = 0

    raw_factors: Sequence[Mapping[str, Any]] = base_category.get("impactFactors") or ()
    for item in raw_factors:
        cloned = deepcopy(dict(item))
        flow = cloned.get("flow") or {}
        fid = str(flow.get("@id") or flow.get("id") or "")
        seen_flow_ids.add(fid)
        if edition == "errata_2025":
            new_val = ERRATA_2025_FLOW_UPDATES.get(fid)
            if new_val is None:
                lname = str(flow.get("name") or "").lower()
                if lname == "methane" or "methane, fossil" in lname:
                    new_val = 28.1
                elif "methane, biogenic" in lname or "methane, non-fossil" in lname:
                    new_val = 25.3
                elif lname.startswith("nitrous oxide"):
                    new_val = 267.0
                elif lname == "hfc-134a":
                    new_val = 1470.0
            if new_val is not None and float(cloned.get("value", 0.0)) != new_val:
                cloned["value"] = new_val
                updated_count += 1
        factors_out.append(cloned)

    if include_fossil_co2_candidate and FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID not in seen_flow_ids:
        # Reuse unit/flowProperty structure from generic CO2 if present
        template_unit = {
            "@type": "Unit",
            "@id": "20aadc24-a391-41cf-b340-3e4529f44bde",
            "name": "kg",
        }
        template_prop = {
            "@type": "FlowProperty",
            "@id": "93a60a56-a3c8-11da-a746-0800200b9a66",
            "name": "Mass",
        }
        for existing in factors_out:
            if (existing.get("flow") or {}).get("@id") == FLCAC_CO2_GENERIC_FLOW_ID:
                if existing.get("unit"):
                    template_unit = deepcopy(existing["unit"])
                if existing.get("flowProperty"):
                    template_prop = deepcopy(existing["flowProperty"])
                break
        factors_out.append(
            {
                "@type": "ImpactFactor",
                "flow": {
                    "@type": "Flow",
                    "@id": FLCAC_CO2_FOSSIL_UNSPECIFIED_FLOW_ID,
                    "name": "Carbon dioxide, fossil",
                    "flowType": "ELEMENTARY_FLOW",
                    "category": "Elementary flows/Emission to air/unspecified",
                },
                "flowProperty": template_prop,
                "unit": template_unit,
                "value": 1.0,
            }
        )

    category_obj: dict[str, Any] = {
        "@type": "ImpactCategory",
        "@id": category_id,
        "name": f"Climate change - {method_label}",
        "version": "01.00.000",
        "refUnit": "kg CO2e",
        "description": (
            f"MOBIUS pinned openLCA ImpactCategory aligned to {method_label}. "
            "Proposed candidate; requires Track 1/Track 2 and scientific sign-off before "
            "generating a production method-equivalence attestation."
        ),
        "impactFactors": factors_out,
    }
    method_obj: dict[str, Any] = {
        "@type": "ImpactMethod",
        "@id": method_id,
        "name": (
            "IPCC AR6 GWP100 (2025 errata)"
            if edition == "errata_2025"
            else "IPCC AR6 GWP100 (2021 published)"
        ),
        "version": "01.00.000",
        "description": f"Pinned openLCA ImpactMethod for {method_label}.",
        "impactCategories": [
            {
                "@type": "ImpactCategory",
                "@id": category_id,
                "name": category_obj["name"],
            }
        ],
    }

    digest = openlca_factor_set_sha256(category_obj, method=method_obj)
    return {
        "edition": edition,
        "method_name": method_label,
        "impact_method": method_obj,
        "impact_category": category_obj,
        "updated_factor_count": updated_count,
        "total_factor_count": len(factors_out),
        "openlca_factor_set_sha256": digest,
    }


def build_pinned_ar6_openlca_method_archive(
    base_category: Mapping[str, Any],
    *,
    edition: Literal["errata_2025", "2021"] = "errata_2025",
    include_fossil_co2_candidate: bool = True,
) -> dict[str, Any]:
    """Build a deterministic openLCA JSON-LD ZIP containing a pinned AR6 method.

    The archive contains only the ImpactMethod and ImpactCategory. It is an
    importable research candidate; importing it into a live database and
    approving it for production are separate decisions.
    """
    import olca_schema as schema

    package = build_pinned_ar6_openlca_method_package(
        base_category,
        edition=edition,
        include_fossil_co2_candidate=include_fossil_co2_candidate,
    )
    category = schema.ImpactCategory.from_dict(package["impact_category"])
    method = schema.ImpactMethod.from_dict(package["impact_method"])
    if not category.id or not method.id:
        raise ValueError("Pinned AR6 method archive entities must have deterministic IDs.")
    if not any(
        str(getattr(ref, "id", "")) == category.id for ref in (method.impact_categories or [])
    ):
        raise ValueError("Pinned AR6 ImpactMethod does not reference its category.")

    def canonical_entity(entity: Any) -> bytes:
        payload = json.loads(entity.to_json())
        payload.pop("lastChange", None)
        return json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        metadata = zipfile.ZipInfo("meta.info.json", date_time=(2026, 12, 11, 0, 0, 0))
        metadata.compress_type = zipfile.ZIP_DEFLATED
        metadata.create_system = 0
        archive.writestr(
            metadata,
            json.dumps({"olca_schema_version": 2}, sort_keys=True, separators=(",", ":")),
        )
        for folder, entity in (
            ("impact_categories", category),
            ("impact_methods", method),
        ):
            entry = zipfile.ZipInfo(f"{folder}/{entity.id}.json", date_time=(2026, 12, 11, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 0
            archive.writestr(entry, canonical_entity(entity))

    archive_bytes = output.getvalue()
    return {
        **package,
        "archive_bytes": archive_bytes,
        "archive_sha256": hashlib.sha256(archive_bytes).hexdigest(),
        "impact_category": json.loads(category.to_json()),
        "impact_method": json.loads(method.to_json()),
    }
