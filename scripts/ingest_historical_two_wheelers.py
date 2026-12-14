#!/usr/bin/env python3
"""Import pinned Table 1 observations as a draft historical reference cohort."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

TARGET = "mobius_evidence_v2_isolated"
LABEL = "india-2020-literature-two-wheeler-reference-v1"
PDF_SHA = "83d7f69a72e0354c03a71822fc47d14db009197981bc6a091f6c941a38672aa4"
FIELDS = (
    ("kerb_weight_kg", "kerb_weight_kg", "kg"),
    ("battery_capacity_kwh", "battery_capacity_kwh", "kWh"),
    ("range_km", "historical_reported_range_km", "km"),
    ("energy_consumption_wh_km", "historical_reported_energy_wh_per_km", "Wh/km"),
    ("maximum_speed_kmh", "maximum_speed_kmh", "km/h"),
)


def stable_id(key: str):
    return uuid5(NAMESPACE_URL, f"mobius:{LABEL}:{key}")


def ingest(database_url: str, candidates: Path, pdf: Path) -> dict:
    url = make_url(database_url)
    if url.host not in {"127.0.0.1", "localhost", "::1"} or (
        url.port != 55441 or url.database != TARGET or url.query
    ):
        raise ValueError(
            "Expected the dedicated loopback evidence-v2 database on port 55441"
        )
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != PDF_SHA:
        raise ValueError(
            "Historical reference PDF does not match the reviewed source pin"
        )
    page = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "3", "-l", "3", str(pdf), "-"],
        text=True,
    )
    with candidates.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    keys = {(row["make"], row["model"]) for row in rows}
    if len(rows) != 16 or len(keys) != 16:
        raise ValueError("Expected 16 distinct Table 1 electric two-wheelers")
    for row in rows:
        model = row["model"]
        make = row["make"].removesuffix(" Electric")
        pattern = rf"^\s*{re.escape(make + ' ' + model)}\s+([\d.]+)\s+[-–]\s+"
        pattern += r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$"
        matches = re.findall(pattern, page, re.MULTILINE)
        if len(matches) != 1 or tuple(map(Decimal, matches[0])) != tuple(
            Decimal(row[field]) for field, _, _ in FIELDS
        ):
            raise ValueError(
                f"Transcription differs from the pinned table for {make} {model}"
            )
    version = stable_id("dataset")
    db_engine = create_engine(url)
    try:
        with db_engine.begin() as db:
            if db.execute(text("SELECT current_database()")).scalar_one() != TARGET:
                raise ValueError("Wrong historical reference import target")
            db.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:label))"), {"label": LABEL}
            )
            source = db.execute(
                text("""
                SELECT s.id FROM mobius.source s JOIN mobius.licence l ON l.id=s.licence_id
                JOIN mobius.source_document d ON d.source_id=s.id
                WHERE s.citation_key='abdul-manan-natcomm-2022' AND d.sha256=:sha
                  AND l.may_store_values AND l.code='NATURE-CC-BY-4.0'
            """),
                {"sha": PDF_SHA},
            ).scalar_one()
            existing = db.execute(
                text("""
                SELECT id FROM mobius.dataset_version WHERE label=:label
            """),
                {"label": LABEL},
            ).scalar_one_or_none()
            if existing is None:
                db.execute(
                    text("""
                    INSERT INTO mobius.dataset_version
                        (id,label,status,parent_id,research_reference_only,change_log)
                    VALUES (:id,:label,'draft',
                        (SELECT id FROM mobius.dataset_version
                         WHERE label='india-2020-literature-vehicle-reference-v1'),false,
                        'Table 1 2020 historical BEV reference cohort. No product-system pins.')
                """),
                    {"id": version, "label": LABEL},
                )
            elif existing != version:
                raise ValueError("Existing historical dataset identity differs")
            for row in rows:
                identity = f"{row['make']}:{row['model']}"
                variant = stable_id(identity)
                if existing is None:
                    db.execute(
                        text("""
                        INSERT INTO mobius.vehicle_variant
                            (id,dataset_version_id,subcategory_code,powertrain_code,make,model,
                             variant,source_id,source_locator,draft_data_status)
                        VALUES (:id,:dv,:subcategory,'BEV',:make,:model,
                            '2020 literature reference',:source,'PDF p.3 Table 1',
                            'partial_specification')
                    """),
                        {
                            "id": variant,
                            "dv": version,
                            "subcategory": row["proposed_subcategory"],
                            "make": row["make"],
                            "model": row["model"],
                            "source": source,
                        },
                    )
                for field, code, unit in FIELDS:
                    values = {
                        "id": stable_id(f"{identity}:{code}"),
                        "v": variant,
                        "code": code,
                        "unit": unit,
                        "value": Decimal(row[field]),
                        "source": source,
                    }
                    if existing is None:
                        db.execute(
                            text("""
                            INSERT INTO mobius.vehicle_specification
                                (id,variant_id,code,value,unit_symbol,source_id,locator,quality,
                                 evidence_class,source_observation_status,evidence_grade)
                            VALUES (:id,:v,:code,:value,:unit,:source,'PDF p.3 Table 1',
                                jsonb_build_object('proxy',1), 'estimated','source_observation_verified',
                                'historical_literature_proxy')
                        """),
                            values,
                        )
                    elif not db.execute(
                        text("""
                        SELECT EXISTS (SELECT 1 FROM mobius.vehicle_specification
                            WHERE id=:id AND variant_id=:v AND code=:code AND value=:value
                              AND unit_symbol=:unit AND source_id=:source)
                    """),
                        values,
                    ).scalar_one():
                        raise ValueError(
                            f"Existing historical record differs: {identity} {code}"
                        )
            return {
                "dataset_id": str(version),
                "label": LABEL,
                "source_sha256": PDF_SHA,
                "identities_inserted": 16 if existing is None else 0,
                "specifications_inserted": 80 if existing is None else 0,
                "pairs": sorted({row["proposed_subcategory"] + "/BEV" for row in rows}),
            }
    finally:
        db_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--candidates", required=True, type=Path)
    parser.add_argument("--pdf", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(ingest(args.database_url, args.candidates, args.pdf), indent=2))
