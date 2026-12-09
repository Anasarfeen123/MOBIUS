"""Recycling allocation and double-credit prevention helpers for MOBIUS EOL pathways.

Supports Cutoff (100/0), Net-Scrap Avoided Burden, and a simplified CFF allocation
while keeping gross lifecycle totals strictly separate from ``avoided_product`` credits.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite


class RecyclingMethod(StrEnum):
    CUTOFF = "cutoff_100_0"
    NET_SCRAP = "net_scrap"
    AVOIDED_BURDEN_NAIVE = "avoided_burden_0_100"
    CFF = "eu_pef_cff"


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
    recycled_content_r1: float,
    collection_rate: float,
    processing_efficiency: float,
    quality_ratio: float = 1.0,
    method: RecyclingMethod = RecyclingMethod.NET_SCRAP,
    cff_a: float = 0.2,
) -> RecyclingResult:
    """Compute gross burdens and separate EOL credit for one vehicle material flow.

    In ``NET_SCRAP``, avoided-virgin credit applies strictly to ``max(0, R2 - R1)``,
    preventing recycled inputs from claiming full avoided-primary credits at both
    manufacturing and end of life. ``avoided_product_credit_kg_co2e`` is always <= 0
    and kept separate from ``gross_manufacturing_kg_co2e`` + ``gross_eol_processing_kg_co2e``.
    """
    m = _check_non_negative("mass_kg", mass_kg)
    ev = _check_non_negative("e_virgin", e_virgin)
    eri = _check_non_negative("e_recycled_input", e_recycled_input)
    ero = _check_non_negative("e_recycled_eol", e_recycled_eol)
    ep = _check_non_negative("e_eol_processing", e_eol_processing)
    r1 = _check_fraction("recycled_content_r1", recycled_content_r1)
    coll = _check_fraction("collection_rate", collection_rate)
    proc_eff = _check_fraction("processing_efficiency", processing_efficiency)
    q_ratio = _check_fraction("quality_ratio", quality_ratio)
    a_factor = _check_fraction("cff_a", cff_a)

    r2 = coll * proc_eff
    gross_eol = m * r2 * ep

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
    elif method == RecyclingMethod.CFF:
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
    )
