#!/usr/bin/env python3
"""Standalone authorized-runtime verifier for canonical product-system content hashes.

Reads only the target canonical release's product-system graphs via SQLAlchemy without
exporting or backing up the database, recomputes deterministic ``model_content_hash()``
digests in Python, and optionally updates mismatched pins when ``--write`` and an
explicit target authorization flag are supplied.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "api"))

from app.production_model import load_product_system, model_content_hash  # noqa: E402

BLOCKED_HOST_SUBSTRINGS = ("supabase.co", "supabase.com", "pooler.supabase.com")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _validate_target(
    dsn: str, *, write: bool, confirm_disposable_db: bool, allow_authorized_target: bool
) -> str:
    url = make_url(dsn)
    host = (url.host or "").lower()
    if any(b in host for b in BLOCKED_HOST_SUBSTRINGS) and not allow_authorized_target:
        raise ValueError(
            f"Refusing live Supabase host {url.host!r} without --allow-authorized-target."
        )
    if write and host not in LOOPBACK_HOSTS and not allow_authorized_target:
        raise ValueError(
            f"Refusing remote write on {url.host!r} without --allow-authorized-target."
        )
    if write and not (confirm_disposable_db or allow_authorized_target):
        raise ValueError("Writes require --confirm-disposable-db or --allow-authorized-target.")
    return dsn


def verify_release_hashes(
    db: Connection,
    *,
    release_key: str,
    write: bool = False,
    expected_db_name: str | None = None,
    expected_fingerprint: str | None = None,
    expected_old_hashes: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Verify (and optionally update) model_content_sha256 for all variants in a release."""
    if expected_db_name is not None:
        actual_db = str(db.execute(text("SELECT current_database()")).scalar_one())
        if actual_db != expected_db_name:
            raise ValueError(
                f"Target database mismatch: expected {expected_db_name!r}, got {actual_db!r}."
            )
    if expected_fingerprint is not None:
        db.execute(text("SET LOCAL extra_float_digits = 0"))
        actual_fp = db.execute(
            text(
                "SELECT mobius.canonical_release_content_sha256(id) "
                "FROM mobius.canonical_release WHERE release_key = :rk"
            ),
            {"rk": release_key},
        ).scalar_one_or_none()
        if actual_fp != expected_fingerprint:
            raise ValueError(
                f"Release fingerprint mismatch: expected {expected_fingerprint!r}, "
                f"got {actual_fp!r}."
            )

    rows = (
        db.execute(
            text("""
                SELECT DISTINCT
                    v.id AS variant_id,
                    v.dataset_version_id,
                    ps.engine,
                    ps.model_ref,
                    ps.synthetic,
                    ps.model_content_sha256
                FROM mobius.canonical_release cr
                JOIN mobius.canonical_release_category crc ON crc.release_id = cr.id
                JOIN mobius.subcategory sub ON sub.segment_code = crc.segment_code
                JOIN mobius.vehicle_variant v
                  ON v.dataset_version_id = crc.dataset_version_id
                 AND v.subcategory_code = sub.code
                LEFT JOIN mobius.vehicle_product_system ps ON ps.variant_id = v.id
                WHERE cr.release_key = :rk
                ORDER BY v.id
            """),
            {"rk": release_key},
        )
        .mappings()
        .all()
    )
    if not rows:
        raise ValueError(f"No variants found for canonical release {release_key!r}.")

    checked = 0
    matched = 0
    mismatched: list[dict[str, Any]] = []
    missing_ps: list[str] = []
    updated = 0

    for row in rows:
        vid = str(row["variant_id"])
        if row["model_ref"] is None or row["engine"] is None:
            missing_ps.append(vid)
            continue
        if bool(row["synthetic"]):
            mismatched.append({"variant_id": vid, "reason": "SYNTHETIC_PRODUCT_SYSTEM"})
            continue
        checked += 1
        if str(row["engine"]) not in {"numpy-fallback", "hybrid"}:
            if row["model_content_sha256"]:
                matched += 1
            else:
                mismatched.append({"variant_id": vid, "reason": "MISSING_HASH"})
            continue

        ps_obj = load_product_system(
            db, uuid.UUID(str(row["dataset_version_id"])), row["model_ref"]
        )
        computed = model_content_hash(ps_obj)
        stored = row["model_content_sha256"]
        if stored == computed:
            matched += 1
            continue

        mismatched.append(
            {
                "variant_id": vid,
                "model_ref": row["model_ref"],
                "stored": stored,
                "computed": computed,
            }
        )

    if write and mismatched:
        if expected_old_hashes is not None:
            actual_map = {m["variant_id"]: m.get("stored") for m in mismatched}
            if set(actual_map) != set(expected_old_hashes):
                raise ValueError(
                    f"Mismatched variant set {sorted(actual_map)} does not match "
                    f"expected {sorted(expected_old_hashes)}."
                )
            for vid, expected_stored in expected_old_hashes.items():
                if actual_map[vid] != expected_stored:
                    raise ValueError(
                        f"Old hash mismatch for {vid}: expected {expected_stored}, "
                        f"got {actual_map[vid]}."
                    )
        for m in mismatched:
            if "computed" not in m:
                continue
            db.execute(
                text("""
                    UPDATE mobius.vehicle_product_system
                       SET model_content_sha256 = :h
                     WHERE variant_id = CAST(:vid AS uuid)
                """),
                {"h": m["computed"], "vid": m["variant_id"]},
            )
            updated += 1

    return {
        "release_key": release_key,
        "write": write,
        "total_variants": len(rows),
        "checked_variants": checked,
        "matched": matched,
        "missing_product_system": missing_ps,
        "mismatched": mismatched,
        "updated": updated,
        "all_valid": len(missing_ps) == 0
        and (len(mismatched) == 0 or (write and updated == len(mismatched))),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-key", required=True)
    parser.add_argument("--dsn", default=os.environ.get("MOBIUS_DATABASE_URL", ""))
    parser.add_argument("--write", action="store_true", help="Update mismatched hashes in place.")
    parser.add_argument("--confirm-disposable-db", action="store_true")
    parser.add_argument("--allow-authorized-target", action="store_true")
    parser.add_argument("--expected-db-name", default=None)
    parser.add_argument("--expected-fingerprint", default=None)
    parser.add_argument("--expected-old-hashes-file", default=None)
    args = parser.parse_args()

    expected_old_hashes = None
    if args.expected_old_hashes_file:
        expected_old_hashes = json.loads(
            Path(args.expected_old_hashes_file).read_text(encoding="utf-8")
        )

    if not args.dsn:
        raise SystemExit("Provide --dsn or MOBIUS_DATABASE_URL.")
    dsn = _validate_target(
        args.dsn,
        write=args.write,
        confirm_disposable_db=args.confirm_disposable_db,
        allow_authorized_target=args.allow_authorized_target,
    )
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    with engine.begin() as conn:
        result = verify_release_hashes(
            conn,
            release_key=args.release_key,
            write=args.write,
            expected_db_name=args.expected_db_name,
            expected_fingerprint=args.expected_fingerprint,
            expected_old_hashes=expected_old_hashes,
        )
    print(json.dumps(result, indent=2))
    return 0 if result["all_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
