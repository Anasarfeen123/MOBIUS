"""Tests for material recycling allocation, downcycling, losses, and double-credit prevention."""

from __future__ import annotations

import math

import pytest

from app.calc.recycling import RecyclingMethod, allocate_recycling


def test_zero_recycling_gives_zero_credit_and_full_virgin_burden() -> None:
    res = allocate_recycling(
        mass_kg=100.0,
        e_virgin=20.5,
        e_recycled_input=0.5,
        e_recycled_eol=0.5,
        e_eol_processing=0.044092,
        recycled_content_r1=0.0,
        collection_rate=0.0,
        processing_efficiency=0.9,
    )
    assert res.recovery_yield_r2 == pytest.approx(0.0)
    assert res.gross_manufacturing_kg_co2e == pytest.approx(2050.0)
    assert res.gross_eol_processing_kg_co2e == pytest.approx(0.0)
    assert res.avoided_product_credit_kg_co2e == pytest.approx(0.0)
    assert res.credit_adjusted_total_kg_co2e == pytest.approx(2050.0)


def test_complete_recovery_virgin_input_gives_full_net_scrap_credit() -> None:
    res = allocate_recycling(
        mass_kg=100.0,
        e_virgin=20.5,
        e_recycled_input=0.5,
        e_recycled_eol=0.5,
        e_eol_processing=0.0,
        recycled_content_r1=0.0,
        collection_rate=1.0,
        processing_efficiency=1.0,
        quality_ratio=1.0,
        method=RecyclingMethod.NET_SCRAP,
    )
    assert res.net_scrap_fraction == pytest.approx(1.0)
    assert res.avoided_product_credit_kg_co2e == pytest.approx(-2000.0)
    assert res.credit_adjusted_total_kg_co2e == pytest.approx(50.0)


def test_secondary_input_never_double_credited_under_net_scrap() -> None:
    """Secondary cast aluminium (R1=1.0 at 0.5 kg/kg) cannot receive avoided-primary credit."""
    net_scrap = allocate_recycling(
        mass_kg=76.7118679245,
        e_virgin=20.5,
        e_recycled_input=0.5,
        e_recycled_eol=0.5,
        e_eol_processing=0.044092,
        recycled_content_r1=1.0,
        collection_rate=0.85,
        processing_efficiency=0.90,
        quality_ratio=1.0,
        method=RecyclingMethod.NET_SCRAP,
    )
    assert net_scrap.net_scrap_fraction == pytest.approx(0.0)
    assert net_scrap.avoided_product_credit_kg_co2e == pytest.approx(0.0)
    assert net_scrap.gross_manufacturing_kg_co2e == pytest.approx(76.7118679245 * 0.5)

    # Naive 0/100 demonstrates why Nexon v3 over-credited secondary Al.
    naive = allocate_recycling(
        mass_kg=76.7118679245,
        e_virgin=20.5,
        e_recycled_input=0.5,
        e_recycled_eol=0.5,
        e_eol_processing=0.044092,
        recycled_content_r1=1.0,
        collection_rate=0.85,
        processing_efficiency=0.90,
        quality_ratio=1.0,
        method=RecyclingMethod.AVOIDED_BURDEN_NAIVE,
    )
    assert naive.avoided_product_credit_kg_co2e < 0.0
    assert naive.credit_adjusted_total_kg_co2e < 0.0


def test_processing_losses_and_downcycling_scale_credit() -> None:
    high_q = allocate_recycling(
        mass_kg=50.0,
        e_virgin=3.25,
        e_recycled_input=0.8,
        e_recycled_eol=0.8,
        e_eol_processing=0.05,
        recycled_content_r1=0.15,
        collection_rate=0.85,
        processing_efficiency=0.90,
        quality_ratio=1.0,
        method=RecyclingMethod.NET_SCRAP,
    )
    downcycled = allocate_recycling(
        mass_kg=50.0,
        e_virgin=3.25,
        e_recycled_input=0.8,
        e_recycled_eol=0.8,
        e_eol_processing=0.05,
        recycled_content_r1=0.15,
        collection_rate=0.85,
        processing_efficiency=0.90,
        quality_ratio=0.60,
        method=RecyclingMethod.NET_SCRAP,
    )
    assert high_q.recovery_yield_r2 == pytest.approx(0.765)
    assert high_q.net_scrap_fraction == pytest.approx(0.615)
    assert downcycled.avoided_product_credit_kg_co2e == pytest.approx(
        0.60 * high_q.avoided_product_credit_kg_co2e
    )


def test_cff_mass_balance_between_cutoff_and_virgin() -> None:
    cff = allocate_recycling(
        mass_kg=100.0,
        e_virgin=10.0,
        e_recycled_input=1.0,
        e_recycled_eol=1.0,
        e_eol_processing=0.1,
        recycled_content_r1=0.5,
        collection_rate=0.5,
        processing_efficiency=1.0,
        quality_ratio=1.0,
        method=RecyclingMethod.CFF,
        cff_a=0.2,
    )
    # Closed-loop R1 = R2 = 0.5 -> CFF A terms cancel into 0.5*E_v + 0.5*E_rec + processing
    assert cff.credit_adjusted_total_kg_co2e == pytest.approx(550.0 + 5.0)


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"collection_rate": -0.01},
        {"collection_rate": 1.05},
        {"processing_efficiency": math.nan},
        {"recycled_content_r1": 1.2},
        {"quality_ratio": -0.1},
        {"cff_a": 1.5},
    ],
)
def test_invalid_recovery_fractions_rejected(bad_kwargs: dict[str, float]) -> None:
    base = {
        "mass_kg": 10.0,
        "e_virgin": 3.0,
        "e_recycled_input": 0.5,
        "e_recycled_eol": 0.5,
        "e_eol_processing": 0.04,
        "recycled_content_r1": 0.0,
        "collection_rate": 0.8,
        "processing_efficiency": 0.9,
    }
    base.update(bad_kwargs)
    with pytest.raises(ValueError):
        allocate_recycling(**base)


def test_nexon_scale_mixed_materials_hand_calculated_net_scrap() -> None:
    """Hand-calculated multi-material Nexon-scale balance prevents double credits across metals."""
    materials = [
        # Secondary cast aluminium (R1=1.0) -> net_scrap = max(0, 0.765 - 1.0) = 0 -> 0 credit
        (75.0, 20.5, 0.5, 0.5, 0.04, 1.0, 0.85, 0.90, 1.0, 39.795, 0.0),
        # Primary steel (R1=0.15, R2=0.765) -> net_scrap = 0.615 -> -(600*0.615*(2.5-0.4)) = -774.9
        (600.0, 2.5, 0.4, 0.4, 0.05, 0.15, 0.85, 0.90, 1.0, 1333.95, -774.9),
        # Copper wiring (R1=0.30, R2=0.80) -> net_scrap = 0.50 -> -(25*0.5*(4.0-0.8)) = -40.0
        (25.0, 4.0, 0.8, 0.8, 0.06, 0.30, 0.80, 1.00, 1.0, 77.20, -40.0),
        # Non-recovered polymers -> zero credit
        (100.0, 3.0, 1.0, 1.0, 0.02, 0.0, 0.0, 1.00, 1.0, 300.0, 0.0),
    ]
    total_mass = 0.0
    total_gross = 0.0
    total_credit = 0.0
    for (
        m,
        ev,
        eri,
        ero,
        ep,
        r1,
        c_rate,
        p_eff,
        q_ratio,
        exp_gross,
        exp_credit,
    ) in materials:
        res = allocate_recycling(
            mass_kg=m,
            e_virgin=ev,
            e_recycled_input=eri,
            e_recycled_eol=ero,
            e_eol_processing=ep,
            recycled_content_r1=r1,
            collection_rate=c_rate,
            processing_efficiency=p_eff,
            quality_ratio=q_ratio,
            method=RecyclingMethod.NET_SCRAP,
        )
        assert res.gross_manufacturing_kg_co2e + res.gross_eol_processing_kg_co2e == pytest.approx(
            exp_gross, rel=1e-9
        )
        assert res.avoided_product_credit_kg_co2e == pytest.approx(exp_credit, rel=1e-9)
        assert res.avoided_product_credit_kg_co2e <= 0.0
        total_mass += res.mass_kg
        total_gross += res.gross_manufacturing_kg_co2e + res.gross_eol_processing_kg_co2e
        total_credit += res.avoided_product_credit_kg_co2e

    assert total_mass == pytest.approx(800.0)
    assert total_gross == pytest.approx(1750.945, rel=1e-9)
    assert total_credit == pytest.approx(-814.9, rel=1e-9)
