#!/usr/bin/env python3
"""Idempotent canonical dataset consolidation and release registration tool.

Defaults to --dry-run (read-only). Refuses non-loopback / live Supabase targets
without explicit --confirm-disposable-db or --allow-authorized-target.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "api"))

from app.canonical_release import CANONICAL_CATEGORIES  # noqa: E402
from app.production_model import load_product_system, model_content_hash  # noqa: E402

BLOCKED_HOST_SUBSTRINGS = ("supabase.co", "supabase.com", "pooler.supabase.com")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
OPERATIONAL_LOCAL_PORT = 55441


def validate_target_dsn(
    dsn: str,
    *,
    dry_run: bool,
    confirm_disposable_db: bool,
    allow_authorized_target: bool,
) -> str:
    """Fail closed if attempting writes against live Supabase or operational DB."""
    if not dsn or not dsn.strip():
        raise ValueError("Database URL must not be empty.")
    url = make_url(dsn)
    host = (url.host or "").lower()
    if any(b in host for b in BLOCKED_HOST_SUBSTRINGS):
        raise ValueError(
            f"Refusing live Supabase host {url.host!r}; "
            "ChatGPT handles authorized Supabase execution separately."
        )
    if dry_run:
        return dsn
    if url.port == OPERATIONAL_LOCAL_PORT and not allow_authorized_target:
        raise ValueError(
            f"Refusing operational port {OPERATIONAL_LOCAL_PORT} without explicit authorization."
        )
    if host not in LOOPBACK_HOSTS and not allow_authorized_target:
        raise ValueError(f"Refusing non-loopback host {url.host!r} without explicit authorization.")
    if not confirm_disposable_db and not allow_authorized_target:
        raise ValueError("Writes require --confirm-disposable-db (or --allow-authorized-target).")
    return dsn


@dataclass(frozen=True)
class VehicleIdentityKey:
    """Normalized vehicle identity preventing unsafe model-name-only merges."""

    make: str
    model: str
    model_year: int | None
    variant: str
    powertrain_code: str
    subcategory_code: str
    sub_type: str | None

    @classmethod
    def from_row(cls, row: Any) -> VehicleIdentityKey:
        return cls(
            make=(row["make"] or "").strip().lower(),
            model=(row["model"] or "").strip().lower(),
            model_year=row["model_year"],
            variant=(row["variant"] or "").strip().lower(),
            powertrain_code=(row["powertrain_code"] or "").strip().upper(),
            subcategory_code=(row["subcategory_code"] or "").strip().upper(),
            sub_type=(row["sub_type"] or "").strip().lower() or None,
        )


def _deterministic_id(release_key: str, kind: str, key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"mobius:canonical:{release_key}:{kind}:{key}"))


def consolidate_release(
    db: Connection,
    *,
    source_dataset_label: str,
    target_dataset_label: str,
    release_key: str,
    release_label: str,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Build or dry-run a canonical release from ``source_dataset_label``."""
    src = (
        db.execute(
            text("""
                SELECT id, label, status, is_synthetic, research_reference_only
                FROM mobius.dataset_version WHERE label = :label
            """),
            {"label": source_dataset_label},
        )
        .mappings()
        .first()
    )
    if src is None:
        raise ValueError(f"Source dataset {source_dataset_label!r} not found.")
    if src["is_synthetic"]:
        raise ValueError(
            "Cannot consolidate a synthetic dataset as a canonical operational release."
        )

    variants = (
        db.execute(
            text("""
                SELECT v.id, v.subcategory_code, sub.segment_code, v.powertrain_code,
                       v.sub_type, v.make, v.model, v.variant, v.model_year,
                       v.kerb_weight_kg, v.use_profile, v.source_id, v.source_locator
                FROM mobius.vehicle_variant v
                JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                WHERE v.dataset_version_id = :src_id
                ORDER BY sub.segment_code, v.make, v.model, v.variant, v.powertrain_code
            """),
            {"src_id": src["id"]},
        )
        .mappings()
        .all()
    )

    seen_identities: dict[VehicleIdentityKey, str] = {}
    conflicts: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {c: 0 for c in CANONICAL_CATEGORIES}
    deduped_variants: list[dict[str, Any]] = []

    for v in variants:
        ident = VehicleIdentityKey.from_row(v)
        if ident in seen_identities:
            conflicts.append(
                {
                    "type": "DUPLICATE_VEHICLE_IDENTITY",
                    "existing_variant_id": seen_identities[ident],
                    "duplicate_variant_id": str(v["id"]),
                    "identity": (
                        f"{ident.make}:{ident.model}:{ident.variant}:{ident.powertrain_code}"
                    ),
                }
            )
            continue
        seen_identities[ident] = str(v["id"])
        seg = v["segment_code"]
        if seg in category_counts:
            category_counts[seg] += 1
        deduped_variants.append(dict(v))

    target_dv_id = _deterministic_id(release_key, "dataset_version", target_dataset_label)
    release_id = _deterministic_id(release_key, "release", release_key)

    summary: dict[str, Any] = {
        "dry_run": dry_run,
        "release_key": release_key,
        "release_id": release_id,
        "source_dataset": source_dataset_label,
        "target_dataset": target_dataset_label,
        "target_dataset_id": target_dv_id,
        "unique_vehicles": len(deduped_variants),
        "conflicts": conflicts,
        "category_counts": category_counts,
        "pinned_hashes": {},
    }

    if dry_run:
        return summary

    # Register canonical_release + all 6 category rows against target
    effective_dv_id = (
        str(src["id"]) if target_dataset_label == source_dataset_label else target_dv_id
    )
    if target_dataset_label != source_dataset_label:
        existing_target = db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label = :label"),
            {"label": target_dataset_label},
        ).scalar_one_or_none()
        if existing_target is not None:
            effective_dv_id = str(existing_target)
        else:
            raise ValueError(
                f"Target dataset {target_dataset_label!r} must be staged before release."
            )

    db.execute(
        text("""
            INSERT INTO mobius.canonical_release (
                id, release_key, label, release_role, dataset_version_id, is_active, description
            ) VALUES (
                CAST(:id AS uuid), :key, :label, 'candidate', CAST(:dv_id AS uuid), false,
                'Staged via scripts/consolidate_canonical_release.py'
            )
            ON CONFLICT (release_key) DO UPDATE
               SET label = EXCLUDED.label,
                   dataset_version_id = EXCLUDED.dataset_version_id
        """),
        {"id": release_id, "key": release_key, "label": release_label, "dv_id": effective_dv_id},
    )

    for seg in CANONICAL_CATEGORIES:
        db.execute(
            text("""
                INSERT INTO mobius.canonical_release_category (
                    release_id, segment_code, dataset_version_id, notes
                ) VALUES (
                    CAST(:rid AS uuid), :seg, CAST(:dv_id AS uuid), :notes
                )
                ON CONFLICT (release_id, segment_code) DO UPDATE
                   SET dataset_version_id = EXCLUDED.dataset_version_id,
                       notes = EXCLUDED.notes
            """),
            {
                "rid": release_id,
                "seg": seg,
                "dv_id": effective_dv_id,
                "notes": f"Category {seg} mapped to {target_dataset_label}",
            },
        )

    # Verify deterministic model_content_hash for pinned vehicles in effective_dv_id
    pins = (
        db.execute(
            text("""
                SELECT v.id::text AS variant_id, ps.model_ref, ps.engine::text AS engine,
                       ps.model_content_sha256
                FROM mobius.vehicle_product_system ps
                JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                WHERE v.dataset_version_id = CAST(:dv_id AS uuid)
                  AND ps.engine::text IN ('numpy-fallback', 'hybrid')
            """),
            {"dv_id": effective_dv_id},
        )
        .mappings()
        .all()
    )
    for pin in pins:
        ps_obj = load_product_system(db, uuid.UUID(effective_dv_id), pin["model_ref"])
        computed = model_content_hash(ps_obj)
        summary["pinned_hashes"][pin["variant_id"]] = {
            "model_ref": pin["model_ref"],
            "stored": pin["model_content_sha256"],
            "computed": computed,
            "matches": pin["model_content_sha256"] == computed,
        }

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("MOBIUS_TEST_DATABASE_URL", ""))
    parser.add_argument("--source-dataset", required=True)
    parser.add_argument("--target-dataset", required=True)
    parser.add_argument("--release-key", required=True)
    parser.add_argument("--release-label", required=True)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist candidate release mapping (default is dry-run).",
    )
    parser.add_argument("--confirm-disposable-db", action="store_true")
    parser.add_argument("--allow-authorized-target", action="store_true")
    args = parser.parse_args()

    dry_run = not args.apply
    dsn = validate_target_dsn(
        args.database_url,
        dry_run=dry_run,
        confirm_disposable_db=args.confirm_disposable_db,
        allow_authorized_target=args.allow_authorized_target,
    )
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    try:
        with engine.begin() as conn:
            result = consolidate_release(
                conn,
                source_dataset_label=args.source_dataset,
                target_dataset_label=args.target_dataset,
                release_key=args.release_key,
                release_label=args.release_label,
                dry_run=dry_run,
            )
            print(json.dumps(result, indent=2))
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
