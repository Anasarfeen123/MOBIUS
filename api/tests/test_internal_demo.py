"""Security checks for the separate local screening viewer (no database needed)."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.execution import ExecutionService
from app.internal_demo import HOST, ORIGIN, DemoRequest, create_demo, require_accepted_pins


def test_demo_requires_local_authentication() -> None:
    service = cast(
        ExecutionService,
        SimpleNamespace(adapter=SimpleNamespace(kind="numpy-fallback", synthetic=False)),
    )
    app = create_demo(service, "test-password")
    with TestClient(app, base_url=ORIGIN, client=(HOST, 50000)) as client:
        assert client.get("/").status_code == 401
        assert client.get("/", auth=("mobius", "wrong")).status_code == 401
        response = client.get("/", auth=("mobius", "test-password"))
        assert response.status_code == 200
        assert "Internal screening" in response.text
        assert response.headers["cache-control"] == "no-store, private"
        assert response.headers["x-frame-options"] == "DENY"
        assert client.get("/openapi.json", auth=("mobius", "test-password")).status_code == 404
        assert (
            client.get(
                "/", headers={"Host": "example.com"}, auth=("mobius", "test-password")
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/", headers={"X-Forwarded-For": "127.0.0.1"}, auth=("mobius", "test-password")
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/calculate",
                headers={"Origin": "https://example.com"},
                auth=("mobius", "test-password"),
                json={},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/calculate",
                headers={"Origin": ORIGIN},
                json={},
            ).status_code
            == 401
        )
    with TestClient(app, base_url=ORIGIN, client=("192.0.2.1", 50000)) as remote:
        assert remote.get("/", auth=("mobius", "test-password")).status_code == 403


def test_demo_rejects_invalid_or_extra_input() -> None:
    body = {"variant_id": "e5fd7b2d-cec1-e502-a247-1c2ea56f0bae"}
    assert DemoRequest.model_validate(body).hydrogen_pathway is None
    for extra in (
        {"lifetime_km": 0},
        {"years": 0},
        {"hydrogen_pathway": "unknown"},
        {"dataset_version": "other"},
        {"validation_mode": "PUBLICATION"},
    ):
        with pytest.raises(ValidationError):
            DemoRequest.model_validate({**body, **extra})


def test_accepted_pins_reject_catalogue_drift() -> None:
    manifest = Path(__file__).resolve().parents[1] / "app" / "internal_demo_pins.json"
    pins = json.loads(manifest.read_text(encoding="utf-8"))
    require_accepted_pins(pins, 100)
    key = next(iter(pins))
    with pytest.raises(HTTPException, match="Candidate vehicle identities or graph pins changed"):
        require_accepted_pins({**pins, key: "0" * 64}, 100)
    with pytest.raises(HTTPException):
        require_accepted_pins(pins, 101)
    with pytest.raises(HTTPException):
        require_accepted_pins({k: v for k, v in pins.items() if k != key}, 99)
