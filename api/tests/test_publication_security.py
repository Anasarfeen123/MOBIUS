"""Transactional publication and runtime boundary regressions on disposable PostgreSQL."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.engine_adapter import ProductionNumpyAdapter
from app.execution import ExecutionService, internal_access_authorized
from app.main import create_app
from app.provenance.snapshot import snapshot_hash
from tests.production_fixture import seed_production

pytestmark = pytest.mark.db


def _url() -> str:
    return os.environ["MOBIUS_TEST_DATABASE_URL"].replace("+psycopg", "", 1)


def _draft(conn: psycopg.Connection, *, synthetic: bool = False) -> UUID:
    row = conn.execute(
        "INSERT INTO mobius.dataset_version (label, is_synthetic) VALUES (%s,%s) RETURNING id",
        (f"publication-test-{uuid4()}", synthetic),
    ).fetchone()
    assert row is not None
    return row[0]


def _parameter(conn: psycopg.Connection, version: UUID, source: UUID | None = None) -> UUID:
    row = conn.execute(
        """
        INSERT INTO mobius.parameter (dataset_version_id, code, description, unit_symbol,
            base_value, assumption_note, source_id, locator, verification)
        VALUES (%s, %s, 'Test fixture', 'fraction', 1, 'Test fixture', %s, 'fixture', 'verified')
        RETURNING id
        """,
        (version, f"fixture-{uuid4()}", source),
    ).fetchone()
    assert row is not None
    return row[0]


def _publish(conn: psycopg.Connection, version: UUID) -> None:
    conn.execute("UPDATE mobius.dataset_version SET status = 'published' WHERE id=%s", (version,))


def _source(conn: psycopg.Connection, *, redistributable: bool) -> UUID:
    licence = uuid4()
    source = uuid4()
    conn.execute(
        """
        INSERT INTO mobius.licence (id,code,original_licence,may_store_values,may_transform_values,
            may_redistribute_values,may_redistribute_documents,attribution,reviewed_on)
        VALUES (%s,%s,'Fixture licence',true,true,%s,false,'Fixture',current_date)
        """,
        (licence, str(licence), redistributable),
    )
    conn.execute(
        """
        INSERT INTO mobius.source (id,citation_key,title,source_type,licence_id)
        VALUES (%s,%s,'Metadata sentinel','team',%s)
        """,
        (source, str(source), licence),
    )
    return source


def test_publication_lifecycle_and_approval() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        version = _draft(conn)
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                "INSERT INTO mobius.dataset_version (label,status,published_at) "
                "VALUES ('direct-publish-fixture','published',now())"
            )
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                "UPDATE mobius.dataset_version SET status='retired',published_at=now() WHERE id=%s",
                (version,),
            )
        with pytest.raises(psycopg.DatabaseError, match="EMPTY_VERSION"), conn.transaction():
            _publish(conn, version)
        param = _parameter(conn, version)
        # A research login may see the draft, but a fixture UPDATE grant still cannot publish.
        conn.execute("CREATE ROLE test_publication_research NOLOGIN INHERIT")
        conn.execute("GRANT mobius_auditor, mobius_team_researcher TO test_publication_research")
        conn.execute("GRANT UPDATE ON mobius.dataset_version TO test_publication_research")
        conn.execute("SET LOCAL ROLE test_publication_research")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            _publish(conn, version)
        conn.execute("SET LOCAL ROLE mobius_curator")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute(
                "UPDATE mobius.dataset_version SET status='published',published_by='other' "
                "WHERE id=%s",
                (version,),
            )
        _publish(conn, version)
        assert conn.execute(
            "SELECT status,published_at IS NOT NULL,published_by "
            "FROM mobius.dataset_version WHERE id=%s",
            (version,),
        ).fetchone() == ("published", True, "mobius_curator")
        assert conn.execute(
            "SELECT publication_status FROM mobius.parameter WHERE id=%s", (param,)
        ).fetchone() == ("published",)
        with pytest.raises(psycopg.DatabaseError, match="PUBLISHED_IMMUTABLE"), conn.transaction():
            conn.execute("UPDATE mobius.parameter SET base_value=2 WHERE id=%s", (param,))
        conn.execute("UPDATE mobius.dataset_version SET status='retired' WHERE id=%s", (version,))
        with pytest.raises(psycopg.DatabaseError, match="PUBLISHED_IMMUTABLE"), conn.transaction():
            _publish(conn, version)


def test_restricted_and_synthetic_versions_and_wrong_owners_cannot_publish() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        held = _draft(conn)
        _parameter(conn, held, _source(conn, redistributable=False))
        with (
            pytest.raises(psycopg.DatabaseError, match="LICENCE_FORBIDS_REDISTRIBUTE"),
            conn.transaction(),
        ):
            _publish(conn, held)
        synthetic = _draft(conn, synthetic=True)
        _parameter(conn, synthetic)
        with pytest.raises(psycopg.DatabaseError, match="DRAFT_ONLY"), conn.transaction():
            _publish(conn, synthetic)
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute(
                "UPDATE mobius.dataset_version SET is_synthetic=false WHERE id=%s", (synthetic,)
            )
        eligible = _draft(conn)
        _parameter(conn, eligible)
        family = conn.execute(
            "INSERT INTO mobius.unit_family (dataset_version_id,code,reference_unit) "
            "VALUES (%s,'test','kg') RETURNING id",
            (held,),
        ).fetchone()
        assert family is not None
        with (
            pytest.raises(psycopg.errors.ForeignKeyViolation, match="unit_family_same_version"),
            conn.transaction(),
        ):
            conn.execute(
                "INSERT INTO mobius.unit (dataset_version_id,family_id,symbol,factor_to_reference) "
                "VALUES (%s,%s,'kg',1)",
                (eligible, family[0]),
            )
        _publish(conn, eligible)
        param = _parameter(conn, held)
        with pytest.raises(psycopg.DatabaseError, match="PUBLISHED_IMMUTABLE"), conn.transaction():
            conn.execute(
                "UPDATE mobius.parameter SET dataset_version_id=%s WHERE id=%s", (eligible, param)
            )
        with pytest.raises(psycopg.DatabaseError, match="assigned only"), conn.transaction():
            conn.execute(
                "UPDATE mobius.parameter SET publication_status='published' WHERE id=%s", (param,)
            )


def test_publication_rechecks_curation_committed_while_waiting() -> None:
    with psycopg.connect(_url()) as setup:
        version = _draft(setup)
        _parameter(setup, version)
        restricted = _source(setup, redistributable=False)

    with psycopg.connect(_url()) as editor, psycopg.connect(_url()) as publisher:
        _parameter(editor, version, restricted)
        publisher_pid = publisher.info.backend_pid

        def attempt() -> str | None:
            with pytest.raises(psycopg.DatabaseError, match="LICENCE_FORBIDS_REDISTRIBUTE") as exc:
                _publish(publisher, version)
            return exc.value.sqlstate

        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(attempt)
            try:
                deadline = monotonic() + 8
                while monotonic() < deadline:
                    waiting = editor.execute(
                        "SELECT %s = ANY(pg_blocking_pids(%s))",
                        (editor.info.backend_pid, publisher_pid),
                    ).fetchone()
                    if waiting == (True,):
                        break
                    sleep(0.01)
                else:
                    pytest.fail("publisher did not wait for curation")
            finally:
                editor.commit()
            assert result.result(timeout=10) == "MB002"
        publisher.rollback()
        assert publisher.execute(
            "SELECT status FROM mobius.dataset_version WHERE id=%s", (version,)
        ).fetchone() == ("draft",)


def test_runtime_reads_only_public_licensed_rows_and_no_audit_details() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        draft = _draft(conn)
        internal_source = _source(conn, redistributable=False)
        _parameter(conn, draft, internal_source)
        public = _draft(conn)
        public_source = _source(conn, redistributable=True)
        _parameter(conn, public, public_source)
        _publish(conn, public)
        conn.execute(
            "INSERT INTO mobius.audit_log (table_name,operation,outcome,detail) "
            "VALUES ('unknown','fixture','ok','{\"internal\":true}')"
        )
        conn.execute("SET LOCAL ROLE mobius_app")
        assert conn.execute(
            "SELECT count(*) FROM mobius.parameter WHERE dataset_version_id=%s", (draft,)
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM mobius.parameter WHERE dataset_version_id=%s", (public,)
        ).fetchone() == (1,)
        assert conn.execute(
            "SELECT count(*) FROM mobius.source WHERE id=%s", (internal_source,)
        ).fetchone() == (0,)
        for query in (
            "SELECT detail FROM mobius.audit_log",
            "SELECT error FROM mobius.calc_run",
            "SELECT storage_path FROM mobius.source_document",
            "SELECT note FROM mobius.source_document_link",
            "SELECT * FROM mobius_private.publication_preflight()",
            "UPDATE mobius.dataset_version SET status='published'",
            "SET session_replication_role=replica",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute(query)
        conn.execute("RESET ROLE; SET LOCAL ROLE mobius_curator")
        assert conn.execute(
            "SELECT count(*) FROM mobius.parameter WHERE dataset_version_id=%s", (draft,)
        ).fetchone() == (1,)
        conn.execute("RESET ROLE")
        conn.execute(
            "UPDATE mobius.licence SET may_redistribute_values=false "
            "WHERE id=(SELECT licence_id FROM mobius.source WHERE id=%s)",
            (public_source,),
        )
        conn.execute("SET LOCAL ROLE mobius_app")
        assert conn.execute(
            "SELECT count(*) FROM mobius.parameter WHERE dataset_version_id=%s", (public,)
        ).fetchone() == (0,)


def test_api_protects_internal_runs_even_after_publication(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    engine = create_engine(url)
    service = ExecutionService(
        engine,
        ProductionNumpyAdapter(),
        allow_internal_educational_use=True,
        internal_access_token="publication-test-token",
    )
    with engine.begin() as db:
        label = f"test-publication-security-api-{uuid4()}"
        variant = seed_production(db, label)["pinned"]
        version = db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label=:label"), {"label": label}
        ).scalar_one()
        snapshot = {"disclosure_scope": "internal_educational", "private": "private sentinel"}
        run_id = db.execute(
            text("""
                INSERT INTO mobius.calc_run
                    (dataset_version_id,variant_id,snapshot,snapshot_hash,engine,status,error)
                VALUES (:version,:variant,CAST(:snapshot AS jsonb),:hash,'numpy-fallback','failed',
                        '{"code":"TEST_ERROR","message":"private error sentinel"}')
                RETURNING id
            """),
            {
                "version": version,
                "variant": variant,
                "snapshot": json.dumps(snapshot),
                "hash": snapshot_hash(snapshot),
            },
        ).scalar_one()
    client = TestClient(create_app(service))
    try:
        root = f"/api/v1/runs/{run_id}"
        for suffix in ("", "/results", "/snapshot", "/graph"):
            response = client.get(root + suffix)
            assert response.status_code == 403
            assert "private sentinel" not in response.text
            assert "no-store" in response.headers["cache-control"]
        response = client.get(
            root + "/snapshot", headers={"Authorization": "Bearer publication-test-token"}
        )
        assert response.status_code == 200
        assert response.json()["snapshot"] == snapshot
        assert "no-store" in response.headers["cache-control"]
    finally:
        client.close()
        engine.dispose()


def test_cloud_allowlist_does_not_override_licence_or_draft_status() -> None:
    from pathlib import Path

    overlay = Path(__file__).resolve().parents[2] / "db/security/supabase_quarantine_rls.sql"
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        held = _draft(conn)
        _parameter(conn, held, _source(conn, redistributable=False))
        approved = _draft(conn)
        _parameter(conn, approved)
        conn.execute(overlay.read_text())
        with pytest.raises(psycopg.DatabaseError, match="QUARANTINED_VERSION"), conn.transaction():
            _publish(conn, approved)
        for version in (held, approved):
            conn.execute(
                "DELETE FROM mobius_private.quarantined_dataset WHERE dataset_version_id=%s",
                (version,),
            )
            conn.execute(
                """
                INSERT INTO mobius_private.public_runtime_dataset_allowlist
                    (dataset_version_id,label,tier_reason)
                SELECT id,label,'test fixture' FROM mobius.dataset_version WHERE id=%s
                """,
                (version,),
            )
        with (
            pytest.raises(psycopg.DatabaseError, match="LICENCE_FORBIDS_REDISTRIBUTE"),
            conn.transaction(),
        ):
            _publish(conn, held)
        _publish(conn, approved)
        conn.execute("SET LOCAL ROLE mobius_app")
        assert conn.execute(
            "SELECT id FROM mobius.dataset_version WHERE id=ANY(%s)", ([held, approved],)
        ).fetchall() == [(approved,)]
        conn.execute("RESET ROLE")
        conn.execute(
            """
            INSERT INTO mobius_private.quarantined_dataset (dataset_version_id,label,reason)
            SELECT id,label,'test fixture' FROM mobius.dataset_version WHERE id=%s
            """,
            (approved,),
        )
        assert conn.execute("SELECT mobius.public_dataset_allowed(%s)", (approved,)).fetchone() == (
            False,
        )


def test_two_publishers_share_one_lifecycle_transition() -> None:
    with psycopg.connect(_url()) as setup:
        version = _draft(setup)
        _parameter(setup, version)

    statement = """
        UPDATE mobius.dataset_version SET status='published'
        WHERE id=%s AND status='draft' RETURNING published_by, published_at
    """
    with psycopg.connect(_url()) as first, psycopg.connect(_url()) as second:
        receipt = first.execute(statement, (version,)).fetchone()
        assert receipt is not None

        def try_publish() -> tuple | None:
            return second.execute(statement, (version,)).fetchone()

        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(try_publish)
            first.commit()
            assert pending.result(timeout=10) is None
        assert (
            second.execute(
                "SELECT published_by, published_at FROM mobius.dataset_version WHERE id=%s",
                (version,),
            ).fetchone()
            == receipt
        )


def test_curator_cannot_stamp_via_own_nested_trigger() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        version = _draft(conn)
        param = _parameter(conn, version)
        conn.execute("SET LOCAL ROLE mobius_curator")
        conn.execute("CREATE TEMP TABLE publication_probe (id uuid)")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("""
                CREATE TRIGGER fake_publication BEFORE UPDATE ON publication_probe
                FOR EACH ROW EXECUTE FUNCTION mobius.trg_dataset_version_guard();
            """)
        conn.execute("""
            CREATE FUNCTION pg_temp.publication_probe() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                UPDATE mobius.parameter SET publication_status='published' WHERE id=NEW.id;
                RETURN NEW;
            END $$;
            CREATE TRIGGER publication_probe BEFORE INSERT ON publication_probe
                FOR EACH ROW EXECUTE FUNCTION pg_temp.publication_probe();
        """)
        with pytest.raises(psycopg.DatabaseError, match="assigned only"), conn.transaction():
            conn.execute("INSERT INTO publication_probe VALUES (%s)", (param,))


def test_production_requires_explicit_internal_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(_url())
    service = ExecutionService(
        engine, ProductionNumpyAdapter(), allow_internal_educational_use=True
    )
    request = Request({"type": "http", "client": ("127.0.0.1", 12345), "headers": []})
    try:
        monkeypatch.setenv("MOBIUS_ENV", "prod")
        assert not internal_access_authorized(request, service)
    finally:
        engine.dispose()
