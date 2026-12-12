"""GET /api/v1/parameters serves the loaded records as a display list.

Records are loaded with the Track 1 loader inside one transaction that the router
also reads through, and rolled back at the end, so the database is left as it was.
A value whose licence forbids redistribution is withheld on its own row; it never
blocks the rest of the list. Needs MOBIUS_TEST_DATABASE_URL.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine

from app.engine_adapter import ProductionAdapter
from app.execution import ExecutionService
from app.main import create_app
from app.provenance.loader import load_into
from app.routers import catalog
from tests.validation.test_track1_loader import make_records, param

pytestmark = pytest.mark.db


@pytest.fixture()
def connection() -> Iterator[Connection]:
    url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set MOBIUS_TEST_DATABASE_URL to run database tests")
    engine = create_engine(url)
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            yield conn
        finally:
            trans.rollback()
    engine.dispose()


def _serve(conn: Connection, monkeypatch: pytest.MonkeyPatch, label: str) -> list[dict[str, Any]]:
    @contextmanager
    def same_transaction(_execution: ExecutionService) -> Iterator[Connection]:
        yield conn

    monkeypatch.setattr(catalog, "database", same_transaction)
    token = "test-internal-token"
    service = ExecutionService(
        conn.engine,
        ProductionAdapter(),
        timeout_s=1,
        poll_s=0.05,
        allow_internal_educational_use=True,
        internal_access_token=token,
    )
    app = create_app(service)
    with TestClient(app, headers={"X-Mobius-Internal-Token": token}) as client:
        response = client.get("/api/v1/parameters", params={"dataset_version": label})
    assert response.status_code == 200, response.text
    return response.json()


def test_parameters_report_quality_and_withhold_restricted_values(
    connection: Connection, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    open_dir = make_records(tmp_path / "open", {"parameters/test_share.yaml": param()})
    restricted = make_records(
        tmp_path / "restricted",
        {
            "parameters/test_restricted.yaml": param(
                code="test_restricted",
                source={"citation_key": "test-src-restricted", "locator": "p3"},
            )
        },
        may_store=False,
    )
    # Licences and sources are shared across versions, so the restricted record gets its own
    # licence (values may not be redistributed) and its own source pointing at it.
    for name, old, new in (
        ("licences.yaml", "TEST-LIC", "TEST-LIC-NO-REDIST"),
        ("sources.yaml", "TEST-LIC", "TEST-LIC-NO-REDIST"),
        ("sources.yaml", "test-src", "test-src-restricted"),
        # one file belongs to one source: the restricted source gets its own document hash
        ("sources.yaml", "a" * 64, "c" * 64),
        ("licences.yaml", "may_redistribute_values: true", "may_redistribute_values: false"),
    ):
        path = restricted / name
        path.write_text(path.read_text().replace(old, new))
    label = f"test-parameters-{uuid4()}"
    cur = connection.connection.driver_connection.cursor()
    cur.execute("SET search_path = mobius, public")
    assert load_into(cur, open_dir, label).errors == []
    # Second load into its own version, then move its row next to the first.
    other = f"{label}-restricted"
    assert load_into(cur, restricted, other).errors == []
    cur.execute(
        """UPDATE parameter SET dataset_version_id =
               (SELECT id FROM dataset_version WHERE label = %s)
           WHERE dataset_version_id = (SELECT id FROM dataset_version WHERE label = %s)""",
        (label, other),
    )
    by_code = {p["code"]: p for p in _serve(connection, monkeypatch, label)}

    shown = by_code["test_share"]
    assert (shown["base"], shown["low"], shown["high"]) == (0.2, 0.1, 0.3)
    assert shown["status"] == "sourced" and shown["withheld"] is None
    assert shown["quality"] == {
        "source_type": "government",
        "verification": "verified",
        "origin": "india",
        "transformation": "none",
        "estimation_basis": "measured",
        "publication_status": "draft",
    }
    assert shown["source"]["locator"] == "p3"

    hidden = by_code["test_restricted"]
    assert (hidden["base"], hidden["low"], hidden["high"]) == (None, None, None)
    assert hidden["step"] == 0  # no range, so no step that could hint at one
    assert hidden["withheld"] and "licence" in hidden["withheld"]
    assert hidden["source"]["locator"] == ""
    assert hidden["status"] == "sourced"
    assert "0.2" not in str(hidden)
