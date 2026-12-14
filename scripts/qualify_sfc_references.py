#!/usr/bin/env python3
"""Source-check the eleven SFC India freight references without production promotion.

The May 2025 original road/rail tables were reviewed. This operation requires
the actual local PDF bytes and exact agreement with the pinned reference plan.
It does not approve a vehicle shipment route, GWP conversion, or redistribution.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import zipfile
from decimal import Decimal
from pathlib import Path

from replay_research import ARCHIVES, outside_repo

ARCHIVE = "MOBIUS_253_NUMERIC_INTEGRATION"
BUNDLE = "all-vehicle-research-v1"
VERSION = "research-reference-253-20261207"
SOURCE_URL = (
    "https://smart-freight-centre-media.s3.amazonaws.com/documents/"
    "India_Default_GHG_Emission_Values_SFC_INDIA_V1_3.pdf"
)
FUELS = (
    "Diesel",
    "Petrol",
    "CNG",
    "Diesel",
    "Diesel",
    "CNG",
    "Diesel",
    "Diesel",
    "Diesel",
    "Diesel",
)


def read_plan(path):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != ARCHIVES[ARCHIVE]:
            raise ValueError("Pinned reference archive mismatch")
    with zipfile.ZipFile(path) as z:
        rows = list(
            csv.DictReader(
                io.StringIO(
                    z.read(ARCHIVE + "/numeric_reference_plan_PRIVATE.csv").decode(
                        "utf-8-sig"
                    )
                )
            )
        )
    rows = sorted(
        (r for r in rows if r["source_key"] == "sfc"), key=lambda r: r["record_id"]
    )
    if [r["record_id"] for r in rows] != [f"R{i:04d}" for i in range(100, 111)]:
        raise ValueError("Unexpected SFC reference identities")
    for r in rows:
        if (
            r["bundle"] != BUNDLE
            or r["resolved_url"] != SOURCE_URL
            or r["unit"] != "kg CO2e/t-km"
            or r["field"] != "freight_wtw"
            or r["production_eligible"] != "false"
            or r["public_redistribution"] != "false"
        ):
            raise ValueError("Unexpected source-plan scope")
    return rows


def extract_pages(pdf):
    return subprocess.run(
        ["pdftotext", "-layout", str(pdf), "-"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.split("\f")


def parse_tables(pages):
    if len([p for p in pages if p.strip()]) != 7:
        raise ValueError("Expected seven-page May 2025 SFC India edition")
    if (
        "India Default GHG Emission Values" not in pages[0]
        or "May 2025" not in pages[0]
    ):
        raise ValueError("Unexpected SFC source title/date")
    road = pages[5]
    rail = pages[3]
    if not all(
        x in road for x in ("WTW", "WTT", "TTW", "Emission", "Commercial", "Trailer")
    ):
        raise ValueError("Road emission table not found")
    # The visual table has ten fuel-labelled rows in the WTW column. Select
    # the last numeric cell only, after the three decimal intensity columns.
    pattern = re.compile(
        r"\b(Diesel|Petrol|CNG)\b.*?(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    matches = pattern.findall(road)
    if tuple(m[0].lower() for m in matches) != tuple(f.lower() for f in FUELS):
        raise ValueError("Road fuel row count/order ambiguous; review original layout")
    if "Rail Emission Intensity Values" not in rail:
        raise ValueError("Rail intensity table not found")
    rail_rows = re.findall(
        r"(?m)^\s*Emission\s+Intensity\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s*$",
        rail,
    )
    if not rail_rows:
        # Support the revised SFC PDF's wrapped row label.
        rail_rows = re.findall(
            r"(?m)^[ \t]*Emission[ \t]+(\d+\.\d+)[ \t]+"
            r"(\d+\.\d+)[ \t]+(\d+\.\d+)[ \t]*\n"
            r"[ \t]*Intensity[ \t]*$",
            rail,
        )
    if not rail_rows:
        rail_rows = re.findall(
            r"(?m)^[ \t]*Emission[ \t]*\n"
            r"[ \t]*Intensity[ \t]+(\d+\.\d+)[ \t]+"
            r"(\d+\.\d+)[ \t]+(\d+\.\d+)[ \t]*$",
            rail,
        )
    if len(rail_rows) != 1:
        raise ValueError("Rail intensity row ambiguous")
    return [Decimal(m[3]) for m in matches] + [Decimal(rail_rows[0][2])]


def qualify(db, rows, values, pdf, apply):
    from sqlalchemy import text

    def q(sql, **kw):
        return db.execute(text(sql), kw)

    q(
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        + ("" if apply else " READ ONLY")
    )
    if apply:
        q("SELECT pg_advisory_xact_lock(hashtext('mobius-reference-253-v1'))")
    with pdf.open("rb") as f:
        pin = hashlib.file_digest(f, "sha256").hexdigest()
    changed = 0
    checked = 0
    source_ids = set()
    for r, expected in zip(rows, values, strict=True):
        if Decimal(r["value"]) != expected:
            raise ValueError(
                "Original table differs from archived reference: " + r["record_id"]
            )
        item = (
            q(
                """SELECT p.id,p.code,p.base_value,p.unit_symbol,p.locator,p.verification,
                      p.assumption_note,p.publication_status,d.status,d.is_synthetic,
                      d.research_reference_only,o.value,o.unit,o.field,o.scope,o.powertrain,
                      o.locator AS original_locator,o.verification AS original_verification,
                      o.production_eligible,l.production_eligible AS link_eligible,
                      l.observation_id,a.observation_id AS alias_observation_id,
                      l.source_check,l.source_resolution,src.id AS source_id,src.url,
                      lic.may_store_values
               FROM mobius_private.reference_parameter_link l
               JOIN mobius.parameter p ON p.id=l.parameter_id
               JOIN mobius.dataset_version d ON d.id=p.dataset_version_id
               JOIN mobius_private.evidence_observation o ON o.id=l.observation_id
               JOIN mobius_private.evidence_observation_alias a
                 ON a.bundle_id=l.bundle_id AND a.record_id=l.record_id
               JOIN mobius_private.evidence_source_alias sa
                 ON sa.bundle_id=l.bundle_id AND sa.source_id=o.source_id AND sa.source_key='sfc'
               JOIN mobius.source src ON src.id=p.source_id
               JOIN mobius.licence lic ON lic.id=src.licence_id
               WHERE d.label=:v AND l.bundle_id=:b AND l.record_id=:r"""
                + (" FOR UPDATE OF p,l" if apply else ""),
                v=VERSION,
                b=BUNDLE,
                r=r["record_id"],
            )
            .mappings()
            .one()
        )
        if (
            item["code"] != r["code"]
            or Decimal(str(item["base_value"])) != expected
            or Decimal(str(item["value"])) != expected
            or item["unit"] != r["unit"]
            or item["unit_symbol"] != r["unit"]
            or item["field"] != r["field"]
            or item["scope"] != r["scope"]
            or (item["powertrain"] or "") != r["powertrain"]
            or item["locator"] != r["source_locator"]
            or item["original_locator"] != r["original_locator"]
            or item["url"] != SOURCE_URL
            or item["source_resolution"] != SOURCE_URL
            or not item["research_reference_only"]
            or item["status"] != "draft"
            or item["publication_status"] != "draft"
            or item["is_synthetic"]
            or item["production_eligible"]
            or item["link_eligible"]
            or item["original_verification"] != "unverified"
            or item["observation_id"] != item["alias_observation_id"]
            or not item["may_store_values"]
        ):
            raise ValueError("Stored original evidence mismatch: " + r["record_id"])
        source_ids.add(item["source_id"])
        note = (
            "SFC India May 2025 default freight table, "
            + r["source_locator"]
            + "; transcription checked against original WTW total. "
            "Default load/empty-running and European WTT uplift; historical mixed rail. "
            "Not a Nexon route or production provider; rights unchanged. PDF SHA-256: "
            + pin
        )
        checked += 1
        if item["verification"] == "verified":
            if item["source_check"] != note or note not in (
                item["assumption_note"] or ""
            ):
                raise ValueError("Unexpected existing qualification")
            continue
        if item["verification"] != "unverified":
            raise ValueError("Unsupported verification state")
        changed += 1
        if apply:
            q(
                """UPDATE mobius.parameter SET verification='verified',
                   assumption_note=concat_ws(' | ',assumption_note,CAST(:n AS text))
                   WHERE id=:id""",
                n=note,
                id=item["id"],
            )
            q(
                """UPDATE mobius_private.reference_parameter_link SET source_check=:n
                   WHERE bundle_id=:b AND record_id=:r""",
                n=note,
                b=BUNDLE,
                r=r["record_id"],
            )
    if len(source_ids) != 1 or checked != 11:
        raise ValueError("Reference source grouping changed")
    sid = next(iter(source_ids))
    pins = (
        q("SELECT sha256 FROM mobius.source_document WHERE source_id=:s", s=sid)
        .scalars()
        .all()
    )
    if pins and pin not in pins:
        raise ValueError("Different original source already registered; review edition")
    if apply and not pins:
        q(
            """INSERT INTO mobius.source_document(source_id,sha256,storage_path,media_type)
               VALUES(:s,:h,:p,'application/pdf')""",
            s=sid,
            h=pin,
            p=str(pdf),
        )
    return {
        "checked": checked,
        "changed" if apply else "eligible": changed,
        "source_sha256": pin,
        "production_eligible": 0,
        "licences_changed": 0,
    }


def main():
    from sqlalchemy import create_engine

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pdf", type=Path, required=True)
    p.add_argument(
        "--archive",
        type=Path,
        default=Path.home() / "mobius-private" / (ARCHIVE + ".zip"),
    )
    p.add_argument("--confirm-disposable-db", action="store_true")
    p.add_argument("--accept-source-checks", action="store_true")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    url = os.environ.get("MOBIUS_DATABASE_URL")
    if (
        not url
        or not a.confirm_disposable_db
        or (a.apply and not a.accept_source_checks)
    ):
        p.error(
            "Explicit research DB and confirmation required; apply requires source-check acceptance"
        )
    pdf = outside_repo(a.pdf)
    rows = read_plan(outside_repo(a.archive))
    values = parse_tables(extract_pages(pdf))
    engine = create_engine(url)
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL required")
        with engine.begin() as db:
            result = qualify(db, rows, values, pdf, a.apply)
        print(json.dumps(result, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
