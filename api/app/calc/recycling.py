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
    recovered_mass_kg: float = 0.0
    unrecovered_mass_kg: float = 0.0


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
    e_eol_processing: float = 0.0,
    e_collection_sorting: float = 0.0,
    e_residual_disposal: float = 0.0,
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
