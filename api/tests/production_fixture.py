"""A published, non-synthetic test dataset with a pinned product system.

It exercises the production run path end to end: publish guards, product-system pinning, the
NumPy production adapter and the API. Every number is a test value chosen for hand arithmetic;
nothing here describes a real vehicle, and the dataset label always starts with "test-".
"""

import hashlib
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from app.engine.numpy_solver import NumpyEngine
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5
from app.vehicle_ingest import Composition, Quality, Specification, VariantDraft, ingest_variant

METHOD = "TEST-GWP100"
TEST_FACTOR_SET: dict[str, Any] = {
    "method": METHOD,
    "version": "test",
    "accepts_co2e_gwp_sets": [METHOD],
    "factors": {
        "co2_fossil_air": {"value": 1.0, "unit": "kg"},
        "ghg_co2e_air": {"value": 1.0, "unit": "kg"},
    },
}
VERIFIED = Quality(
    source_type="team",
    verification="verified",
    origin="india",
    transformation="none",
    estimation_basis="measured",
    publication_status="draft",
)
UNITS = {"mass": "kg", "items": "item", "energy": "kWh", "transport": "t*km", "distance": "km"}

# code: (stage, reference (flow, amount, unit), inputs [(flow, amount, unit, provider)],
#        emissions [(flow, kg)], co2e gwp_set or None for CO2 only)
PROCESSES: dict[str, tuple[Any, ...]] = {
    "vehicle": (
        None,
        ("vehicle", 1, "item"),
        [
            ("steel", 1000, "kg", "steel"),
            ("battery", 1, "item", "battery"),
            ("assembly", 1, "item", "assembly"),
            ("freight", 500, "t*km", "freight"),
            ("service", 1, "km", "service"),
            ("dismantling", 1, "item", "dismantling"),
            ("recycling", 1, "item", "recycling"),
        ],
        [],
        None,
    ),
    "vehicle-petrol": (
        None,
        ("vehicle", 1, "item"),
        [
            ("steel", 1000, "kg", "steel"),
            ("engine", 1, "item", "engine"),
            ("assembly", 1, "item", "assembly"),
            ("freight", 500, "t*km", "freight"),
            ("service", 1, "km", "service"),
            ("dismantling", 1, "item", "dismantling"),
        ],
        [],
        None,
    ),
    "engine": ("components", ("engine", 1, "item"), [], [("ghg_co2e_air", 500)], METHOD),
    "steel": ("materials", ("steel", 1, "kg"), [], [("co2_fossil_air", 2.0)], None),
    "battery": ("components", ("battery", 1, "item"), [], [("ghg_co2e_air", 3000)], METHOD),
    "assembly": (
        "assembly",
        ("assembly", 1, "item"),
        [("electricity", 200, "kWh", "grid")],
        [("co2_fossil_air", 10)],
        None,
    ),
    "grid": ("assembly", ("electricity", 1, "kWh"), [], [("co2_fossil_air", 0.7)], None),
    "freight": ("distribution", ("freight", 1, "t*km"), [], [("co2_fossil_air", 0.1)], None),
    "service": ("maintenance", ("service", 1, "km"), [], [("ghg_co2e_air", 0.002)], METHOD),
    "dismantling": ("end_of_life", ("dismantling", 1, "item"), [], [("co2_fossil_air", 50)], None),
    "recycling": ("end_of_life", ("recycling", 1, "item"), [], [("co2_fossil_air", -150)], None),
}
PARAMETERS = {
    "grid_ef": (0.7, 0.6, 0.8, "kg CO2/kWh"),
    "eta_batt": (6.0, 5.0, 7.0, "km/kWh"),
    "eta_chg": (0.9, 0.85, 0.95, "fraction"),
    "lambda_td": (0.1, 0.05, 0.15, "fraction"),
    "battery_ef": (100.0, 80.0, 120.0, "kg CO2e/kWh"),
    "fe_test": (15.0, 12.0, 18.0, "km/L"),
    "k_rw": (0.8, 0.7, 0.9, "ratio"),
    "ef_fuel": (70.0, 65.0, 75.0, "kg CO2/GJ"),
    "ncv": (44.0, 43.0, 45.0, "MJ/kg"),
    "density": (0.75, 0.72, 0.78, "kg/L"),
    "lifetime_km": (150000.0, 100000.0, 200000.0, "km"),
}


def seed_production(db: Connection, label: str) -> dict[str, UUID]:
    """Create, pin and publish the test dataset; return the variant ids."""
    assert label.startswith("test-")
    version = mobius_uuid5(f"test-production-dataset:{label}")
    licence = mobius_uuid5(f"test-production-licence:{label}")
    supporting_licence = mobius_uuid5(f"test-production-supporting-licence:{label}")
    source = mobius_uuid5(f"test-production-source:{label}")
    supporting_source = mobius_uuid5(f"test-production-supporting-source:{label}")
    document = mobius_uuid5(f"test-production-document:{label}")
    db.execute(
        text("""
        INSERT INTO mobius.dataset_version (id, label, is_synthetic, change_log)
        VALUES (:id, :label, false, 'Production run-path test fixture')
    """),
        {"id": version, "label": label},
    )
    db.execute(
        text("""
        INSERT INTO mobius.licence
          (id, code, original_licence, may_store_values, may_transform_values,
           may_redistribute_values, may_redistribute_documents, attribution, reviewed_on)
        VALUES (:id, :code, 'Test fixture', true, true, true, false, 'MOBIUS tests', current_date)
    """),
        {"id": licence, "code": f"TEST-{label}"},
    )
    db.execute(
        text("""
        INSERT INTO mobius.source (id, citation_key, title, publisher, source_type, licence_id)
        VALUES (:id, :key, 'Production run-path fixture', 'MOBIUS tests', 'team', :licence)
    """),
        {"id": source, "key": f"test-production-{label}", "licence": licence},
    )
    db.execute(
        text("""
        INSERT INTO mobius.licence
          (id, code, original_licence, may_store_values, may_transform_values,
           may_redistribute_values, may_redistribute_documents, attribution, reviewed_on)
        VALUES (:id, :code, 'Supporting test fixture', true, true, true, false,
                'MOBIUS tests', current_date)
    """),
        {"id": supporting_licence, "code": f"TEST-SUPPORT-{label}"},
    )
    db.execute(
        text("""
        INSERT INTO mobius.source (id, citation_key, title, publisher, source_type, licence_id)
        VALUES (:id, :key, 'Supporting production run-path fixture', 'MOBIUS tests',
                'team', :licence)
    """),
        {
            "id": supporting_source,
            "key": f"test-production-supporting-{label}",
            "licence": supporting_licence,
        },
    )
    db.execute(
        text("""
        INSERT INTO mobius.source_document (id, source_id, sha256, storage_path, media_type)
        VALUES (:id, :source, :sha, 'tests/fixture.txt', 'text/plain')
    """),
        {"id": document, "source": source, "sha": hashlib.sha256(label.encode()).hexdigest()},
    )
    unit_ids: dict[str, UUID] = {}
    for family, symbol in UNITS.items():
        family_id = mobius_uuid5(f"test-production-family:{label}:{family}")
        db.execute(
            text("""
            INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit)
            VALUES (:id, :version, :code, :symbol)
        """),
            {"id": family_id, "version": version, "code": family, "symbol": symbol},
        )
        unit_ids[symbol] = mobius_uuid5(f"test-production-unit:{label}:{symbol}")
        db.execute(
            text("""
            INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference)
            VALUES (:id, :version, :family, :symbol, 1)
        """),
            {"id": unit_ids[symbol], "version": version, "family": family_id, "symbol": symbol},
        )
    process_ids = {
        code: mobius_uuid5(f"test-production-process:{label}:{code}") for code in PROCESSES
    }
    for code, (stage, _, _, _, gwp_set) in PROCESSES.items():
        db.execute(
            text("""
            INSERT INTO mobius.process
              (id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,
               geography, source_type, verification, origin, estimation_basis)
            VALUES (:id, :version, :code, :name, :stage, 'cradle_to_gate', :basis, :gwp,
                    'IN', 'team', 'verified', 'india', 'measured')
        """),
            {
                "id": process_ids[code],
                "version": version,
                "code": code,
                "name": f"Test {code}",
                "stage": stage,
                "basis": "co2e" if gwp_set else "co2",
                "gwp": gwp_set,
            },
        )

    def exchange(process: str, index: int, values: dict[str, Any]) -> None:
        exchange_id = mobius_uuid5(f"test-production-exchange:{label}:{process}:{index}")
        db.execute(
            text("""
            INSERT INTO mobius.exchange
              (id, process_id, direction, flow_code, is_reference, is_elementary,
               amount, unit_id, provider_id, required_boundary_tag,
               credit_kind, credit_evidence)
            VALUES (:id, :process, :direction, :flow, :reference, :elementary,
                    :amount, :unit, :provider,
                    CASE WHEN CAST(:provider AS uuid) IS NULL THEN NULL
                         ELSE 'cradle_to_gate'::mobius.boundary_tag END,
                    :credit_kind, :credit_evidence)
        """),
            {
                "id": exchange_id,
                "process": process_ids[process],
                "credit_kind": None,
                "credit_evidence": None,
                **values,
            },
        )
        db.execute(
            text("""
            INSERT INTO mobius.exchange_source
              (exchange_id, source_id, role, locator, source_document_id)
            VALUES (:exchange, :source, 'primary', :locator, :document)
        """),
            {
                "exchange": exchange_id,
                "source": source,
                "locator": f"fixture {process} {index}",
                "document": document,
            },
        )
        if process == "assembly" and values["elementary"]:
            db.execute(
                text("""
                INSERT INTO mobius.exchange_source
                  (exchange_id, source_id, role, locator)
                VALUES (:exchange, :source, 'supporting', 'supporting fixture emission factor')
            """),
                {"exchange": exchange_id, "source": supporting_source},
            )

    for code, (_, ref, inputs, emissions, _) in PROCESSES.items():
        rows: list[dict[str, Any]] = [
            {
                "direction": "output",
                "flow": ref[0],
                "reference": True,
                "elementary": False,
                "amount": ref[1],
                "unit": unit_ids[ref[2]],
                "provider": None,
            }
        ]
        rows += [
            {
                "direction": "input",
                "flow": flow,
                "reference": False,
                "elementary": False,
                "amount": amount,
                "unit": unit_ids[unit],
                "provider": process_ids[provider],
            }
            for flow, amount, unit, provider in inputs
        ]
        rows += [
            {
                "direction": "output",
                "flow": flow,
                "reference": False,
                "elementary": True,
                "amount": amount,
                "unit": unit_ids["kg"],
                "provider": None,
                "credit_kind": "avoided_product" if (code == "recycling" and amount < 0) else None,
                "credit_evidence": (
                    "Test fixture avoided-product credit"
                    if (code == "recycling" and amount < 0)
                    else None
                ),
            }
            for flow, amount in emissions
        ]
        for index, values in enumerate(rows):
            exchange(code, index, values)
    for code, (base, low, high, unit) in PARAMETERS.items():
        db.execute(
            text("""
            INSERT INTO mobius.parameter
              (dataset_version_id, code, description, unit_symbol, base_value, low_value,
               high_value, source_id, locator, verification, source_type, origin,
               transformation, estimation_basis)
            VALUES (:version, :code, :description, :unit, :base, :low, :high, :source,
                    'fixture parameters', 'verified', 'team', 'india', 'none', 'measured')
        """),
            {
                "version": version,
                "code": code,
                "description": f"Test {code}",
                "unit": unit,
                "base": base,
                "low": low,
                "high": high,
                "source": source,
            },
        )
    pinned = {
        root: model_content_hash(load_product_system(db, version, root))
        for root in ("vehicle", "vehicle-petrol")
    }

    def variant(name: str, model_hash: str, powertrain: str = "BEV") -> UUID:
        bev = powertrain == "BEV"
        return ingest_variant(
            db,
            VariantDraft(
                dataset_version=label,
                synthetic=False,
                subcategory_code="CAR_COMPACT_SUV",
                powertrain_code=powertrain,
                make="Test",
                model="Run-path fixture",
                variant=name,
                model_year=2026,
                kerb_weight_kg=1000,
                specifications=[
                    Specification(
                        code=code,
                        value=value,
                        unit=unit,
                        source_id=source,
                        locator=f"fixture spec {code}",
                        quality=VERIFIED,
                    )
                    for code, value, unit in (
                        ("kerb_weight_kg", 1000, "kg"),
                        *(
                            (
                                ("battery_capacity_kwh", 30, "kWh"),
                                ("battery_pack_mass_kg", 200, "kg"),
                            )
                            if bev
                            else (("arai_fuel_efficiency_kmpl", 15, "km/L"),)
                        ),
                    )
                ],
                composition=[
                    Composition(
                        component="steel body",
                        material_process_id=process_ids["steel"],
                        mass_kg=1000,
                        mass_low_kg=1000,
                        mass_high_kg=1000,
                        basis="measured",
                        origin="india",
                        source_id=source,
                        locator="fixture composition",
                    )
                ],
                engine="numpy-fallback",
                engine_version=NumpyEngine().version,
                model_ref="vehicle" if bev else "vehicle-petrol",
                model_content_sha256=model_hash,
                boundary="cradle_to_grave",
                characterisation=METHOD,
            ),
        )

    pinned_id = variant("pinned", pinned["vehicle"])
    petrol_id = variant("petrol", pinned["vehicle-petrol"], "ICE_PETROL")
    stale_id = variant("stale pin", "f" * 64)
    db.execute(
        text("UPDATE mobius.vehicle_variant SET source_id = :source WHERE id = ANY(:ids)"),
        {"source": source, "ids": [pinned_id, petrol_id, stale_id]},
    )
    db.execute(
        text("UPDATE mobius.dataset_version SET status = 'published' WHERE id = :id"),
        {"id": version},
    )
    return {
        "pinned": pinned_id,
        "petrol": petrol_id,
        "stale": stale_id,
        "version": version,
        "supporting_licence": supporting_licence,
        "supporting_source": supporting_source,
    }
