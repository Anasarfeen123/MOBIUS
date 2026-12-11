"""Typed multi-source derivation DAG for MOBIUS private evidence records.

Implements deterministic unit conversion, interval/range propagation, strictest
rights intersection, and SHA-256 provenance hashing without weakening
composite-source safety guards.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

RightsTier = Literal[
    "LOCAL_PRIVATE_RESEARCH_ONLY",
    "INTERNAL_EDUCATIONAL_ONLY",
    "PUBLIC_OPEN_DATA",
]

RIGHTS_RANK: dict[RightsTier, int] = {
    "LOCAL_PRIVATE_RESEARCH_ONLY": 0,
    "INTERNAL_EDUCATIONAL_ONLY": 1,
    "PUBLIC_OPEN_DATA": 2,
}


@dataclass(frozen=True)
class DerivationInput:
    """A single verified or held upstream input in a derivation DAG."""

    input_id: str
    source_id: str
    locator: str
    document_sha256: str
    unit: str
    low: Decimal | None
    central: Decimal | None
    high: Decimal | None
    rights_tier: RightsTier
    verified: bool
    blocker: str = ""


@dataclass(frozen=True)
class DerivationOutput:
    """Evaluated output of a typed derivation node."""

    record_id: str
    formula_id: str
    formula_version: str
    inputs: tuple[DerivationInput, ...]
    unit: str
    low: Decimal | None
    central: Decimal | None
    high: Decimal | None
    rights_tier: RightsTier
    applicability: str
    ready_to_stage: bool
    hold_reason: str
    provenance_sha256: str


def intersect_rights(inputs: tuple[DerivationInput, ...]) -> RightsTier:
    """Return the strictest rights tier across all derivation inputs."""
    return min(inputs, key=lambda item: RIGHTS_RANK[item.rights_tier]).rights_tier


def _hash_provenance(
    record_id: str,
    formula_id: str,
    formula_version: str,
    inputs: tuple[DerivationInput, ...],
    low: Decimal | None,
    central: Decimal | None,
    high: Decimal | None,
) -> str:
    payload = {
        "record_id": record_id,
        "formula_id": formula_id,
        "formula_version": formula_version,
        "inputs": [
            {
                "input_id": i.input_id,
                "source_id": i.source_id,
                "locator": i.locator,
                "document_sha256": i.document_sha256,
                "unit": i.unit,
                "low": str(i.low) if i.low is not None else None,
                "central": str(i.central) if i.central is not None else None,
                "high": str(i.high) if i.high is not None else None,
                "verified": i.verified,
            }
            for i in inputs
        ],
        "output": {
            "low": str(low) if low is not None else None,
            "central": str(central) if central is not None else None,
            "high": str(high) if high is not None else None,
        },
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def derive_mass_from_volume_and_density(
    record_id: str,
    volume_l: DerivationInput,
    density_kg_per_l: DerivationInput,
    *,
    formula_version: str = "1.0.0",
    applicability: str = "service_fill_proxy_not_exact_factory_mass",
) -> DerivationOutput:
    """Multiply volume (L) by density (kg/L) with interval propagation."""
    inputs = (volume_l, density_kg_per_l)
    rights = intersect_rights(inputs)
    blockers = [i.blocker or f"unverified:{i.input_id}" for i in inputs if not i.verified]
    if blockers:
        return DerivationOutput(
            record_id=record_id,
            formula_id="mass_kg = volume_L * density_kg_per_L",
            formula_version=formula_version,
            inputs=inputs,
            unit="kg",
            low=None,
            central=None,
            high=None,
            rights_tier=rights,
            applicability=applicability,
            ready_to_stage=False,
            hold_reason="; ".join(blockers),
            provenance_sha256=_hash_provenance(
                record_id,
                "mass_kg = volume_L * density_kg_per_L",
                formula_version,
                inputs,
                None,
                None,
                None,
            ),
        )

    v_low = volume_l.low if volume_l.low is not None else volume_l.central
    v_high = volume_l.high if volume_l.high is not None else volume_l.central
    d_low = density_kg_per_l.low if density_kg_per_l.low is not None else density_kg_per_l.central
    d_high = (
        density_kg_per_l.high if density_kg_per_l.high is not None else density_kg_per_l.central
    )

    low = (v_low * d_low) if (v_low is not None and d_low is not None) else None
    high = (v_high * d_high) if (v_high is not None and d_high is not None) else None
    if volume_l.central is not None and density_kg_per_l.central is not None:
        central: Decimal | None = volume_l.central * density_kg_per_l.central
    elif low is not None and high is not None:
        central = (low + high) / Decimal(2)
    else:
        central = None

    return DerivationOutput(
        record_id=record_id,
        formula_id="mass_kg = volume_L * density_kg_per_L",
        formula_version=formula_version,
        inputs=inputs,
        unit="kg",
        low=low,
        central=central,
        high=high,
        rights_tier=rights,
        applicability=applicability,
        ready_to_stage=True,
        hold_reason="",
        provenance_sha256=_hash_provenance(
            record_id,
            "mass_kg = volume_L * density_kg_per_L",
            formula_version,
            inputs,
            low,
            central,
            high,
        ),
    )


def evaluate_fluid_derivation_dag(
    *,
    ice_manual_sha256: str,
    ev_manual_sha256: str,
    eg4060_sha256: str,
    eg5050_sha256: str,
    dot4_sha256: str,
    sp10_sha256: str,
) -> dict[str, DerivationOutput]:
    """Evaluate D002, D004, D005, D006, D008 (and blocked D001/D003/D007/D009/D010)."""
    # Verified staged density / SG inputs
    e007 = DerivationInput(
        "E007",
        "EG4060",
        "Alliance Chemical EG 40/60 TDS: 1.0549 g/cm3 at 20 C",
        eg4060_sha256,
        "kg/L",
        Decimal("1.0549"),
        Decimal("1.0549"),
        Decimal("1.0549"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    e008 = DerivationInput(
        "E008",
        "EG5050",
        "Alliance Chemical EG 50/50 TDS: 1.0679 g/cm3 at 20 C",
        eg5050_sha256,
        "kg/L",
        Decimal("1.0679"),
        Decimal("1.0679"),
        Decimal("1.0679"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    e009 = DerivationInput(
        "E009",
        "DOT4",
        "Kalika DOT-4 TDS p.1: 1.03-1.06 g/cm3 at 20 C",
        dot4_sha256,
        "kg/L",
        Decimal("1.03"),
        Decimal("1.045"),
        Decimal("1.06"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    e010_approx = DerivationInput(
        "E010",
        "SP10",
        "Sanden SP-10 p.1 SG=1.046 at 15 C (explicit 1.0 kg/L reference water density approx)",
        sp10_sha256,
        "kg/L",
        Decimal("1.046"),
        Decimal("1.046"),
        Decimal("1.046"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )

    # Verified pinned OEM manual volumes (T1-OM-02, T1-OM-06, T1-OM-11, T1-OM-13)
    om02 = DerivationInput(
        "T1-OM-02",
        "ICE_MANUAL_2026",
        "nexon-owners-manual-2026.pdf p.292 (printed 283): Coolant 5.5 L",
        ice_manual_sha256,
        "L",
        Decimal("5.5"),
        Decimal("5.5"),
        Decimal("5.5"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    om06 = DerivationInput(
        "T1-OM-06",
        "ICE_MANUAL_2026",
        "nexon-owners-manual-2026.pdf p.293 (printed 284): AC oil 120+-15 mL = 0.120 L",
        ice_manual_sha256,
        "L",
        Decimal("0.105"),
        Decimal("0.120"),
        Decimal("0.135"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    om11_bcs = DerivationInput(
        "T1-OM-11a",
        "EV_MANUAL_2026",
        "nexon-ev-new-owners-manual.pdf p.295 (printed 287): BCS coolant 4.7 L",
        ev_manual_sha256,
        "L",
        Decimal("4.7"),
        Decimal("4.7"),
        Decimal("4.7"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    om11_tcs = DerivationInput(
        "T1-OM-11b",
        "EV_MANUAL_2026",
        "nexon-ev-new-owners-manual.pdf p.295 (printed 287): TCS coolant 3.5 L",
        ev_manual_sha256,
        "L",
        Decimal("3.5"),
        Decimal("3.5"),
        Decimal("3.5"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    om13 = DerivationInput(
        "T1-OM-13",
        "EV_MANUAL_2026",
        "nexon-ev-new-owners-manual.pdf p.295 (printed 287): Brake fluid DOT 4 0.69 L",
        ev_manual_sha256,
        "L",
        Decimal("0.69"),
        Decimal("0.69"),
        Decimal("0.69"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )

    # Held Castrol density inputs
    e004 = DerivationInput(
        "E004",
        "OIL5W30",
        "Castrol WEPP-C8JFNT.pdf",
        "",
        "kg/L",
        None,
        None,
        None,
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        False,
        blocker="Castrol server TLS incomplete chain; local PDF absent",
    )
    e005 = DerivationInput(
        "E005",
        "MTF75W85",
        "Castrol BPXE-A25QEF.pdf",
        "",
        "kg/L",
        None,
        None,
        None,
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        False,
        blocker="Castrol server TLS incomplete chain; local PDF absent",
    )
    e006 = DerivationInput(
        "E006",
        "MTF75W90",
        "Castrol wepp-bpvdjg.pdf",
        "",
        "kg/L",
        None,
        None,
        None,
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        False,
        blocker="Castrol server TLS incomplete chain; local PDF absent",
    )
    om01 = DerivationInput(
        "T1-OM-01",
        "ICE_MANUAL_2026",
        "p.292: 3.5 L",
        ice_manual_sha256,
        "L",
        Decimal("3.5"),
        Decimal("3.5"),
        Decimal("3.5"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    om03 = DerivationInput(
        "T1-OM-03",
        "ICE_MANUAL_2026",
        "p.292: 2.3 L",
        ice_manual_sha256,
        "L",
        Decimal("2.3"),
        Decimal("2.3"),
        Decimal("2.3"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )
    om12 = DerivationInput(
        "T1-OM-12",
        "EV_MANUAL_2026",
        "p.295: 0.9+-0.1 L",
        ev_manual_sha256,
        "L",
        Decimal("0.8"),
        Decimal("0.9"),
        Decimal("1.0"),
        "LOCAL_PRIVATE_RESEARCH_ONLY",
        True,
    )

    return {
        "D001": derive_mass_from_volume_and_density("D001", om01, e004),
        "D002": derive_mass_from_volume_and_density("D002", om02, e007),
        "D003": derive_mass_from_volume_and_density("D003", om03, e005),
        "D004": derive_mass_from_volume_and_density(
            "D004",
            om06,
            e010_approx,
            applicability="service_fill_proxy_using_1kg_per_L_water_density_approx",
        ),
        "D005": derive_mass_from_volume_and_density("D005", om11_bcs, e008),
        "D006": derive_mass_from_volume_and_density("D006", om11_tcs, e008),
        "D007": derive_mass_from_volume_and_density("D007", om12, e006),
        "D008": derive_mass_from_volume_and_density(
            "D008",
            om13,
            e009,
            applicability="service_fill_proxy_bounds_1.03_to_1.06_with_midpoint_assumption",
        ),
    }
