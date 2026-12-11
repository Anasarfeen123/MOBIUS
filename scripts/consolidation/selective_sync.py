"""Explicit, hash-bound transfer of a small reviewed provenance closure.

No private table or dataset graph is eligible through this route. Extend the
allowlist only with a reviewed dependency specification and fixture tests.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from psycopg import Connection, sql

TABLES = ("mobius.licence", "mobius.source")
DEPENDENCIES = {"mobius.source": (("licence_id", "mobius.licence"),)}


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _row(conn: Connection, table: str, key: str) -> dict[str, Any] | None:
    if table not in TABLES:
        raise ValueError("Table is not approved for selective transfer")
    return conn.execute(f"SELECT * FROM {table} WHERE id = %s", (key,)).fetchone()


def fingerprint(conn: Connection) -> str:
    """Fingerprint all eligible destination rows, including existing dependencies."""
    return digest(
        {
            table: [
                digest(row)
                for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")
            ]
            for table in TABLES
        }
    )


def scoped_parity(
    source: Connection, target: Connection, manifest: dict[str, Any]
) -> dict[str, Any]:
    """Compare exact reviewed keys and typed content, excluding held local rows."""
    mismatches = []
    for item in manifest.get("rows", []):
        table, key = item["table"], str(item["id"])
        local = _row(source, table, key)
        remote = _row(target, table, key)
        if local is None or remote is None or digest(local) != digest(remote):
            mismatches.append({"table": table, "id": key})
    return {
        "compared": len(manifest.get("rows", [])),
        "mismatches": mismatches,
        "equal": not mismatches,
    }


def transfer(
    source: Connection,
    target: Connection,
    manifest: dict[str, Any],
    *,
    destination: str,
    execute: bool = False,
    authorized_digest: str | None = None,
) -> dict[str, Any]:
    """Validate exact approved rows and closure, then insert atomically.

    Manifest approvals must be supplied by a reviewer, never generated here.
    Existing target dependencies must be byte-equivalent in typed canonical form.
    """
    if manifest.get("destination") != destination:
        raise ValueError("Wrong destination")
    approvals = manifest.get("rows", [])
    if not isinstance(approvals, list):
        raise TypeError("Invalid approvals")
    plan_hash = digest(manifest)
    if execute and authorized_digest != plan_hash:
        raise ValueError("Plan digest was not authorized")
    if not approvals:
        return {"selected": 0, "inserted": 0, "plan_sha256": plan_hash}
    if (
        not manifest.get("reviewer")
        or not manifest.get("approved_at")
        or not manifest.get("basis")
    ):
        raise ValueError("Missing reviewer, time or rights basis")
    if manifest.get("source_fingerprint") != fingerprint(source):
        raise ValueError("Stale source fingerprint")
    if manifest.get("target_fingerprint") != fingerprint(target):
        raise ValueError("Stale target fingerprint")
    selected: dict[tuple[str, str], dict[str, Any]] = {}
    for approval in approvals:
        table, key = approval["table"], str(approval["id"])
        if table not in TABLES or (table, key) in selected:
            raise ValueError("Unapproved table or duplicate key")
        row = _row(source, table, key)
        if row is None or digest(row) != approval.get("sha256"):
            raise ValueError("Missing or changed approved row")
        if approval.get("scope") != "cloud_team" or not approval.get("basis"):
            raise ValueError("Missing cloud rights approval")
        if table == "mobius.licence" and not row["may_redistribute_values"]:
            raise ValueError("Licence forbids cloud redistribution")
        selected[(table, key)] = row
    for (table, _), row in selected.items():
        for column, dep_table in DEPENDENCIES.get(table, ()):
            dep_key = str(row[column])
            dep = _row(source, dep_table, dep_key)
            if dep is None:
                raise ValueError("Missing source dependency")
            remote_dep = _row(target, dep_table, dep_key)
            if (dep_table, dep_key) not in selected and (
                remote_dep is None or digest(remote_dep) != digest(dep)
            ):
                raise ValueError("Unapproved or divergent dependency")
            if not dep["may_redistribute_values"]:
                raise ValueError("Dependency forbids cloud redistribution")
    for (table, key), row in selected.items():
        existing = _row(target, table, key)
        if existing is not None and digest(existing) != digest(row):
            raise ValueError("Conflicting destination row")
    inserted = 0
    if execute:
        with target.transaction():
            if manifest["target_fingerprint"] != fingerprint(target):
                raise ValueError("Target changed during transfer")
            for table in TABLES:
                for (selected_table, key), row in selected.items():
                    if selected_table != table or _row(target, table, key) is not None:
                        continue
                    columns = tuple(row)
                    query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                        sql.Identifier(*table.split(".")),
                        sql.SQL(", ").join(map(sql.Identifier, columns)),
                        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
                    )
                    target.execute(query, tuple(row.values()))
                    inserted += 1
            # Compare actual target rows (including trigger effects) with the approved hashes.
            for (table, key), row in selected.items():
                actual = _row(target, table, key)
                if actual is None or digest(actual) != digest(row):
                    raise ValueError("Inserted destination row differs from approval")
            if manifest["source_fingerprint"] != fingerprint(source):
                raise ValueError("Source changed during transfer")
    return {"selected": len(selected), "inserted": inserted, "plan_sha256": plan_hash}
