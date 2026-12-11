"""Disposable PostgreSQL proof that reviewed provenance rows transfer selectively."""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from scripts.consolidation.selective_sync import digest, fingerprint, scoped_parity, transfer

ADMIN = "postgresql://mobius:mobius@127.0.0.1:55441/postgres"


def test_approved_graph_transfers_and_unapproved_row_stays_local() -> None:
    names = [f"mobius_selective_{uuid4().hex[:12]}" for _ in range(2)]
    try:
        with psycopg.connect(ADMIN, autocommit=True) as admin:
            for name in names:
                admin.execute(f"CREATE DATABASE {name}")
        conns = [
            psycopg.connect(ADMIN.replace("/postgres", f"/{name}"), row_factory=dict_row)
            for name in names
        ]
        try:
            for conn in conns:
                conn.execute("CREATE SCHEMA mobius")
                conn.execute(
                    "CREATE TABLE mobius.licence (id uuid PRIMARY KEY, "
                    "may_redistribute_values boolean NOT NULL, code text NOT NULL)"
                )
                conn.execute(
                    "CREATE TABLE mobius.source (id uuid PRIMARY KEY, "
                    "licence_id uuid NOT NULL REFERENCES mobius.licence(id), "
                    "citation_key text NOT NULL)"
                )
                conn.commit()
            source, target = conns
            licence_id, source_id, held_id = [uuid4() for _ in range(3)]
            source.execute(
                "INSERT INTO mobius.licence VALUES (%s, true, 'SHAREABLE')", (licence_id,)
            )
            source.execute(
                "INSERT INTO mobius.source VALUES (%s, %s, 'approved')", (source_id, licence_id)
            )
            source.execute(
                "INSERT INTO mobius.source VALUES (%s, %s, 'held')", (held_id, licence_id)
            )
            source.commit()
            rows = [
                {
                    "table": table,
                    "id": str(key),
                    "sha256": digest(
                        source.execute(f"SELECT * FROM {table} WHERE id=%s", (key,)).fetchone()
                    ),
                    "scope": "cloud_team",
                    "basis": "synthetic fixture",
                }
                for table, key in (("mobius.licence", licence_id), ("mobius.source", source_id))
            ]
            manifest = {
                "destination": "isolated-fixture",
                "reviewer": "fixture",
                "approved_at": "2026-12-11T00:00:00Z",
                "basis": "synthetic",
                "source_fingerprint": fingerprint(source),
                "target_fingerprint": fingerprint(target),
                "rows": rows,
            }
            plan = transfer(source, target, manifest, destination="isolated-fixture")
            assert plan["selected"] == 2 and plan["inserted"] == 0
            with pytest.raises(ValueError, match="Wrong destination"):
                transfer(source, target, manifest, destination="other")
            result = transfer(
                source,
                target,
                manifest,
                destination="isolated-fixture",
                execute=True,
                authorized_digest=plan["plan_sha256"],
            )
            assert result["inserted"] == 2
            assert target.execute("SELECT count(*) AS n FROM mobius.source").fetchone()["n"] == 1
            assert scoped_parity(source, target, manifest) == {
                "compared": 2,
                "mismatches": [],
                "equal": True,
            }
            target.commit()
        finally:
            for conn in conns:
                conn.close()
    finally:
        with psycopg.connect(ADMIN, autocommit=True) as admin:
            for name in names:
                admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
