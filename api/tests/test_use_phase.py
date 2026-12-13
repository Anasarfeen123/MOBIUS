import pytest

from app.calc.use_phase import even_distance, tailpipe_factor_kg_per_l, use_phase_ev, use_phase_ice

IPCC_EF = 69.3  # kg CO2/GJ, motor gasoline (IPCC 2006)
IPCC_NCV = 44.3  # MJ/kg


@pytest.mark.parametrize(
    ("density", "expected"),
    [(0.720, 2.21), (0.752, 2.31), (0.775, 2.38)],
)
def test_tailpipe_factor_matches_methodology(density: float, expected: float) -> None:
    got = tailpipe_factor_kg_per_l(IPCC_EF, IPCC_NCV, density)
    assert got == pytest.approx(expected, abs=0.005)


def test_tailpipe_counts_fossil_share_only() -> None:
    e0 = tailpipe_factor_kg_per_l(IPCC_EF, IPCC_NCV, 0.752, 1.0)
    e20 = tailpipe_factor_kg_per_l(IPCC_EF, IPCC_NCV, 0.752, 0.8)
    assert e20 == pytest.approx(0.8 * e0)


def test_ev_use_phase_constant_grid() -> None:
    # 150,000 km, 7.67 km/kWh, eta_chg 0.9, T&D 17.63 %, 0.675 kg/kWh
    years = 10
    got = use_phase_ev(even_distance(150_000, years), [0.675] * years, 7.67, 0.9, 0.1763)
    expected = 150_000 / 7.67 / 0.9 / (1 - 0.1763) * 0.675
    assert got == pytest.approx(expected, rel=1e-12)


def test_ev_use_phase_declining_grid_is_lower() -> None:
    d = even_distance(150_000, 5)
    flat = use_phase_ev(d, [0.675] * 5, 7.8, 0.9, 0.17)
    falling = use_phase_ev(d, [0.675, 0.65, 0.62, 0.6, 0.57], 7.8, 0.9, 0.17)
    assert falling < flat


def test_ice_use_phase_without_wtt() -> None:
    ef = tailpipe_factor_kg_per_l(IPCC_EF, IPCC_NCV, 0.752)
    assert use_phase_ice(150_000, 17.44, ef) == pytest.approx(150_000 / 17.44 * ef)


def test_real_world_adjustment_applied_once() -> None:
    ef = 2.31
    measured = use_phase_ice(150_000, 13.0, ef)  # real-world input, k_rw = 1
    adjusted = use_phase_ice(150_000, 17.44, ef, k_rw=13.0 / 17.44)
    assert measured == pytest.approx(adjusted)


def test_rejects_bad_parameters() -> None:
    with pytest.raises(ValueError):
        use_phase_ev([1.0], [0.7], 7.0, eta_chg=1.2, lambda_td=0.1)
    with pytest.raises(ValueError):
        use_phase_ev([1.0, 2.0], [0.7], 7.0, 0.9, 0.1)


def test_battery_and_wall_boundaries_apply_charging_loss_once() -> None:
    # Controlled research input. The wall factor in this example is delivered electricity.
    distance, grid_factor, charging = 150_000.0, 0.82, 0.88
    battery_efficiency = 350.0 / 45.0
    wall_efficiency = battery_efficiency * charging
    use = use_phase_ev([distance], [grid_factor], battery_efficiency, charging, 0.0)
    assert use == pytest.approx(distance * 45 / 350 / charging * grid_factor, rel=1e-12)
    assert use_phase_ev([distance], [grid_factor], wall_efficiency, 1.0, 0.0) == pytest.approx(
        use, rel=1e-12
    )
    assert use_phase_ev([2 * distance], [grid_factor], battery_efficiency, charging, 0.0) == (
        pytest.approx(2 * use)
    )
    assert use_phase_ev([distance], [grid_factor / 2], battery_efficiency, charging, 0.0) == (
        pytest.approx(use / 2)
    )
    assert use_phase_ev([distance], [grid_factor], battery_efficiency, 0.8, 0.0) > use
