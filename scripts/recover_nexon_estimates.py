#!/usr/bin/env python3
"""Import the eight previously reviewed private mass scenarios, not OEM BOMs.

The pinned independent archive includes reconstructed old and revised masses.
Only the revised alternatives are admitted to a separate private table. No
production provider, exact vehicle specification or publication flag is changed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from recover_nexon_private import PAIR, TARGET_VERSION
from replay_research import ARCHIVES, outside_repo

ARCHIVE = "MOBIUS_TRACK13_INDEPENDENT"
BUNDLE = "nexon-reconstructed-aux-v2-20261207"
MATERIALS = set(
    [
        "steel",
        "cast_iron",
        "wrought_aluminium",
        "cast_aluminium",
        "copper",
        "glass",
        "average_plastic",
        "rubber",
        "other",
        "traction_pack",
        "auxiliary_battery",
        "initial_fuel",
        "unresolved_initial_fluids",
    ]
)
PIN = ARCHIVES[ARCHIVE]
DDL = (
    """CREATE TABLE IF NOT EXISTS mobius_private.nexon_estimate_scenario (
        bundle_id text NOT NULL,
        scenario_id text NOT NULL,
        variant_id uuid NOT NULL REFERENCES mobius.vehicle_variant(id),
        archive_sha256 text NOT NULL CHECK (archive_sha256 ~ '^[0-9a-f]{64}$'),
        target_mass_kg numeric NOT NULL CHECK(target_mass_kg > 0),
        payload jsonb NOT NULL,
        production_eligible boolean NOT NULL DEFAULT false CHECK(NOT production_eligible),
        PRIMARY KEY(bundle_id,scenario_id)
    )""",
    """CREATE TABLE IF NOT EXISTS mobius_private.nexon_estimate_mass (
        bundle_id text NOT NULL,
        scenario_id text NOT NULL,
        material text NOT NULL,
        mass_kg numeric NOT NULL CHECK(mass_kg >= 0),
        payload jsonb NOT NULL,
        production_eligible boolean NOT NULL DEFAULT false CHECK(NOT production_eligible),
        PRIMARY KEY(bundle_id,scenario_id,material),
        FOREIGN KEY(bundle_id,scenario_id) REFERENCES mobius_private.nexon_estimate_scenario
            (bundle_id,scenario_id)
    )""",
)


def load_archive(path: Path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != PIN:
            raise ValueError("Unexpected independent research archive fingerprint")
    with zipfile.ZipFile(path) as archive:

        def read(name):
            return list(
                csv.DictReader(
                    io.StringIO(
                        archive.read(ARCHIVE + "/private/" + name).decode("utf-8-sig")
                    )
                )
            )

        rows = read("03_revised_mass_scenarios_PRIVATE.csv")
        closures = read("04_mass_closure.csv")
    return validate(rows, closures)


def validate(rows, closures):
    groups = defaultdict(list)
    for r in rows:
        if (
            r["production_eligible"] != "false"
            or r["status"] != "PRIVATE_ALTERNATIVE_NOT_OEM"
            or r["scenario_id"] != r["parent_scenario_id"] + ":aux-v2"
            or r["powertrain"] not in ("BEV", "ICE_PETROL")
        ):
            raise ValueError("Unexpected research row identity")
        old, new, delta = (
            Decimal(r[k]) for k in ("old_mass_kg", "revised_mass_kg", "delta_kg")
        )
        if not all(v.is_finite() for v in (old, new, delta)) or min(old, new) < 0:
            raise ValueError("Nonfinite or negative mass")
        if new - old != delta:
            raise ValueError("Archived delta arithmetic mismatch")
        if r["material"] in {
            "traction_pack",
            "initial_fuel",
            "unresolved_initial_fluids",
        }:
            if old != new:
                raise ValueError("Protected inventory compartment changed")
        codes = [
            c
            for c in (
                r["candidate_process_codes"] + ";" + r["additional_candidate_code"]
            ).split(";")
            if c
        ]
        if len(codes) != len(set(codes)) or (new == 0 and codes):
            raise ValueError("Invalid candidate list")
        groups[r["scenario_id"]].append(r)
    closure = {r["scenario_id"]: r for r in closures}
    if (
        len(rows) != 104
        or len(closures) != 8
        or set(closure) != set(groups)
        or len(groups) != 8
    ):
        raise ValueError("Unexpected scenario set")
    for sid, members in groups.items():
        c = closure[sid]
        if (
            len(members) != 13
            or {r["material"] for r in members} != MATERIALS
            or any(r["parent_scenario_id"] != c["parent_scenario_id"] for r in members)
            or len({r["powertrain"] for r in members}) != 1
            or sid.split(":")[0] != members[0]["powertrain"]
        ):
            raise ValueError("Material set or scenario identity mismatch")
        target = Decimal(c["target_mass_kg"])
        for field in ("old_mass_kg", "revised_mass_kg"):
            if abs(sum(Decimal(r[field]) for r in members) - target) > Decimal(
                "0.000001"
            ):
                raise ValueError("Mass closure failure")
    if Counter(sid.split(":")[0] for sid in groups) != {"ICE_PETROL": 3, "BEV": 5}:
        raise ValueError("Expected exact pair and scenario counts")
    return dict(groups), closure


def candidate_codes(row):
    return [
        c
        for c in (
            row["candidate_process_codes"] + ";" + row["additional_candidate_code"]
        ).split(";")
        if c
    ]


def recover(db, groups, closures, apply):
    from sqlalchemy import text

    def q(sql, **kw):
        return db.execute(text(sql), kw)

    q(
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        + ("" if apply else " READ ONLY")
    )
    if apply:
        q("SELECT pg_advisory_xact_lock(hashtext('mobius-nexon-estimate-v1'))")
    version = q(
        """SELECT id,status,is_synthetic,research_reference_only FROM mobius.dataset_version
           WHERE label=:label""",
        label=TARGET_VERSION,
    ).one()
    if tuple(version[1:]) != ("draft", False, False):
        raise ValueError("Expected the existing real unpublished Nexon candidate")
    variant_ids = {}
    for _, (target, model, trim, power) in PAIR.items():
        row = q(
            """SELECT model,variant,powertrain_code,model_year,subcategory_code,kerb_weight_kg
               FROM mobius.vehicle_variant WHERE id=CAST(:v AS uuid) AND dataset_version_id=:d""",
            v=target,
            d=version[0],
        ).one()
        if tuple(row[:5]) != (model, trim, power, 2026, "CAR_COMPACT_SUV"):
            raise ValueError("Candidate identity differs")
        variant_ids[power] = (target, row[5])
    if apply:
        for sql in DDL:
            q(sql)
        q("""REVOKE ALL ON mobius_private.nexon_estimate_scenario,
              mobius_private.nexon_estimate_mass FROM PUBLIC""")
    exists = q(
        "SELECT to_regclass('mobius_private.nexon_estimate_scenario')"
    ).scalar_one()
    results = []
    written = Counter()
    candidates = set()
    for sid, rows in sorted(groups.items()):
        closure = closures[sid]
        target = Decimal(closure["target_mass_kg"])
        power = rows[0]["powertrain"]
        vid, authoritative_mass = variant_ids[power]
        if power == "BEV" and (
            authoritative_mass is None or Decimal(str(authoritative_mass)) != target
        ):
            raise ValueError(
                "EV estimate no longer matches the authoritative model mass"
            )
        payload = {
            **closure,
            "basis": "reconstructed_prior_engineering_estimate_not_oem",
            "parent_original_archive_available": False,
            "archive_member": "private/03_revised_mass_scenarios_PRIVATE.csv",
            "production_eligible": False,
        }
        old = None
        if exists:
            old = q(
                """SELECT variant_id,archive_sha256,target_mass_kg,payload,production_eligible
                   FROM mobius_private.nexon_estimate_scenario WHERE bundle_id=:b AND scenario_id=:s""",
                b=BUNDLE,
                s=sid,
            ).one_or_none()
        if old is not None:
            if (str(old[0]), old[1], old[2], old[3], old[4]) != (
                vid,
                PIN,
                target,
                payload,
                False,
            ):
                raise ValueError("Existing scenario differs; immutable collision")
            written["scenarios_already_present"] += 1
        else:
            written["scenarios_inserted"] += 1
            if apply:
                q(
                    """INSERT INTO mobius_private.nexon_estimate_scenario
                       (bundle_id,scenario_id,variant_id,archive_sha256,target_mass_kg,payload)
                       VALUES(:b,:s,CAST(:v AS uuid),:pin,:m,CAST(:p AS jsonb))""",
                    b=BUNDLE,
                    s=sid,
                    v=vid,
                    pin=PIN,
                    m=target,
                    p=json.dumps(payload),
                )
        for r in rows:
            mass = Decimal(r["revised_mass_kg"])
            codes = candidate_codes(r)
            candidates.update(codes)
            old = None
            if exists:
                old = q(
                    """SELECT mass_kg,payload,production_eligible
                       FROM mobius_private.nexon_estimate_mass
                       WHERE bundle_id=:b AND scenario_id=:s AND material=:m""",
                    b=BUNDLE,
                    s=sid,
                    m=r["material"],
                ).one_or_none()
            if old is not None:
                if tuple(old) != (mass, r, False):
                    raise ValueError("Existing mass differs; immutable collision")
                written["mass_rows_already_present"] += 1
            else:
                written["mass_rows_inserted"] += 1
                if apply:
                    q(
                        """INSERT INTO mobius_private.nexon_estimate_mass
                           (bundle_id,scenario_id,material,mass_kg,payload)
                           VALUES(:b,:s,:m,:kg,CAST(:p AS jsonb))""",
                        b=BUNDLE,
                        s=sid,
                        m=r["material"],
                        kg=mass,
                        p=json.dumps(r),
                    )
        results.append(
            {
                "scenario": sid,
                "materials": len(rows),
                "nonzero_rows": sum(Decimal(r["revised_mass_kg"]) > 0 for r in rows),
                "nonzero_unmapped_rows": sum(
                    Decimal(r["revised_mass_kg"]) > 0 and not candidate_codes(r)
                    for r in rows
                ),
                "mass_closure_kg": str(
                    sum(Decimal(r["revised_mass_kg"]) for r in rows) - target
                ),
            }
        )
    if apply:
        counts = q(
            """SELECT
               (SELECT count(*) FROM mobius_private.nexon_estimate_scenario WHERE bundle_id=:b),
               (SELECT count(*) FROM mobius_private.nexon_estimate_mass WHERE bundle_id=:b)""",
            b=BUNDLE,
        ).one()
        if tuple(counts) != (8, 104):
            raise ValueError("Persisted scenario count differs")
    providers = []
    for code in sorted(candidates):
        row = (
            q(
                """SELECT p.id,p.boundary,p.gas_basis,p.gwp_set,p.verification,
                      p.publication_status,
                      (SELECT count(*) FROM mobius.exchange e
                       JOIN mobius.exchange_source es ON es.exchange_id=e.id
                       JOIN mobius.source src ON src.id=es.source_id
                       JOIN mobius.licence l ON l.id=src.licence_id
                       WHERE e.process_id=p.id AND NOT l.may_redistribute_values) AS held_links
               FROM mobius.process p WHERE p.dataset_version_id=:d AND p.code=:c""",
                d=version[0],
                c=code,
            )
            .mappings()
            .one_or_none()
        )
        providers.append(
            {
                "code": code,
                "matched": dict(row) if row else None,
                "production_approved": False,
            }
        )
    return {
        "applied": apply,
        "scenario_count": 8,
        "material_rows": 104,
        "writes": dict(written),
        "scenarios": results,
        "candidate_providers": providers,
        "candidate_dataset": TARGET_VERSION,
        "public_composition_rows_added": 0,
        "production_eligible_added": 0,
        "published": False,
    }


def main():
    from sqlalchemy import create_engine

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--archive",
        type=Path,
        default=Path.home() / "mobius-private" / (ARCHIVE + ".zip"),
    )
    p.add_argument("--confirm-disposable-db", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--validate-only", action="store_true")
    a = p.parse_args()
    groups, closures = load_archive(outside_repo(a.archive))
    if a.validate_only:
        print(
            json.dumps(
                {
                    "scenarios": len(groups),
                    "rows": sum(map(len, groups.values())),
                    "mass_closure_checked": True,
                    "production_eligible": 0,
                }
            )
        )
        return
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if not url or not a.confirm_disposable_db:
        p.error("Explicit database URL and disposable DB confirmation required")
    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.begin() as db:
            result = recover(db, groups, closures, a.apply)
        print(json.dumps(result, indent=2, default=str))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
