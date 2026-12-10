"""Idempotent ingestion of evidence-backed draft vehicle records."""

import argparse
import json
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Connection, create_engine, text

from app.engine_adapter import SYNTHETIC_MODEL_SHA256
from app.provenance.ids import mobius_uuid5
from app.provenance.snapshot import canonical_json


class Quality(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_type: Literal["government", "peer_reviewed", "industry", "manufacturer", "team"]
    verification: Literal["verified", "unverified"]
    origin: Literal["india", "foreign_or_generic"]
    transformation: Literal["none", "derived", "adapted"]
    estimation_basis: Literal["measured", "estimated", "declared"]
    publication_status: Literal["draft", "reviewed", "published", "placeholder"]


class Specification(BaseModel):
    code: str = Field(min_length=1)
    value: float = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1)
    source_id: UUID | None = None
    locator: str | None = None
    assumption_note: str | None = None
    quality: Quality
    evidence_class: (
        Literal[
            "manufacturer_declared",
            "certified_test",
            "measured",
            "model_family_range",
            "calculated",
            "estimated",
            "unverified_candidate",
        ]
        | None
    ) = None
    source_observation_status: (
        Literal[
            "source_observation_verified",
            "unpinned_external_reference",
            "unverified_observation",
        ]
        | None
    ) = None
    derivation_status: (
        Literal["not_derived", "derivation_verified", "derivation_unverified"] | None
    ) = None
    evidence_grade: (
        Literal[
            "exact_oem_measurement",
            "exact_oem_declared",
            "certified_test",
            "model_family_range",
            "historical_literature_proxy",
            "engineering_estimate",
            "unpinned_external_evidence",
            "unverified_candidate",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def provenance(self) -> "Specification":
        if (self.source_id is None or not self.locator) and not self.assumption_note:
            raise ValueError("specification needs source and locator or an assumption note")
        if self.quality.estimation_basis == "declared" and (
            self.quality.source_type not in {"manufacturer", "government"}
            or self.quality.transformation != "none"
        ):
            raise ValueError(
                "declared estimation_basis requires primary un-derived official source"
            )
        exact_classes = {"manufacturer_declared", "certified_test", "measured"}
        exact_grades = {"exact_oem_measurement", "exact_oem_declared", "certified_test"}
        is_exact_candidate = (
            self.quality.verification == "verified"
            and (
                self.quality.estimation_basis == "measured"
                or (
                    self.quality.estimation_basis == "declared"
                    and self.quality.source_type in {"manufacturer", "government"}
                )
            )
            and self.quality.transformation == "none"
            and self.quality.publication_status != "placeholder"
        )
        if not is_exact_candidate and self.evidence_grade in exact_grades:
            raise ValueError("estimated, derived, or unverified specs cannot claim exact OEM grade")
        if self.evidence_class is None:
            if is_exact_candidate:
                self.evidence_class = (
                    "manufacturer_declared"
                    if self.quality.source_type == "manufacturer"
                    else "measured"
                )
            elif self.quality.transformation == "derived":
                self.evidence_class = "calculated"
            else:
                self.evidence_class = "estimated"
        if self.evidence_class not in exact_classes and self.evidence_grade in exact_grades:
            raise ValueError("non-OEM evidence_class cannot carry an exact OEM evidence_grade")
        if self.source_observation_status is None:
            self.source_observation_status = (
                "source_observation_verified"
                if (self.source_id is not None and bool((self.locator or "").strip()))
                else "unverified_observation"
            )
        if self.derivation_status is None:
            self.derivation_status = (
                "derivation_verified" if self.quality.transformation == "derived" else "not_derived"
            )
        if self.evidence_grade is None:
            if is_exact_candidate and self.evidence_class in exact_classes:
                self.evidence_grade = (
                    "exact_oem_declared"
                    if self.evidence_class == "manufacturer_declared"
                    else "certified_test"
                    if self.evidence_class == "certified_test"
                    else "exact_oem_measurement"
                )
            elif self.evidence_class == "model_family_range":
                self.evidence_grade = "model_family_range"
            elif self.quality.verification == "unverified":
                self.evidence_grade = "unverified_candidate"
            else:
                self.evidence_grade = "engineering_estimate"
        return self


class Composition(BaseModel):
    component: str = Field(min_length=1)
    material_process_id: UUID
    mass_kg: float = Field(ge=0, allow_inf_nan=False)
    mass_low_kg: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    mass_high_kg: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    basis: str
    origin: str
    source_id: UUID | None = None
    locator: str | None = None
    method_note: str | None = None

    @model_validator(mode="after")
    def provenance(self) -> "Composition":
        if self.basis == "measured" and (self.source_id is None or not self.locator):
            raise ValueError("measured composition needs a source and locator")
        if self.basis == "estimated" and not self.method_note:
            raise ValueError("estimated composition needs a method note")
        if (
            self.mass_low_kg is not None
            and self.mass_high_kg is not None
            and not self.mass_low_kg <= self.mass_kg <= self.mass_high_kg
        ):
            raise ValueError("composition mass must lie inside uncertainty bounds")
        return self


class VariantDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_version: str
    synthetic: bool = False
    subcategory_code: str
    powertrain_code: str
    make: str
    model: str
    variant: str
    model_year: int | None = None
    kerb_weight_kg: float = Field(gt=0, allow_inf_nan=False)
    sub_type: str | None = None
    specifications: list[Specification]
    composition: list[Composition]
    engine: str
    engine_version: str
    model_ref: str
    model_content_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    boundary: str
    characterisation: str

    @model_validator(mode="after")
    def mass_balance(self) -> "VariantDraft":
        if self.synthetic and self.model_ref != "synthetic-seven-stage-v1":
            raise ValueError("unknown synthetic model reference")
        if abs(sum(item.mass_kg for item in self.composition) - self.kerb_weight_kg) > (
            0.03 * self.kerb_weight_kg
        ):
            raise ValueError("composition mass differs from kerb mass by more than 3%")
        if len({item.code for item in self.specifications}) != len(self.specifications):
            raise ValueError("duplicate specification codes")
        keys = [(item.component, item.material_process_id) for item in self.composition]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate composition components")
        return self


def ingest_variant(db: Connection, draft: VariantDraft) -> UUID:
    version = (
        db.execute(
            text(
                "SELECT id, status, is_synthetic FROM mobius.dataset_version "
                "WHERE label = :label FOR UPDATE"
            ),
            {"label": draft.dataset_version},
        )
        .mappings()
        .first()
    )
    if version is None or version["status"] != "draft":
        raise ValueError("vehicle ingestion requires an existing draft dataset version")
    if bool(version["is_synthetic"]) != draft.synthetic:
        raise ValueError("synthetic flag differs from dataset version")
    valid_pair = db.execute(
        text("""SELECT 1 FROM mobius.category_powertrain
                WHERE subcategory_code = :sub AND powertrain_code = :powertrain"""),
        {"sub": draft.subcategory_code, "powertrain": draft.powertrain_code},
    ).scalar_one_or_none()
    if valid_pair is None:
        raise ValueError("unknown subcategory and powertrain pair")
    process_ids = {item.material_process_id for item in draft.composition}
    known = set(
        db.execute(
            text("SELECT id FROM mobius.process WHERE dataset_version_id = :version"),
            {"version": version["id"]},
        ).scalars()
    )
    if process_ids - known:
        raise ValueError("composition references a missing or different-version material process")
    variant_id = mobius_uuid5(
        f"variant:{draft.dataset_version}:{draft.make}:{draft.model}:"
        f"{draft.variant}:{draft.powertrain_code}:{draft.model_year}"
    )
    db.execute(
        text("""
            INSERT INTO mobius.vehicle_variant
              (id, dataset_version_id, subcategory_code, powertrain_code, sub_type,
               make, model, variant, model_year, kerb_weight_kg)
            VALUES (:id, :version, :sub, :powertrain, :sub_type,
                    :make, :model, :variant, :year, :kerb)
            ON CONFLICT (id) DO UPDATE SET
              sub_type = EXCLUDED.sub_type, make = EXCLUDED.make,
              model_year = EXCLUDED.model_year, kerb_weight_kg = EXCLUDED.kerb_weight_kg
        """),
        {
            "id": variant_id,
            "version": version["id"],
            "sub": draft.subcategory_code,
            "powertrain": draft.powertrain_code,
            "sub_type": draft.sub_type,
            "make": draft.make,
            "model": draft.model,
            "variant": draft.variant,
            "year": draft.model_year,
            "kerb": draft.kerb_weight_kg,
        },
    )
    db.execute(
        text(
            "DELETE FROM mobius.vehicle_specification "
            "WHERE variant_id = :variant AND NOT (code = ANY(:codes))"
        ),
        {"variant": variant_id, "codes": [item.code for item in draft.specifications]},
    )
    composition_ids = [
        mobius_uuid5(f"composition:{variant_id}:{item.component}:{item.material_process_id}")
        for item in draft.composition
    ]
    db.execute(
        text(
            "DELETE FROM mobius.vehicle_composition "
            "WHERE variant_id = :variant AND NOT (id = ANY(:ids))"
        ),
        {"variant": variant_id, "ids": composition_ids},
    )
    for item in draft.specifications:
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_specification
                  (variant_id, code, value, unit_symbol, source_id, locator,
                   assumption_note, quality, evidence_class, source_observation_status,
                   derivation_status, evidence_grade, legacy_classification_exempt)
                VALUES (:variant, :code, :value, :unit, :source, :locator,
                        :note, CAST(:quality AS jsonb), :evidence_class,
                        :source_observation_status, :derivation_status, :evidence_grade, false)
                ON CONFLICT (variant_id, code) DO UPDATE SET
                  value = EXCLUDED.value, unit_symbol = EXCLUDED.unit_symbol,
                  source_id = EXCLUDED.source_id, locator = EXCLUDED.locator,
                  assumption_note = EXCLUDED.assumption_note, quality = EXCLUDED.quality,
                  evidence_class = EXCLUDED.evidence_class,
                  source_observation_status = EXCLUDED.source_observation_status,
                  derivation_status = EXCLUDED.derivation_status,
                  evidence_grade = EXCLUDED.evidence_grade,
                  legacy_classification_exempt = false
            """),
            {
                "variant": variant_id,
                "code": item.code,
                "value": item.value,
                "unit": item.unit,
                "source": item.source_id,
                "locator": item.locator,
                "note": item.assumption_note,
                "quality": canonical_json(item.quality.model_dump()),
                "evidence_class": item.evidence_class,
                "source_observation_status": item.source_observation_status,
                "derivation_status": item.derivation_status,
                "evidence_grade": item.evidence_grade,
            },
        )
    for component in draft.composition:
        composition_id = mobius_uuid5(
            f"composition:{variant_id}:{component.component}:{component.material_process_id}"
        )
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_composition
                  (id, variant_id, material_process_id, component, mass_kg,
                   mass_low_kg, mass_high_kg, basis, origin, method_note,
                   source_id, locator)
                VALUES (:id, :variant, :process, :component, :mass,
                        :low, :high, CAST(:basis AS mobius.estimation_basis),
                        CAST(:origin AS mobius.origin), :note, :source, :locator)
                ON CONFLICT (id) DO UPDATE SET
                  mass_kg = EXCLUDED.mass_kg, mass_low_kg = EXCLUDED.mass_low_kg,
                  mass_high_kg = EXCLUDED.mass_high_kg, method_note = EXCLUDED.method_note,
                  source_id = EXCLUDED.source_id, locator = EXCLUDED.locator
            """),
            {
                "id": composition_id,
                "variant": variant_id,
                "process": component.material_process_id,
                "component": component.component,
                "mass": component.mass_kg,
                "low": component.mass_low_kg,
                "high": component.mass_high_kg,
                "basis": component.basis,
                "origin": component.origin,
                "note": component.method_note,
                "source": component.source_id,
                "locator": component.locator,
            },
        )
    db.execute(
        text("""
            INSERT INTO mobius.vehicle_product_system
              (variant_id, engine, engine_version, model_ref, model_content_sha256,
               boundary, characterisation, synthetic)
            VALUES (:variant, CAST(:engine AS mobius.engine_kind), :version,
                    :model, :hash, :boundary, :characterisation, :synthetic)
            ON CONFLICT (variant_id) DO UPDATE SET
              engine = EXCLUDED.engine, engine_version = EXCLUDED.engine_version,
              model_ref = EXCLUDED.model_ref,
              model_content_sha256 = EXCLUDED.model_content_sha256,
              boundary = EXCLUDED.boundary,
              characterisation = EXCLUDED.characterisation,
              synthetic = EXCLUDED.synthetic
        """),
        {
            "variant": variant_id,
            "engine": draft.engine,
            "version": draft.engine_version,
            "model": draft.model_ref,
            "hash": SYNTHETIC_MODEL_SHA256 if draft.synthetic else draft.model_content_sha256,
            "boundary": draft.boundary,
            "characterisation": draft.characterisation,
            "synthetic": draft.synthetic,
        },
    )
    return variant_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest one draft vehicle JSON/YAML record")
    parser.add_argument("file", type=Path)
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args()
    path: Path = args.file
    content: Any = (
        json.loads(path.read_text()) if path.suffix == ".json" else yaml.safe_load(path.read_text())
    )
    draft = VariantDraft.model_validate(content)
    engine = create_engine(args.database_url)
    with engine.begin() as db:
        variant_id = ingest_variant(db, draft)
    print(variant_id)


if __name__ == "__main__":
    main()
