"""Tests for migration 0023 provenance guards, loader checks, and roles."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.provenance.loader import LoadError, load_into

REPO_ROOT = Path(__file__).resolve().parents[2]
ROLE_SQL = REPO_ROOT / "db" / "security" / "least_privilege_roles.sql"


def _db_url() -> str | None:
    if os.getenv("MOBIUS_TEST_DATABASE") != "1":
        return None
    url = os.getenv("MOBIUS_TEST_DATABASE_URL", "")
    return url.replace("postgresql+psycopg://", "postgresql://") if url else None


def test_exchange_source_document_ownership_and_reported_pair_db_guards() -> None:
    """Verify migration 0023 blocks ownership mismatches, dangling pairs, and owner swaps."""
    url = _db_url()
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 and MOBIUS_TEST_DATABASE_URL to test DB guards")

    with psycopg.connect(url) as conn, conn.transaction(force_rollback=True):
        cur = conn.cursor()
        lic_id = cur.execute(
            "INSERT INTO mobius.licence (code, original_licence, may_store_values, "
            "may_transform_values, may_redistribute_values, may_redistribute_documents, "
            "attribution, reviewed_on) VALUES (%s, 'CC-BY-4.0', true, true, true, true, "
            "'test', '2026-12-09') RETURNING id",
            (f"lic-{uuid4().hex[:8]}",),
        ).fetchone()[0]
        sid_a = cur.execute(
            "INSERT INTO mobius.source (citation_key, title, source_type, licence_id) "
            "VALUES (%s, 'Source A', 'peer_reviewed', %s) RETURNING id",
            (f"src-a-{uuid4().hex[:8]}", lic_id),
        ).fetchone()[0]
        sid_b = cur.execute(
            "INSERT INTO mobius.source (citation_key, title, source_type, licence_id) "
            "VALUES (%s, 'Source B', 'peer_reviewed', %s) RETURNING id",
            (f"src-b-{uuid4().hex[:8]}", lic_id),
        ).fetchone()[0]
        doc_a = cur.execute(
            "INSERT INTO mobius.source_document (source_id, sha256, storage_path, media_type) "
            "VALUES (%s, %s, 'test/a.pdf', 'application/pdf') RETURNING id",
            (sid_a, uuid4().hex + uuid4().hex),
        ).fetchone()[0]
        vid = cur.execute(
            "INSERT INTO mobius.dataset_version (label, status) VALUES (%s, 'draft') RETURNING id",
            (f"guard-test-{uuid4().hex[:8]}",),
        ).fetchone()[0]
        uf = cur.execute("SELECT id FROM mobius.unit_family WHERE code = 'mass' LIMIT 1").fetchone()
        if uf is None:
            uf_id = cur.execute(
                "INSERT INTO mobius.unit_family (code) VALUES ('mass') RETURNING id"
            ).fetchone()[0]
        else:
            uf_id = uf[0]
        uid = cur.execute(
            "INSERT INTO mobius.unit (dataset_version_id, family_id, symbol, "
            "factor_to_reference) VALUES (%s, %s, 'kg', 1.0) "
            "ON CONFLICT DO NOTHING RETURNING id",
            (vid, uf_id),
        ).fetchone()[0]
        pid = uuid4()
        cur.execute(
            "INSERT INTO mobius.process (id, dataset_version_id, code, name, stage, boundary, "
            "gas_basis, gwp_set, geography, source_type, verification, origin, "
            "transformation, estimation_basis, publication_status) "
            "VALUES (%s, %s, 'proc-guard', 'Proc Guard', 'materials', 'cradle_to_gate', "
            "'co2e', 'IPCC-AR6-GWP100', 'IN', 'peer_reviewed', 'unverified', 'india', "
            "'none', 'measured', 'draft')",
            (pid, vid),
        )
        xid = uuid4()
        cur.execute(
            "INSERT INTO mobius.exchange (id, process_id, direction, flow_code, is_reference, "
            "is_elementary, amount, unit_id) VALUES (%s, %s, 'output', 'ghg_co2e_air', false, "
            "true, 1.0, %s)",
            (xid, pid, uid),
        )

        # 1. Reject INSERT where source_id B tries to attach source_document owned by A
        with (
            pytest.raises(psycopg.errors.CheckViolation, match="does not own source_document"),
            conn.transaction(),
        ):
            cur.execute(
                "INSERT INTO mobius.exchange_source (exchange_id, source_id, role, "
                "locator, source_document_id) VALUES (%s, %s, 'primary', 'p.1', %s)",
                (xid, sid_b, doc_a),
            )

        # 2. Reject INSERT with reported_value set and reported_unit NULL
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            cur.execute(
                "INSERT INTO mobius.exchange_source (exchange_id, source_id, role, "
                "locator, source_document_id, reported_value, reported_unit) "
                "VALUES (%s, %s, 'primary', 'p.1', %s, 1.5, NULL)",
                (xid, sid_a, doc_a),
            )

        # 3. Valid INSERT (matching owner and matching pair) succeeds
        cur.execute(
            "INSERT INTO mobius.exchange_source (exchange_id, source_id, role, "
            "locator, source_document_id, reported_value, reported_unit) "
            "VALUES (%s, %s, 'primary', 'p.1', %s, 1.5, 'kg')",
            (xid, sid_a, doc_a),
        )

        # 4. Reject reassigning source_document owner while referenced
        with (
            pytest.raises(psycopg.errors.CheckViolation, match="Cannot reassign source_document"),
            conn.transaction(),
        ):
            cur.execute(
                "UPDATE mobius.source_document SET source_id = %s WHERE id = %s",
                (sid_b, doc_a),
            )

        # 5. Reject clearing reported_unit on UPDATE while leaving reported_value set
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            cur.execute(
                "UPDATE mobius.exchange_source SET reported_unit = NULL "
                "WHERE exchange_id = %s AND source_id = %s",
                (xid, sid_a),
            )


def test_loader_rejects_shared_sha256_owned_by_other_source(tmp_path: Path) -> None:
    """Verify scientific YAML loader refuses borrowing a SHA-256 belonging to another source."""
    url = _db_url()
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 and MOBIUS_TEST_DATABASE_URL to test loader")

    shared_sha = uuid4().hex + uuid4().hex
    rec_dir = tmp_path / "records"
    (rec_dir / "energy").mkdir(parents=True)
    (rec_dir / "licences.yaml").write_text(
        "- code: open-ccby\n"
        "  original_licence: CC BY 4.0\n"
        "  attribution: Test\n"
        "  reviewed_on: '2026-12-09'\n"
        "  may_store_values: true\n"
        "  may_transform_values: true\n"
        "  may_redistribute_values: true\n"
        "  may_redistribute_documents: true\n",
        encoding="utf-8",
    )
    (rec_dir / "sources.yaml").write_text(
        f"- citation_key: s-one\n  title: One\n  source_type: team\n  licence: open-ccby\n"
        f"  sha256: {shared_sha}\n  file: one.pdf\n"
        f"- citation_key: s-two\n  title: Two\n  source_type: team\n  licence: open-ccby\n"
        f"  sha256: {shared_sha}\n  file: one.pdf\n",
        encoding="utf-8",
    )
    (rec_dir / "energy" / "e.yaml").write_text(
        "code: e-test\nkind: process\nstage: materials\nboundary: cradle_to_gate\n"
        "gas_basis: co2e\ngwp_set: IPCC-AR6-GWP100\nvalue: 1.0\nunit: kgCO2e/kg\n"
        "quality:\n  verification: unverified\n  source_type: team\n  origin: india\n"
        "  transformation: none\n  estimation_basis: measured\n"
        "source:\n  citation_key: s-two\n  locator: p.1\n",
        encoding="utf-8",
    )

    with psycopg.connect(url) as conn:
        try:
            with (
                conn.cursor() as cur,
                pytest.raises(
                    LoadError,
                    match=(
                        r"(already belongs to a different source"
                        r"|is already the document of source)"
                    ),
                ),
            ):
                load_into(cur, rec_dir, f"loader-col-{uuid4().hex[:8]}")
        finally:
            conn.rollback()


def test_least_privilege_roles_enforce_boundaries() -> None:
    """Validate SQL role matrix blocks private reads, licence edits, DDL, and result mutation."""
    url = _db_url()
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 and MOBIUS_TEST_DATABASE_URL to test roles")

    sql_text = ROLE_SQL.read_text(encoding="utf-8")
    with psycopg.connect(url) as conn, conn.transaction(force_rollback=True):
        cur = conn.cursor()
        cur.execute(sql_text)
        # Re-application must be idempotent without dropping hybrid_result_detail/link grants.
        cur.execute(sql_text)

        # Verify all 6 roles exist and are NOLOGIN
        roles = cur.execute(
            "SELECT rolname, rolcanlogin, rolsuper FROM pg_roles "
            "WHERE rolname IN ('mobius_migrator','mobius_curator','mobius_app',"
            "'mobius_auditor','mobius_private_reader','mobius_exporter') "
            "ORDER BY rolname"
        ).fetchall()
        assert len(roles) == 6
        assert all(not r[1] and not r[2] for r in roles)

        assert cur.execute(
            "SELECT has_table_privilege('mobius_app', 'mobius.hybrid_result_detail', 'INSERT')"
        ).fetchone()[0]
        assert not cur.execute(
            "SELECT has_table_privilege('mobius_app', 'mobius.hybrid_result_detail', 'UPDATE')"
        ).fetchone()[0]
        assert not cur.execute(
            "SELECT has_table_privilege('mobius_app', 'mobius.hybrid_result_detail', 'DELETE')"
        ).fetchone()[0]
        assert cur.execute(
            "SELECT has_table_privilege('mobius_curator', 'mobius.source_document_link', 'INSERT')"
        ).fetchone()[0]
        assert not cur.execute(
            "SELECT has_table_privilege('mobius_exporter', 'mobius.calc_run', 'INSERT')"
        ).fetchone()[0]

        # Test mobius_app restrictions inside savepoints
        cur.execute("SET LOCAL ROLE mobius_app")
        cur.execute("SELECT count(*) FROM mobius.dataset_version").fetchone()
        cur.execute("SELECT count(*) FROM mobius.hybrid_result_detail").fetchone()

        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            cur.execute("SELECT count(*) FROM mobius_private.evidence_observation")

        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            cur.execute("UPDATE mobius.licence SET may_redistribute_values = true")

        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            cur.execute("DELETE FROM mobius.result")

        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            cur.execute("DELETE FROM mobius.hybrid_result_detail")

        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            cur.execute("CREATE TABLE mobius.evil_test (id int)")

        # Test mobius_auditor & mobius_exporter cannot write calc_run/detail/source
        cur.execute("RESET ROLE; SET LOCAL ROLE mobius_exporter")
        cur.execute("SELECT count(*) FROM mobius.dataset_version").fetchone()
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            cur.execute("DELETE FROM mobius.calc_run")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            cur.execute("SELECT count(*) FROM mobius_private.evidence_observation")

        cur.execute("RESET ROLE; SET LOCAL ROLE mobius_auditor")
        assert not cur.execute(
            "SELECT has_table_privilege('mobius_auditor', 'mobius.hybrid_result_detail', 'INSERT')"
        ).fetchone()[0]

        cur.execute("RESET ROLE")


def test_integration_script_destination_and_fingerprint_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify integration script refuses wrong target, canonical DB, and hash drift."""
    url = _db_url()
    if not url:
        pytest.skip(
            "Set MOBIUS_TEST_DATABASE=1 and MOBIUS_TEST_DATABASE_URL to test integration guards"
        )

    import json

    from psycopg.rows import dict_row
    from scripts import integrate_scientific_update as integration

    eol_file = tmp_path / "eol.json"
    eol_file.write_text("{}", encoding="utf-8")
    manifest = {
        "dataset_label": "research-reference-253-20261207",
        "source_documents_to_register": [],
        "promotions": [],
        "eol_credit_path": str(eol_file),
    }
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")

    # 1. Refuses wrong --confirm-target
    with pytest.raises(RuntimeError, match="Destination identity mismatch"):
        integration.integrate_scientific_update(
            url,
            manifest_path=manifest_file,
            eol_credit_path=eol_file,
            confirm_target="wrong_database_name",
            apply=False,
        )

    with psycopg.connect(url) as conn:
        actual_db = conn.execute("SELECT current_database()").fetchone()[0]
        with conn.cursor(row_factory=dict_row) as dcur:
            schema_sha = integration.compute_schema_fingerprint(dcur)["schema_fingerprint_sha256"]
            record_sha = integration.compute_record_fingerprint(dcur)["record_fingerprint_sha256"]
    assert len(schema_sha) == 64 and len(record_sha) == 64

    # 2. Exercise the canonical-target guard on the disposable test database.
    with monkeypatch.context() as patch:
        patch.setattr(
            integration,
            "CANONICAL_PROTECTED_DBS",
            integration.CANONICAL_PROTECTED_DBS | {actual_db},
        )
        with pytest.raises(RuntimeError, match="Refusing protected canonical database"):
            integration.integrate_scientific_update(
                url,
                manifest_path=manifest_file,
                eol_credit_path=eol_file,
                confirm_target=actual_db,
                apply=False,
            )

    # 3. Refuses pre-flight fingerprint mismatch
    with pytest.raises(RuntimeError, match="Pre-flight record fingerprint mismatch"):
        integration.integrate_scientific_update(
            url,
            manifest_path=manifest_file,
            eol_credit_path=eol_file,
            confirm_target=actual_db,
            expected_schema_sha=schema_sha,
            expected_record_sha="0" * 64,
            apply=False,
        )
