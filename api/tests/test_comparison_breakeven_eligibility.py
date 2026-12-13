"""HTTP-level regression tests for scientific breakeven eligibility in /api/v1/comparisons."""

from contextlib import nullcontext
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.execution import get_execution
from app.main import app
from app.routers import analysis
from app.schemas import Comparison


def _run_pair_payload(
    *,
    ev_fixed: float = 8000.0,
    ev_per_km: float = 0.05,
    ice_fixed: float = 4000.0,
    ice_per_km: float = 0.15,
    lifetime_km: float = 150000.0,
    years: int = 10,
    ev_suitability: dict[str, Any] | None = None,
    ice_suitability: dict[str, Any] | None = None,
    ev_completeness: dict[str, Any] | None = None,
    ice_completeness: dict[str, Any] | None = None,
    research_scenario: bool = False,
    limitations: list[str] | None = None,
    limitation_codes: list[str] | None = None,
    grid_scenario: str = "constant",
    battery_replacement: bool = False,
) -> tuple[tuple[dict[str, Any], dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]]:
    ev_run_id = uuid4()
    ice_run_id = uuid4()
    ev_var_id = uuid4()
    ice_var_id = uuid4()

    def _make_result(
        run_id: Any,
        var_id: Any,
        fixed: float,
        per_km: float,
        suitability: dict[str, Any] | None,
        completeness: dict[str, Any] | None,
    ) -> dict[str, Any]:
        annual_use = [per_km * lifetime_km / years for _ in range(years)]
        total = fixed + per_km * lifetime_km
        return {
            "run_id": str(run_id),
            "variant_id": str(var_id),
            "total_kg_co2e": total,
            "fixed_kg_co2e": fixed,
            "per_km_kg_co2e": per_km,
            "lifetime_km": lifetime_km,
            "annual_use_kg_co2e": annual_use,
            "stages": [
                {"stage": "materials_manufacturing", "kg_co2e": fixed},
                {"stage": "maintenance", "kg_co2e": 0.0},
                {"stage": "use_fuel_electricity", "kg_co2e": per_km * lifetime_km},
            ],
            "illustrative": False,
            "disclosure_scope": "public",
            "research_scenario": research_scenario,
            "limitations": limitations or [],
            "limitation_codes": limitation_codes or [],
            "scenario": {
                "lifetime_km": lifetime_km,
                "years": years,
                "grid_scenario": grid_scenario,
                "battery_replacement": battery_replacement,
                "full_chain": True,
                "occupancy": 1.0,
            },
            "inventory_completeness": completeness,
            "scientific_suitability": suitability,
        }

    ev_res = _make_result(
        ev_run_id, ev_var_id, ev_fixed, ev_per_km, ev_suitability, ev_completeness
    )
    ice_res = _make_result(
        ice_run_id, ice_var_id, ice_fixed, ice_per_km, ice_suitability, ice_completeness
    )
    return (
        ({"id": ev_run_id, "variant_id": ev_var_id, "snapshot": {}}, ev_res),
        ({"id": ice_run_id, "variant_id": ice_var_id, "snapshot": {}}, ice_res),
    )


class _DummyExecution:
    def db(self):
        return nullcontext(None)


def _call_comparison(
    monkeypatch: pytest.MonkeyPatch,
    pair_data: tuple[tuple[dict[str, Any], dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]],
) -> dict[str, Any]:
    monkeypatch.setattr(analysis, "_pair", lambda *args, **kwargs: pair_data)
    monkeypatch.setattr(analysis, "enforce_internal_auth_state", lambda req, exe: (False, False))
    app.dependency_overrides[get_execution] = _DummyExecution
    try:
        ev_id = str(pair_data[0][0]["id"])
        ice_id = str(pair_data[1][0]["id"])
        res = TestClient(app).post("/api/v1/comparisons", json={"run_ids": [ev_id, ice_id]})
        assert res.status_code == 200, res.text
        return res.json()
    finally:
        app.dependency_overrides.clear()


def test_comparison_suppresses_breakeven_when_scientifically_ineligible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Curves with a 40,000 km crossover must suppress crossover when ineligible."""
    partial_comp = {
        "status": "PARTIAL",
        "connected_flows": 8,
        "cutoff_flows": 2,
        "recovered_coproduct_flows": 0,
        "total_flows": 10,
        "cutoff_codes": ["cutoff-steel"],
        "stage_coverage": {},
        "breakeven_suitable": False,
        "comparison_suitable": False,
    }
    ineligible_suit = {
        "mathematical_comparable": True,
        "comparison_suitable": False,
        "breakeven_suitable": False,
        "publication_eligible": False,
        "status": "LIMITED_PARTIAL",
        "reasons": ["Partial inventory excludes unresolved background cut-off flows"],
    }
    pair_data = _run_pair_payload(
        ev_suitability=ineligible_suit,
        ice_suitability=ineligible_suit,
        ev_completeness=partial_comp,
        ice_completeness=partial_comp,
    )
    body = _call_comparison(monkeypatch, pair_data)

    assert body["comparable"] is True
    assert body["breakeven_definitive"] is False
    assert body["breakeven"]["outcome"] == "not_eligible"
    assert body["breakeven"]["d_star_km"] is None
    assert body["breakeven"]["within_lifetime"] is None
    assert body["breakeven"]["crossovers_km"] == []
    assert body["scientific_suitability"]["breakeven_suitable"] is False
    assert (
        "Partial inventory excludes unresolved background cut-off flows"
        in body["scientific_suitability"]["reasons"]
    )
    # Screening arithmetic remains available
    assert body["difference_kg_co2e"] == pytest.approx(-11000.0)
    assert len(body["cumulative"]) == 2


def test_comparison_preserves_breakeven_when_scientifically_eligible_with_crossover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    eligible_comp = {
        "status": "COMPLETE",
        "connected_flows": 10,
        "cutoff_flows": 0,
        "recovered_coproduct_flows": 0,
        "total_flows": 10,
        "cutoff_codes": [],
        "stage_coverage": {},
        "breakeven_suitable": True,
        "comparison_suitable": True,
    }
    eligible_suit = {
        "mathematical_comparable": True,
        "comparison_suitable": True,
        "breakeven_suitable": True,
        "publication_eligible": True,
        "status": "SUITABLE",
        "reasons": [],
    }
    pair_data = _run_pair_payload(
        ev_suitability=eligible_suit,
        ice_suitability=eligible_suit,
        ev_completeness=eligible_comp,
        ice_completeness=eligible_comp,
    )
    body = _call_comparison(monkeypatch, pair_data)

    assert body["breakeven_definitive"] is True
    assert body["breakeven"]["outcome"] == "ev_lower_beyond_d"
    assert body["breakeven"]["d_star_km"] == pytest.approx(40000.0)
    assert body["breakeven"]["within_lifetime"] is True


def test_comparison_preserves_no_crossover_when_eligible_without_crossover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    eligible_suit = {
        "mathematical_comparable": True,
        "comparison_suitable": True,
        "breakeven_suitable": True,
        "publication_eligible": True,
        "status": "SUITABLE",
        "reasons": [],
    }
    pair_data = _run_pair_payload(
        ev_fixed=10000.0,
        ev_per_km=0.15,
        ice_fixed=5000.0,
        ice_per_km=0.15,
        ev_suitability=eligible_suit,
        ice_suitability=eligible_suit,
    )
    body = _call_comparison(monkeypatch, pair_data)

    assert body["breakeven_definitive"] is True
    assert body["breakeven"]["outcome"] == "ev_never_lower"
    assert body["breakeven"]["d_star_km"] is None
    assert body["breakeven"]["within_lifetime"] is None
    assert body["breakeven"]["crossovers_km"] == []


def test_comparison_suppresses_breakeven_for_mixed_gwp_research_scenario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    research_suit = {
        "mathematical_comparable": True,
        "comparison_suitable": False,
        "breakeven_suitable": False,
        "publication_eligible": False,
        "status": "RESEARCH_ONLY",
        "reasons": ["Mixed GWP characterisation basis (AR6 + legacy proxy)"],
    }
    pair_data = _run_pair_payload(
        ev_suitability=research_suit,
        ice_suitability=research_suit,
        research_scenario=True,
        limitations=["Mixed GWP characterisation basis (AR6 + legacy proxy)"],
        limitation_codes=["MIXED_GWP_RESEARCH_PROXY"],
        grid_scenario="cea_trajectory",
    )
    body = _call_comparison(monkeypatch, pair_data)

    assert body["research_scenario"] is True
    assert body["scenario_classification"] == "internal_research_scenario"
    assert body["breakeven_definitive"] is False
    assert body["breakeven"]["outcome"] == "not_eligible"
    assert body["breakeven"]["d_star_km"] is None
    assert body["breakeven"]["within_lifetime"] is None
    assert body["breakeven"]["crossovers_km"] == []
    assert "MIXED_GWP_RESEARCH_PROXY" in body["limitation_codes"]


def test_comparison_schema_rejects_numeric_crossover_when_ineligible() -> None:
    base = {
        "run_ids": [str(uuid4()), str(uuid4())],
        "comparable": True,
        "reasons": [],
        "difference_kg_co2e": -11000.0,
        "cumulative": [{"variant_id": str(uuid4()), "points": [[0.0, 100.0]]}],
        "illustrative": False,
        "scientific_suitability": {
            "mathematical_comparable": True,
            "comparison_suitable": False,
            "breakeven_suitable": False,
            "publication_eligible": False,
            "status": "LIMITED_PARTIAL",
            "reasons": ["Partial inventory"],
        },
        "breakeven_definitive": False,
    }
    with pytest.raises(ValidationError, match="Ineligible comparison"):
        Comparison.model_validate(
            {
                **base,
                "breakeven": {
                    "outcome": "ev_lower_beyond_d",
                    "d_star_km": 40000.0,
                    "within_lifetime": True,
                    "crossovers_km": [40000.0],
                },
            }
        )
    with pytest.raises(ValidationError, match="Ineligible comparison"):
        Comparison.model_validate(
            {
                **base,
                "breakeven": {
                    "outcome": "no_crossover",
                    "d_star_km": None,
                    "within_lifetime": None,
                    "crossovers_km": [],
                },
            }
        )


def test_historical_comparison_uses_immutable_snapshot_suitability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Historical runs without scientific_suitability still suppress if completeness disallows."""
    partial_comp = {
        "status": "PARTIAL",
        "connected_flows": 5,
        "cutoff_flows": 1,
        "recovered_coproduct_flows": 0,
        "total_flows": 6,
        "cutoff_codes": ["legacy-cutoff"],
        "stage_coverage": {},
        "breakeven_suitable": False,
        "comparison_suitable": False,
    }
    pair_data = _run_pair_payload(
        ev_suitability=None,
        ice_suitability=None,
        ev_completeness=partial_comp,
        ice_completeness=partial_comp,
    )
    body = _call_comparison(monkeypatch, pair_data)
    assert body["breakeven_definitive"] is False
    assert body["breakeven"]["outcome"] == "not_eligible"
    assert body["breakeven"]["d_star_km"] is None
    assert body["breakeven"]["crossovers_km"] == []
