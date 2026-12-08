"""Regression tests for TERI vs MOBIUS tyre replacement and maintenance accounting."""

from __future__ import annotations

import pytest

from app.maintenance_inventory import ReplacementInput, calculate_replacement_production
from app.maintenance_schedule import MaintenanceSchedule, schedule_events


def test_teri_150k_50k_tyre_schedule_yields_two_replacements_not_three() -> None:
    """50,000 km interval over 150,000 km yields 2 replacements (50k, 100k -> 8 tyres)."""
    tyre_schedule = MaintenanceSchedule(
        component="tyres_set_4",
        operation="replacement",
        distance_interval_km=50000.0,
        time_interval_months=60.0,
    )
    annual_km = [float(month * (150000.0 / 180.0)) for month in range(181)]
    events = schedule_events(tyre_schedule, annual_km)
    assert len(events) == 2
    assert [round(e.month, 2) for e in events] == [60.0, 120.0]

    # Spare tyre excluded from replacement events (4 road tyres x 2 replacements = 8 tyres)
    jk_proxy_16 = ReplacementInput(
        quantity_per_event=4.0,
        quantity_unit="item",
        # 9.6 kg * 4.03896568 kg CO2e/kg from JK UX Royale EPD ratio
        factor_kg_co2e=38.774070543374634,
        factor_denominator="item",
        boundary="cradle_to_gate",
        gwp_set="EN 15804+A2 EF 3.1 (GWP-total; CFs from IPCC 2013)",
        quantity_source=(
            "4 road tyres per replacement (initial fitment & spare wheel in manufacturing)"
        ),
        factor_source="JK UX Royale 2026 EPD mass-scaled to 16-inch tyre proxy",
        provider_code="maintenance-tyres",
    )
    prod_events = calculate_replacement_production(
        events,
        {"tyres_set_4": jk_proxy_16},
        "EN 15804+A2 EF 3.1 (GWP-total; CFs from IPCC 2013)",
    )
    assert len(prod_events) == 2
    assert sum(p.kg_co2e for p in prod_events) == pytest.approx(8.0 * 38.774070543374634)


def test_tyre_replacements_scale_across_lifetimes_and_time_or_distance_triggers() -> None:
    tyre_schedule = MaintenanceSchedule(
        component="tyres_set_4",
        operation="replacement",
        distance_interval_km=50000.0,
        time_interval_months=60.0,
    )
    # 100k km / 10 years -> 1 replacement (50k) = 4 tyres
    ev_100k = schedule_events(tyre_schedule, [float(m * (100000.0 / 120.0)) for m in range(121)])
    # 200k km / 20 years -> 3 replacements (50k, 100k, 150k) = 12 tyres
    ev_200k = schedule_events(tyre_schedule, [float(m * (200000.0 / 240.0)) for m in range(241)])
    # 250k km / 25 years -> 4 replacements (50k, 100k, 150k, 200k) = 16 tyres
    ev_250k = schedule_events(tyre_schedule, [float(m * (250000.0 / 300.0)) for m in range(301)])

    assert len(ev_100k) == 1
    assert len(ev_200k) == 3
    assert len(ev_250k) == 4


def test_jk_ux_royale_215_55r18_vs_16_inch_proxy_factor_precision() -> None:
    """Verify JK UX Royale 215/55R18 EPD arithmetic (10.49 kg, FU 0.016, 0.6779 kg CO2e/FU)."""
    fu_per_tyre = 1.0 / 0.016
    ef_per_tyre_r18 = 0.6779 * fu_per_tyre
    ef_per_kg = ef_per_tyre_r18 / 10.49
    ef_16_inch_proxy = ef_per_kg * 9.6
    assert ef_per_tyre_r18 == pytest.approx(42.36875, rel=1e-9)
    assert ef_per_kg == pytest.approx(4.0389656816, rel=1e-9)
    assert ef_16_inch_proxy == pytest.approx(38.774070543374634, rel=1e-9)
