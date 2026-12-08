"""Regression tests ensuring EOL credits step only at retirement (never at t=0)."""

from __future__ import annotations

import pytest

from app.calc.breakeven import retirement_credit_adjusted_comparison


def test_eol_credit_never_shifts_operational_crossover_before_retirement() -> None:
    # Operational gross breakeven is 75,000 km (> 60,000 km lifetime).
    # Large EV EOL credit (-2,000 kg) only happens at vehicle retirement (d = 60,000 km);
    # subtracting it at t=0 would falsely yield d* = 37,500 km.
    res = retirement_credit_adjusted_comparison(
        ev_fixed_kg_co2e=10000.0,
        ev_per_km_kg_co2e=0.08,
        ev_eol_credit_kg_co2e=-2000.0,
        ice_fixed_kg_co2e=7000.0,
        ice_per_km_kg_co2e=0.12,
        ice_eol_credit_kg_co2e=-500.0,
        lifetime_km=60000.0,
    )
    assert res["boundary"] == "retirement_step_credit_sensitivity_non_cutoff"
    assert res["operational_breakeven_gross"]["d_star_km"] == pytest.approx(75000.0)
    assert res["operational_breakeven_gross"]["within_lifetime"] is False
    # Pre-retirement gross totals: EV=14800, ICE=14200 -> diff=+600
    assert res["gross_cutoff_totals"]["difference_kg_co2e"] == pytest.approx(600.0)
    # Post-retirement credit-adjusted totals at 60,000 km: EV=12800, ICE=13700 -> diff=-900
    assert res["lifetime_credit_adjusted_totals"]["difference_kg_co2e"] == pytest.approx(-900.0)
    assert res["retirement_step"]["applied_at_km"] == pytest.approx(60000.0)
    assert res["retirement_step"]["crossed_at_retirement"] is True
    assert res["retirement_step"]["outcome"] == "ev_lower_only_after_retirement_step"
    assert res["retirement_step"]["d_star_km"] == pytest.approx(60000.0)
    assert res["retirement_step"]["within_lifetime"] is True


def test_earlier_operational_crossover_stays_at_operational_distance() -> None:
    # Operational gross breakeven is 50,000 km (< 60,000 km lifetime).
    # Adding EOL credits at 60,000 km must keep d* = 50,000 km (never pull down to 12,500 km).
    res = retirement_credit_adjusted_comparison(
        ev_fixed_kg_co2e=9000.0,
        ev_per_km_kg_co2e=0.08,
        ev_eol_credit_kg_co2e=-2000.0,
        ice_fixed_kg_co2e=7000.0,
        ice_per_km_kg_co2e=0.12,
        ice_eol_credit_kg_co2e=-500.0,
        lifetime_km=60000.0,
    )
    assert res["operational_breakeven_gross"]["d_star_km"] == pytest.approx(50000.0)
    assert res["retirement_step"]["crossed_at_retirement"] is False
    assert res["retirement_step"]["d_star_km"] == pytest.approx(50000.0)
    assert res["retirement_step"]["within_lifetime"] is True


def test_insufficient_eol_credit_leaves_ev_higher_within_lifetime() -> None:
    res = retirement_credit_adjusted_comparison(
        ev_fixed_kg_co2e=10000.0,
        ev_per_km_kg_co2e=0.08,
        ev_eol_credit_kg_co2e=-600.0,
        ice_fixed_kg_co2e=7000.0,
        ice_per_km_kg_co2e=0.12,
        ice_eol_credit_kg_co2e=-500.0,
        lifetime_km=60000.0,
    )
    assert res["gross_cutoff_totals"]["difference_kg_co2e"] == pytest.approx(600.0)
    assert res["lifetime_credit_adjusted_totals"]["difference_kg_co2e"] == pytest.approx(500.0)
    assert res["retirement_step"]["crossed_at_retirement"] is False
    assert res["retirement_step"]["within_lifetime"] is False


def test_rejects_positive_eol_credit_or_invalid_lifetime() -> None:
    with pytest.raises(ValueError):
        retirement_credit_adjusted_comparison(10000, 0.08, 100.0, 7000, 0.12, -500, 60000)
    with pytest.raises(ValueError):
        retirement_credit_adjusted_comparison(10000, 0.08, -100.0, 7000, 0.12, -500, 0)
