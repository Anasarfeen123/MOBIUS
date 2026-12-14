#!/usr/bin/env python3
"""Reconcile three exact Tata source aliases with the existing team facts policy.

The policy is a team decision on isolated numerical facts, not an open licence
or publisher permission. Applying it requires explicit curator acceptance.
Only three pinned sources and their currently reviewed uses are covered.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import zipfile
from collections import Counter
from pathlib import Path

import yaml
from audit_nexon_source_rights import ROOT, audit
from recover_nexon_private import PAIR, PINS, SOURCE_VERSION, TARGET_VERSION
from sqlalchemy import create_engine, text

KEYS = {
    "tata-nexon-ice-manual-2026": ("ICE-MANUAL", "OEM-OWNER-MANUAL", "ICE_PETROL"),
    "tata-nexon-ev-manual-2026": ("EV-MANUAL", "OEM-OWNER-MANUAL", "BEV"),
    "tata-nexon-ev-brochure-2026": ("EV-BROCHURE", "OEM-BROCHURE-INDIA", "BEV"),
}
EXPECTED = {
    "tata-nexon-ice-manual-2026": {
        ("specification", TARGET_VERSION): 25,
        ("variant", SOURCE_VERSION): 1,
        ("variant", TARGET_VERSION): 1,
    },
    "tata-nexon-ev-manual-2026": {
        ("specification", TARGET_VERSION): 18,
        ("variant", SOURCE_VERSION): 1,
        ("variant", TARGET_VERSION): 1,
    },
    "tata-nexon-ev-brochure-2026": {
        ("specification", SOURCE_VERSION): 12,
        ("specification", TARGET_VERSION): 12,
    },
}
PREFIX = "TATA-ISOLATED-FACTS-20261207-"


def exact_scope(source):
    key = source["citation_key"]
    return (
        key in EXPECTED
        and source["pinned"]
        and source["may_store_values"]
        and source["matching_repository_source"] is not None
        and all(r["status"] == "draft" for r in source["uses"])
        and {(r["kind"], r["label"]): r["rows"] for r in source["uses"]}
        == EXPECTED[key]
    )


def available_documents(root: Path):
    found = set()
    pins = {PINS[k]: k for k in KEYS}
    for p in root.rglob("*.pdf"):
        with p.open("rb") as f:
            key = pins.get(hashlib.file_digest(f, "sha256").hexdigest())
        if key:
            found.add(key)
    archive = root / "MOBIUS_PUBLIC_INTEGRATION.zip"
    if archive.is_file():
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                if item.filename.endswith("/nexon-ev-brochure.pdf"):
                    with z.open(item) as f:
                        key = pins.get(hashlib.file_digest(f, "sha256").hexdigest())
                    if key:
                        found.add(key)
    return found


def reconcile(db, found, apply):
    def q(sql, **kw):
        return db.execute(text(sql), kw)

    q(
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        + ("" if apply else " READ ONLY")
    )
    if apply:
        # Prevent concurrent new source uses during the global source-alias update.
        q("""LOCK TABLE mobius.dataset_version,mobius.source,mobius.licence,
              mobius.source_document,mobius.vehicle_variant,mobius.vehicle_specification,
              mobius.vehicle_composition,mobius.parameter,mobius.exchange_source,
              mobius.exchange,mobius.process,mobius.calc_run IN SHARE ROW EXCLUSIVE MODE""")
    before = audit(db, configure_transaction=False)
    policy = next(
        r
        for r in yaml.safe_load((ROOT / "data/records/licences.yaml").read_text())
        if r["code"] == before["team_policy"]
    )
    if (
        policy["code"] != "TATA-OWNERS-MANUAL"
        or tuple(
            policy[k]
            for k in (
                "may_store_values",
                "may_transform_values",
                "may_redistribute_values",
                "may_redistribute_documents",
            )
        )
        != (True, True, True, False)
        or str(policy["reviewed_on"]) != "2026-12-07"
    ):
        raise ValueError("Existing team policy changed; independent review required")
    if q(
        """SELECT EXISTS (SELECT 1 FROM mobius.calc_run r
           JOIN mobius.dataset_version d ON d.id=r.dataset_version_id
           WHERE d.label IN (:source,:target))""",
        source=SOURCE_VERSION,
        target=TARGET_VERSION,
    ).scalar_one():
        raise ValueError(
            "Existing runs depend on the reviewed drafts; preserve snapshots"
        )
    decisions = {}
    for source in before["sources"]:
        key = source["citation_key"]
        if key not in KEYS:
            decisions[key] = "held_no_exact_policy_match"
            continue
        suffix, old_licence, powertrain = KEYS[key]
        code = PREFIX + suffix
        if not exact_scope(source):
            decisions[key] = "held_scope_mismatch"
            continue
        if key not in found:
            decisions[key] = "held_missing_original_bytes"
            continue
        # All numerical uses must be verified draft facts for the exact two variants.
        rows = (
            q(
                """SELECT v.id AS variant_id,s.quality->>'verification' AS verification,
                      s.locator,s.evidence_class,v.model_year,v.powertrain_code
               FROM mobius.vehicle_specification s
               JOIN mobius.vehicle_variant v ON v.id=s.variant_id
               JOIN mobius.source src ON src.id=s.source_id
               WHERE src.citation_key=:key""",
                key=key,
            )
            .mappings()
            .all()
        )
        allowed = {i for i, p in PAIR.items() if p[-1] == powertrain}
        allowed |= {p[0] for p in PAIR.values() if p[-1] == powertrain}
        if any(
            str(r["variant_id"]) not in allowed
            or r["model_year"] != 2026
            or r["powertrain_code"] != powertrain
            or r["verification"] != "verified"
            or not r["locator"]
            or r["evidence_class"]
            not in (
                "manufacturer_declared",
                "certified_test",
                "model_family_range",
                "estimated",
            )
            for r in rows
        ):
            decisions[key] = "held_unreviewed_specification_use"
            continue
        variants = (
            q(
                """SELECT v.id FROM mobius.vehicle_variant v
               JOIN mobius.source s ON s.id=v.source_id WHERE s.citation_key=:key""",
                key=key,
            )
            .scalars()
            .all()
        )
        if any(str(v) not in allowed for v in variants):
            decisions[key] = "held_variant_identity_mismatch"
            continue
        note = (
            "Source-specific reconciliation of repository team policy TATA-OWNERS-MANUAL "
            "(2026-12-07). Only reviewed isolated specification facts with source/page "
            "attribution; no original document or compiled OEM dataset redistribution. "
            "Not explicit publisher permission. New uses require review. Source: "
            + key
            + "; SHA-256: "
            + PINS[key]
        )
        values = dict(
            code=code,
            original=policy["original_licence"],
            attribution=policy["attribution"],
            note=note,
            date=policy["reviewed_on"],
        )
        if source["licence"] == code:
            existing = q(
                """SELECT original_licence,may_store_values,may_transform_values,
                          may_redistribute_values,may_redistribute_documents,
                          attribution,reviewed_on,notes FROM mobius.licence WHERE code=:code""",
                code=code,
            ).one()
            if tuple(existing) != (
                values["original"],
                True,
                True,
                True,
                False,
                values["attribution"],
                values["date"],
                note,
            ):
                raise ValueError(
                    "Existing source-specific licence conflicts with reviewed policy"
                )
            decisions[key] = "already_reconciled"
            continue
        if source["licence"] != old_licence or source["may_redistribute_values"]:
            decisions[key] = "held_unexpected_licence"
            continue
        if q("SELECT 1 FROM mobius.licence WHERE code=:code", code=code).first():
            raise ValueError("Unexpected existing scoped licence")
        decisions[key] = "reconciled" if apply else "eligible"
        if apply:
            licence_id = q(
                """INSERT INTO mobius.licence
                   (code,original_licence,may_store_values,may_transform_values,
                    may_redistribute_values,may_redistribute_documents,attribution,
                    reviewed_on,notes)
                   VALUES(:code,:original,true,true,true,false,:attribution,:date,:note)
                   RETURNING id""",
                **values,
            ).scalar_one()
            result = q(
                """UPDATE mobius.source SET licence_id=:licence
                   WHERE citation_key=:key AND EXISTS (
                       SELECT 1 FROM mobius.licence old
                       WHERE old.id=mobius.source.licence_id AND old.code=:old
                   )""",
                licence=licence_id,
                key=key,
                old=old_licence,
            )
            if result.rowcount != 1:
                raise ValueError("Source alias changed unexpectedly")
    after = audit(db, configure_transaction=False)
    blockers = (
        q(
            """SELECT rule FROM mobius.publish_blockers(
           (SELECT id FROM mobius.dataset_version WHERE label=:target))""",
            target=TARGET_VERSION,
        )
        .scalars()
        .all()
    )
    return {
        "applied": apply,
        "matched_originals": sorted(found),
        "decisions": decisions,
        "before_mandatory_gaps": before["mandatory_gaps"],
        "after_mandatory_gaps": after["mandatory_gaps"],
        "candidate_blockers": dict(Counter(blockers)),
        "publisher_permission_established": False,
        "published": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source-root", type=Path, default=Path.home() / "mobius-private")
    p.add_argument("--confirm-disposable-db", action="store_true")
    p.add_argument("--accept-team-policy", action="store_true")
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if (
        not url
        or not args.confirm_disposable_db
        or (args.apply and not args.accept_team_policy)
    ):
        p.error(
            "Explicit database and confirmation required; apply also requires team-policy acceptance"
        )
    found = available_documents(args.source_root)
    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.begin() as db:
            result = reconcile(db, found, args.apply)
        print(json.dumps(result, indent=2, default=str))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
