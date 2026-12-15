"""Production product systems for the NumPy engine.

A vehicle's product system is pinned in ``mobius.vehicle_product_system``: ``model_ref`` names the
root process (one vehicle) in the same dataset version, and ``model_content_sha256`` pins its
content. When a run is queued, the root and every process it reaches through explicit
``provider_id`` links are loaded, checked and stored in the run snapshot, so the calculation runs
on exactly what was pinned. Nothing is inferred: a missing link, stage, factor or approval refuses
the run with the reason.

The product system covers every stage except use. Maintenance depends on distance (methodology
2.3), so the root buys it per km: one input of exactly 1 km per maintenance process, which the run
multiplies by the scenario's lifetime distance. The use stage is
calculated from equations (2)-(3) of docs/methodology.md with the run's sourced parameters, so a
product system that also models use would count it twice and is refused.
"""

from __future__ import annotations

import argparse
import json
import tomllib
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import Connection, create_engine, text

from app.errors import MobiusError
from app.provenance.snapshot import snapshot_hash

MODEL_STAGES = ("materials", "components", "assembly", "distribution", "maintenance", "end_of_life")
CHARACTERISATION_FILE = Path(__file__).resolve().parent / "engine" / "characterisation.toml"

# Parameters the production calculation reads, by powertrain. Sensitivity varies only these, so
# every bar in the tornado chart moves a value the calculation actually uses.
BOUND_PARAMETERS = {
    "BEV": ("grid_ef", "eta_batt", "eta_chg", "lambda_td", "lifetime_km"),
    "ICE_PETROL": ("fe_test", "k_rw", "ef_fuel", "ncv", "density", "lifetime_km"),
    "ICE_DIESEL": ("fe_test", "k_rw", "ef_fuel", "ncv", "density", "lifetime_km"),
    "HEV": ("fe_test", "k_rw", "ef_fuel", "ncv", "density", "lifetime_km"),
    "FFV": ("fe_test", "k_rw", "ef_fuel", "ncv", "density", "lifetime_km"),
    "LPG": ("fe_test", "k_rw", "ef_fuel", "ncv", "density", "lifetime_km"),
    "CNG": ("fe_test", "k_rw", "ef_fuel", "ncv", "lifetime_km"),
    "PHEV": (
        "grid_ef",
        "eta_batt",
        "eta_chg",
        "lambda_td",
        "fe_test",
        "k_rw",
        "ef_fuel",
        "ncv",
        "density",
        "uf_ev",
        "lifetime_km",
    ),
    "FCEV": ("fe_test", "k_rw", "h2_wtt_kg_co2e_per_kg", "lifetime_km"),
}

_GASOLINE_FULL_CHAIN_EXTRA = ("gasoline_wtt_g_co2e_per_mj",)
_E20_FULL_CHAIN_EXTRA = (
    "gasoline_wtt_g_co2e_per_mj",
    "e20_ethanol_share",
    "e20_fe_penalty_e20_tuned",
    "ethanol_wtt_g_co2e_per_mj",
    "ethanol_lhv_mj_per_l",
    "ethanol_density_kg_per_l",
    "ethanol_iluc_kg_co2e_per_l",
)

FULL_CHAIN_BOUND_PARAMETERS = {
    "BEV": (
        *BOUND_PARAMETERS["BEV"],
        "coal_mining_ch4_per_mwh",
        "coal_transport_per_mwh",
        "grid_coal_share",
        "grid_ch4_per_kwh",
        "grid_n2o_per_kwh",
    ),
    "ICE_PETROL": (*BOUND_PARAMETERS["ICE_PETROL"], *_E20_FULL_CHAIN_EXTRA),
    "ICE_DIESEL": (*BOUND_PARAMETERS["ICE_DIESEL"], "research-canonical-diesel-wtt-co2e"),
    "HEV": (*BOUND_PARAMETERS["HEV"], *_GASOLINE_FULL_CHAIN_EXTRA),
    "FFV": (*BOUND_PARAMETERS["FFV"], *_GASOLINE_FULL_CHAIN_EXTRA),
    "PHEV": (
        *BOUND_PARAMETERS["PHEV"],
        *_GASOLINE_FULL_CHAIN_EXTRA,
        "coal_mining_ch4_per_mwh",
        "coal_transport_per_mwh",
        "grid_coal_share",
        "grid_ch4_per_kwh",
        "grid_n2o_per_kwh",
    ),
}

OPTIONAL_SENSITIVITY_PARAMETERS = frozenset({"cast_al_recycled_share"})

_QUALITY_FIELDS = (
    "source_type",
    "verification",
    "origin",
    "transformation",
    "estimation_basis",
    "publication_status",
)


def _refuse(message: str, code: str = "SOURCE_REQUIRED", status: int = 409) -> MobiusError:
    return MobiusError(code, message, status)


def load_product_system(db: Connection, dataset_version_id: UUID, root_code: str) -> dict[str, Any]:
    """Load the root process and its explicit provider closure as plain, hashable data."""
    # The pin hashes these amounts, so read them exactly. Some hosts (Supabase) default to
    # extra_float_digits = 0, which rounds doubles to 15 digits and breaks every pin there.
    db.execute(text("SET extra_float_digits = 3"))
    rows = (
        db.execute(
            text("""
            WITH RECURSIVE closure(id) AS (
                SELECT p.id FROM mobius.process p
                WHERE p.dataset_version_id = :version AND p.code = :root
                UNION
                SELECT x.provider_id
                FROM mobius.exchange x JOIN closure c ON x.process_id = c.id
                WHERE x.provider_id IS NOT NULL AND x.direction = 'input'
                  AND NOT x.is_elementary AND NOT x.is_cutoff
            )
            SELECT p.code, p.name, p.stage, p.boundary, p.gas_basis, p.gwp_set,
                   p.dataset_version_id, p.source_type, p.verification, p.origin,
                   p.transformation, p.estimation_basis, p.publication_status,
                   x.id AS exchange_id, x.direction, x.flow_code, x.is_reference,
                   x.is_elementary, x.amount, u.symbol AS unit, prov.code AS provider_code,
                   x.is_cutoff, x.cutoff_reason, x.required_boundary_tag,
                   x.credit_kind, x.credit_evidence,
                   es.source_id, es.locator, s.citation_key, s.title, s.publisher,
                   s.edition, l.code AS licence_code,
                   l.may_store_values, l.may_transform_values, l.may_redistribute_values,
                   exchange_source_rows.sources AS exchange_source_rows
            FROM closure c
            JOIN mobius.process p ON p.id = c.id
            JOIN mobius.exchange x ON x.process_id = p.id
            JOIN mobius.unit u ON u.id = x.unit_id
            LEFT JOIN mobius.process prov ON prov.id = x.provider_id
            LEFT JOIN mobius.exchange_source es ON es.exchange_id = x.id AND es.role = 'primary'
            LEFT JOIN mobius.source s ON s.id = es.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'id', source.id,
                        'citation_key', source.citation_key,
                        'title', source.title,
                        'publisher', source.publisher,
                        'edition', source.edition,
                        'locator', exchange_source.locator,
                        'licence_code', licence.code,
                        'may_store_values', licence.may_store_values,
                        'may_transform_values', licence.may_transform_values,
                        'may_redistribute_values', licence.may_redistribute_values,
                        'role', exchange_source.role
                    ) ORDER BY CASE exchange_source.role WHEN 'primary' THEN 0 ELSE 1 END,
                               source.citation_key
                ) AS sources
                FROM mobius.exchange_source exchange_source
                JOIN mobius.source source ON source.id = exchange_source.source_id
                JOIN mobius.licence licence ON licence.id = source.licence_id
                WHERE exchange_source.exchange_id = x.id
                  AND exchange_source.role IN ('primary', 'supporting')
            ) exchange_source_rows ON TRUE
            ORDER BY p.code, x.id
        """),
            {"version": dataset_version_id, "root": root_code},
        )
        .mappings()
        .all()
    )
    if not rows:
        raise _refuse(f"Product-system root process {root_code} is not in this dataset version")
    processes: dict[str, dict[str, Any]] = {}
    closure_permissions: dict[str, dict[str, Any]] = {}
    unverified_processes: list[str] = []
    placeholder_processes: list[str] = []
    unsourced_elementary: list[str] = []
    for row in rows:
        if row["dataset_version_id"] != dataset_version_id:
            raise _refuse(
                f"Product system links to {row['code']} in another dataset version",
                "VERSION_MISMATCH",
            )
        process = processes.setdefault(
            row["code"],
            {
                "code": row["code"],
                "name": row["name"],
                "stage": row["stage"],
                "boundary": row["boundary"],
                "gas_basis": row["gas_basis"],
                "gwp_set": row["gwp_set"],
                "quality": {field: row[field] for field in _QUALITY_FIELDS},
                "reference": None,
                "inputs": [],
                "elementary": [],
                "source": None,
                "exchange_sources": [],
            },
        )
        if row["publication_status"] == "placeholder" and row["code"] not in placeholder_processes:
            placeholder_processes.append(row["code"])
        if (
            row["verification"] != "verified"
            and row["source_type"] != "team"
            and row["code"] not in unverified_processes
        ):
            unverified_processes.append(row["code"])
        amount = float(row["amount"])
        if row["is_reference"]:
            if process["reference"] is not None:
                raise _refuse(f"Process {row['code']} has multiple reference products")
            if row["direction"] != "output" or row["is_elementary"]:
                raise _refuse(f"Process {row['code']} reference exchange must be a product output")
            process["reference"] = {"flow": row["flow_code"], "amount": amount, "unit": row["unit"]}
        elif row["is_elementary"]:
            if row["source_id"] is None:
                unsourced_elementary.append(f"{row['code']}:{row['flow_code']}")
            elem: dict[str, Any] = {
                "flow": row["flow_code"],
                "direction": row["direction"],
                "amount": amount,
                "unit": row["unit"],
            }
            if row["credit_kind"] is not None:
                elem["credit_kind"] = row["credit_kind"]
            if row["credit_evidence"]:
                elem["credit_evidence"] = row["credit_evidence"]
            process["elementary"].append(elem)
        elif row["direction"] == "input":
            if row["is_cutoff"] and not (row["cutoff_reason"] or "").strip():
                raise _refuse(f"Process {row['code']} cut-off exchange lacks a reason")
            item: dict[str, Any] = {
                "flow": row["flow_code"],
                "amount": amount,
                "unit": row["unit"],
                "provider": row["provider_code"],
                "cutoff": bool(row["is_cutoff"]),
            }
            if row["required_boundary_tag"] is not None:
                item["required_boundary_tag"] = row["required_boundary_tag"]
            process["inputs"].append(item)
        else:
            raise _refuse(
                f"Process {row['code']} has a second product output; no allocation contract exists"
            )
        source_rows = row["exchange_source_rows"] or []
        for source_row in source_rows:
            sid = str(source_row["id"])
            closure_permissions[sid] = {
                "citation_key": source_row["citation_key"],
                "licence_code": source_row["licence_code"],
                "store": bool(source_row["may_store_values"]),
                "transform": bool(source_row["may_transform_values"]),
                "redistribute": bool(source_row["may_redistribute_values"]),
            }
            src_summary = {
                "id": sid,
                "citation_key": source_row["citation_key"],
                "title": source_row["title"],
                "publisher": source_row["publisher"],
                "edition": source_row["edition"],
                "locator": source_row["locator"] or "",
                "licence_code": source_row["licence_code"],
                "role": source_row["role"],
            }
            if sid not in {s["id"] for s in process["exchange_sources"]}:
                process["exchange_sources"].append(src_summary)
            # Keep the primary citation in the compact field; retain every permitted source in
            # exchange_sources and closure_permissions so supporting factor citations and their
            # licences travel through the immutable run snapshot too.
            if source_row["role"] == "primary" and (
                row["is_elementary"] or process["source"] is None
            ):
                process["source"] = src_summary
    _check_structure(processes, root_code)
    return {
        "root": root_code,
        "processes": [processes[code] for code in sorted(processes)],
        "closure_provenance": {
            "source_permissions": closure_permissions,
            "unverified_processes": sorted(unverified_processes),
            "placeholder_processes": sorted(placeholder_processes),
            "unsourced_elementary": sorted(unsourced_elementary),
        },
    }


def _check_structure(processes: dict[str, dict[str, Any]], root_code: str) -> None:
    if root_code not in processes:
        raise _refuse(f"Product-system root process {root_code} is missing")
    root_ref = processes[root_code].get("reference")
    if root_ref is not None and (root_ref["amount"] != 1 or root_ref["unit"] != "item"):
        raise _refuse(
            f"Root process {root_code} must supply 1 item, "
            f"got {root_ref['amount']} {root_ref['unit']}",
            "BOUNDARY_MISMATCH",
        )
    for process in processes.values():
        code = process["code"]
        if process["reference"] is None:
            raise _refuse(f"Process {code} has no reference product")
        if process["reference"]["amount"] <= 0:
            raise _refuse(f"Process {code} has a non-positive reference amount")
        if code != root_code and process["stage"] is None:
            raise _refuse(f"Process {code} has no lifecycle stage")
        if process["stage"] == "use":
            raise _refuse(
                f"Process {code} models the use stage, which the run calculates from its "
                "parameters; including it would count use twice",
                "BOUNDARY_MISMATCH",
            )
        for item in process["inputs"]:
            if item["provider"] is None and not item["cutoff"]:
                raise _refuse(f"Process {code} has an input without a provider or a cut-off")
            if not item["cutoff"]:
                if item["provider"] not in processes:
                    raise _refuse(f"Process {code} references missing provider {item['provider']}")
                _check_link(process, item, processes[item["provider"]], code == root_code)
    per_km = [
        item["provider"]
        for item in processes[root_code]["inputs"]
        if item["unit"] == "km" and not item["cutoff"]
    ]
    if len(set(per_km)) != len(per_km):
        raise _refuse(
            f"Root process {root_code} buys the same maintenance process twice", "BOUNDARY_MISMATCH"
        )
    if processes[root_code]["stage"] == "maintenance":
        raise _refuse(f"Root process {root_code} cannot be a maintenance process")
    covered = {p["stage"] for p in processes.values() if p["stage"] is not None}
    missing = [stage for stage in MODEL_STAGES if stage not in covered]
    if missing:
        raise _refuse("Product system lacks stages: " + ", ".join(missing))


def _check_link(
    buyer: dict[str, Any], item: dict[str, Any], provider: dict[str, Any], from_root: bool
) -> None:
    link = f"{buyer['code']} \u2190 {provider['code']}"
    reference = provider["reference"]
    if reference is None:
        raise _refuse(f"Process {provider['code']} has no reference product")
    if (item["flow"], item["unit"]) != (reference["flow"], reference["unit"]):
        raise _refuse(
            f"{link}: needs {item['flow']} in {item['unit']}, but the provider supplies "
            f"{reference['flow']} in {reference['unit']}"
        )
    required_tag = item.get("required_boundary_tag")
    provider_boundary = provider.get("boundary")
    if (
        required_tag is not None
        and provider_boundary is not None
        and required_tag != provider_boundary
    ):
        raise _refuse(
            f"{link}: requires boundary {required_tag}, but provider is {provider_boundary}",
            "BOUNDARY_MISMATCH",
        )
    maintenance = provider["stage"] == "maintenance"
    if from_root:
        # The run scales km inputs of the root by lifetime distance; only maintenance may scale.
        if maintenance != (item["unit"] == "km") or (maintenance and item["amount"] != 1):
            raise _refuse(
                f"{link}: the root buys maintenance, and only maintenance, as exactly 1 km",
                "BOUNDARY_MISMATCH",
            )
    elif maintenance != (buyer["stage"] == "maintenance"):
        # Mixed chains would put distance-dependent emissions in a fixed stage, or the reverse.
        raise _refuse(
            f"{link}: maintenance and fixed-stage processes cannot supply each other",
            "BOUNDARY_MISMATCH",
        )


def model_content_hash(product_system: dict[str, Any]) -> str:
    """Hash of what the calculation reads. Sources and quality labels are not part of it."""

    def _clean_input(item: dict[str, Any]) -> dict[str, Any]:
        return {
            k: item[k]
            for k in ("flow", "amount", "unit", "provider", "cutoff", "required_boundary_tag")
            if k in item
        }

    def _clean_elem(item: dict[str, Any]) -> dict[str, Any]:
        return {
            k: item[k]
            for k in ("flow", "direction", "amount", "unit", "credit_kind", "credit_evidence")
            if k in item
        }

    return snapshot_hash(
        {
            "root": product_system["root"],
            "processes": [
                {
                    "code": process["code"],
                    "stage": process["stage"],
                    "gas_basis": process["gas_basis"],
                    "gwp_set": process["gwp_set"],
                    "reference": process["reference"],
                    "inputs": [_clean_input(item) for item in process["inputs"]],
                    "elementary": [_clean_elem(item) for item in process["elementary"]],
                }
                for process in product_system["processes"]
            ],
        }
    )


def apply_cast_al_recycled_share(
    product_system: dict[str, Any],
    share: float,
    *,
    wrought_al_tonnes: float,
    cast_al_tonnes: float,
) -> dict[str, Any]:
    """Return an ephemeral product-system copy mixing primary & secondary cast Al."""
    if not 0.0 <= share <= 1.0:
        raise ValueError("cast_al_recycled_share must be within [0, 1]")
    adjusted = deepcopy(product_system)
    root_code = adjusted.get("root")
    primary_target = wrought_al_tonnes + (1.0 - share) * cast_al_tonnes
    secondary_target = share * cast_al_tonnes
    for proc in adjusted.get("processes", ()):
        if proc.get("code") != root_code:
            continue
        has_prim = False
        has_sec = False
        for item in proc.get("inputs", ()):
            prov = item.get("provider")
            if prov == "aluminium-primary-india" and not item.get("cutoff"):
                item["amount"] = (
                    primary_target if item.get("unit") == "t" else primary_target * 1000.0
                )
                has_prim = True
            elif prov == "aluminium-secondary-india" and not item.get("cutoff"):
                item["amount"] = (
                    secondary_target if item.get("unit") == "t" else secondary_target * 1000.0
                )
                has_sec = True
        if not (has_prim and has_sec):
            raise ValueError(
                "Root product system requires both aluminium-primary-india and "
                "aluminium-secondary-india providers to apply cast_al_recycled_share"
            )
    return adjusted


RESEARCH_METHOD_NAME = "RESEARCH-SCENARIO-MIXED-GWP100"


def _load_characterisation_by_status(
    path: Path, *, target_status: Literal["approved", "proposed", "research"]
) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for name, method in config.get("methods", {}).items():
        status = method.get("status")
        if status != target_status:
            continue
        if status == "approved" and (
            not method.get("approved_by") or not method.get("approved_on")
        ):
            raise ValueError(f"Characterisation method {name} is approved without an approver")
        factors = method.get("factors", {})
        if not factors:
            raise ValueError(f"Characterisation method {name} has no factors")
        entry: dict[str, Any] = {
            "method": name,
            "status": status,
            "version": str(method["version"]),
            "accepts_co2e_gwp_sets": list(method.get("accepts_co2e_gwp_sets", [])),
            "factors": {
                flow: {"value": float(item["factor"]), "unit": str(item["unit"])}
                for flow, item in sorted(factors.items())
            },
        }
        if target_status in {"proposed", "research"}:
            entry["research_only"] = True
        out[name] = entry
    return out


def load_characterisation(
    path: Path = CHARACTERISATION_FILE, *, include_research: bool = False
) -> dict[str, dict[str, Any]]:
    """Return approved production methods, optionally adding proposed/research methods."""
    approved = _load_characterisation_by_status(path, target_status="approved")
    if include_research:
        approved.update(_load_characterisation_by_status(path, target_status="proposed"))
        approved.update(_load_characterisation_by_status(path, target_status="research"))
    return approved


def load_research_characterisation(path: Path = CHARACTERISATION_FILE) -> dict[str, dict[str, Any]]:
    """Return explicit opt-in research factor sets (never treated as production-approved)."""
    return _load_characterisation_by_status(path, target_status="research")


def select_characterisation_sets(
    *,
    allow_internal_educational_use: bool,
    allow_research_characterisation: bool,
    path: Path = CHARACTERISATION_FILE,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Unified policy returning (approved_production_sets, opt_in_internal_research_sets).

    Production approved methods contain only `status = "approved"`.
    Both `proposed` and `research` methods are permitted strictly when internal
    educational disclosure and explicit research characterisation opt-in are both active.
    """
    approved_sets = load_characterisation(path, include_research=False)
    if not (allow_internal_educational_use and allow_research_characterisation):
        return approved_sets, {}
    all_internal = load_characterisation(path, include_research=True)
    research_allowed = {
        name: cfg for name, cfg in all_internal.items() if name not in approved_sets
    }
    return approved_sets, research_allowed


def factor_sets_match(current: dict[str, Any] | None, pinned: dict[str, Any]) -> bool:
    """Verify whether a pinned factor set matches the active method without factor drift.

    Preserves reproducibility for pre-`status` immutable historical snapshots whose
    method, version, factors, units, `accepts_co2e_gwp_sets`, and `research_only`
    flags are otherwise byte-for-byte equivalent.
    """
    if current is None:
        return False
    if snapshot_hash(current) == snapshot_hash(pinned):
        return True
    if "status" in current and "status" not in pinned:
        if bool(current.get("research_only", False)) != bool(pinned.get("research_only", False)):
            return False
        without_status = {k: v for k, v in current.items() if k != "status"}
        return snapshot_hash(without_status) == snapshot_hash(pinned)
    return False


def check_characterisation(
    product_system: dict[str, Any], factor_set: dict[str, Any] | None, method: str
) -> None:
    """Refuse a run whose emissions the approved method cannot characterise consistently."""
    if factor_set is None:
        raise _refuse(f"Characterisation method {method} is not approved for production runs")
    factors = factor_set["factors"]
    accepted = set(factor_set["accepts_co2e_gwp_sets"])
    for process in product_system["processes"]:
        for item in process["elementary"]:
            factor = factors.get(item["flow"])
            if factor is None:
                raise _refuse(f"{method} has no approved factor for flow {item['flow']}")
            if factor["unit"] != item["unit"]:
                raise _refuse(
                    f"Flow {item['flow']} in {process['code']} is in {item['unit']}, "
                    f"but its {method} factor is per {factor['unit']}"
                )
        # A CO2e figure already carries a GWP basis; AR5 and AR6 are never mixed (methodology 3).
        if process["gas_basis"] == "co2e" and process["gwp_set"] not in accepted:
            raise _refuse(
                f"Process {process['code']} reports CO2e under {process['gwp_set']}, "
                f"which {method} does not accept"
            )


def main() -> None:
    """Print the content hash to pin for a root process, after the same checks a run makes."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--dataset-version", required=True, help="dataset version label")
    parser.add_argument("--root", required=True, help="root process code (model_ref)")
    args = parser.parse_args()
    url = args.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    with create_engine(url).connect() as db:
        version = db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label = :label"),
            {"label": args.dataset_version},
        ).scalar_one()
        try:
            product_system = load_product_system(db, version, args.root)
        except MobiusError as error:
            raise SystemExit(f"Not pinnable: {error.message}") from None
    print(
        json.dumps(
            {
                "model_ref": args.root,
                "model_content_sha256": model_content_hash(product_system),
                "processes": len(product_system["processes"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
