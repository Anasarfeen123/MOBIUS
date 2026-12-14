#!/usr/bin/env python3
"""Verify recovered Nexon facts using the reviewed private audit and exact PDFs.

No numerical payload, public rights change, production model or publication.
Only the 45 recovered rows are eligible. Missing documents remain held.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import zipfile
from collections import Counter
from pathlib import Path

from recover_nexon_private import NOTE, PAIR, PINS, TARGET_VERSION
from sqlalchemy import create_engine, text

AUDIT_PIN = "4b5c779cb5e735d605ce4ac8e33ac010a1725319c0ff36072a381bfef16be201"
REVIEW = "Original Tata technical/service table transcription independently reviewed; exact local PDF fingerprint matched. Internal draft; no public reuse clearance."
EXPECTED = {
    "tata-nexon-ice-manual-2026": 25,
    "tata-nexon-ev-manual-2026": 18,
    "tata-nexon-ice-brochure-2026": 2,
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def documents(roots):
    found = set()
    wanted = {PINS[k]: k for k in EXPECTED}
    for root in roots:
        root = root.expanduser().resolve()
        if not root.exists():
            continue
        paths = [root] if root.is_file() else root.rglob("*")
        for p in paths:
            if not p.is_file():
                continue
            if p.suffix.lower() == ".pdf":
                key = wanted.get(digest(p))
                if key:
                    found.add(key)
            elif p.name == "MOBIUS_PUBLIC_INTEGRATION.zip":
                with zipfile.ZipFile(p) as z:
                    for member in z.infolist():
                        if member.filename.lower().endswith(".pdf"):
                            with z.open(member) as f:
                                key = wanted.get(
                                    hashlib.file_digest(f, "sha256").hexdigest()
                                )
                            if key:
                                found.add(key)
            if found == set(EXPECTED):
                return found
    return found


def load_audit(path):
    if digest(path) != AUDIT_PIN:
        raise ValueError(
            "Original reviewed audit fingerprint differs; do not substitute a new report"
        )
    facts = json.loads(path.read_text())["private_nexon_facts"]
    result = {(f["variant_id"], f["code"]): f for f in facts}
    if len(facts) != 57 or len(result) != 57:
        raise ValueError("Original fact identities differ")
    return result


def run(db, facts, available, apply):
    def q(sql, **params):
        return db.execute(text(sql), params)

    q(
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        + ("" if apply else " READ ONLY")
    )
    q("SELECT pg_advisory_xact_lock(hashtext('mobius-nexon-private-recovery-v1'))")
    ver = (
        q(
            """SELECT id,status,is_synthetic,research_reference_only FROM mobius.dataset_version
           WHERE label=:label"""
            + (" FOR UPDATE" if apply else ""),
            label=TARGET_VERSION,
        )
        .mappings()
        .one()
    )
    vid = ver["id"]
    if (
        ver["status"] != "draft"
        or ver["is_synthetic"]
        or ver["research_reference_only"]
    ):
        raise ValueError("Expected unpublished real candidate")
    if q(
        """SELECT EXISTS(SELECT 1 FROM mobius.calc_run WHERE dataset_version_id=:v)
           OR EXISTS(SELECT 1 FROM mobius.vehicle_product_system p
             JOIN mobius.vehicle_variant v ON v.id=p.variant_id WHERE v.dataset_version_id=:v)""",
        v=vid,
    ).scalar_one():
        raise ValueError(
            "Candidate has existing calculations or models; preserve snapshot"
        )
    rows = (
        q(
            """SELECT s.*,v.make,v.model,v.variant,v.model_year,v.powertrain_code,
                  v.subcategory_code, v.source_id AS variant_source,
                  v.kerb_weight_kg AS variant_mass,
                  src.citation_key,l.may_store_values,
                  EXISTS(SELECT 1 FROM mobius.source_document d JOIN
                    mobius_private.source_decision dec ON dec.source_id=d.source_id
                    AND dec.document_sha256=d.sha256 WHERE d.source_id=s.source_id
                    AND d.sha256=dec.document_sha256) AS pinned
           FROM mobius.vehicle_specification s
           JOIN mobius.vehicle_variant v ON v.id=s.variant_id
           JOIN mobius.source src ON src.id=s.source_id
           JOIN mobius.licence l ON l.id=src.licence_id
           WHERE v.dataset_version_id=:v AND s.assumption_note LIKE :prefix
           ORDER BY v.id,s.code"""
            + (" FOR UPDATE OF s,v" if apply else ""),
            v=vid,
            prefix=NOTE + "%",
        )
        .mappings()
        .all()
    )
    if Counter(r["citation_key"] for r in rows) != EXPECTED:
        raise ValueError("Recovered row counts differ from reviewed set")
    reverse = {v[0]: (k, *v[1:]) for k, v in PAIR.items()}
    decisions = Counter()
    mass = "held"
    for r in rows:
        original, model, trim, powertrain = reverse[str(r["variant_id"])]
        if (
            r["make"],
            r["model"],
            r["variant"],
            r["model_year"],
            r["subcategory_code"],
            r["powertrain_code"],
        ) != ("Tata Motors", model, trim, 2026, "CAR_COMPACT_SUV", powertrain):
            raise ValueError("Candidate identity mismatch")
        f = facts[original, r["code"]]
        for key in (
            "code",
            "value",
            "unit_symbol",
            "source_id",
            "locator",
            "evidence_class",
            "citation_key",
        ):
            if str(r[key]) != str(f[key]):
                # PostgreSQL double and JSON numeric representations may differ only by
                # decimal formatting, never by numerical value.
                if key == "value" and float(r[key]) == float(f[key]):
                    continue
                raise ValueError(f"Reviewed row mismatch: {model}/{r['code']}/{key}")
        live = (
            q(
                """SELECT value,unit_symbol,source_id,locator,evidence_class
               FROM mobius_private.vehicle_fact WHERE variant_id=CAST(:v AS uuid) AND code=:code""",
                v=original,
                code=r["code"],
            )
            .mappings()
            .one()
        )
        if any(str(live[k]) != str(r[k]) for k in live):
            raise ValueError("Original private evidence differs")
        if (
            not r["pinned"]
            or not r["may_store_values"]
            or not q(
                """SELECT EXISTS(SELECT 1 FROM mobius.source_document
               WHERE source_id=:s AND sha256=:pin)""",
                s=r["source_id"],
                pin=PINS[r["citation_key"]],
            ).scalar_one()
        ):
            raise ValueError("Original source pin or storage right differs")
        if r["citation_key"] not in available:
            decisions["missing_original_bytes"] += 1
            continue
        quality = dict(r["quality"])
        if quality.get("publication_status") != "draft":
            raise ValueError("Expected draft specification")
        if quality.get("verification") == "verified":
            if REVIEW not in r["assumption_note"]:
                raise ValueError("Unexpected prior verification; preserve for review")
            decisions["already_verified"] += 1
        elif quality.get("verification") == "unverified":
            decisions["verified" if apply else "eligible"] += 1
            quality["verification"] = "verified"
            ev_cls = r["evidence_class"]
            if ev_cls == "manufacturer_declared":
                obs_status = "source_observation_verified"
                deriv_status = "not_derived"
                ev_grade = "exact_oem_declared"
                quality["spec_grade"] = "exact_oem_declared"
                quality["is_exact_oem_spec"] = True
            elif ev_cls == "model_family_range":
                obs_status = "source_observation_verified"
                deriv_status = "not_derived"
                ev_grade = "model_family_range"
                quality["spec_grade"] = "model_family_range"
                quality["is_exact_oem_spec"] = False
            else:
                obs_status = "source_observation_verified"
                deriv_status = "derivation_unverified"
                ev_grade = "engineering_estimate"
                quality["is_exact_oem_spec"] = False
            quality["source_observation_status"] = obs_status
            quality["derivation_status"] = deriv_status
            if apply:
                q(
                    """UPDATE mobius.vehicle_specification
                       SET quality=CAST(:quality AS jsonb),
                           assumption_note=:note,
                           source_observation_status=:obs,
                           derivation_status=:deriv,
                           evidence_grade=:grade
                       WHERE id=:id""",
                    quality=json.dumps(quality),
                    note=r["assumption_note"] + " | " + REVIEW,
                    obs=obs_status,
                    deriv=deriv_status,
                    grade=ev_grade,
                    id=r["id"],
                )
        else:
            raise ValueError("Unsupported verification state")
        # Only the EV manual's exact 45 kWh model mass; never use ICE family range.
        # Keep the existing variant source and its disclosure guard intact.
        if powertrain == "BEV" and r["code"] == "kerb_weight_kg":
            if r["variant_source"] != r["source_id"]:
                mass = "held_variant_source_mismatch"
            elif r["variant_mass"] is not None:
                if r["variant_mass"] != r["value"]:
                    raise ValueError("Existing EV kerb mass conflicts")
                mass = "already_present"
            else:
                mass = "set" if apply else "eligible"
                if apply:
                    q(
                        """UPDATE mobius.vehicle_variant SET kerb_weight_kg=:value,
                           source_locator=:locator WHERE id=:id""",
                        value=r["value"],
                        locator=r["locator"],
                        id=r["variant_id"],
                    )
    return {
        "matched_originals": sorted(available),
        "decisions": dict(decisions),
        "ev_kerb_mass": mass,
        "applied": apply,
        "published": False,
        "licences_changed": False,
        "publication_blockers": dict(
            Counter(
                q(
                    "SELECT rule FROM mobius.publish_blockers(:v)",
                    v=vid,
                )
                .scalars()
                .all()
            )
        ),
        "missing_required_specs": q(
            "SELECT count(*) FROM mobius.missing_required_vehicle_specs(:v)",
            v=vid,
        ).scalar_one(),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--audit",
        type=Path,
        default=Path.home() / "mobius-private/nexon_recovery_PRIVATE.json",
    )
    p.add_argument("--source-root", type=Path, action="append", default=[])
    p.add_argument("--confirm-disposable-db", action="store_true")
    p.add_argument("--accept-source-checks", action="store_true")
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if (
        not url
        or not args.confirm_disposable_db
        or (args.apply and not args.accept_source_checks)
    ):
        p.error(
            "Explicit database and confirmation required; apply also requires source-check acceptance"
        )
    facts = load_audit(args.audit)
    available = documents(args.source_root or [Path.home() / "mobius-private"])
    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.begin() as db:
            result = run(db, facts, available, args.apply)
        print(json.dumps(result, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
