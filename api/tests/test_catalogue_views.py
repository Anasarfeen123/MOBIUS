"""PostgreSQL read-model regressions against the real application roles."""

from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest

from tests.test_publication_security import _draft, _parameter, _publish, _source, _url

pytestmark = pytest.mark.db
DB = Path(__file__).resolve().parents[2] / "db"


def _vehicle(conn: psycopg.Connection, dataset: UUID) -> UUID:
    variant = uuid4()
    conn.execute(
        """
        INSERT INTO mobius.vehicle_variant (
            id, dataset_version_id, subcategory_code, powertrain_code,
            model, variant, kerb_weight_kg
        ) SELECT %s, %s, subcategory_code, powertrain_code, 'Fixture vehicle', 'Test', 10
          FROM mobius.category_powertrain ORDER BY subcategory_code, powertrain_code LIMIT 1
        """,
        (variant, dataset),
    )
    return variant


def test_inventory_and_composition_respect_rls_and_preserve_empty_vehicles() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        draft = _draft(conn)
        _parameter(conn, draft, _source(conn, redistributable=False))
        public = _draft(conn)
        _parameter(conn, public)
        conn.execute("UPDATE mobius.dataset_version SET parent_id=%s WHERE id=%s", (draft, public))
        _publish(conn, public)
        first, second = (_vehicle(conn, draft) for _ in range(2))
        process = conn.execute(
            """
            INSERT INTO mobius.process (
                id, dataset_version_id, code, name, boundary, gas_basis,
                geography, source_type, origin, estimation_basis
            ) VALUES (gen_random_uuid(), %s, 'fixture', 'Fixture', 'cradle_to_gate',
                      'co2', 'IN', 'team', 'india', 'measured')
            RETURNING id
            """,
            (draft,),
        ).fetchone()
        assert process
        conn.execute(
            """
            INSERT INTO mobius.vehicle_composition
                (variant_id,material_process_id,component,mass_kg,basis,origin)
            VALUES (%s,%s,'Fixture',9,'measured','india')
            """,
            (second, process[0]),
        )
        conn.execute("SET LOCAL ROLE mobius_curator")
        for variant, expected in ((first, (0, None, None)), (second, (1, 9, 0.1))):
            assert (
                conn.execute(
                    """
                SELECT composition_row_count,composition_kg,rel_error
                FROM mobius.v_composition_balance WHERE variant_id=%s
                """,
                    (variant,),
                ).fetchone()
                == expected
            )
        assert conn.execute(
            """
            SELECT variant_count, composition_row_count
            FROM mobius.v_dataset_inventory WHERE id=%s
            """,
            (draft,),
        ).fetchone() == (2, 1)

        conn.execute("SET LOCAL ROLE mobius_app")
        assert conn.execute(
            "SELECT id FROM mobius.v_public_dataset_catalogue WHERE id IN (%s,%s)",
            (public, draft),
        ).fetchall() == [(public,)]
        assert conn.execute(
            "SELECT parent_label FROM mobius.v_dataset_inventory WHERE id=%s", (public,)
        ).fetchone() == (None,)
        assert (
            conn.execute(
                "SELECT id FROM mobius.v_vehicle_catalogue WHERE id=%s", (second,)
            ).fetchone()
            is None
        )
        assert (
            conn.execute(
                "SELECT composition_kg FROM mobius.v_composition_balance WHERE variant_id=%s",
                (second,),
            ).fetchone()
            is None
        )


def test_quarantine_hides_published_catalogue_rows_from_runtime() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        public = _draft(conn)
        _parameter(conn, public)
        _publish(conn, public)
        conn.execute((DB / "security" / "supabase_quarantine_rls.sql").read_text())
        # The overlay initially adds unknown versions to the quarantine ledger.
        conn.execute(
            "DELETE FROM mobius_private.quarantined_dataset WHERE dataset_version_id=%s", (public,)
        )
        conn.execute(
            """
            INSERT INTO mobius_private.public_runtime_dataset_allowlist
                (dataset_version_id,label,tier_reason)
            SELECT id,label,'Fixture approval' FROM mobius.dataset_version WHERE id=%s
            """,
            (public,),
        )
        conn.execute("SET LOCAL ROLE mobius_app")
        assert conn.execute(
            "SELECT id FROM mobius.v_public_dataset_catalogue WHERE id=%s", (public,)
        ).fetchone() == (public,)
        conn.execute("RESET ROLE")
        conn.execute(
            """
            INSERT INTO mobius_private.quarantined_dataset (dataset_version_id,label,reason)
            SELECT id,label,'Fixture quarantine' FROM mobius.dataset_version WHERE id=%s
            """,
            (public,),
        )
        conn.execute("SET LOCAL ROLE mobius_app")
        assert (
            conn.execute(
                "SELECT id FROM mobius.v_public_dataset_catalogue WHERE id=%s", (public,)
            ).fetchone()
            is None
        )
        assert (
            conn.execute(
                "SELECT id FROM mobius.v_dataset_inventory WHERE id=%s", (public,)
            ).fetchone()
            is None
        )


def test_provenance_deduplicates_primary_and_enforces_both_document_licences() -> None:
    with psycopg.connect(_url()) as conn, conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL statement_timeout = '10s'")
        public = _draft(conn)
        owner, alias, withheld = (_source(conn, redistributable=True) for _ in range(3))
        conn.execute(
            """
            UPDATE mobius.licence SET may_redistribute_documents=true
            WHERE id IN (SELECT licence_id FROM mobius.source WHERE id IN (%s,%s))
            """,
            (owner, alias),
        )
        for source in (owner, alias, withheld):
            _parameter(conn, public, source)
        _publish(conn, public)
        doc, blocked_doc = uuid4(), uuid4()
        for document, source in ((doc, owner), (blocked_doc, withheld)):
            conn.execute(
                """
                INSERT INTO mobius.source_document (id,source_id,sha256,storage_path,media_type)
                VALUES (%s,%s,%s,'local-fixture','application/pdf')
                """,
                (document, source, document.hex * 2),
            )
        for source, document, kind in (
            (owner, doc, "primary_owned"),
            (alias, doc, "shared_identical_edition"),
            (withheld, doc, "shared_identical_edition"),
            (alias, blocked_doc, "shared_identical_edition"),
        ):
            conn.execute(
                """
                INSERT INTO mobius.source_document_link
                    (source_id,source_document_id,association_kind) VALUES (%s,%s,%s)
                """,
                (source, document, kind),
            )
        conn.execute("SET LOCAL ROLE mobius_curator")
        query = """
            SELECT source_id, sha256, kind FROM mobius.v_source_document_provenance
            WHERE source_id IN (%s,%s,%s)
        """
        expected_public = {
            (owner, doc.hex * 2, "primary"),
            (alias, doc.hex * 2, "shared_identical_edition"),
        }
        assert set(conn.execute(query, (owner, alias, withheld)).fetchall()) == expected_public | {
            (withheld, blocked_doc.hex * 2, "primary"),
            (withheld, doc.hex * 2, "shared_identical_edition"),
            (alias, blocked_doc.hex * 2, "shared_identical_edition"),
        }
        assert conn.execute(
            "SELECT may_store_values,may_redistribute_documents "
            "FROM mobius.v_licence_audit WHERE source_id=%s",
            (withheld,),
        ).fetchone() == (True, False)
        conn.execute("SET LOCAL ROLE mobius_app")
        runtime_query = query.replace("IN (%s,%s,%s)", "= %s")
        assert {
            row
            for source in (owner, alias, withheld)
            for row in conn.execute(runtime_query, (source,)).fetchall()
        } == expected_public
        conn.execute("SET LOCAL ROLE mobius_private_reader")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute(query, (owner, alias, withheld))
