"""/comparisons must not report a crossover when scientific break-even suitability fails.

The two pairs share one arithmetic shape (synthetic values, not MOBIUS results): the electric
car starts 5 t higher and gains 36 g/km, so the curves cross at about 138,889 km. Only the
stored scientific suitability differs. The ineligible pair mirrors the canonical Nexon research
pair's state: partial inventory, research only, break-even not suitable.
"""

from contextlib import nullcontext
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.engine_adapter import SyntheticMatrixAdapter
from app.execution import get_execution
from app.main import app

STAGES = (
    "materials",
    "manufacturing",
    "battery",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
)

INELIGIBLE = {
    "mathematical_comparable": True,
    "comparison_suitable": False,
    "breakeven_suitable": False,
    "publication_eligible": False,
    "status": "RESEARCH_ONLY",
    "reasons": ["Partial inventory: unresolved cut-off flows"],
}
ELIGIBLE = {
    "mathematical_comparable": True,
    "comparison_suitable": True,
    "breakeven_suitable": True,
    "publication_eligible": False,
    "status": "SUITABLE",
    "reasons": [],
}


def payload(fixed: float, per_km: float, suitability: dict[str, Any]) -> dict[str, Any]:
    years, lifetime = 10, 150_000.0
    annual = [per_km * lifetime / years] * years
    total = fixed + sum(annual)
    return {
        "scenario": {"years": years, "grid_scenario": "constant", "battery_replacement": False},
        "lifetime_km": lifetime,
        "fixed_kg_co2e": fixed,
        "per_km_kg_co2e": per_km,
        "annual_use_kg_co2e": annual,
        "total_kg_co2e": total,
        "stages": [{"stage": s, "kg_co2e": 0.0} for s in STAGES],
        "illustrative": True,
        "disclosure_scope": "public",
        "scientific_suitability": suitability,
        "inventory_completeness": None
        if suitability["breakeven_suitable"]
        else {"status": "PARTIAL", "cutoff_flows": 16},
    }


class Service:
    adapter = SyntheticMatrixAdapter()
    timeout_s = 1

    def db(self):
        return nullcontext(None)


@pytest.fixture
def compare(monkeypatch):
    from app.routers import analysis

    pairs: dict[str, Any] = {}

    def pair(db, ids, execution):
        return pairs["current"]

    monkeypatch.setattr(analysis, "_pair", pair)
    app.dependency_overrides[get_execution] = Service
    client = TestClient(app)

    def run(suitability: dict[str, Any]):
        ev = ({"id": str(uuid4()), "variant_id": uuid4()}, payload(10_000, 0.120, suitability))
        ice = ({"id": str(uuid4()), "variant_id": uuid4()}, payload(5_000, 0.156, suitability))
        pairs["current"] = (ev, ice)
        return client.post(
            "/api/v1/comparisons", json={"run_ids": [ev[0]["id"], ice[0]["id"]]}
        )

    yield run
    app.dependency_overrides.clear()


def test_ineligible_pair_reports_no_crossover(compare):
    response = compare(INELIGIBLE)
    assert response.status_code == 200, response.text
    body = response.json()
    # Arithmetic compatibility stays separate from scientific eligibility.
    assert body["comparable"] is True
    assert body["scientific_suitability"]["mathematical_comparable"] is True
    assert body["difference_kg_co2e"] == pytest.approx(-400)
    # No crossover distance of any kind, and the unavailable state is explicit.
    assert body["breakeven"] == {
        "outcome": "unavailable",
        "d_star_km": None,
        "within_lifetime": None,
        "crossovers_km": [],
    }
    assert body["breakeven_available"] is False
    assert body["breakeven_definitive"] is False
    assert "Partial inventory" in body["breakeven_unavailable_reason"]
    assert response.headers["Cache-Control"].startswith("no-store")


def test_eligible_synthetic_control_keeps_crossover(compare):
    response = compare(ELIGIBLE)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["breakeven_available"] is True
    assert body["breakeven_definitive"] is True
    assert body["breakeven_unavailable_reason"] is None
    assert body["breakeven"]["outcome"] == "ev_lower_beyond_d"
    assert body["breakeven"]["d_star_km"] == pytest.approx(5_000 / 0.036)
    assert body["breakeven"]["within_lifetime"] is True


def test_suppressed_response_does_not_reuse_an_earlier_crossover(compare):
    assert compare(ELIGIBLE).json()["breakeven"]["d_star_km"] is not None
    again = compare(INELIGIBLE)
    assert again.json()["breakeven"]["d_star_km"] is None
    assert again.json()["breakeven"]["crossovers_km"] == []
    assert again.headers["Cache-Control"].startswith("no-store")
