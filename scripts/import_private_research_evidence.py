"""Load the two vehicle research ledgers and prior reference index into private PostgreSQL.

No row is made calculation-ready or inserted into public scientific tables. The
disposition CSV contains identifiers and decisions, never numerical values.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import create_engine, text

NAMESPACE = UUID("8c728f64-034c-51f9-a92a-ecfd3a87c277")
STAGES = {
    "materials",
    "components",
    "assembly",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
}
BUNDLE_OLD = "all-vehicle-research-v1"
BUNDLE_DELTA = "all-vehicle-research-delta-02"
BUNDLE_REF = "track13-private-reference-v1"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def verify_manifest(root: Path) -> None:
    manifest = root / "SHA256SUMS.txt"
    if not manifest.is_file():
        raise ValueError(f"missing research manifest: {root}")
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, name = line.split(maxsplit=1)
        relative = Path(name.lstrip("* "))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("unsafe research manifest path")
        actual = hashlib.sha256((root / relative).read_bytes()).hexdigest()
        if actual != expected.lower():
            raise ValueError(f"research checksum mismatch: {relative}")


def number(value: str) -> Decimal:
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("invalid numerical evidence") from exc
    if not result.is_finite():
        raise ValueError("non-finite numerical evidence")
    return result


def identity(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def checked_insert(db, table: str, key: dict[str, Any], values: dict[str, Any]) -> None:
    predicate = " AND ".join(f"{column}=:{column}" for column in key)
    existing = (
        db.execute(text(f"SELECT * FROM mobius_private.{table} WHERE {predicate}"), key)
        .mappings()
        .first()
    )
    if existing is not None:
        for column, expected in values.items():
            actual = existing[column]
            if column == "payload":
                expected = json.loads(expected)
            if column == "value":
                actual = Decimal(actual)
            if actual != expected:
                raise ValueError(f"immutable private {table} conflict: {key}")
        return
    data = {**key, **values}
    columns = ", ".join(data)
    placeholders = ", ".join(
        f"CAST(:{column} AS jsonb)" if column == "payload" else f":{column}"
        for column in data
    )
    db.execute(
        text(f"INSERT INTO mobius_private.{table} ({columns}) VALUES ({placeholders})"),
        data,
    )


def source_identity(url: str, source_key: str) -> str:
    if url and not url.startswith("https://"):
        raise ValueError(f"non-HTTPS source URL: {source_key}")
    return f"url:{url}" if url else f"unresolved-key:{source_key}"


def register_source(
    db,
    bundle: str,
    key: str,
    url: str,
    payload: dict[str, Any],
    sha256: str = "",
) -> UUID:
    canonical = source_identity(url, key)
    if sha256 and (
        len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256)
    ):
        raise ValueError(f"invalid source fingerprint: {key}")
    matches = (
        db.execute(text("SELECT id FROM mobius.source WHERE url=:url"), {"url": url})
        .scalars()
        .all()
        if url
        else []
    )
    source_id = uuid5(NAMESPACE, canonical)
    # Preserve the recorded association at first ingestion; registering another
    # source later must not change immutable original evidence or break reruns.
    previous = (
        db.execute(
            text(
                "SELECT public_source_id FROM mobius_private.evidence_source WHERE id=:id"
            ),
            {"id": source_id},
        )
        .mappings()
        .one_or_none()
    )
    public_source_id = (
        previous["public_source_id"]
        if previous is not None
        else matches[0]
        if len(matches) == 1
        else None
    )
    checked_insert(
        db,
        "evidence_source",
        {"id": source_id},
        {
            "canonical_identity": canonical,
            "url": url or None,
            "public_source_id": public_source_id,
            "document_sha256": sha256 or None,
            "provenance_status": "document_pinned"
            if sha256
            else "unfingerprinted"
            if url
            else "source_key_only",
        },
    )
    checked_insert(
        db,
        "evidence_source_alias",
        {"bundle_id": bundle, "source_key": key},
        {"source_id": source_id, "payload": json.dumps(payload, sort_keys=True)},
    )
    return source_id


def classify_old(row: dict[str, str]) -> tuple[str, str | None]:
    match row["evidence_kind"]:
        case "manufacturer_declared":
            return "vehicle_specification", None
        case "published_factor":
            if row["field"] != "freight_wtw" or row["unit"] != "kg CO2e/t-km":
                raise ValueError(f"unexpected published factor: {row['record_id']}")
            return "freight_factor", "distribution"
        case "study_assumption":
            return "scenario_parameter", "use"
        case _:
            raise ValueError(f"unknown evidence kind: {row['record_id']}")


def classify_delta(row: dict[str, str]) -> str:
    stage, unit = row["stage"], row["unit"]
    if stage not in STAGES:
        raise ValueError(f"unknown lifecycle stage: {row['record_id']}")
    if row["source_id"] == "cea_v22_guide":
        if unit != "kg CO2/kWh" or stage != "use":
            raise ValueError("CEA cross-check unit or boundary changed")
        return "physical_emission_factor"
    if row["field"] == "plantation_sequestration":
        return "scenario_parameter"  # Separate credit, never a gross production factor.
    return {
        "end_of_life": "end_of_life_evidence",
        "maintenance": "maintenance_evidence",
        "assembly": "assembly_evidence",
        "components": "component_inventory",
        "use": "scenario_parameter",
        "materials": "physical_emission_factor"
        if "CO2" in unit
        else "material_inventory",
    }[stage]


def classify_reference(group: str, unit: str) -> tuple[str, str]:
    if group == "recovered_auxiliary":
        return "battery_inventory", "components"
    if group in {"recovered_fluid", "01_tyre_screening.csv"}:
        return "maintenance_evidence", "maintenance"
    if group == "02_freight_candidates.csv":
        return "freight_factor", "distribution"
    if group == "new_material_candidates_PRIVATE.csv":
        return "physical_emission_factor", "materials"
    if group == "prior_numeric_reference_candidates.csv":
        return (
            "physical_emission_factor" if "CO2" in unit else "scenario_parameter"
        ), "use"
    raise ValueError(f"unknown private reference group: {group}")


def cea_match(
    db, row: dict[str, str], value: Decimal, dataset_version_id: UUID | None = None
) -> UUID:
    suffix = (
        "excl-imports"
        if row["field"] == "weighted_average_excl_imports"
        else "incl-imports"
    )
    code = f"grid-cea-v22-fy{row['scope']}-{suffix}"
    matches = (
        db.execute(
            text("""
            SELECT p.id, p.boundary, p.gas_basis, x.amount, u.symbol,
                   ref_u.symbol AS reference_unit
            FROM mobius.process p
            JOIN mobius.exchange x ON x.process_id=p.id
              AND x.is_elementary AND x.flow_code='co2_fossil_air'
            JOIN mobius.unit u ON u.id=x.unit_id
            JOIN mobius.exchange ref ON ref.process_id=p.id AND ref.is_reference
            JOIN mobius.unit ref_u ON ref_u.id=ref.unit_id
            WHERE p.code=:code
              AND (CAST(:version AS uuid) IS NULL OR p.dataset_version_id=CAST(:version AS uuid))
        """),
            {"code": code, "version": dataset_version_id},
        )
        .mappings()
        .all()
    )
    if (
        not matches
        and suffix == "incl-imports"
        and row["scope"] in {"2024-25", "2025-26"}
    ):
        matches = (
            db.execute(
                text("""
                SELECT p.id, p.boundary, p.gas_basis, x.amount, u.symbol,
                       ref_u.symbol AS reference_unit
                FROM mobius.process p
                JOIN mobius.exchange x ON x.process_id=p.id
                  AND x.is_elementary AND x.flow_code='co2_fossil_air'
                JOIN mobius.unit u ON u.id=x.unit_id
                JOIN mobius.exchange ref ON ref.process_id=p.id AND ref.is_reference
                JOIN mobius.unit ref_u ON ref_u.id=ref.unit_id
                WHERE p.code=:code
                  AND (CAST(:version AS uuid) IS NULL OR p.dataset_version_id=CAST(:version AS uuid))
            """),
                {
                    "code": f"grid-cea-v22-fy{row['scope']}",
                    "version": dataset_version_id,
                },
            )
            .mappings()
            .all()
        )
    if len(matches) != 1:
        raise ValueError(f"CEA full-precision process missing or ambiguous: {code}")
    item = matches[0]
    if (
        str(item["boundary"]) != "combustion_only"
        or str(item["gas_basis"]) != "co2"
        or item["symbol"] != "kg"
        or item["reference_unit"] != "kWh"
        or abs(Decimal(str(item["amount"])) - value) > Decimal("0.0005")
    ):
        raise ValueError(f"CEA cross-check mismatch: {code}")
    return item["id"]


def store_observation(
    db,
    bundle: str,
    record_id: str,
    source_id: UUID,
    category: str,
    stage: str | None,
    scope: str,
    powertrain: str | None,
    field: str,
    value: Decimal,
    unit: str,
    locator: str | None,
    method_boundary: str | None,
    evidence_kind: str,
    source_check: str,
    disposition: str,
    matched_process_id: UUID | None,
    payload: dict[str, Any],
) -> None:
    if not field or not unit or not scope or not value.is_finite():
        raise ValueError(f"incomplete research observation: {bundle}/{record_id}")
    fingerprint = identity(
        [
            str(source_id),
            scope,
            powertrain or "",
            stage or "",
            field,
            unit,
            locator or "",
        ]
    )
    existing = (
        db.execute(
            text(
                "SELECT * FROM mobius_private.evidence_observation WHERE identity_sha256=:sha"
            ),
            {"sha": fingerprint},
        )
        .mappings()
        .first()
    )
    if existing is not None and Decimal(existing["value"]) != value:
        raise ValueError(
            f"conflicting value for duplicate evidence: {bundle}/{record_id}"
        )
    observation_id = (
        existing["id"] if existing else uuid5(NAMESPACE, f"observation:{fingerprint}")
    )
    values = {
        "bundle_id": bundle,
        "record_id": record_id,
        "identity_sha256": fingerprint,
        "source_id": source_id,
        "category": category,
        "stage": stage,
        "scope": scope,
        "powertrain": powertrain,
        "field": field,
        "value": value,
        "unit": unit,
        "locator": locator,
        "method_boundary": method_boundary,
        "evidence_kind": evidence_kind,
        "source_check": source_check,
        "verification": "unverified",
        "publication_status": "draft",
        "production_eligible": False,
        "disposition": disposition,
        "matched_process_id": matched_process_id,
        "payload": json.dumps(payload, sort_keys=True),
    }
    if existing is None or (existing["bundle_id"], existing["record_id"]) == (
        bundle,
        record_id,
    ):
        checked_insert(
            db,
            "evidence_observation",
            {"id": observation_id},
            values,
        )
    elif any(
        existing[key] != values[key]
        for key in (
            "source_id",
            "category",
            "stage",
            "scope",
            "powertrain",
            "field",
            "unit",
            "locator",
        )
    ):
        raise ValueError(f"incompatible duplicate evidence: {bundle}/{record_id}")
    checked_insert(
        db,
        "evidence_observation_alias",
        {"bundle_id": bundle, "record_id": record_id},
        {
            "observation_id": observation_id,
            "payload": json.dumps(payload, sort_keys=True),
        },
    )


def reference_sources(paths: list[Path]) -> dict[str, list[str]]:
    urls: dict[str, list[str]] = {}
    for path in paths:
        if not path.exists():
            continue
        for row in read_csv(path):
            key = row.get("source_id") or row.get("id")
            if key and row.get("url"):
                choices = urls.setdefault(key, [])
                if row["url"] not in choices:
                    choices.append(row["url"])
    return urls


def ingest(
    database_url: str,
    old_root: Path,
    delta_root: Path,
    reference_sqlite: Path,
    source_registers: list[Path],
    report_out: Path,
    scientific_version: str | None = None,
) -> dict[str, Any]:
    verify_manifest(old_root)
    verify_manifest(delta_root)
    old_sources = read_csv(old_root / "01_sources.csv")
    old_rows = read_csv(old_root / "02_numeric_evidence_PRIVATE.csv")
    old_coverage = read_csv(old_root / "03_subtype_coverage.csv")
    old_gaps = read_csv(old_root / "04_nexon_exact_gaps.csv")
    delta_sources = read_csv(delta_root / "01_sources.csv")
    delta_rows = read_csv(delta_root / "02_numeric_delta_PRIVATE.csv")
    delta_coverage = read_csv(delta_root / "03_updated_coverage.csv")
    delta_gaps = read_csv(delta_root / "04_remaining_gaps.csv")
    if tuple(
        map(
            len,
            (
                old_sources,
                old_rows,
                old_coverage,
                old_gaps,
                delta_sources,
                delta_rows,
                delta_coverage,
                delta_gaps,
            ),
        )
    ) != (41, 203, 161, 13, 13, 89, 161, 13):
        raise ValueError("research package counts changed")
    with sqlite3.connect(reference_sqlite) as reference_db:
        references = reference_db.execute(
            "SELECT group_id,candidate_id,value_decimal,unit,payload FROM private_reference"
        ).fetchall()
    if len(references) != 37:
        raise ValueError("private reference index count changed")
    known_urls = reference_sources(source_registers)
    engine = create_engine(database_url)
    if engine.dialect.name != "postgresql":
        raise ValueError("disposable PostgreSQL required")
    with engine.begin() as db:
        if (
            db.execute(
                text("SELECT to_regclass('mobius_private.evidence_observation')")
            ).scalar_one()
            is None
        ):
            raise ValueError("apply migration 0015 first")
        db.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtext('private-research-evidence-v1'))"
            )
        )
        version_id = None
        if scientific_version is not None:
            version_id = db.execute(
                text("SELECT id FROM mobius.dataset_version WHERE label=:label"),
                {"label": scientific_version},
            ).scalar_one()
        source_ids: dict[tuple[str, str], UUID] = {}
        for bundle, sources in (
            (BUNDLE_OLD, old_sources),
            (BUNDLE_DELTA, delta_sources),
        ):
            for row in sources:
                key = row["source_id"]
                source_ids[bundle, key] = register_source(
                    db, bundle, key, row["url"], row, row.get("sha256", "")
                )
        for row in old_rows:
            if (
                row["production_eligible"] != "false"
                or row["verification"] != "unverified"
                or row["publication_status"] != "draft"
            ):
                raise ValueError(f"unexpected eligibility: {row['record_id']}")
            category, stage = classify_old(row)
            store_observation(
                db,
                BUNDLE_OLD,
                row["record_id"],
                source_ids[BUNDLE_OLD, row["source_id"]],
                category,
                stage,
                row["scope"],
                row["powertrain"],
                row["field"],
                number(row["value"]),
                row["unit"],
                row["locator"],
                None,
                row["evidence_kind"],
                row["source_check"],
                "private_research",
                None,
                row,
            )
        for row in delta_rows:
            if (
                row["production_eligible"] != "false"
                or row["verification"] != "unverified"
                or row["publication_status"] != "draft"
            ):
                raise ValueError(f"unexpected eligibility: {row['record_id']}")
            value = number(row["value"])
            crosscheck = row["source_id"] == "cea_v22_guide"
            matched = cea_match(db, row, value, version_id) if crosscheck else None
            store_observation(
                db,
                BUNDLE_DELTA,
                row["record_id"],
                source_ids[BUNDLE_DELTA, row["source_id"]],
                classify_delta(row),
                row["stage"],
                row["scope"],
                None,
                row["field"],
                value,
                row["unit"],
                row["locator"],
                row["method_boundary"],
                row["evidence_kind"],
                row["source_check"],
                "existing_full_precision_crosscheck"
                if crosscheck
                else "private_research",
                matched,
                row,
            )
        for group, candidate_id, raw_value, unit, raw_payload in references:
            payload = json.loads(raw_payload)
            if str(
                payload.get(
                    "production_eligible", payload.get("production_approved", "False")
                )
            ).lower() not in {"false", "0"}:
                raise ValueError(
                    f"unexpected private reference approval: {candidate_id}"
                )
            key = (
                payload.get("source_id")
                or payload.get("source")
                or payload.get("factor_url")
                or payload.get("candidate")
                or group
            )
            source_urls = known_urls.get(key, [])
            url = (
                source_urls[-1]
                if source_urls
                else (key if str(key).startswith("https://") else "")
            )
            source_id = register_source(
                db,
                BUNDLE_REF,
                str(key),
                url,
                {
                    "source_key": key,
                    "url": url,
                    "other_document_urls": source_urls[:-1],
                },
            )
            category, stage = classify_reference(group, unit)
            store_observation(
                db,
                BUNDLE_REF,
                f"{group}:{candidate_id}",
                source_id,
                category,
                stage,
                str(
                    payload.get("material")
                    or payload.get("transport_class")
                    or payload.get("powertrain")
                    or group
                ),
                payload.get("powertrain"),
                str(payload.get("quantity") or candidate_id),
                number(raw_value),
                unit,
                payload.get("locator") or payload.get("schedule_locator"),
                payload.get("boundary") or payload.get("method"),
                group,
                str(payload.get("status") or "private_reference"),
                "source_required" if not url else "private_research",
                None,
                payload,
            )
        for bundle, coverage in (
            (BUNDLE_OLD, old_coverage),
            (BUNDLE_DELTA, delta_coverage),
        ):
            for row in coverage:
                if row["production_eligible"] != "false" or row["stage"] not in STAGES:
                    raise ValueError("ineligible or invalid coverage row")
                current = db.execute(
                    text(
                        "SELECT functional_unit FROM mobius.subcategory WHERE code=:code"
                    ),
                    {"code": row["subcategory_code"]},
                ).scalar_one()
                if current != row["functional_unit"]:
                    raise ValueError(
                        f"functional-unit mismatch: {row['subcategory_code']}"
                    )
                checked_insert(
                    db,
                    "evidence_coverage",
                    {
                        "bundle_id": bundle,
                        "subcategory_code": row["subcategory_code"],
                        "stage": row["stage"],
                    },
                    {
                        "functional_unit": current,
                        "payload": json.dumps(row, sort_keys=True),
                    },
                )
        for bundle, gaps in ((BUNDLE_OLD, old_gaps), (BUNDLE_DELTA, delta_gaps)):
            for row in gaps:
                checked_insert(
                    db,
                    "evidence_gap",
                    {"bundle_id": bundle, "code": row["code"]},
                    {"payload": json.dumps(row, sort_keys=True)},
                )
        results = {
            "sources": db.execute(
                text("SELECT count(*) FROM mobius_private.evidence_source")
            ).scalar_one(),
            "source_aliases": db.execute(
                text("SELECT count(*) FROM mobius_private.evidence_source_alias")
            ).scalar_one(),
            "observations": db.execute(
                text("SELECT count(*) FROM mobius_private.evidence_observation")
            ).scalar_one(),
            "observation_aliases": db.execute(
                text("SELECT count(*) FROM mobius_private.evidence_observation_alias")
            ).scalar_one(),
            "coverage": db.execute(
                text("SELECT count(*) FROM mobius_private.evidence_coverage")
            ).scalar_one(),
            "gaps": db.execute(
                text("SELECT count(*) FROM mobius_private.evidence_gap")
            ).scalar_one(),
        }
        disposition = (
            db.execute(
                text("""
            SELECT a.bundle_id,a.record_id,o.category,o.disposition,
                   s.provenance_status,o.matched_process_id
            FROM mobius_private.evidence_observation_alias a
            JOIN mobius_private.evidence_observation o ON o.id=a.observation_id
            JOIN mobius_private.evidence_source s ON s.id=o.source_id
            ORDER BY a.bundle_id,a.record_id
        """)
            )
            .mappings()
            .all()
        )
    report_out.parent.mkdir(parents=True, exist_ok=True)
    with report_out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "bundle",
                "record_id",
                "category",
                "disposition",
                "source_status",
                "matched_process_id",
            )
        )
        for row in disposition:
            writer.writerow(
                tuple(
                    str(row[key] or "")
                    for key in (
                        "bundle_id",
                        "record_id",
                        "category",
                        "disposition",
                        "provenance_status",
                        "matched_process_id",
                    )
                )
            )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--all-root", type=Path, required=True)
    parser.add_argument("--delta-root", type=Path, required=True)
    parser.add_argument("--reference-sqlite", type=Path, required=True)
    parser.add_argument("--source-register", type=Path, action="append", default=[])
    parser.add_argument("--report-out", type=Path, required=True)
    parser.add_argument(
        "--scientific-version", help="Exact dataset label for CEA cross-checks"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            ingest(
                args.database_url,
                args.all_root,
                args.delta_root,
                args.reference_sqlite,
                args.source_register,
                args.report_out,
                args.scientific_version,
            )
        )
    )
