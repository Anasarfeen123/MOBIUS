"""Validate a privately reviewed 0030 alternative on a disposable PostgreSQL restore.

This runner does not install subsequent migrations or update migration history.
Its default dry run executes the proposal under locks and rolls it back.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ROOT / "db/migrations/0030_enforce_scientific_integrity.sql"
BASE_TABLES = (
    ("mobius", "vehicle_composition"),
    ("mobius", "parameter"),
    ("mobius", "calc_run"),
    ("mobius", "result"),
    ("mobius", "result_stage"),
    ("mobius", "hybrid_result_detail"),
    ("mobius", "dataset_version"),
    ("mobius_private", "evidence_observation"),
    ("mobius_private", "evidence_qualification_ledger"),
)


def read_pinned(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Fingerprint mismatch for {path.name}")
    return data


def fingerprints(db: psycopg.Connection) -> dict[str, dict]:
    result = {}
    for schema, table in BASE_TABLES:
        row = sql.SQL("to_jsonb(r)")
        if table == "parameter":
            row += sql.SQL(" - 'synthetic_range_exception'")
        key = (
            sql.SQL("jsonb_build_array(result_id, stage)::text")
            if table == "result_stage"
            else sql.SQL("id::text")
        )
        query = sql.SQL("""
            SELECT count(*),
                   encode(sha256(convert_to(coalesce(string_agg({key}, '' ORDER BY {key}), ''), 'UTF8')), 'hex'),
                   encode(sha256(convert_to(coalesce(string_agg(
                       encode(sha256(convert_to(({row})::text, 'UTF8')), 'hex'), '' ORDER BY {key}
                   ), ''), 'UTF8')), 'hex')
            FROM {table} AS r
        """).format(key=key, row=row, table=sql.Identifier(schema, table))
        count, ids, content = db.execute(query).fetchone()
        result[f"{schema}.{table}"] = {
            "count": count,
            "id_sha256": ids,
            "content_sha256": content,
        }
    return result


def archived_edges(
    db: psycopg.Connection, *, installed: bool
) -> set[tuple[UUID, UUID, UUID]]:
    source = (
        "mobius_private.archived_composition_relationship"
        if installed
        else "mobius.vehicle_composition"
    )
    if installed:
        return set(
            db.execute(
                "SELECT composition_id, variant_id, material_process_id FROM "
                "mobius_private.archived_composition_relationship"
            )
        )
    return set(
        db.execute(
            sql.SQL("""
            SELECT c.id, c.variant_id, c.material_process_id
            FROM {} c
            JOIN mobius.vehicle_variant v ON v.id = c.variant_id
            JOIN mobius.process p ON p.id = c.material_process_id
            WHERE v.dataset_version_id <> p.dataset_version_id
        """).format(sql.Identifier(*source.split(".")))
        )
    )


def exception_markers(db: psycopg.Connection) -> dict[UUID, str]:
    return dict(
        db.execute("""
        SELECT id, synthetic_range_exception
        FROM mobius.parameter
        WHERE synthetic_range_exception IS NOT NULL
    """)
    )


def negative_control(db: psycopg.Connection) -> UUID:
    rows = db.execute("""
        SELECT p.id
        FROM mobius.parameter p JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
        WHERE d.is_synthetic AND d.status = 'draft'
          AND mobius.is_archived_eta_chg_fixture(
              p.id, p.dataset_version_id, p.code, p.unit_symbol, p.base_value,
              p.low_value, p.high_value, p.synthetic_range_exception
          )
    """).fetchall()
    if len(rows) != 1:
        raise ValueError(
            "Expected exactly one preserved synthetic charging-efficiency control"
        )
    return rows[0][0]


def check_archive(
    db: psycopg.Connection, expected: set[tuple[UUID, UUID, UUID]]
) -> None:
    if archived_edges(db, installed=True) != expected:
        raise ValueError(
            "Installed archive identities differ from the reviewed manifest"
        )
    if db.execute(
        "SELECT count(*) FROM mobius_private.scientific_integrity_preflight()"
    ).fetchone()[0]:
        raise ValueError("Scientific preflight still has unexpected violations")
    flags = db.execute("""
        SELECT count(*), bool_and(NOT mobius.public_dataset_allowed(v.dataset_version_id))
        FROM mobius_private.archived_composition_relationship a
        JOIN mobius.vehicle_variant v ON v.id = a.variant_id
    """).fetchone()
    if flags != (len(expected), True):
        raise ValueError("Unexpected archive exposure")
    guards = db.execute("""
        SELECT count(*) FROM pg_trigger
        WHERE (tgenabled = 'O' AND (tgrelid, tgname) IN
              (('mobius.vehicle_composition'::regclass, 'archived_vehicle_composition_immutable'),
               ('mobius.vehicle_composition'::regclass, 'composition_same_version')))
           OR (tgenabled = 'O' AND tgrelid = 'mobius.calc_run'::regclass
              AND tgname = 'archived_composition_no_new_runs'
              AND (tgtype & 20) = 20)
           OR (tgenabled = 'A' AND tgrelid =
                 'mobius_private.archived_composition_relationship'::regclass
              AND tgname = 'archived_composition_registry_sealed')
    """).fetchone()[0]
    if guards != 4:
        raise ValueError("An archive or same-version guard is missing")


def run(args: argparse.Namespace) -> dict:
    manifest = json.loads(read_pinned(args.manifest, args.manifest_sha256))
    rows = manifest["archived_associations"]
    expected = {
        tuple(
            UUID(item[k])
            for k in ("composition_id", "variant_id", "material_process_id")
        )
        for item in rows
    }
    if not expected or len(expected) != len(rows):
        raise ValueError(
            "The manifest must positively identify unique archived associations"
        )
    proposal = read_pinned(args.proposal, args.proposal_sha256).decode()
    body = re.fullmatch(r"\s*BEGIN;\s*(.+)\s*COMMIT;\s*", proposal, flags=re.DOTALL)
    if body is None:
        raise ValueError("Expected one transaction in the reviewed proposal")
    if args.port == 55441:
        raise ValueError("Refusing operational local PostgreSQL port 55441")
    if not re.fullmatch(r"mobius_rehearsal_[a-z0-9_]+", args.database):
        raise ValueError("Expected a dedicated mobius_rehearsal_* database")

    with psycopg.connect(
        host="127.0.0.1",
        port=args.port,
        dbname=args.database,
        user=args.user,
        connect_timeout=5,
    ) as db:
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        db.execute("SET LOCAL lock_timeout = '10s'")
        db.execute("SET LOCAL statement_timeout = '120s'")
        db.execute("""
            LOCK TABLE mobius.vehicle_composition, mobius.parameter, mobius.calc_run,
                       mobius.result, mobius.result_stage, mobius.hybrid_result_detail,
                       mobius.dataset_version, mobius_private.evidence_observation,
                       mobius_private.evidence_qualification_ledger IN SHARE ROW EXCLUSIVE MODE
        """)
        before = fingerprints(db)
        markers_before = exception_markers(db)
        preflight = dict(
            db.execute(
                "SELECT rule, count(*) FROM mobius_private.scientific_integrity_preflight() GROUP BY rule"
            )
        )
        installed = db.execute(
            "SELECT to_regclass('mobius_private.archived_composition_relationship') IS NOT NULL"
        ).fetchone()[0]
        if not installed:
            if archived_edges(db, installed=False) != expected:
                raise ValueError(
                    "Cross-version edges differ from the reviewed manifest"
                )
            if preflight != {
                "CROSS_VERSION_COMPOSITION": len(expected),
                "PARAMETER_DOMAIN": 1,
                "PARAMETER_DEFAULT_OUTSIDE_RANGE": 1,
            }:
                raise ValueError("Unexpected scientific preflight violations")
            offending_parameters = {
                UUID(row[0])
                for row in db.execute(
                    "SELECT row_id FROM mobius_private.scientific_integrity_preflight() "
                    "WHERE rule IN ('PARAMETER_DOMAIN', 'PARAMETER_DEFAULT_OUTSIDE_RANGE')"
                )
            }
            if len(offending_parameters) != 1:
                raise ValueError(
                    "Domain and range violations must identify the same control"
                )
            db.execute(body[1])
        check_archive(db, expected)
        preserved_control = negative_control(db)
        markers_after = exception_markers(db)
        if not installed:
            if offending_parameters != {preserved_control} or (
                {
                    key: marker
                    for key, marker in markers_after.items()
                    if key != preserved_control
                }
                != markers_before
            ):
                raise ValueError(
                    "Reconciliation changed an unreviewed synthetic marker"
                )
        elif markers_after != markers_before:
            raise ValueError("Repeating reconciliation changed a synthetic marker")
        if fingerprints(db) != before:
            raise ValueError("A protected table lost or changed stored content")
        if not args.apply:
            db.rollback()
        return {
            "database": args.database,
            "applied": args.apply,
            "already_reconciled": installed,
            "archived_associations": len(expected),
            "synthetic_negative_controls_preserved": 1,
            "canonical_0030_sha256": hashlib.sha256(CANONICAL.read_bytes()).hexdigest(),
            "proposed_alternative_sha256": args.proposal_sha256,
            "preflight_before": preflight,
            "preflight_after": {},
            "protected_tables_before_and_after": before,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--user", default=os.getenv("PGUSER", "mobius"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--proposal", type=Path, required=True)
    parser.add_argument("--proposal-sha256", required=True)
    parser.add_argument(
        "--apply", action="store_true", help="Commit to the disposable restore"
    )
    print(json.dumps(run(parser.parse_args()), indent=2))


if __name__ == "__main__":
    main()
