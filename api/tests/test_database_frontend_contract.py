"""Real PostgreSQL and HTTP checks for architecture integration."""

import os
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.engine_adapter import ProductionNumpyAdapter
from app.execution import ExecutionService
from app.main import create_app
from tests.test_catalogue_views import _vehicle
from tests.test_publication_security import _draft, _parameter, _publish, _source, _url

pytestmark = pytest.mark.db


def test_composition_withholding_lineage_and_correction_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    monkeypatch.setenv("MOBIUS_ENV", "prod")
    engine = create_engine(url)
    with psycopg.connect(_url()) as conn:
        parent, child = _draft(conn), _draft(conn)
        conn.execute("UPDATE mobius.dataset_version SET parent_id=%s WHERE id=%s", (parent, child))
        public = _draft(conn)
        conn.execute("UPDATE mobius.dataset_version SET parent_id=%s WHERE id=%s", (child, public))
        _parameter(conn, public)
        _publish(conn, public)
        visible = _source(conn, redistributable=True)
        restricted = _source(conn, redistributable=False)
        variant = _vehicle(conn, child)
        empty = _vehicle(conn, child)
        conn.execute(
            "UPDATE mobius.vehicle_variant SET source_id=%s WHERE id=%s", (visible, variant)
        )
        for code, source in (("fixture_visible", visible), ("fixture_restricted", restricted)):
            conn.execute(
                """INSERT INTO mobius.vehicle_specification
                    (variant_id, code, value, unit_symbol, source_id, locator, quality)
                    VALUES (%s, %s, 17.5, 'kg', %s, %s, '{"verification":"unverified"}')""",
                (variant, code, source, code),
            )
        process = uuid4()
        conn.execute(
            """
            INSERT INTO mobius.process (
                id, dataset_version_id, code, name, boundary, gas_basis,
                geography, source_type, origin, estimation_basis
            ) VALUES (%s, %s, 'test-material', 'Test material', 'cradle_to_gate',
                      'co2', 'IN', 'team', 'india', 'measured')
            """,
            (process, child),
        )
        conn.execute(
            """
            INSERT INTO mobius.vehicle_product_system (
                variant_id, engine, engine_version, model_ref, boundary, characterisation
            ) VALUES
                (%s, 'numpy-fallback', 'fixture-version', 'test-material', 'fixture', 'fixture')
            """,
            (variant,),
        )
        root_cutoff = uuid4()
        conn.execute(
            """
            WITH family AS (
                INSERT INTO mobius.unit_family (dataset_version_id, code, reference_unit)
                VALUES (%s, 'mass', 'kg') RETURNING id
            ), unit AS (
                INSERT INTO mobius.unit (dataset_version_id, family_id, symbol, factor_to_reference)
                SELECT %s, id, 'kg', 1 FROM family RETURNING id
            )
            INSERT INTO mobius.exchange (
                id, process_id, direction, flow_code, amount, unit_id, is_cutoff, cutoff_reason
            )
            SELECT %s, %s, 'input', 'unresolved-vehicle-material-mass-cutoff',
                   1, id, true, 'fixture'
            FROM unit
            """,
            (child, child, root_cutoff, process),
        )
        conn.execute(
            """
            INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator)
            VALUES (%s, %s, 'primary', 'fixture')
            """,
            (root_cutoff, visible),
        )
        for source, value, locator in (
            (visible, 2, "fixture"),
            (restricted, 7, "private sentinel"),
        ):
            conn.execute(
                """
                INSERT INTO mobius.vehicle_composition (
                    variant_id, material_process_id, component, mass_kg, basis, origin,
                    source_id, locator
                ) VALUES (%s, %s, 'Fixture component', %s, 'measured', 'india', %s, %s)
                """,
                (variant, process, value, source, locator),
            )
        for version, default in ((parent, 1), (child, 2)):
            conn.execute(
                """
                INSERT INTO mobius.parameter (dataset_version_id, code, description,
                    unit_symbol, base_value, assumption_note)
                VALUES (%s, 'fixture-param', 'Fixture', 'fraction', %s, 'Fixture')
                """,
                (version, default),
            )
        code = f"fixture-{uuid4()}"
        conn.execute(
            """
            INSERT INTO mobius.correction (
                code, found_on, old_dataset_version_id, new_dataset_version_id,
                item, problem, evidence, resolution
            ) VALUES (%s, current_date, %s, %s, 'fixture', 'private sentinel',
                      'private sentinel', 'private sentinel')
            """,
            (code, parent, child),
        )
        labels = dict(
            conn.execute(
                "SELECT id,label FROM mobius.dataset_version WHERE id IN (%s,%s,%s)",
                (parent, child, public),
            ).fetchall()
        )

    service = ExecutionService(
        engine,
        ProductionNumpyAdapter(),
        allow_internal_educational_use=True,
        internal_access_token="fixture-token",
    )
    auth = {"Authorization": "Bearer fixture-token"}
    prefix = "/api/v1"
    path = f"{prefix}/variants/{variant}/composition"
    differences = f"{prefix}/dataset-versions/{child}/differences"
    try:
        with TestClient(create_app(service)) as client:
            assert client.get(path).status_code == 404
            assert client.get(differences).status_code == 404
            assert client.get(f"{prefix}/corrections").status_code == 403
            public_versions = client.get(f"{prefix}/dataset-versions").json()
            visible_versions = {row["label"]: row for row in public_versions}
            assert visible_versions[labels[public]]["parent_label"] is None
            assert visible_versions[labels[public]]["public_disclosure_allowed"] is True
            assert labels[child] not in visible_versions
            research_versions = client.get(f"{prefix}/dataset-versions", headers=auth).json()
            research_by_label = {row["label"]: row for row in research_versions}
            assert research_by_label[labels[child]]["parent_label"] == labels[parent]
            assert research_by_label[labels[child]]["public_disclosure_allowed"] is False

            coverage_path = f"{prefix}/variants/{variant}/coverage"
            report = client.get(
                coverage_path, headers=auth, params={"dataset_version": labels[child]}
            )
            assert report.status_code == 200, report.text
            coverage = report.json()
            assert coverage["dataset_version"] == labels[child]
            assert coverage["product_system"]["engine"] == "numpy-fallback"
            assert coverage["product_system"]["engine_version"] == "fixture-version"
            hidden, shared = coverage["specifications"]
            assert hidden["withheld"] and hidden["value"] is None
            assert hidden["source_id"] is None and hidden["locator"] is None
            assert not shared["withheld"] and shared["value"] == 17.5
            different = client.get(
                coverage_path, headers=auth, params={"dataset_version": labels[parent]}
            )
            assert different.status_code == 409

            first = client.get(path, headers=auth, params={"limit": 1})
            assert first.status_code == 200, first.text
            assert "no-store" in first.headers["cache-control"]
            page = first.json()
            assert page["total"] == 2
            assert page["composition_kg"] is None
            assert page["relative_error"] is None
            assert page["within_tolerance"] is None
            assert page["unresolved_material_cutoff"] is True
            assert page["unresolved_material_kg"] == 1
            second = client.get(path, headers=auth, params={"cursor": page["next_cursor"]})
            assert second.status_code == 200, second.text
            assert second.json()["next_cursor"] is None
            rows = sorted(page["items"] + second.json()["items"], key=lambda row: row["withheld"])
            assert rows[0]["mass_kg"] == 2 and rows[0]["locator"] == "fixture"
            assert rows[1]["withheld"] and rows[1]["mass_kg"] is None
            assert rows[1]["source_id"] is None and rows[1]["locator"] is None
            assert "private sentinel" not in first.text + second.text
            empty_page = client.get(f"{prefix}/variants/{empty}/composition", headers=auth).json()
            assert empty_page["total"] == 0 and empty_page["composition_kg"] is None

            assert empty_page["unresolved_material_cutoff"] is None
            with psycopg.connect(_url()) as conn:
                conn.execute(
                    """
                    UPDATE mobius.licence SET may_transform_values=false
                    WHERE id=(SELECT licence_id FROM mobius.source WHERE id=%s)
                    """,
                    (visible,),
                )
            without_transform = client.get(path, headers=auth)
            assert without_transform.status_code == 200
            assert without_transform.json()["unresolved_material_kg"] is None
            assert any(row["mass_kg"] == 2 for row in without_transform.json()["items"])

            with psycopg.connect(_url()) as conn:
                conn.execute(
                    """
                    UPDATE mobius.licence SET may_transform_values=true
                    WHERE id=(SELECT licence_id FROM mobius.source WHERE id=%s)
                    """,
                    (visible,),
                )
                conn.execute(
                    """
                    INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator)
                    VALUES (%s, %s, 'supporting', 'private sentinel')
                    """,
                    (root_cutoff, restricted),
                )
            cutoff = client.get(path, headers=auth)
            assert cutoff.json()["unresolved_material_cutoff"] is True
            assert cutoff.json()["unresolved_material_kg"] is None

            diff = client.get(differences, headers=auth)
            assert diff.status_code == 200, diff.text
            assert diff.json() == {
                "dataset_version": labels[child],
                "base_dataset_version": labels[parent],
                "processes": {"added": 1, "removed": 0, "changed": 0, "unchanged": 0},
                "parameters": {"added": 0, "removed": 0, "changed": 1, "unchanged": 0},
            }
            corrections = client.get(
                f"{prefix}/corrections", headers=auth, params={"dataset_version": labels[child]}
            )
            assert corrections.status_code == 200, corrections.text
            assert len(corrections.json()["items"]) == 1
            correction = corrections.json()["items"][0]
            assert correction["code"] == code and correction["has_resolution"]
            assert correction["old_dataset_version"] == labels[parent]
            assert "private sentinel" not in corrections.text
    finally:
        engine.dispose()


def test_run_identity_is_immutable_while_queue_state_can_advance() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        version = _draft(conn)
        variant = _vehicle(conn, version)
        row = conn.execute(
            """
            INSERT INTO mobius.calc_run (
                dataset_version_id, variant_id, snapshot, snapshot_hash, engine
            )
            VALUES (%s, %s, '{}', %s, 'numpy-fallback') RETURNING id
            """,
            (version, variant, "a" * 64),
        ).fetchone()
        assert row is not None
        for assignment in ("id=gen_random_uuid()", "created_at=now() + interval '1 day'"):
            with pytest.raises(psycopg.DatabaseError) as failure, conn.transaction():
                conn.execute(f"UPDATE mobius.calc_run SET {assignment} WHERE id=%s", (row[0],))
            assert failure.value.sqlstate == "MB001"
        conn.execute("UPDATE mobius.calc_run SET status='running' WHERE id=%s", (row[0],))
        assert conn.execute(
            """
            SELECT
                has_column_privilege('mobius_app', 'mobius.calc_run', 'status', 'UPDATE'),
                has_column_privilege('mobius_app', 'mobius.calc_run', 'id', 'UPDATE'),
                has_column_privilege('mobius_app', 'mobius.calc_run', 'snapshot', 'UPDATE')
            """
        ).fetchone() == (True, False, False)


def test_corrupt_snapshot_is_refused_without_exposing_its_content() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    try:
        with psycopg.connect(_url()) as conn:
            version = _draft(conn)
            variant = _vehicle(conn, version)
            conn.execute(
                "UPDATE mobius.vehicle_variant SET source_id=%s WHERE id=%s",
                (_source(conn, redistributable=True), variant),
            )
            stored = conn.execute(
                """
                INSERT INTO mobius.calc_run (
                    dataset_version_id, variant_id, snapshot, snapshot_hash, engine, status
                )
                VALUES (%s, %s, '{"disclosure_scope":"internal_educational","private":"sentinel"}',
                        %s, 'numpy-fallback', 'failed') RETURNING id
                """,
                (version, variant, "a" * 64),
            ).fetchone()
            assert stored
        service = ExecutionService(
            engine,
            ProductionNumpyAdapter(),
            allow_internal_educational_use=True,
            internal_access_token="fixture-token",
        )
        with TestClient(create_app(service)) as client:
            response = client.get(
                f"/api/v1/runs/{stored[0]}/snapshot",
                headers={"Authorization": "Bearer fixture-token"},
            )
            assert response.status_code == 409
            assert response.json()["error"]["code"] == "SNAPSHOT_CORRUPT"
            assert "sentinel" not in response.text
    finally:
        engine.dispose()
