"""Idempotent ingestion of incomplete, source-linked draft vehicle identities.

This path intentionally has no composition or product-system inputs. Complete
vehicles continue through vehicle_ingest.py and its strict mass-balance checks.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, create_engine, text

from app.provenance.ids import mobius_uuid5
from app.provenance.snapshot import canonical_json


class PartialSpecification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    value: float = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1)
    source_citation: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    quality: dict[str, Any]

    @model_validator(mode="after")
    def draft_only(self) -> PartialSpecification:
        if (
            self.quality.get("verification") != "unverified"
            or self.quality.get("publication_status") != "draft"
        ):
            raise ValueError("partial specifications must remain unverified drafts")
        return self


class PartialVehicle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_code: str = Field(min_length=1)
    variant_uuid: UUID
    dataset_version: str = Field(min_length=1)
    synthetic: bool = False
    subcategory_code: str = Field(min_length=1)
    powertrain_code: str = Field(min_length=1)
    make: str = Field(min_length=1)
    model: str = Field(min_length=1)
    variant: str = Field(min_length=1)
    model_year: int | None = None
    matched_pair_group: str | None = None
    source_citation: str = Field(min_length=1)
    inventory_status: str = "metadata_only_rights_hold"
    calculation_ready: bool = False
    kerb_weight_kg: float | None = None
    specifications: list[PartialSpecification] = Field(default_factory=list)
    composition: list[Any] = Field(default_factory=list)
    product_system: None = None
    quality: dict[str, str]
    licence: str = Field(min_length=1)

    @model_validator(mode="after")
    def incomplete_and_draft(self) -> PartialVehicle:
        expected = mobius_uuid5(
            f"variant:{self.dataset_version}:{self.make}:{self.model}:"
            f"{self.variant}:{self.powertrain_code}:{self.model_year}"
        )
        if self.variant_uuid != expected:
            raise ValueError(
                f"variant UUID differs from deterministic convention: {self.variant_code}"
            )
        if (
            self.synthetic
            or self.calculation_ready
            or self.kerb_weight_kg is not None
            or self.composition
        ):
            raise ValueError(
                "partial vehicle cannot carry mass, composition or calculation-ready status"
            )
        if (
            self.quality.get("verification") != "unverified"
            or self.quality.get("publication_status") != "draft"
        ):
            raise ValueError("partial vehicle must remain an unverified draft")
        if len({item.code for item in self.specifications}) != len(self.specifications):
            raise ValueError("duplicate specification codes")
        expected_status = (
            "partial_specification" if self.specifications else "metadata_only_rights_hold"
        )
        if self.inventory_status != expected_status:
            raise ValueError("partial vehicle status does not match specification content")
        return self


def _load_yaml(path: Path) -> list[dict[str, Any]]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError(f"expected a YAML list: {path}")
    return value


def _register_vehicle_sources(
    db: Connection, sources: list[dict[str, Any]], licences: list[dict[str, Any]]
) -> dict[str, tuple[UUID, bool, str]]:
    for item in licences:
        code = item["code"]
        existing = (
            db.execute(
                text("SELECT id, may_redistribute_values FROM mobius.licence WHERE code = :code"),
                {"code": code},
            )
            .mappings()
            .first()
        )
        if existing is None:
            db.execute(
                text("""
                    INSERT INTO mobius.licence
                      (id, code, original_licence, may_store_values, may_transform_values,
                       may_redistribute_values, may_redistribute_documents, attribution,
                       reviewed_on, notes)
                    VALUES (:id, :code, :original, :store, :transform, :redistribute,
                            :documents, :attribution, :reviewed, :notes)
                """),
                {
                    "id": mobius_uuid5(f"licence:{code}"),
                    "code": code,
                    "original": item["original_licence"],
                    "store": item["may_store_values"],
                    "transform": item["may_transform_values"],
                    "redistribute": item["may_redistribute_values"],
                    "documents": item["may_redistribute_documents"],
                    "attribution": item["attribution"],
                    "reviewed": item["reviewed_on"],
                    "notes": item.get("notes"),
                },
            )
        elif bool(existing["may_redistribute_values"]) != bool(item["may_redistribute_values"]):
            raise ValueError(f"licence permission conflict: {code}")

    result = {}
    for item in sources:
        key, licence_code = item["citation_key"], item["licence"]
        existing = (
            db.execute(
                text("""
                SELECT s.id, l.code AS licence_code, l.may_redistribute_values
                FROM mobius.source s JOIN mobius.licence l ON l.id = s.licence_id
                WHERE s.citation_key = :key
            """),
                {"key": key},
            )
            .mappings()
            .first()
        )
        if existing is None:
            licence = (
                db.execute(
                    text(
                        "SELECT id, may_redistribute_values FROM mobius.licence WHERE code = :code"
                    ),
                    {"code": licence_code},
                )
                .mappings()
                .first()
            )
            if licence is None:
                raise ValueError(f"unknown licence {licence_code} for source {key}")
            source_id = mobius_uuid5(f"source:{key}")
            db.execute(
                text("""
                    INSERT INTO mobius.source
                      (id, citation_key, title, publisher, source_type, edition, url,
                       licence_id, accessed_on)
                    VALUES (:id, :key, :title, :publisher,
                            CAST(:source_type AS mobius.source_type), :edition, :url,
                            :licence, :accessed)
                """),
                {
                    "id": source_id,
                    "key": key,
                    "title": item["title"],
                    "publisher": item.get("publisher"),
                    "source_type": item["source_type"],
                    "edition": item.get("edition"),
                    "url": item.get("url"),
                    "licence": licence["id"],
                    "accessed": item.get("accessed_on"),
                },
            )
            result[key] = (source_id, bool(licence["may_redistribute_values"]), licence_code)
        else:
            if existing["licence_code"] != licence_code:
                raise ValueError(f"source licence conflict: {key}")
            result[key] = (existing["id"], bool(existing["may_redistribute_values"]), licence_code)
    return result


def ingest_partial_vehicles(
    db: Connection,
    records: list[PartialVehicle],
    source_registry: dict[str, tuple[UUID, bool, str]],
) -> tuple[int, int]:
    if not records:
        raise ValueError("no partial vehicles supplied")
    labels = {record.dataset_version for record in records}
    if len(labels) != 1:
        raise ValueError("partial vehicles require one dedicated draft version")
    label = labels.pop()
    version_id = mobius_uuid5(f"dataset_version:{label}")
    db.execute(
        text("""
            INSERT INTO mobius.dataset_version (id, label, status, is_synthetic, change_log)
            VALUES (:id, :label, 'draft', false, 'Partial vehicle metadata; not calculation-ready')
            ON CONFLICT (label) DO NOTHING
        """),
        {"id": version_id, "label": label},
    )
    version = (
        db.execute(
            text(
                "SELECT id, status, is_synthetic FROM mobius.dataset_version "
                "WHERE label = :label FOR UPDATE"
            ),
            {"label": label},
        )
        .mappings()
        .one()
    )
    if version["status"] != "draft" or version["is_synthetic"]:
        raise ValueError("partial vehicle ingestion requires a non-synthetic draft version")
    if any(record.variant_code != record.variant_code.lower() for record in records):
        raise ValueError("variant codes must be canonical lowercase")
    if len({record.variant_uuid for record in records}) != len(records):
        raise ValueError("duplicate variant IDs")
    spec_count = 0
    for record in records:
        source = source_registry.get(record.source_citation)
        if source is None or source[2] != record.licence:
            raise ValueError(f"unresolved vehicle source or licence: {record.variant_code}")
        valid_pair = db.execute(
            text("""
                SELECT 1 FROM mobius.category_powertrain
                WHERE subcategory_code = :sub AND powertrain_code = :powertrain
            """),
            {"sub": record.subcategory_code, "powertrain": record.powertrain_code},
        ).scalar_one_or_none()
        if valid_pair is None:
            raise ValueError(f"unsupported category/powertrain: {record.variant_code}")
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_variant
                  (id, dataset_version_id, subcategory_code, powertrain_code,
                   make, model, variant, model_year, kerb_weight_kg,
                   source_id, draft_data_status)
                VALUES (:id, :version, :sub, :powertrain, :make, :model,
                        :variant, :year, NULL, :source, :draft_status)
                ON CONFLICT (id) DO NOTHING
            """),
            {
                "id": record.variant_uuid,
                "version": version["id"],
                "sub": record.subcategory_code,
                "powertrain": record.powertrain_code,
                "make": record.make,
                "model": record.model,
                "variant": record.variant,
                "year": record.model_year,
                "source": source[0],
                "draft_status": record.inventory_status,
            },
        )
        existing = (
            db.execute(
                text("""
                SELECT dataset_version_id, source_id, draft_data_status
                FROM mobius.vehicle_variant WHERE id = :id
            """),
                {"id": record.variant_uuid},
            )
            .mappings()
            .one()
        )
        if (
            existing["dataset_version_id"] != version["id"]
            or existing["source_id"] != source[0]
            or existing["draft_data_status"] != record.inventory_status
        ):
            raise ValueError(f"existing vehicle differs from partial draft: {record.variant_code}")
        for specification in record.specifications:
            spec_source = source_registry.get(specification.source_citation)
            if spec_source is None or not spec_source[1]:
                raise ValueError(
                    f"specification source cannot redistribute values: {record.variant_code}"
                )
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_specification
                      (variant_id, code, value, unit_symbol, source_id, locator, quality)
                    VALUES (:variant, :code, :value, :unit, :source, :locator,
                            CAST(:quality AS jsonb))
                    ON CONFLICT (variant_id, code) DO NOTHING
                """),
                {
                    "variant": record.variant_uuid,
                    "code": specification.code,
                    "value": specification.value,
                    "unit": specification.unit,
                    "source": spec_source[0],
                    "locator": specification.locator,
                    "quality": canonical_json(specification.quality),
                },
            )
            persisted = (
                db.execute(
                    text("""
                    SELECT value, unit_symbol, source_id, locator, quality
                    FROM mobius.vehicle_specification
                    WHERE variant_id = :variant AND code = :code
                """),
                    {"variant": record.variant_uuid, "code": specification.code},
                )
                .mappings()
                .one()
            )
            if (
                float(persisted["value"]) != specification.value
                or persisted["unit_symbol"] != specification.unit
                or persisted["source_id"] != spec_source[0]
                or persisted["locator"] != specification.locator
                or persisted["quality"] != specification.quality
            ):
                raise ValueError(
                    f"existing specification conflicts: {record.variant_code}/{specification.code}"
                )
            spec_count += 1
    return len(records), spec_count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("MOBIUS_DATABASE_URL"))
    parser.add_argument(
        "--variants-dir",
        type=Path,
        default=Path("data/staging/antigravity-expansion/vehicles/variants"),
    )
    parser.add_argument(
        "--sources",
        type=Path,
        default=Path("data/staging/antigravity-expansion/vehicles/vehicle_sources_expansion.yaml"),
    )
    parser.add_argument(
        "--scientific-sources",
        type=Path,
        default=Path("data/staging/antigravity-expansion/sources_expansion.yaml"),
    )
    parser.add_argument(
        "--licences",
        type=Path,
        default=Path("data/staging/antigravity-expansion/licences_expansion.yaml"),
    )
    args = parser.parse_args()
    if not args.database_url:
        parser.error("--database-url or MOBIUS_DATABASE_URL is required")
    records = [
        PartialVehicle.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted(args.variants_dir.rglob("*.yaml"))
    ]
    engine = create_engine(args.database_url)
    try:
        with engine.begin() as db:
            registry = _register_vehicle_sources(
                db,
                _load_yaml(args.sources) + _load_yaml(args.scientific_sources),
                _load_yaml(args.licences),
            )
            vehicles, specs = ingest_partial_vehicles(db, records, registry)
        print(json.dumps({"draft_vehicles": vehicles, "draft_specifications": specs}))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
