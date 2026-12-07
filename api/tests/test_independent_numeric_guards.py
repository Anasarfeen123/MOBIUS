"""Engine-independent regression checks. No vehicle facts are claimed."""

import pytest

from app.calc.use_phase import even_distance, tailpipe_factor_kg_per_l, use_phase_ev, use_phase_ice

BAD = [-1.0, float("nan"), float("inf"), -float("inf"), True]


@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize("slot", range(4))
def test_tailpipe_bad_inputs(bad, slot):
    args = [69.3, 44.3, 0.752, 0.8]
    args[slot] = bad
    with pytest.raises(ValueError):
        tailpipe_factor_kg_per_l(*args)


@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize("slot", range(6))
def test_ev_bad_inputs(bad, slot):
    args = [[100.0], [0.5], 5.0, 0.9, 0.1, 0.8]
    args[slot] = [bad] if slot in (0, 1) else bad
    with pytest.raises(ValueError):
        use_phase_ev(*args)


@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize("slot", range(5))
def test_ice_bad_inputs(bad, slot):
    args = [100.0, 15.0, 2.0, 0.5, 0.8]
    args[slot] = bad
    with pytest.raises(ValueError):
        use_phase_ice(*args)


@pytest.mark.parametrize("bad", BAD)
def test_even_distance_bad_inputs(bad):
    with pytest.raises(ValueError):
        even_distance(bad, 10)


@pytest.mark.parametrize("years", [0, -1, 1.5, True])
def test_year_count(years):
    with pytest.raises(ValueError):
        even_distance(100, years)


def test_zero_annual_distance_and_grid_valid():
    assert use_phase_ev([0, 50], [1, 0], 5, 0.9, 0.1) == 0
    assert use_phase_ice(0, 10, 2) == 0
    assert tailpipe_factor_kg_per_l(69.3, 44.3, 0.752, 0) == 0


def test_empty_series_rejected():
    with pytest.raises(ValueError):
        use_phase_ev([], [], 5, 0.9, 0.1)


def test_overflow_rejected():
    with pytest.raises(ValueError):
        tailpipe_factor_kg_per_l(1e300, 1e300, 1)
    with pytest.raises(ValueError):
        use_phase_ev([1e300], [1e300], 1, 1, 0)
    with pytest.raises(ValueError):
        use_phase_ice(1e300, 1, 1e300)


def test_petrol_e20_wtt_hand_calculation():
    # Fictional arithmetic fixture: not a current fuel factor or vehicle claim.
    tailpipe = tailpipe_factor_kg_per_l(70, 40, 0.75, 0.8)
    assert tailpipe == pytest.approx(1.68)
    assert use_phase_ice(1200, 15, tailpipe, 0.32, 0.8) == pytest.approx(200)


def test_v7_petrol_perturbations():
    base = use_phase_ice(150000, 15, 2, 0.5, 0.8)
    assert use_phase_ice(150000, 16, 2, 0.5, 0.8) < base
    assert use_phase_ice(150000, 15, 2, 0.5, 0.9) < base
    assert use_phase_ice(150000, 15, 2.1, 0.5, 0.8) > base
    assert use_phase_ice(150000, 15, 2, 0.6, 0.8) > base
    assert use_phase_ice(160000, 15, 2, 0.5, 0.8) > base
    assert tailpipe_factor_kg_per_l(70, 40, 0.75, 0.9) > tailpipe_factor_kg_per_l(70, 40, 0.75, 0.8)


def test_v7_ev_perturbations():
    base = use_phase_ev([1000, 1000], [0.6, 0.5], 5, 0.9, 0.1, 0.8)
    assert use_phase_ev([1000, 1000], [0.7, 0.5], 5, 0.9, 0.1, 0.8) > base
    assert use_phase_ev([1000, 1000], [0.6, 0.5], 5, 0.8, 0.1, 0.8) > base
    assert use_phase_ev([1000, 1000], [0.6, 0.5], 5, 0.9, 0.2, 0.8) > base
    assert use_phase_ev([1000, 1000], [0.6, 0.5], 6, 0.9, 0.1, 0.8) < base
    assert use_phase_ev([1000, 1000], [0.6, 0.5], 5, 0.9, 0.1, 0.9) < base
