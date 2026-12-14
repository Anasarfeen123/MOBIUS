#!/usr/bin/env python3
"""Build successor draft dataset `nexon-research-scenario-20261211-evidence-v1`.

Clones `nexon-research-scenario-20261210-cutoff-v2` non-destructively into a new
isolated draft dataset (`status='draft'`, `is_synthetic=false`) in the review
database. Preserves all pinned baseline assumptions (150,000 km / 15 years,
road freight, 0 avoided credits cut-off, explicit unknown residual mass) with
NO baseline activation or public release: newly verified V2/E-series private
evidence records are recorded as non-activated reference/sensitivity candidates
because none replace missing OEM/Indian-supplier primary measurements.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "api"
for p in (str(REPO_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.calc.evidence_sensitivities import (  # type: ignore[import-untyped]
    coal_stack_nonco2_envelope,
    pvdf_cell_sensitivity,
    refrigerant_r134a_sensitivity,
)
from app.calc.fuel_boundary import ev_full_chain_gen_breakdown  # type: ignore[import-untyped]
from app.calc.research_scenarios import exploratory_e20_use_phase  # type: ignore[import-untyped]
from app.engine_adapter import ProductionNumpyAdapter  # type: ignore[import-untyped]
from app.execution import active_characterisation_sets, resolve_snapshot  # type: ignore[import-untyped]
from app.production_model import (  # type: ignore[import-untyped]
    load_characterisation,
    load_product_system,
    model_content_hash,
)
from app.schemas import Blend, GridScenario, Scenario  # type: ignore[import-untyped]

SRC_LABEL = "nexon-research-scenario-20261210-cutoff-v2"
DST_LABEL = "nexon-research-scenario-20261211-evidence-v1"

SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})
ALLOWED_ISOLATED_DBS = frozenset({"mobius_evidence_review_20261211", "mobius_test"})


def _uid(kind: str, seed: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"mobius:evidence-v1:{kind}:{seed}")


def _serialize_row(row_d: dict[str, Any]) -> dict[str, Any]:
    return {
        k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in row_d.items()
    }


def _is_loopback_host(host: str | None) -> bool:
    return host in {None, "", "localhost", "127.0.0.1", "::1"}


def _compute_sensitivity_outputs(
    db: Connection, dataset_version_id: uuid.UUID
) -> dict[str, Any]:
    """Compute baseline verification and non-activated sensitivity cases."""
    param_rows = db.execute(
        text(
            "SELECT code, base_value FROM mobius.parameter WHERE dataset_version_id = :v"
        ),
        {"v": dataset_version_id},
    ).fetchall()
    pmap = {str(r[0]): float(r[1]) for r in param_rows}
    pmap.setdefault("grid_ef", 0.675)

    # 1. Grid alternative sensitivity (coal-only 0.654929 vs all-thermal 0.696403)
    pmap_all_thermal = dict(pmap)
    pmap_all_thermal["grid_coal_share"] = 0.6964026
    grid_sensitivity = {
        "coal_share_base_v22": pmap["grid_coal_share"],
        "ev_gen_2021_overlap_disclosed": ev_full_chain_gen_breakdown(
            pmap, ar6_edition="2021"
        ),
        "ev_gen_2021_excl_grid_ch4": ev_full_chain_gen_breakdown(
            pmap,
            ar6_edition="2021",
            grid_ch4_boundary_mode="exclude_unverified_grid_ch4",
        ),
        "ev_gen_errata_2025": ev_full_chain_gen_breakdown(
            pmap, ar6_edition="errata_2025"
        ),
        "ev_gen_all_thermal_2021": ev_full_chain_gen_breakdown(
            pmap_all_thermal, ar6_edition="2021"
        ),
    }

    # 2. Actual pinned baseline & cast-Al recycled content 0/50/100% via resolve_snapshot
    approved = load_characterisation(include_research=False)
    all_sets = load_characterisation(include_research=True)
    research = {k: v for k, v in all_sets.items() if k not in approved}
    adapter = ProductionNumpyAdapter(
        approved_methods=tuple(approved),
        approved_factor_sets=approved,
        research_factor_sets=research,
    )
    active_characterisation_sets(
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
        adapter=adapter,
    )

    def _run_dataset_variants(
        ds_vid: uuid.UUID, ds_label: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        variants = (
            db.execute(
                text("""
                    SELECT vv.id, vv.powertrain_code, vv.variant, vps.model_ref
                    FROM mobius.vehicle_variant vv
                    JOIN mobius.vehicle_product_system vps ON vps.variant_id = vv.id
                    WHERE vv.dataset_version_id = :v
                    ORDER BY vv.powertrain_code
                """),
                {"v": ds_vid},
            )
            .mappings()
            .all()
        )
        base_out: dict[str, Any] = {}
        al_out: dict[str, Any] = {}
        for var in variants:
            mref = str(var["model_ref"])
            vid = var["id"]
            per_share: dict[str, Any] = {}
            for label, share in (
                ("0pct_primary_default", 0.0),
                ("50pct_exploratory", 0.5),
                ("80pct_sector_proxy", 0.8),
                ("100pct_secondary", 1.0),
            ):
                sc = Scenario(
                    dataset_version=ds_label,
                    lifetime_km=150000,
                    years=15,
                    grid_scenario=GridScenario.CONSTANT,
                    blend=Blend.E0,
                    full_chain=True,
                    occupancy=1.0,
                    battery_replacement=0,
                    cell_country="IN",
                    overrides={"cast_al_recycled_share": share},
                )
                _, snap = resolve_snapshot(
                    db,
                    vid,
                    sc,
                    adapter,
                    allow_internal_educational_use=True,
                    allow_research_characterisation=True,
                )
                res = adapter.calculate(snap)
                entry = {
                    "variant_id": str(vid),
                    "powertrain_code": str(var["powertrain_code"]),
                    "variant": str(var["variant"]),
                    "model_content_sha256": snap["model_content_sha256"],
                    "characterisation": snap["characterisation"],
                    "characterisation_sha256": snap["characterisation_sha256"],
                    "total_kg_co2e": res.engine_result.total_kg_co2e,
                    "fixed_kg_co2e": res.fixed_kg_co2e,
                    "per_km_kg_co2e": res.per_km_kg_co2e,
                    "eol_credit_kg_co2e": res.engine_result.eol_credit_kg_co2e,
                    "stages": dict(res.engine_result.stages),
                    "quality": snap.get("quality"),
                    "cutoff_share": snap.get("cutoff_share"),
                }
                per_share[label] = entry
                if share == 0.0:
                    base_out[mref] = entry
            al_out[mref] = per_share
        return base_out, al_out

    baseline_models, cast_al_sensitivity = _run_dataset_variants(
        dataset_version_id, DST_LABEL
    )

    # Compare against actual rerun of parent cutoff-v2 under identical inputs
    parent_row = (
        db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
            {"l": SRC_LABEL},
        )
        .mappings()
        .first()
    )
    parent_comparison: dict[str, Any] = {}
    if parent_row is not None:
        parent_base, _ = _run_dataset_variants(parent_row["id"], SRC_LABEL)
        for mref, child_entry in baseline_models.items():
            p_entry = parent_base.get(mref, {})
            parent_comparison[mref] = {
                "parent_total_kg_co2e": p_entry.get("total_kg_co2e"),
                "child_total_kg_co2e": child_entry.get("total_kg_co2e"),
                "delta_kg_co2e": (
                    round(child_entry["total_kg_co2e"] - p_entry["total_kg_co2e"], 9)
                    if "total_kg_co2e" in p_entry
                    else None
                ),
                "model_content_sha256_match": (
                    child_entry.get("model_content_sha256")
                    == p_entry.get("model_content_sha256")
                ),
            }

    # Breakeven km (BEV vs ICE at 0% primary default)
    ev_b = baseline_models.get("nexon-ev-vehicle")
    ice_b = baseline_models.get("nexon-petrol-vehicle")
    breakeven: dict[str, Any] = {}
    if ev_b and ice_b:
        per_km_diff = ice_b["per_km_kg_co2e"] - ev_b["per_km_kg_co2e"]
        fixed_diff = ev_b["fixed_kg_co2e"] - ice_b["fixed_kg_co2e"]
        breakeven = {
            "ev_fixed_kg_co2e": ev_b["fixed_kg_co2e"],
            "ice_fixed_kg_co2e": ice_b["fixed_kg_co2e"],
            "ev_per_km_kg_co2e": ev_b["per_km_kg_co2e"],
            "ice_per_km_kg_co2e": ice_b["per_km_kg_co2e"],
            "breakeven_km": round(fixed_diff / per_km_diff, 2)
            if per_km_diff > 0
            else None,
        }

    def _e20_summary(penalty: float) -> dict[str, Any]:
        e0_onroad_fe = float(pmap.get("fe_test", 17.857142857)) * float(
            pmap.get("k_rw", 0.8333333333)
        )
        r = exploratory_e20_use_phase(
            lifetime_km=150000.0,
            base_e0_fe_km_per_l=e0_onroad_fe,
            fuel_economy_penalty_fraction=penalty,
            penalty_basis="economy_reduction_km_per_l",
            ethanol_volume_fraction=float(pmap.get("e20_ethanol_share", 0.2)),
            petrol_density_kg_per_l=float(pmap.get("density", 0.7475)),
            petrol_ncv_mj_per_kg=float(pmap.get("ncv", 44.3)),
            petrol_ef_kg_co2_per_gj=float(pmap.get("ef_fuel", 69.3)),
            petrol_wtt_kg_co2e_per_l=0.573,
            ethanol_wtt_kg_co2e_per_l=0.0,
            ethanol_iluc_kg_co2e_per_l=0.0,
            ethanol_density_kg_per_l=0.789,
            ethanol_tailpipe_biogenic_kg_co2_per_kg=1.9102,
        )
        return {
            "effective_fe_km_per_l": r.effective_fe_km_per_l,
            "litres_consumed": r.litres_consumed,
            "fossil_tailpipe_kg_co2": r.fossil_tailpipe_kg_co2,
            "biogenic_ethanol_tailpipe_disclosed_kg_co2": (
                r.biogenic_ethanol_tailpipe_disclosed_kg_co2
            ),
            "petrol_wtt_kg_co2e": r.petrol_wtt_kg_co2e,
        }

    # 3. Executable opt-in conditional sensitivity scenarios (explicitly NOT baseline)
    conditional_sensitivities = {
        "refrigerant_r134a_ar6_2021": {
            "status": "CONDITIONAL_OPT_IN_NOT_ACTIVATED",
            "ICE": refrigerant_r134a_sensitivity(
                initial_charge_kg=Decimal("0.500"), edition="2021"
            ),
            "BEV": refrigerant_r134a_sensitivity(
                initial_charge_kg=Decimal("0.560"), edition="2021"
            ),
        },
        "refrigerant_r134a_ar6_errata_2025": {
            "status": "CONDITIONAL_OPT_IN_NOT_ACTIVATED",
            "ICE": refrigerant_r134a_sensitivity(
                initial_charge_kg=Decimal("0.500"), edition="errata_2025"
            ),
            "BEV": refrigerant_r134a_sensitivity(
                initial_charge_kg=Decimal("0.560"), edition="errata_2025"
            ),
        },
        "pvdf_binder_cell_reference": pvdf_cell_sensitivity(),
        "coal_stack_nonco2_envelope_32_38pct": coal_stack_nonco2_envelope(
            coal_share=Decimal(str(pmap["grid_coal_share"]))
        ),
        "e20_fe_penalty_branches": {
            "status": "EXECUTABLE_OPT_IN_SCENARIOS",
            "ice_e0_total_kg_co2e": (ice_b or {}).get("total_kg_co2e"),
            "ice_e20_1_5pct_penalty": _e20_summary(0.015),
            "ice_e20_6_5pct_penalty": _e20_summary(0.065),
        },
        "alternative_reference_providers": {
            "CUROD": {
                "value": 4.12,
                "unit": "kg CO2e/kg",
                "method": "EF 3.1",
                "status": "CONDITIONAL_REFERENCE_ROD_NOT_HARNESS",
            },
            "WINDSCREEN": {
                "value": 1.6376,
                "unit": "kg CO2e/kg",
                "method": "EN 15804+A2",
                "status": "CONDITIONAL_FRENCH_WINDSHIELD_PROXY",
            },
            "EURACDISC": {
                "value": 1.03,
                "unit": "kg CO2e/kg",
                "method": "EF 3.1",
                "status": "CONDITIONAL_CZECH_CAST_IRON_PROXY",
            },
            "JINDALDI": {
                "value": 2.44,
                "unit": "kg CO2e/kg",
                "method": "EF 3.1",
                "status": "CONDITIONAL_INDIA_PIPE_NOT_AUTO_CASTING",
            },
            "ICARRUBBER_RSS": {
                "low": 0.9267,
                "high": 1.39,
                "unit": "kg CO2/kg",
                "status": "CONDITIONAL_RAW_NR_EXCL_SEQUESTRATION",
            },
            "ICARRUBBER_TSR": {
                "low": 0.4433,
                "high": 0.7633,
                "unit": "kg CO2/kg",
                "status": "CONDITIONAL_RAW_NR_EXCL_SEQUESTRATION",
            },
            "CLICPCB": {
                "value": 9.2373,
                "unit": "kg CO2e/kg",
                "method": "ecoinvent 3.12 cut-off",
                "status": "PRIVATE_REFERENCE_ONLY",
            },
            "SFCRAIL": {
                "wtt": 0.0064,
                "ttw": 0.0041,
                "unit": "kg CO2e/tkm",
                "status": "NOT_ACTIVATED_NO_RAIL_LEG",
            },
        },
    }

    return {
        "baseline_activation": False,
        "no_activation_reason": (
            "No newly staged private observation replaces missing OEM/Indian-supplier primary measurements; "
            "SFCRAIL rail observations are non-activated because Nexon distribution has no verified rail leg; "
            "baseline totals remain identical to nexon-research-scenario-20261210-cutoff-v2."
        ),
        "baseline_models": baseline_models,
        "parent_comparison": parent_comparison,
        "breakeven": breakeven,
        "grid_sensitivity": grid_sensitivity,
        "cast_al_sensitivity": cast_al_sensitivity,
        "conditional_sensitivities": conditional_sensitivities,
    }


def apply_evidence_v1_on_conn(
    db: Connection,
    *,
    allow_protected_canonical: bool = False,
    confirm_target: str = "",
    verify_calc: bool = False,
    _successor: tuple[str, str, str] | None = None,
) -> dict[str, Any]:
    target_db = str(db.execute(text("SELECT current_database()")).scalar_one())
    if target_db in SYSTEM_DATABASES:
        raise RuntimeError(f"Refusing system database {target_db!r}")
    if confirm_target and confirm_target != target_db:
        raise RuntimeError(
            f"Target confirmation mismatch: got {confirm_target!r}, live DB is {target_db!r}"
        )
    if target_db == "mobius" and not allow_protected_canonical:
        raise RuntimeError(
            "Protected canonical database 'mobius' requires --authorize-canonical-target"
        )
    if target_db not in ALLOWED_ISOLATED_DBS and not allow_protected_canonical:
        raise RuntimeError(
            f"Database {target_db!r} is not in isolated allowlist {sorted(ALLOWED_ISOLATED_DBS)}"
        )

    src_label, dst_label, successor_note = _successor or (SRC_LABEL, DST_LABEL, "")
    if _successor and verify_calc:
        raise ValueError(
            "The evidence-v1 calculation receipt is specific to evidence-v1"
        )

    def uid(kind: str, seed: str) -> uuid.UUID:
        if _successor is None:
            return _uid(kind, seed)
        return uuid.uuid5(uuid.NAMESPACE_URL, f"mobius:{dst_label}:{kind}:{seed}")

    existing = (
        db.execute(
            text("SELECT id, status FROM mobius.dataset_version WHERE label = :l"),
            {"l": dst_label},
        )
        .mappings()
        .first()
    )
    if existing is not None:
        out: dict[str, Any] = {
            "status": "already_exists",
            "database": target_db,
            "dataset_version_id": str(existing["id"]),
            "label": dst_label,
            "version_status": existing["status"],
        }
        if verify_calc:
            out["calc_verification"] = _compute_sensitivity_outputs(db, existing["id"])
        return out

    src_row = (
        db.execute(
            text("SELECT id, status FROM mobius.dataset_version WHERE label = :l"),
            {"l": src_label},
        )
        .mappings()
        .one()
    )
    src_vid = src_row["id"]
    dst_vid = uid("dataset_version", dst_label)

    change_log = successor_note or (
        "Successor draft cloned from nexon-research-scenario-20261210-cutoff-v2: "
        "preserves 150,000 km / 15 yr pinned baseline, road freight, 0 avoided credits cut-off, "
        "and explicit unknown residual mass with NO baseline activation. "
        "Newly verified private evidence records (CUROD, WINDSCREEN, EURACDISC, JINDALDI, "
        "ICARRUBBER, CLICPCB, AIDAESY26, CPCB2019ELV, EXIDE/VARTA/DOT4/SP10/EG/BPCL/HYDRO75, SFCRAIL) "
        "are tracked as non-activated private/conditional references."
    )
    db.execute(
        text("""
            INSERT INTO mobius.dataset_version (
                id, label, status, is_synthetic, parent_id,
                research_reference_only, change_log
            ) VALUES (
                :id, :label, 'draft', false, :pid, false, :clog
            )
        """),
        {"id": dst_vid, "label": dst_label, "pid": src_vid, "clog": change_log},
    )

    uf_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT * FROM mobius.unit_family WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        nid = uid("unit_family", str(r["id"]))
        uf_map[r["id"]] = nid
        db.execute(
            text("""
                INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit)
                VALUES (:id, :v, :c, :ru)
            """),
            {"id": nid, "v": dst_vid, "c": r["code"], "ru": r["reference_unit"]},
        )

    unit_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text("SELECT * FROM mobius.unit WHERE dataset_version_id = :v ORDER BY symbol"),
        {"v": src_vid},
    ).mappings():
        nid = uid("unit", str(r["id"]))
        unit_map[r["id"]] = nid
        db.execute(
            text("""
                INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference)
                VALUES (:id, :v, :fid, :sym, :fac)
            """),
            {
                "id": nid,
                "v": dst_vid,
                "fid": uf_map[r["family_id"]],
                "sym": r["symbol"],
                "fac": r["factor_to_reference"],
            },
        )

    proc_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT * FROM mobius.process WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        nid = uid("process", str(r["id"]))
        proc_map[r["id"]] = nid
        row_d = dict(r)
        row_d["id"] = nid
        row_d["dataset_version_id"] = dst_vid
        cols = list(row_d.keys())
        placeholders = ", ".join(f":{c}" for c in cols)
        db.execute(
            text(
                f"INSERT INTO mobius.process ({', '.join(cols)}) VALUES ({placeholders})"
            ),
            row_d,
        )

    ex_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text("""
            SELECT e.* FROM mobius.exchange e
            JOIN mobius.process p ON p.id = e.process_id
            WHERE p.dataset_version_id = :v
            ORDER BY e.id
        """),
        {"v": src_vid},
    ).mappings():
        nid = uid("exchange", str(r["id"]))
        ex_map[r["id"]] = nid
        row_d = dict(r)
        row_d["id"] = nid
        row_d["process_id"] = proc_map[r["process_id"]]
        row_d["unit_id"] = unit_map[r["unit_id"]]
        if row_d["provider_id"] is not None:
            row_d["provider_id"] = proc_map[r["provider_id"]]
        cols = list(row_d.keys())
        placeholders = ", ".join(f":{c}" for c in cols)
        db.execute(
            text(
                f"INSERT INTO mobius.exchange ({', '.join(cols)}) VALUES ({placeholders})"
            ),
            row_d,
        )

    for r in db.execute(
        text("""
            SELECT es.* FROM mobius.exchange_source es
            JOIN mobius.exchange e ON e.id = es.exchange_id
            JOIN mobius.process p ON p.id = e.process_id
            WHERE p.dataset_version_id = :v
            ORDER BY es.exchange_id, es.source_id, es.role
        """),
        {"v": src_vid},
    ).mappings():
        row_d = dict(r)
        row_d["exchange_id"] = ex_map[r["exchange_id"]]
        cols = list(row_d.keys())
        placeholders = ", ".join(f":{c}" for c in cols)
        db.execute(
            text(
                f"INSERT INTO mobius.exchange_source ({', '.join(cols)}) VALUES ({placeholders})"
            ),
            row_d,
        )

    for r in db.execute(
        text(
            "SELECT * FROM mobius.parameter WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        row_d = dict(r)
        row_d["id"] = uid("parameter", str(r["id"]))
        row_d["dataset_version_id"] = dst_vid
        cols = list(row_d.keys())
        placeholders = ", ".join(f":{c}" for c in cols)
        db.execute(
            text(
                f"INSERT INTO mobius.parameter ({', '.join(cols)}) VALUES ({placeholders})"
            ),
            row_d,
        )

    var_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT * FROM mobius.vehicle_variant WHERE dataset_version_id = :v ORDER BY variant"
        ),
        {"v": src_vid},
    ).mappings():
        nid = uid("vehicle_variant", str(r["id"]))
        var_map[r["id"]] = nid
        row_d = dict(r)
        row_d["id"] = nid
        row_d["dataset_version_id"] = dst_vid
        cols = list(row_d.keys())
        placeholders = ", ".join(f":{c}" for c in cols)
        db.execute(
            text(
                f"INSERT INTO mobius.vehicle_variant ({', '.join(cols)}) VALUES ({placeholders})"
            ),
            row_d,
        )

    for r in db.execute(
        text("""
            SELECT vs.* FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
            WHERE vv.dataset_version_id = :v
            ORDER BY vs.id
        """),
        {"v": src_vid},
    ).mappings():
        row_d = dict(r)
        row_d["id"] = uid("vehicle_specification", str(r["id"]))
        row_d["variant_id"] = var_map[r["variant_id"]]
        row_d = _serialize_row(row_d)
        cols = list(row_d.keys())
        placeholders = ", ".join(f":{c}" for c in cols)
        db.execute(
            text(
                f"INSERT INTO mobius.vehicle_specification ({', '.join(cols)}) VALUES ({placeholders})"
            ),
            row_d,
        )

    for r in db.execute(
        text("""
            SELECT vc.* FROM mobius.vehicle_composition vc
            JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
            WHERE vv.dataset_version_id = :v
            ORDER BY vc.id
        """),
        {"v": src_vid},
    ).mappings():
        row_d = dict(r)
        row_d["id"] = uid("vehicle_composition", str(r["id"]))
        row_d["variant_id"] = var_map[r["variant_id"]]
        if row_d["material_process_id"] is not None:
            row_d["material_process_id"] = proc_map[r["material_process_id"]]
        cols = list(row_d.keys())
        placeholders = ", ".join(f":{c}" for c in cols)
        db.execute(
            text(
                f"INSERT INTO mobius.vehicle_composition ({', '.join(cols)}) VALUES ({placeholders})"
            ),
            row_d,
        )

    ps_meta: list[dict[str, Any]] = []
    for r in db.execute(
        text("""
            SELECT vps.* FROM mobius.vehicle_product_system vps
            JOIN mobius.vehicle_variant vv ON vv.id = vps.variant_id
            WHERE vv.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        nvar = var_map[r["variant_id"]]
        ps_dict = load_product_system(db, dst_vid, r["model_ref"])
        chash = model_content_hash(ps_dict)
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_product_system (
                    variant_id, engine, engine_version, model_ref, boundary,
                    characterisation, synthetic, model_content_sha256
                ) VALUES (
                    :vid, :eng, :ev, :mr, :bnd, :char, :syn, :sha
                )
            """),
            {
                "vid": nvar,
                "eng": r["engine"],
                "ev": r["engine_version"],
                "mr": r["model_ref"],
                "bnd": r["boundary"],
                "char": r["characterisation"],
                "syn": r["synthetic"],
                "sha": chash,
            },
        )
        ps_meta.append(
            {
                "variant_id": str(nvar),
                "model_ref": r["model_ref"],
                "model_content_sha256": chash,
            }
        )

    calc_summary: dict[str, Any] = {}
    if verify_calc:
        calc_summary = _compute_sensitivity_outputs(db, dst_vid)

    return {
        "status": "created",
        "database": target_db,
        "dataset_version_id": str(dst_vid),
        "parent_dataset_version_id": str(src_vid),
        "label": dst_label,
        "product_systems": ps_meta,
        "calc_verification": calc_summary,
    }


def build_evidence_v1(
    database_url: str,
    confirm_target: str,
    *,
    apply: bool = False,
    expected_port: int | None = None,
    authorize_canonical_target: bool = False,
    authorize_remote_target: bool = False,
    verify_calc: bool = False,
) -> dict[str, Any]:
    parsed = make_url(database_url)
    if expected_port is not None and int(parsed.port or 5432) != int(expected_port):
        raise RuntimeError(
            f"Connection port mismatch: URL port {parsed.port or 5432}, expected {expected_port}"
        )
    if not _is_loopback_host(parsed.host) and not authorize_remote_target:
        raise RuntimeError(
            f"Refusing non-loopback target host {parsed.host!r} without --authorize-remote-target"
        )
    if parsed.database and parsed.database in SYSTEM_DATABASES:
        raise RuntimeError(f"Refusing system database {parsed.database!r}")

    engine = create_engine(
        database_url, future=True, connect_args={"connect_timeout": 5}
    )
    with engine.connect() as db:
        trans = db.begin()
        try:
            res = apply_evidence_v1_on_conn(
                db,
                allow_protected_canonical=authorize_canonical_target,
                confirm_target=confirm_target,
                verify_calc=verify_calc,
            )
            if apply:
                trans.commit()
                res["action"] = (
                    "applied" if res["status"] == "created" else "no_op_verified"
                )
            else:
                trans.rollback()
                res["action"] = "dry_run_rolled_back"
            return res
        except Exception:
            trans.rollback()
            raise
        finally:
            engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--confirm-target", required=True)
    parser.add_argument("--expected-port", type=int, default=55441)
    parser.add_argument("--authorize-canonical-target", action="store_true")
    parser.add_argument("--authorize-remote-target", action="store_true")
    parser.add_argument("--verify-calc", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    out = build_evidence_v1(
        args.database_url,
        args.confirm_target,
        apply=args.apply,
        expected_port=args.expected_port,
        authorize_canonical_target=args.authorize_canonical_target,
        authorize_remote_target=args.authorize_remote_target,
        verify_calc=args.verify_calc,
    )
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
