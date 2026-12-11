"""Import prepared observations into the private, isolated evidence ledger."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

TARGET = "mobius_evidence_v2_isolated"
BUNDLE = "oem-brochure-pins-20261211"
POLICY = "OEM-BROCHURE-INDIA"
PUBLISHER_HOSTS = {
    "Tata Motors": "smalltrucks.tatamotors.com",
    "Mahindra": "mahindralastmilemobility.com",
}


def ingest(conninfo: str, package: Path, pdf_dir: Path) -> dict:
    config = conninfo_to_dict(conninfo)
    if (
        config.get("host") != "127.0.0.1"
        or config.get("port") != "55441"
        or config.get("dbname") != TARGET
        or set(config) - {"host", "port", "dbname", "user", "password"}
    ):
        raise ValueError("Expected the dedicated loopback evidence-v2 database")
    pins = json.loads((package / "OEM_SOURCE_PINS.json").read_text(encoding="utf-8"))
    sources = {pin["source_key"]: pin for pin in pins}
    if len(sources) != len(pins):
        raise ValueError("Duplicate source key")
    with (package / "OEM_SPEC_OBSERVATIONS_PRIVATE.csv").open(
        newline="", encoding="utf-8-sig"
    ) as handle:
        rows = list(csv.DictReader(handle))
    if len({row["observation_id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate observation key")
    for pin in pins:
        filename = pin["filename"]
        url = urlsplit(pin["source_url_expected"])
        if (
            Path(filename).name != filename
            or pin["policy_candidate"] != POLICY
            or url.scheme != "https"
            or url.netloc != PUBLISHER_HOSTS.get(pin["publisher"])
        ):
            raise ValueError("Invalid OEM pin")
        if (
            hashlib.sha256((pdf_dir / filename).read_bytes()).hexdigest()
            != pin["sha256"]
        ):
            raise ValueError(f"PDF differs from prepared pin: {pin['source_key']}")

    with psycopg.connect(conninfo, row_factory=dict_row) as db:
        if db.execute("SELECT current_database() AS name").fetchone()["name"] != TARGET:
            raise ValueError("Wrong live database")
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (BUNDLE,))
        policy = db.execute(
            """SELECT id, may_store_values, may_transform_values, may_redistribute_values,
                      may_redistribute_documents, attribution
               FROM mobius.licence WHERE code=%s""",
            (POLICY,),
        ).fetchone()
        if policy is None or tuple(
            policy[key]
            for key in (
                "may_store_values",
                "may_transform_values",
                "may_redistribute_values",
                "may_redistribute_documents",
            )
        ) != (True, True, False, False):
            raise ValueError("Current OEM policy does not match local-only approval")

        source_ids = {}
        counts = {
            "sources": 0,
            "source_aliases": 0,
            "observations": 0,
            "observation_aliases": 0,
        }
        for key, pin in sources.items():
            sha = pin["sha256"]
            identity = f"sha256:{sha}"
            source_id = uuid5(NAMESPACE_URL, f"mobius:private-oem:{identity}")
            matches = db.execute(
                "SELECT id FROM mobius_private.evidence_source WHERE document_sha256=%s",
                (sha,),
            ).fetchall()
            if len(matches) > 1:
                raise ValueError(f"Ambiguous existing evidence source: {key}")
            if matches:
                source_id = matches[0]["id"]
            else:
                counts["sources"] += db.execute(
                    """INSERT INTO mobius_private.evidence_source
                         (id,canonical_identity,document_sha256,provenance_status)
                       VALUES (%s,%s,%s,'document_pinned')""",
                    (source_id, identity, sha),
                ).rowcount
            source_ids[key] = source_id
            payload = {
                "filename": pin["filename"],
                "publisher": pin["publisher"],
                "expected_url": pin["source_url_expected"],
                "acquisition": pin["acquisition"],
                "licence_code": POLICY,
                "licence_id": str(policy["id"]),
                "attribution": policy["attribution"],
                "local_private_only": True,
                "no_cloud_or_baseline_activation": True,
            }
            counts["source_aliases"] += db.execute(
                """INSERT INTO mobius_private.evidence_source_alias
                    (bundle_id,source_key,source_id,payload) VALUES (%s,%s,%s,%s)
                    ON CONFLICT (bundle_id,source_key) DO NOTHING""",
                (BUNDLE, key, source_id, Jsonb(payload)),
            ).rowcount
            saved = db.execute(
                """SELECT source_id,payload FROM mobius_private.evidence_source_alias
                   WHERE bundle_id=%s AND source_key=%s""",
                (BUNDLE, key),
            ).fetchone()
            if saved != {"source_id": source_id, "payload": payload}:
                raise ValueError(f"Source alias drift: {key}")

        observations, held, text_records = {}, [], []
        counts["text_mapping_records"] = 0
        for row in rows:
            pin = sources[row["source_key"]]
            record = row["observation_id"]
            page = int(row["pdf_page"])
            if (
                row["source_sha256"] != pin["sha256"]
                or row["source_url"] != pin["source_url_expected"]
                or not 1 <= page <= pin["pages"]
                or row["licence_candidate"] != POLICY
                or row["production_eligible"] != "false"
                or row["cloud_approved"] != "false"
            ):
                raise ValueError(f"Invalid scope or source binding: {record}")
            if row["qualification"] != "PAGE_VERIFIED_CANDIDATE":
                held.append(record)
                continue
            if row["candidate_code"] in {"battery_chemistry", "tyre_spec"}:
                payload = {
                    **row,
                    "local_private_only": True,
                    "no_cloud_or_baseline_activation": True,
                    "mapping_gap": "Text fact has no approved stable variant mapping",
                }
                counts["text_mapping_records"] += db.execute(
                    """INSERT INTO mobius_private.evidence_gap (bundle_id,code,payload)
                       VALUES (%s,%s,%s) ON CONFLICT (bundle_id,code) DO NOTHING""",
                    (BUNDLE, record, Jsonb(payload)),
                ).rowcount
                saved = db.execute(
                    "SELECT payload FROM mobius_private.evidence_gap WHERE bundle_id=%s AND code=%s",
                    (BUNDLE, record),
                ).fetchone()
                if saved != {"payload": payload}:
                    raise ValueError(f"Text mapping record drift: {record}")
                text_records.append(record)
                continue
            value = Decimal(row["value"])
            if not value.is_finite():
                raise ValueError(f"Nonfinite value: {record}")
            payload = {
                **row,
                "local_private_only": True,
                "no_cloud_or_baseline_activation": True,
            }
            fields = ("source_sha256", "variant", "candidate_code", "unit")
            signature = [row[field] for field in fields] + [str(value.normalize())]
            digest = hashlib.sha256(
                json.dumps(signature, ensure_ascii=False).encode()
            ).hexdigest()
            source_id = source_ids[row["source_key"]]
            observation_id = uuid5(NAMESPACE_URL, f"mobius:private-oem:{digest}")
            counts["observations"] += db.execute(
                """INSERT INTO mobius_private.evidence_observation
                    (id,bundle_id,record_id,identity_sha256,source_id,category,scope,powertrain,
                     field,value,unit,locator,evidence_kind,source_check,disposition,payload)
                    VALUES (%s,%s,%s,%s,%s,'vehicle_specification',%s,%s,%s,%s,%s,%s,
                            'manufacturer_declared','prepared_page_checked','private_research',%s)
                    ON CONFLICT (identity_sha256) DO NOTHING""",
                (
                    observation_id,
                    BUNDLE,
                    record,
                    digest,
                    source_id,
                    row["segment"],
                    row["powertrain"],
                    row["candidate_code"],
                    value,
                    row["unit"],
                    f"PDF p.{page}",
                    Jsonb(payload),
                ),
            ).rowcount
            saved = db.execute(
                """SELECT id,source_id,field,value,unit FROM mobius_private.evidence_observation
                   WHERE identity_sha256=%s""",
                (digest,),
            ).fetchone()
            if saved != {
                "id": observation_id,
                "source_id": source_id,
                "field": row["candidate_code"],
                "value": value,
                "unit": row["unit"],
            }:
                raise ValueError(f"Observation drift: {record}")
            counts["observation_aliases"] += db.execute(
                """INSERT INTO mobius_private.evidence_observation_alias
                    (bundle_id,record_id,observation_id,payload) VALUES (%s,%s,%s,%s)
                    ON CONFLICT (bundle_id,record_id) DO NOTHING""",
                (BUNDLE, record, observation_id, Jsonb(payload)),
            ).rowcount
            alias = db.execute(
                """SELECT observation_id,payload FROM mobius_private.evidence_observation_alias
                   WHERE bundle_id=%s AND record_id=%s""",
                (BUNDLE, record),
            ).fetchone()
            if alias != {"observation_id": observation_id, "payload": payload}:
                raise ValueError(f"Observation alias drift: {record}")
            observations[record] = str(observation_id)
        return {
            "database": TARGET,
            "bundle": BUNDLE,
            "licence": POLICY,
            "inserted": counts,
            "sources": {k: str(v) for k, v in source_ids.items()},
            "observation_ids": observations,
            "held": held,
            "text_mapping_records": text_records,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conninfo", required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--pdf-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(ingest(args.conninfo, args.package, args.pdf_dir), indent=2))
