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
        e_collection_sorting=0.0,
        e_residual_disposal=0.0,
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
        e_collection_sorting=0.0,
        e_residual_disposal=0.0,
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
        e_collection_sorting=0.0,
        e_residual_disposal=0.0,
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
        e_collection_sorting=0.0,
        e_residual_disposal=0.0,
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
        e_collection_sorting=0.0,
        e_residual_disposal=0.0,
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
        e_collection_sorting=0.0,
        e_residual_disposal=0.0,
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
        e_collection_sorting=0.0,
        e_residual_disposal=0.0,
        recycled_content_r1=0.5,
        collection_rate=0.5,
        processing_efficiency=1.0,
        quality_ratio=1.0,
        method=RecyclingMethod.CFF_SIMPLIFIED,
        cff_a=0.2,
    )
    # Closed-loop R1 = R2 = 0.5 -> CFF A terms cancel into 0.5*E_v + 0.5*E_rec + processing
    assert cff.credit_adjusted_total_kg_co2e == pytest.approx(550.0 + 5.0)


@pytest.mark.parametrize(
    (
        "case_name",
        "mass_kg",
        "r1",
        "collection",
        "proc_eff",
        "quality_ratio",
        "ev",
        "eri",
        "ero",
        "sorting",
        "disposal",
        "exp_r2",
        "exp_recovered",
        "exp_unrecovered",
        "exp_mfg",
        "exp_handling",
        "exp_credit",
        "exp_net_total",
        "exp_cutoff_total",
    ),
    [
        (
            "no_recovery",
            100.0,
            0.3,
            0.0,
            0.8,
            1.0,
            2.0,
            0.5,
            0.6,
            0.1,
            0.2,
            0.0,
            0.0,
            100.0,
            155.0,
            20.0,
            0.0,
            175.0,
            175.0,
        ),
        (
            "zero_yield",
            100.0,
            0.3,
            0.8,
            0.0,
            1.0,
            2.0,
            0.5,
            0.6,
            0.1,
            0.2,
            0.0,
            0.0,
            100.0,
            155.0,
            28.0,
            0.0,
            183.0,
            183.0,
        ),
        (
            "net_scrap",
            100.0,
            0.3,
            0.8,
            0.75,
            0.9,
            2.0,
            0.5,
            0.6,
            0.1,
            0.2,
            0.60,
            60.0,
            40.0,
            155.0,
            16.0,
            -37.8,
            133.2,
            171.0,
        ),
        (
            "r1_exceeds_r2",
            100.0,
            0.8,
            0.5,
            0.8,
            1.0,
            2.0,
            0.5,
            0.6,
            0.1,
            0.2,
            0.40,
            40.0,
            60.0,
            80.0,
            17.0,
            0.0,
            97.0,
            97.0,
        ),
        (
            "full_recovery_full_recycled",
            100.0,
            1.0,
            1.0,
            1.0,
            1.0,
            2.0,
            0.5,
            0.6,
            0.1,
            0.2,
            1.0,
            100.0,
            0.0,
            50.0,
            10.0,
            0.0,
            60.0,
            60.0,
        ),
        (
            "zero_recycled_full_recovery",
            100.0,
            0.0,
            1.0,
            1.0,
            1.0,
            2.0,
            0.5,
            0.6,
            0.1,
            0.2,
            1.0,
            100.0,
            0.0,
            200.0,
            10.0,
            -140.0,
            70.0,
            210.0,
        ),
        (
            "no_avoided_advantage",
            100.0,
            0.2,
            0.9,
            0.9,
            0.8,
            1.0,
            0.7,
            1.2,
            0.1,
            0.2,
            0.81,
            81.0,
            19.0,
            94.0,
            12.8,
            0.0,
            106.8,
            106.8,
        ),
    ],
)
def test_v17_independent_collection_sorting_and_disposal_oracle(
    case_name: str,
    mass_kg: float,
    r1: float,
    collection: float,
    proc_eff: float,
    quality_ratio: float,
    ev: float,
    eri: float,
    ero: float,
    sorting: float,
    disposal: float,
    exp_r2: float,
    exp_recovered: float,
    exp_unrecovered: float,
    exp_mfg: float,
    exp_handling: float,
    exp_credit: float,
    exp_net_total: float,
    exp_cutoff_total: float,
) -> None:
    """Verify V17 oracle cases: collection sorting scales with m*c, disposal with m*(1-r2)."""
    net_res = allocate_recycling(
        mass_kg=mass_kg,
        e_virgin=ev,
        e_recycled_input=eri,
        e_recycled_eol=ero,
        e_eol_processing=0.0,
        e_collection_sorting=sorting,
        e_residual_disposal=disposal,
        recycled_content_r1=r1,
        collection_rate=collection,
        processing_efficiency=proc_eff,
        quality_ratio=quality_ratio,
        method=RecyclingMethod.NET_SCRAP,
    )
    assert net_res.recovery_yield_r2 == pytest.approx(exp_r2, abs=1e-9), case_name
    assert net_res.recovered_mass_kg == pytest.approx(exp_recovered, abs=1e-9), case_name
    assert net_res.unrecovered_mass_kg == pytest.approx(exp_unrecovered, abs=1e-9), case_name
    assert net_res.gross_manufacturing_kg_co2e == pytest.approx(exp_mfg, abs=1e-9), case_name
    assert net_res.gross_eol_processing_kg_co2e == pytest.approx(exp_handling, abs=1e-9), case_name
    assert net_res.avoided_product_credit_kg_co2e == pytest.approx(exp_credit, abs=1e-9), case_name
    assert net_res.credit_adjusted_total_kg_co2e == pytest.approx(exp_net_total, abs=1e-9), (
        case_name
    )
    assert net_res.avoided_product_credit_kg_co2e <= 0.0
    assert net_res.recovered_mass_kg + net_res.unrecovered_mass_kg == pytest.approx(mass_kg)

    cutoff_res = allocate_recycling(
        mass_kg=mass_kg,
        e_virgin=ev,
        e_recycled_input=eri,
        e_recycled_eol=ero,
        e_eol_processing=0.0,
        e_collection_sorting=sorting,
        e_residual_disposal=disposal,
        recycled_content_r1=r1,
        collection_rate=collection,
        processing_efficiency=proc_eff,
        quality_ratio=quality_ratio,
        method=RecyclingMethod.CUTOFF,
    )
    assert cutoff_res.credit_adjusted_total_kg_co2e == pytest.approx(exp_cutoff_total, abs=1e-9)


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
        "e_collection_sorting": 0.0,
        "e_residual_disposal": 0.0,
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
            e_collection_sorting=0.0,
            e_residual_disposal=0.0,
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
