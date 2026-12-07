"""Idempotent ingestion of incomplete, source-linked draft vehicle identities.

This path intentionally has no composition or product-system inputs. Complete
vehicles continue through vehicle_ingest.py and its strict mass-balance checks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, create_engine, text

from app.provenance.ids import mobius_uuid5
from app.provenance.snapshot import canonical_json
from app.vehicle_ingest import Quality

SPECIFICATION_UNITS = {
    "arai_fuel_efficiency_km_per_kg": "km/kg",
    "arai_fuel_efficiency_kmpl": "km/L",
    "arai_range_km": "km",
    "battery_capacity_kwh": "kWh",
    "battery_pack_mass_kg": "kg",
    "battery_usable_capacity_kwh": "kWh",
    "boot_space_l": "L",
    "brake_fluid_capacity_l": "L",
    "coolant_capacity_l": "L",
    "engine_displacement_cc": "cm3",
    "engine_oil_capacity_l": "L",
    "fuel_tank_capacity_l": "L",
    "gcw_kg": "kg",
    "gvw_kg": "kg",
    "gvw_kg_max": "kg",
    "gvw_kg_min": "kg",
    "hydrogen_tank_capacity_kg": "kg",
    "idc_range_km": "km",
    "kerb_weight_kg": "kg",
    "kerb_weight_max_kg": "kg",
    "kerb_weight_min_kg": "kg",
    "max_power_kw": "kW",
    "max_torque_nm": "Nm",
    "midc_range_km": "km",
    "nedc_range_km": "km",
    "pack_voltage_v": "V",
    "payload_capacity_kg": "kg",
    "real_world_c75_range_km_high": "km",
    "real_world_c75_range_km_low": "km",
    "refrigerant_charge_g": "g",
    "service_interval_km": "km",
    "service_interval_months": "month",
    "transaxle_oil_capacity_l": "L",
    "wltp_range_km": "km",
    "wheelbase_mm": "mm",
    "certified_energy_consumption_wh_per_km": "Wh/km",
    "overall_length_mm": "mm",
    "overall_width_mm": "mm",
    "overall_height_mm": "mm",
    "front_track_mm": "mm",
    "rear_track_mm": "mm",
    "laden_ground_clearance_mm": "mm",
    "unladen_ground_clearance_mm": "mm",
    "aux_system_voltage_v": "V",
    "engine_cylinder_count": "item",
    "ac_compressor_oil_ml": "mL",
    "initial_service_km": "km",
    "initial_service_months": "month",
    "battery_coolant_capacity_l": "L",
    "traction_coolant_capacity_l": "L",
    "aux_battery_capacity_ah": "Ah",
}

MAXIMUM_BY_UNIT = {
    "km/kg": 1000,
    "km/L": 300,
    "km": 1_000_000,
    "kWh": 10_000,
    "L": 2_000,
    "cm3": 20_000,
    "kg": 100_000,
    "kW": 10_000,
    "Nm": 100_000,
    "V": 2_000,
    "g": 50_000,
    "month": 240,
    "mm": 20_000,
    "Wh/km": 5_000,
    "item": 100,
    "mL": 100_000,
    "Ah": 10_000,
}


@dataclass(frozen=True)
class RegisteredSource:
    id: UUID
    may_store_values: bool
    may_transform_values: bool
    may_redistribute_values: bool
    licence_code: str
    source_type: str
    document_sha256: str | None


class PartialSpecification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    value: float = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1)
    source_citation: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    evidence_class: Literal[
        "manufacturer_declared",
        "certified_test",
        "measured",
        "model_family_range",
        "calculated",
        "estimated",
        "unverified_candidate",
    ]
    quality: Quality

    @model_validator(mode="after")
    def draft_only(self) -> PartialSpecification:
        if SPECIFICATION_UNITS.get(self.code) != self.unit:
            raise ValueError(f"unsupported specification code or unit: {self.code}/{self.unit}")
        if self.value <= 0:
            raise ValueError("partial specification value must be positive")
        if self.value > MAXIMUM_BY_UNIT[self.unit]:
            raise ValueError(f"partial specification exceeds screening bound: {self.code}")
        if not re.search(
            r"(?:\b(?:p\.?|page|table|section|figure|fig\.?)\s*\d+|\b[A-Z][A-Z0-9_]*![A-Z]+\d+)",
            self.locator,
            flags=re.IGNORECASE,
        ):
            raise ValueError("specification requires a precise document locator")
        if self.quality.verification != "unverified" or self.quality.publication_status != "draft":
            raise ValueError("partial specifications must remain unverified drafts")
        return self


class PartialVehicleQuality(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification: Literal["unverified"]
    publication_status: Literal["draft"]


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
    quality: PartialVehicleQuality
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
        if self.quality.verification != "unverified" or self.quality.publication_status != "draft":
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
    db: Connection,
    sources: list[dict[str, Any]],
    licences: list[dict[str, Any]],
    document_root: Path | None = None,
) -> dict[str, RegisteredSource]:
    for item in licences:
        code = item["code"]
        existing = (
            db.execute(
                text(
                    "SELECT id, may_store_values, may_transform_values, may_redistribute_values "
                    "FROM mobius.licence WHERE code = :code"
                ),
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
        elif (
            bool(existing["may_store_values"]) != bool(item["may_store_values"])
            or bool(existing["may_transform_values"]) != bool(item["may_transform_values"])
            or bool(existing["may_redistribute_values"]) != bool(item["may_redistribute_values"])
        ):
            raise ValueError(f"licence permission conflict: {code}")

    result = {}
    for item in sources:
        key, licence_code = item["citation_key"], item["licence"]
        existing = (
            db.execute(
                text("""
                SELECT s.id, s.title, s.publisher, s.edition, s.url, s.source_type,
                       l.code AS licence_code, l.may_store_values,
                       l.may_transform_values, l.may_redistribute_values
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
                        "SELECT id, may_store_values, may_transform_values, "
                        "may_redistribute_values "
                        "FROM mobius.licence WHERE code = :code"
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
            source_type = item["source_type"]
            storable = bool(licence["may_store_values"])
            transformable = bool(licence["may_transform_values"])
            redistributable = bool(licence["may_redistribute_values"])
        else:
            if (
                existing["licence_code"] != licence_code
                or existing["source_type"] != item["source_type"]
                or existing["title"] != item["title"]
                or existing["publisher"] != item.get("publisher")
                or existing["edition"] != item.get("edition")
                or existing["url"] != item.get("url")
            ):
                raise ValueError(f"source provenance conflict: {key}")
            source_id = existing["id"]
            source_type = existing["source_type"]
            storable = bool(existing["may_store_values"])
            transformable = bool(existing["may_transform_values"])
            redistributable = bool(existing["may_redistribute_values"])
        document_sha = item.get("sha256")
        if document_sha is not None and not re.fullmatch(r"[0-9a-f]{64}", document_sha):
            raise ValueError(f"invalid source document hash: {key}")
        registered_hashes = {
            row[0]
            for row in db.execute(
                text("SELECT sha256 FROM mobius.source_document WHERE source_id = :id"),
                {"id": source_id},
            )
        }
        if document_sha and registered_hashes and registered_hashes != {document_sha}:
            raise ValueError(f"source document hash conflict: {key}")
        if document_sha and document_root is not None:
            candidates = list(document_root.rglob(Path(item["file"]).name))
            matches = [
                path
                for path in candidates
                if hashlib.sha256(path.read_bytes()).hexdigest() == document_sha
            ]
            if candidates and len(matches) != 1:
                raise ValueError(f"source document hash cannot be verified: {key}")
            if matches:
                db.execute(
                    text("""
                    INSERT INTO mobius.source_document
                      (id, source_id, sha256, storage_path, media_type)
                    VALUES (:id, :source, :sha, :path, :media)
                    ON CONFLICT (sha256) DO NOTHING
                """),
                    {
                        "id": mobius_uuid5(f"source_document:{document_sha}"),
                        "source": source_id,
                        "sha": document_sha,
                        "path": str(matches[0]),
                        "media": "application/pdf"
                        if matches[0].suffix.lower() == ".pdf"
                        else "application/octet-stream",
                    },
                )
        result[key] = RegisteredSource(
            source_id,
            storable,
            transformable,
            redistributable,
            licence_code,
            source_type,
            document_sha,
        )
    return result


def _validate_specification_relationships(db: Connection, variant_id: UUID) -> None:
    values = {
        row["code"]: float(row["value"])
        for row in db.execute(
            text("SELECT code, value FROM mobius.vehicle_specification WHERE variant_id = :id"),
            {"id": variant_id},
        ).mappings()
    }
    pairs = (
        ("kerb_weight_min_kg", "kerb_weight_max_kg"),
        ("gvw_kg_min", "gvw_kg_max"),
        ("real_world_c75_range_km_low", "real_world_c75_range_km_high"),
        ("kerb_weight_kg", "gvw_kg"),
    )
    for low, high in pairs:
        if low in values and high in values and values[low] > values[high]:
            raise ValueError(f"inconsistent partial specification bounds: {low}/{high}")


def ingest_partial_vehicles(
    db: Connection,
    records: list[PartialVehicle],
    source_registry: dict[str, RegisteredSource],
) -> tuple[int, int]:
    """Roll back the entire batch on a rejected draft, even if caller handles the error."""
    with db.begin_nested():
        return _ingest_partial_vehicles(db, records, source_registry)


def _ingest_partial_vehicles(
    db: Connection,
    records: list[PartialVehicle],
    source_registry: dict[str, RegisteredSource],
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
        if source is None or source.licence_code != record.licence:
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
                "source": source.id,
                "draft_status": record.inventory_status,
            },
        )
        existing = (
            db.execute(
                text("""
                SELECT dataset_version_id, source_id, draft_data_status,
                       subcategory_code, powertrain_code, make, model, variant,
                       model_year, kerb_weight_kg
                FROM mobius.vehicle_variant WHERE id = :id FOR UPDATE
            """),
                {"id": record.variant_uuid},
            )
            .mappings()
            .one()
        )
        if any(
            (
                existing["dataset_version_id"] != version["id"],
                existing["source_id"] != source.id,
                existing["subcategory_code"] != record.subcategory_code,
                existing["powertrain_code"] != record.powertrain_code,
                existing["make"] != record.make,
                existing["model"] != record.model,
                existing["variant"] != record.variant,
                existing["model_year"] != record.model_year,
                existing["kerb_weight_kg"] is not None,
                existing["draft_data_status"]
                not in {"metadata_only_rights_hold", "partial_specification"},
            )
        ):
            raise ValueError(f"existing vehicle differs from partial draft: {record.variant_code}")
        for specification in record.specifications:
            spec_source = source_registry.get(specification.source_citation)
            if (
                spec_source is None
                or not spec_source.may_store_values
                or not spec_source.may_redistribute_values
            ):
                raise ValueError(
                    "specification source cannot store or redistribute values: "
                    f"{record.variant_code}"
                )
            if specification.quality.source_type != spec_source.source_type:
                raise ValueError(f"specification source type conflict: {record.variant_code}")
            if (
                specification.quality.transformation != "none"
                and not spec_source.may_transform_values
            ):
                raise ValueError(
                    f"specification source cannot be transformed: {record.variant_code}"
                )
            if not spec_source.document_sha256:
                raise ValueError(f"specification source document missing: {record.variant_code}")
            document = db.execute(
                text("""
                    SELECT 1 FROM mobius.source_document
                    WHERE source_id = :source AND sha256 = :sha
                """),
                {"source": spec_source.id, "sha": spec_source.document_sha256},
            ).scalar_one_or_none()
            if document is None:
                raise ValueError(
                    f"specification source document not verified: {record.variant_code}"
                )
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_specification
                      (variant_id, code, value, unit_symbol, source_id, locator,
                       evidence_class, quality)
                    VALUES (:variant, :code, :value, :unit, :source, :locator,
                            :evidence_class,
                            CAST(:quality AS jsonb))
                    ON CONFLICT (variant_id, code) DO NOTHING
                """),
                {
                    "variant": record.variant_uuid,
                    "code": specification.code,
                    "value": specification.value,
                    "unit": specification.unit,
                    "source": spec_source.id,
                    "locator": specification.locator,
                    "evidence_class": specification.evidence_class,
                    "quality": canonical_json(specification.quality.model_dump()),
                },
            )
            persisted = (
                db.execute(
                    text("""
                    SELECT value, unit_symbol, source_id, locator, evidence_class, quality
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
                or persisted["source_id"] != spec_source.id
                or persisted["locator"] != specification.locator
                or persisted["evidence_class"] != specification.evidence_class
                or persisted["quality"] != specification.quality.model_dump()
            ):
                raise ValueError(
                    f"existing specification conflicts: {record.variant_code}/{specification.code}"
                )
            spec_count += 1
        _validate_specification_relationships(db, record.variant_uuid)
        if existing["draft_data_status"] == "metadata_only_rights_hold" and record.specifications:
            db.execute(
                text("""
                    UPDATE mobius.vehicle_variant SET draft_data_status = 'partial_specification'
                    WHERE id = :id AND draft_data_status = 'metadata_only_rights_hold'
                """),
                {"id": record.variant_uuid},
            )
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
    parser.add_argument("--source-files-root", type=Path)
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
                args.source_files_root,
            )
            vehicles, specs = ingest_partial_vehicles(db, records, registry)
        print(json.dumps({"draft_vehicles": vehicles, "draft_specifications": specs}))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
