"""Breakeven distance, equation (4): d* = (F_EV − F_ICE) / (v_ICE − v_EV)."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise
from math import isfinite
from typing import Any


class Outcome(StrEnum):
    EV_LOWER_BEYOND = "ev_lower_beyond_d"
    EV_LOWER_FROM_START = "ev_lower_from_first_km"
    EV_LOWER_UNTIL = "ev_lower_only_up_to_d"
    EV_NEVER_LOWER = "ev_never_lower"
    NO_CROSSOVER = "no_crossover"
    MULTIPLE_CROSSOVERS = "multiple_crossovers"
    ENDPOINT_EQUALITY = "endpoint_equality"
    NOT_ELIGIBLE = "not_eligible"


@dataclass(frozen=True)
class Breakeven:
    outcome: Outcome
    d_star_km: float | None
    within_lifetime: bool | None
    crossovers_km: tuple[float, ...] = ()


def breakeven(
    f_ev: float, v_ev: float, f_ice: float, v_ice: float, lifetime_km: float | None = None
) -> Breakeven:
    """Analytical crossover for constant per-km emissions (sign table in methodology §2.3).

    With a year-by-year grid or a battery replacement, use the numerical crossover on the
    cumulative curves instead.
    """
    if not all(isfinite(value) for value in (f_ev, v_ev, f_ice, v_ice)):
        raise ValueError("breakeven inputs must be finite")
    if lifetime_km is not None and (not isfinite(lifetime_km) or lifetime_km <= 0):
        raise ValueError("lifetime distance must be finite and positive")
    dv = v_ice - v_ev
    df = f_ev - f_ice
    if dv == 0:
        if df < 0:
            return Breakeven(Outcome.EV_LOWER_FROM_START, 0.0, True)
        if df > 0:
            return Breakeven(Outcome.EV_NEVER_LOWER, None, None)
        return Breakeven(Outcome.NO_CROSSOVER, None, None)
    if dv > 0:
        if df <= 0:
            return Breakeven(Outcome.EV_LOWER_FROM_START, 0.0, True)
        outcome = Outcome.EV_LOWER_BEYOND
    else:
        if df >= 0:
            return Breakeven(Outcome.EV_NEVER_LOWER, None, None)
        outcome = Outcome.EV_LOWER_UNTIL
    d = df / dv
    within = None if lifetime_km is None else d <= lifetime_km
    return Breakeven(outcome, d, within)


def numerical_breakeven(
    ev_points: Sequence[tuple[float, float]],
    ice_points: Sequence[tuple[float, float]],
) -> Breakeven:
    """Find the first sign change in piecewise-linear cumulative curves."""
    if len(ev_points) != len(ice_points) or len(ev_points) < 2:
        raise ValueError("aligned curves need at least two points")
    if not all(isfinite(x) and isfinite(y) for x, y in (*ev_points, *ice_points)):
        raise ValueError("curve points must be finite")
    distances = [point[0] for point in ev_points]
    if distances != [point[0] for point in ice_points] or any(
        right <= left for left, right in pairwise(distances)
    ):
        raise ValueError("curves must share strictly increasing distances")
    differences = [ev[1] - ice[1] for ev, ice in zip(ev_points, ice_points, strict=True)]
    scale = max(1.0, *(abs(value) for value in differences))
    tolerance = scale * 1e-12
    signs = [0 if abs(value) <= tolerance else (1 if value > 0 else -1) for value in differences]
    nonzero = [(index, sign) for index, sign in enumerate(signs) if sign]
    if not nonzero:
        return Breakeven(Outcome.NO_CROSSOVER, None, None)
    first_nonzero = nonzero[0][1]
    crossings: list[float] = []
    for (left_i, left), (right_i, right) in pairwise(nonzero):
        if left == right:
            continue
        if right_i > left_i + 1:
            crossings.append(distances[left_i + 1])
        else:
            previous, current = differences[left_i], differences[right_i]
            crossings.append(
                distances[left_i]
                + (distances[right_i] - distances[left_i]) * -previous / (current - previous)
            )
    sign_changes = len(crossings)
    if signs[-1] == 0 and nonzero[-1][0] < len(signs) - 1:
        crossings.append(distances[nonzero[-1][0] + 1])
    if crossings:
        first = crossings[0]
        if sign_changes == 0:
            outcome = Outcome.ENDPOINT_EQUALITY
        else:
            outcome = Outcome.EV_LOWER_BEYOND if first_nonzero > 0 else Outcome.EV_LOWER_UNTIL
        if sign_changes > 1:
            outcome = Outcome.MULTIPLE_CROSSOVERS
        return Breakeven(outcome, first, True, tuple(crossings))
    # Same reading as the analytical form: no crossing distance, no lifetime claim.
    if first_nonzero > 0:
        return Breakeven(Outcome.EV_NEVER_LOWER, None, None)
    return Breakeven(Outcome.EV_LOWER_FROM_START, 0.0, True)


def retirement_credit_adjusted_comparison(
    ev_fixed_kg_co2e: float,
    ev_per_km_kg_co2e: float,
    ev_eol_credit_kg_co2e: float,
    ice_fixed_kg_co2e: float,
    ice_per_km_kg_co2e: float,
    ice_eol_credit_kg_co2e: float,
    lifetime_km: float,
) -> dict[str, Any]:
    """Compare EV vs ICE with EOL credits stepped ONLY at retirement (d = lifetime_km).

    Never subtracts EOL credits from t=0 upfront fixed manufacturing emissions; pre-retirement
    operational breakeven remains identical to the gross cutoff trajectory, while credits apply
    as a discrete step once the vehicle reaches end-of-life at `lifetime_km`.
    """
    vals = (
        ev_fixed_kg_co2e,
        ev_per_km_kg_co2e,
        ev_eol_credit_kg_co2e,
        ice_fixed_kg_co2e,
        ice_per_km_kg_co2e,
        ice_eol_credit_kg_co2e,
        lifetime_km,
    )
    if not all(isfinite(v) for v in vals) or lifetime_km <= 0:
        raise ValueError(
            "retirement credit comparison inputs must be finite with positive lifetime"
        )
    if ev_eol_credit_kg_co2e > 0 or ice_eol_credit_kg_co2e > 0:
        raise ValueError("EOL credits must be non-positive (<= 0 kg CO2e)")

    gross_be = breakeven(
        ev_fixed_kg_co2e, ev_per_km_kg_co2e, ice_fixed_kg_co2e, ice_per_km_kg_co2e, lifetime_km
    )
    ev_gross_total = ev_fixed_kg_co2e + ev_per_km_kg_co2e * lifetime_km
    ice_gross_total = ice_fixed_kg_co2e + ice_per_km_kg_co2e * lifetime_km
    gross_diff = ev_gross_total - ice_gross_total

    ev_net_total = ev_gross_total + ev_eol_credit_kg_co2e
    ice_net_total = ice_gross_total + ice_eol_credit_kg_co2e
    net_diff = ev_net_total - ice_net_total

    crossed_at_retirement = (gross_diff > 0 and net_diff <= 0) or (gross_diff < 0 and net_diff >= 0)
    if gross_be.within_lifetime is True and gross_be.outcome in (
        Outcome.EV_LOWER_FROM_START,
        Outcome.EV_LOWER_BEYOND,
    ):
        if net_diff <= 0:
            step_outcome = str(gross_be.outcome)
            step_d_star = gross_be.d_star_km
            step_within: bool | None = True
        else:
            step_outcome = "multiple_crossovers_with_retirement_reversal"
            step_d_star = gross_be.d_star_km
            step_within = True
    elif gross_diff > 0 and net_diff <= 0:
        step_outcome = "ev_lower_only_after_retirement_step"
        step_d_star = float(lifetime_km)
        step_within = True
    else:
        step_outcome = str(gross_be.outcome)
        step_d_star = gross_be.d_star_km
        step_within = False if gross_diff > 0 and net_diff > 0 else gross_be.within_lifetime

    return {
        "boundary": "retirement_step_credit_sensitivity_non_cutoff",
        "operational_breakeven_gross": {
            "outcome": str(gross_be.outcome),
            "d_star_km": gross_be.d_star_km,
            "within_lifetime": gross_be.within_lifetime,
        },
        "gross_cutoff_totals": {
            "ev_kg_co2e": ev_gross_total,
            "ice_kg_co2e": ice_gross_total,
            "difference_kg_co2e": gross_diff,
        },
        "eol_credits_applied_at_retirement": {
            "ev_kg_co2e": ev_eol_credit_kg_co2e,
            "ice_kg_co2e": ice_eol_credit_kg_co2e,
            "difference_kg_co2e": ev_eol_credit_kg_co2e - ice_eol_credit_kg_co2e,
        },
        "lifetime_credit_adjusted_totals": {
            "ev_kg_co2e": ev_net_total,
            "ice_kg_co2e": ice_net_total,
            "difference_kg_co2e": net_diff,
        },
        "retirement_step": {
            "applied_at_km": float(lifetime_km),
            "crossed_at_retirement": crossed_at_retirement,
            "outcome": step_outcome,
            "d_star_km": step_d_star,
            "within_lifetime": step_within,
        },
    }
