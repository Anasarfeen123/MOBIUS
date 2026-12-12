"""Recycling allocation and double-credit prevention helpers for MOBIUS EOL pathways.

Supports Cutoff (100/0), Net-Scrap Avoided Burden, and a simplified CFF allocation
(``R3 = 0``, no energy-recovery credit) while keeping gross lifecycle totals strictly
separate from ``avoided_product`` credits and separating collection-based sorting,
unrecovered-mass disposal, and recovery-yield-based processing.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import Any

import numpy as np

from app.engine.numpy_solver import MatrixModel, NumpyEngine


class RecyclingMethod(StrEnum):
    CUTOFF = "cutoff_100_0"
    NET_SCRAP = "net_scrap"
    AVOIDED_BURDEN_NAIVE = "avoided_burden_0_100"
    # Scope limit: material terms only (R3=0 energy recovery omitted; not full EU PEF CFF).
    CFF_SIMPLIFIED = "cff_simplified_no_energy_recovery"


@dataclass(frozen=True)
class RecyclingResult:
    method: RecyclingMethod
    mass_kg: float
    recycled_content_r1: float
    recovery_yield_r2: float
    net_scrap_fraction: float
    gross_manufacturing_kg_co2e: float
    gross_eol_processing_kg_co2e: float
    avoided_product_credit_kg_co2e: float
    credit_adjusted_total_kg_co2e: float
    recovered_mass_kg: float
    unrecovered_mass_kg: float


def _check_fraction(name: str, value: float) -> float:
    if not isfinite(value) or value < 0.0 or value > 1.0:
        raise ValueError(f"{name} must be finite and within [0, 1], got {value!r}")
    return float(value)


def _check_non_negative(name: str, value: float) -> float:
    if not isfinite(value) or value < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {value!r}")
    return float(value)


def allocate_recycling(
    *,
    mass_kg: float,
    e_virgin: float,
    e_recycled_input: float,
    e_recycled_eol: float,
    e_eol_processing: float,
    e_collection_sorting: float,
    e_residual_disposal: float,
    recycled_content_r1: float,
    collection_rate: float,
    processing_efficiency: float,
    quality_ratio: float = 1.0,
    method: RecyclingMethod = RecyclingMethod.NET_SCRAP,
    cff_a: float = 0.2,
) -> RecyclingResult:
    """Compute gross burdens and separate EOL credit for one vehicle material flow.

    Handling burdens stay unit-consistent across pipeline stages:
    - ``e_collection_sorting`` scales with collected mass (``m * collection_rate``).
    - ``e_residual_disposal`` scales with unrecovered residual mass (``m * (1 - R2)``).
    - ``e_eol_processing`` scales with recovered mass (``m * R2``), avoiding conflation
      between sorting per collected kg and reprocessing per recovered kg.

    In ``NET_SCRAP``, avoided-virgin credit applies strictly to ``max(0, R2 - R1)``,
    preventing recycled inputs from claiming full avoided-primary credits at both
    manufacturing and end of life. ``avoided_product_credit_kg_co2e`` is always <= 0
    and kept separate from gross totals.
    """
    m = _check_non_negative("mass_kg", mass_kg)
    ev = _check_non_negative("e_virgin", e_virgin)
    eri = _check_non_negative("e_recycled_input", e_recycled_input)
    ero = _check_non_negative("e_recycled_eol", e_recycled_eol)
    ep = _check_non_negative("e_eol_processing", e_eol_processing)
    e_sort = _check_non_negative("e_collection_sorting", e_collection_sorting)
    e_disp = _check_non_negative("e_residual_disposal", e_residual_disposal)
    r1 = _check_fraction("recycled_content_r1", recycled_content_r1)
    coll = _check_fraction("collection_rate", collection_rate)
    proc_eff = _check_fraction("processing_efficiency", processing_efficiency)
    q_ratio = _check_fraction("quality_ratio", quality_ratio)
    a_factor = _check_fraction("cff_a", cff_a)

    r2 = coll * proc_eff
    recovered_kg = m * r2
    unrecovered_kg = m - recovered_kg
    gross_eol = m * coll * e_sort + unrecovered_kg * e_disp + recovered_kg * ep

    if method == RecyclingMethod.CUTOFF:
        gross_mfg = m * ((1.0 - r1) * ev + r1 * eri)
        net_frac = 0.0
        credit = 0.0
    elif method == RecyclingMethod.AVOIDED_BURDEN_NAIVE:
        # Exposes double-counting when both R1 > 0 in manufacturing and full R2 credit at EoL.
        gross_mfg = m * ((1.0 - r1) * ev + r1 * eri)
        net_frac = r2
        credit = -m * r2 * q_ratio * max(0.0, ev - ero)
    elif method == RecyclingMethod.NET_SCRAP:
        gross_mfg = m * ((1.0 - r1) * ev + r1 * eri)
        net_frac = max(0.0, r2 - r1)
        credit = -m * net_frac * q_ratio * max(0.0, ev - ero)
    elif method == RecyclingMethod.CFF_SIMPLIFIED:
        # This simplified allocation shares one quality ratio and excludes energy
        # recovery and disposal terms. It does not implement the full EU PEF CFF.
        gross_mfg = m * ((1.0 - r1) * ev + r1 * (a_factor * eri + (1.0 - a_factor) * ev * q_ratio))
        net_frac = (1.0 - a_factor) * r2
        credit = -m * net_frac * q_ratio * max(0.0, ev - ero)
    else:
        raise ValueError(f"Unsupported recycling method: {method}")

    return RecyclingResult(
        method=method,
        mass_kg=m,
        recycled_content_r1=r1,
        recovery_yield_r2=r2,
        net_scrap_fraction=net_frac,
        gross_manufacturing_kg_co2e=gross_mfg,
        gross_eol_processing_kg_co2e=gross_eol,
        avoided_product_credit_kg_co2e=credit,
        credit_adjusted_total_kg_co2e=gross_mfg + gross_eol + credit,
        recovered_mass_kg=recovered_kg,
        unrecovered_mass_kg=unrecovered_kg,
    )


class DoubleCreditError(ValueError):
    """Raised when an integrated product system violates V17 recycling double-credit rules."""


@dataclass(frozen=True)
class MaterialRecyclingInput:
    material_code: str
    mass_kg: float
    e_virgin: float
    e_recycled_input: float
    e_recycled_eol: float
    e_eol_processing: float
    e_collection_sorting: float
    e_residual_disposal: float
    recycled_content_r1: float = 0.0
    collection_rate: float = 0.0
    processing_efficiency: float = 1.0
    quality_ratio: float = 1.0


@dataclass(frozen=True)
class IntegratedVehicleRecyclingReport:
    method: RecyclingMethod
    material_results: tuple[tuple[str, RecyclingResult], ...]
    total_mass_kg: float
    total_recovered_mass_kg: float
    total_unrecovered_mass_kg: float
    gross_manufacturing_kg_co2e: float
    gross_eol_handling_kg_co2e: float
    gross_vehicle_model_kg_co2e: float
    avoided_product_credit_kg_co2e: float
    net_credit_adjusted_kg_co2e: float


def evaluate_integrated_vehicle_recycling(
    materials: tuple[MaterialRecyclingInput, ...] | list[MaterialRecyclingInput],
    *,
    method: RecyclingMethod = RecyclingMethod.NET_SCRAP,
    assembly_kg_co2e: float,
    distribution_kg_co2e: float,
    maintenance_kg_co2e: float,
    components_kg_co2e: float,
    enforce_v17_guard: bool = True,
) -> IntegratedVehicleRecyclingReport:
    """Solve full vehicle recycling accounting across a multi-stage MatrixModel via NumpyEngine.

    Enforces V17 invariants across integrated manufacturing, EOL collection/disposal/reprocessing,
    and strictly separate ``avoided_product`` credits unless ``enforce_v17_guard=False``.
    """
    if enforce_v17_guard and method == RecyclingMethod.AVOIDED_BURDEN_NAIVE:
        raise DoubleCreditError(
            "AVOIDED_BURDEN_NAIVE double-credits secondary R1 > 0 inputs at end of life"
        )

    per_material: list[tuple[str, RecyclingResult]] = []
    for item in materials:
        res = allocate_recycling(
            mass_kg=item.mass_kg,
            e_virgin=item.e_virgin,
            e_recycled_input=item.e_recycled_input,
            e_recycled_eol=item.e_recycled_eol,
            e_eol_processing=item.e_eol_processing,
            e_collection_sorting=item.e_collection_sorting,
            e_residual_disposal=item.e_residual_disposal,
            recycled_content_r1=item.recycled_content_r1,
            collection_rate=item.collection_rate,
            processing_efficiency=item.processing_efficiency,
            quality_ratio=item.quality_ratio,
            method=method,
        )
        if enforce_v17_guard:
            if abs((res.recovered_mass_kg + res.unrecovered_mass_kg) - res.mass_kg) > 1e-6:
                raise DoubleCreditError(f"Mass balance failure for {item.material_code}")
            if (
                item.recycled_content_r1 >= res.recovery_yield_r2
                and res.avoided_product_credit_kg_co2e < -1e-9
            ):
                raise DoubleCreditError(
                    f"Double credit on secondary-rich {item.material_code}: "
                    f"R1={item.recycled_content_r1} >= R2={res.recovery_yield_r2} "
                    "cannot receive avoided credit"
                )
            if item.recycled_content_r1 > 0.0 and method == RecyclingMethod.NET_SCRAP:
                max_net_credit = (
                    -item.mass_kg
                    * max(0.0, res.recovery_yield_r2 - item.recycled_content_r1)
                    * max(0.0, item.e_virgin - item.e_recycled_eol)
                )
                if res.avoided_product_credit_kg_co2e < max_net_credit - 1e-6:
                    raise DoubleCreditError(
                        f"Avoided credit on {item.material_code} exceeds net-scrap upper bound"
                    )
        per_material.append((item.material_code, res))

    # Build real multi-process MatrixModel solved via NumpyEngine keeping gross totals and
    # avoided-product credit structurally separate.
    proc_ids = [
        "materials-integrated",
        "components-integrated",
        "assembly-integrated",
        "distribution-integrated",
        "maintenance-integrated",
        "eol-handling-integrated",
        "eol-avoided-credit",
        "vehicle-root",
    ]
    proc_stages = (
        "materials",
        "components",
        "assembly",
        "distribution",
        "maintenance",
        "end_of_life",
        "end_of_life",
        "materials",
    )
    gross_mfg = sum(r.gross_manufacturing_kg_co2e for _, r in per_material)
    gross_eol = sum(r.gross_eol_processing_kg_co2e for _, r in per_material)
    total_credit = sum(r.avoided_product_credit_kg_co2e for _, r in per_material)

    n = len(proc_ids)
    tech = np.eye(n, dtype=float)
    for k in range(n - 1):
        tech[k, n - 1] = -1.0
    interventions = np.array(
        [
            [
                gross_mfg,
                components_kg_co2e,
                assembly_kg_co2e,
                distribution_kg_co2e,
                maintenance_kg_co2e,
                gross_eol,
                total_credit,
                0.0,
            ]
        ],
        dtype=float,
    )
    elementary_credit = (False, True)
    gross_model = MatrixModel(
        technology=tech[:-1, :-1],
        interventions=interventions[:, :-1],
        characterisation=np.array([1.0], dtype=float),
        process_ids=proc_ids[:-1],
        elementary_flow_ids=("ghg_co2e_air",),
        process_stages=proc_stages[:-1],
        impact_method="MOBIUS-V17-CHECK",
        impact_method_version="1.0",
    )
    # Gross demand selects all gross processes (excluding avoided credit)
    gross_demand = np.array([1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0], dtype=float)
    gross_res = NumpyEngine().calculate(gross_model, gross_demand)
    # Credit demand isolates avoided credit
    credit_demand = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0], dtype=float)
    credit_res = NumpyEngine().calculate(gross_model, credit_demand)
    _ = elementary_credit

    return IntegratedVehicleRecyclingReport(
        method=method,
        material_results=tuple(per_material),
        total_mass_kg=sum(r.mass_kg for _, r in per_material),
        total_recovered_mass_kg=sum(r.recovered_mass_kg for _, r in per_material),
        total_unrecovered_mass_kg=sum(r.unrecovered_mass_kg for _, r in per_material),
        gross_manufacturing_kg_co2e=gross_mfg,
        gross_eol_handling_kg_co2e=gross_eol,
        gross_vehicle_model_kg_co2e=gross_res.total_kg_co2e,
        avoided_product_credit_kg_co2e=credit_res.total_kg_co2e,
        net_credit_adjusted_kg_co2e=gross_res.total_kg_co2e + credit_res.total_kg_co2e,
    )


def _solve_process_scales(product_system: dict[str, Any]) -> dict[str, float]:
    """Solve linear process activity scales relative to the product-system root."""
    procs = product_system.get("processes") or []
    codes = [str(p.get("code") or "") for p in procs]
    idx = {c: i for i, c in enumerate(codes) if c}
    n = len(procs)
    if n == 0 or not idx:
        return {}
    has_internal_links = any(
        not inp.get("cutoff") and str(inp.get("process") or "") in idx
        for p in procs
        for inp in (p.get("inputs") or [])
    )
    if not has_internal_links:
        return {c: 1.0 for c in codes if c}

    root_code = str(product_system.get("root") or "")
    if root_code not in idx:
        referenced = {
            str(inp.get("process") or "")
            for p in procs
            for inp in (p.get("inputs") or [])
            if not inp.get("cutoff") and str(inp.get("process") or "") in idx
        }
        top_level = [c for c in codes if c and c not in referenced]
        root_code = top_level[0] if len(top_level) == 1 else ""
    if root_code not in idx:
        return {c: 1.0 for c in codes if c}

    tech = np.zeros((n, n), dtype=float)
    for j, proc in enumerate(procs):
        ref_amt = float(proc.get("reference_amount") or 1.0)
        tech[j, j] += ref_amt
        for inp in proc.get("inputs") or []:
            if inp.get("cutoff"):
                continue
            prov = str(inp.get("process") or "")
            if prov in idx:
                tech[idx[prov], j] -= float(inp.get("amount") or 0.0)
    demand = np.zeros(n, dtype=float)
    demand[idx[root_code]] = 1.0
    from app.engine.numpy_solver import (
        MatrixModelError,
        SingularTechnosphereError,
        _solve_equilibrated,
    )

    try:
        scales = _solve_equilibrated(tech, demand, condition_limit=1e12)
    except (SingularTechnosphereError, MatrixModelError, np.linalg.LinAlgError):
        return {c: 1.0 for c in codes if c}
    return {c: float(scales[idx[c]]) for c in codes if c}


def _infer_single_credit_material(proc_code: str, elem: dict[str, Any]) -> str | None:
    """Return an explicit single material tag when an avoided credit targets one material."""
    explicit = elem.get("material_code") or elem.get("credit_material")
    if explicit:
        return str(explicit)
    haystack = f"{proc_code} {elem.get('flow') or ''} {elem.get('credit_evidence') or ''}".lower()
    if "primary metals" in haystack or " + " in haystack:
        return None
    matches: list[str] = []
    aliases = (
        (
            "cast_aluminium",
            ("cast_aluminium", "cast-aluminium", "cast_al", "cast al", "secondary_cast_al"),
        ),
        (
            "wrought_aluminium",
            ("wrought_aluminium", "wrought-aluminium", "wrought_al", "wrought al"),
        ),
        ("steel", ("steel",)),
        ("copper", ("copper", " kg cu", " cu*", " cu ")),
        ("lead_acid", ("lead_acid", "lead-acid", "lead_battery", "lead acid")),
        ("lfp", ("lfp", "traction_pack", "lithium_iron_phosphate")),
    )
    for canonical, tokens in aliases:
        if any(tok in haystack for tok in tokens):
            matches.append(canonical)
    return matches[0] if len(matches) == 1 else None


def assert_product_system_no_double_credit(
    product_system: dict[str, Any],
    composition_rows: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    max_credit_per_kg_by_material: dict[str, float],
) -> dict[str, Any]:
    """Validate an actual MOBIUS `load_product_system()` + composition graph against V17.

    Rejects:
    - Any negative elementary flow outside `end_of_life` or without `credit_kind='avoided_product'`.
    - Positive avoided credits.
    - Per-material avoided-primary credits exceeding each material's primary-only bound
      (catches excess secondary-input credit even when other materials are under-credited).
    - Aggregate avoided-primary credits exceeding total solved primary-metal net-scrap upper bound,
      evaluating solved process activity scaling across the product-system technosphere graph.
    """
    for material, cap in max_credit_per_kg_by_material.items():
        _check_non_negative(f"max_credit_per_kg_by_material[{material}]", cap)
    scales = _solve_process_scales(product_system)
    total_credit = 0.0
    credited_by_material: dict[str, float] = {}
    for proc in product_system.get("processes", []):
        pcode = str(proc.get("code") or "")
        stage = proc.get("stage")
        proc_scale = scales.get(pcode, 1.0)
        for elem in proc.get("elementary", []):
            raw_amt = float(elem["amount"])
            amt = raw_amt * proc_scale
            ck = elem.get("credit_kind")
            if raw_amt < 0.0:
                if stage != "end_of_life" or ck != "avoided_product":
                    raise DoubleCreditError(
                        f"Negative elementary flow outside separate avoided_product EOL in "
                        f"{pcode}: stage={stage}, credit_kind={ck}"
                    )
                total_credit += amt
                per_mat = elem.get("per_material_credits") or proc.get("per_material_credits")
                if isinstance(per_mat, dict):
                    for mkey, mval in per_mat.items():
                        credited_by_material[str(mkey)] = (
                            credited_by_material.get(str(mkey), 0.0) + float(mval) * proc_scale
                        )
                else:
                    single_mat = _infer_single_credit_material(pcode, elem)
                    if single_mat is not None:
                        credited_by_material[single_mat] = (
                            credited_by_material.get(single_mat, 0.0) + amt
                        )
            elif ck == "avoided_product" and raw_amt > 0.0:
                raise DoubleCreditError(
                    f"avoided_product credit must be non-positive, got {raw_amt} in {pcode}"
                )

    max_allowed_credit = 0.0
    allowed_by_material: dict[str, float] = {}
    for row in composition_rows:
        comp = str(row["component"])
        mat_proc = str(row.get("material_process_code") or row.get("mat_proc") or "")
        mass = float(row["mass_kg"])
        # Secondary inputs (R1=1) cannot receive avoided-primary credit.
        if "secondary" in mat_proc:
            allowed_by_material.setdefault(comp, 0.0)
            continue
        if comp in max_credit_per_kg_by_material:
            bound = mass * max_credit_per_kg_by_material[comp]
            allowed_by_material[comp] = allowed_by_material.get(comp, 0.0) + bound
            max_allowed_credit += bound

    # Enforce per-material bounds first so excess credit on Material A cannot hide under Material B.
    for mat, credit_val in credited_by_material.items():
        mat_bound = allowed_by_material.get(mat, 0.0)
        if -credit_val > mat_bound + 0.05:
            raise DoubleCreditError(
                f"Per-material avoided credit magnitude {-credit_val:.6f} kg for {mat!r} exceeds "
                f"primary-only net-scrap bound {mat_bound:.6f} kg "
                "(secondary-input double credit suspected)"
            )

    # Credit magnitude must not exceed primary-only upper bound (0.05 kg rounding tolerance).
    if -total_credit > max_allowed_credit + 0.05:
        raise DoubleCreditError(
            f"Avoided credit magnitude {-total_credit:.6f} kg exceeds physical primary-metal "
            f"net-scrap bound {max_allowed_credit:.6f} kg (secondary-input double credit suspected)"
        )
    return {
        "eol_credit_kg_co2e": total_credit,
        "max_allowed_primary_credit_kg_co2e": max_allowed_credit,
        "credited_by_material": credited_by_material,
        "allowed_by_material": allowed_by_material,
    }
