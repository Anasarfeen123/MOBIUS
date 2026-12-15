"""Mixed-powertrain canonical calculation acceptance tests against disposable PG17."""

from __future__ import annotations

import json
import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import get_settings
from app.dataset_audit import audit_dataset_version_operational
from app.errors import MobiusError
from app.execution import ProductionNumpyAdapter, active_characterisation_sets, resolve_snapshot
from app.main import create_app
from app.production_model import load_product_system, model_content_hash
from app.schemas import Scenario


def _seed_mixed_canonical_dataset(conn) -> tuple[uuid.UUID, str, dict[str, uuid.UUID]]:
    dv_id = uuid.uuid4()
    lbl = f"mixed-canon-{dv_id.hex[:6]}"
    rel_key = f"mixed-rel-{dv_id.hex[:6]}"
    conn.execute(
        text(
            "INSERT INTO mobius.dataset_version(id, label, status, is_synthetic, "
            "research_reference_only) VALUES (:id, :lbl, 'draft', false, false)"
        ),
        {"id": dv_id, "lbl": lbl},
    )

    lic_id = uuid.uuid4()
    src_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    conn.execute(
        text("""
            INSERT INTO mobius.licence(
                id, code, original_licence, may_store_values, may_transform_values,
                may_redistribute_values, may_redistribute_documents, attribution, reviewed_on
            ) VALUES (
                :id, :code, 'Open Research', true, true, true, true, 'Research Attr', CURRENT_DATE
            )
        """),
        {"id": lic_id, "code": f"MIX-LIC-{lic_id.hex[:6]}"},
    )
    conn.execute(
        text(
            "INSERT INTO mobius.source("
            "id, citation_key, title, publisher, source_type, licence_id) "
            "VALUES (:id, :ck, 'Mixed Canonical Source', 'MOBIUS', 'peer_reviewed', :lid)"
        ),
        {"id": src_id, "ck": f"mix-src-{src_id.hex[:6]}", "lid": lic_id},
    )
    conn.execute(
        text(
            "INSERT INTO mobius.source_document(id, source_id, sha256, storage_path, media_type) "
            "VALUES (:id, :sid, :sha, 'sanitized://mix.pdf', 'application/pdf')"
        ),
        {"id": doc_id, "sid": src_id, "sha": doc_id.hex * 2},
    )

    # Units & full 6-stage product system graph
    uf_mass, u_kg = uuid.uuid4(), uuid.uuid4()
    uf_cnt, u_item = uuid.uuid4(), uuid.uuid4()
    uf_dist, u_km = uuid.uuid4(), uuid.uuid4()
    for ufid, code, ref in (
        (uf_mass, "mass", "kg"),
        (uf_cnt, "count", "item"),
        (uf_dist, "distance", "km"),
    ):
        conn.execute(
            text(
                "INSERT INTO mobius.unit_family(id, dataset_version_id, code, reference_unit) "
                "VALUES (:id, :dv, :code, :ref)"
            ),
            {"id": ufid, "dv": dv_id, "code": code, "ref": ref},
        )
    for uid, ufid, sym in ((u_kg, uf_mass, "kg"), (u_item, uf_cnt, "item"), (u_km, uf_dist, "km")):
        conn.execute(
            text(
                "INSERT INTO mobius.unit("
                "id, dataset_version_id, family_id, symbol, factor_to_reference) "
                "VALUES (:id, :dv, :fid, :sym, 1.0)"
            ),
            {"id": uid, "dv": dv_id, "fid": ufid, "sym": sym},
        )

    mat_p, root_p = uuid.uuid4(), uuid.uuid4()
    for pid, pcode, pstage, ref_uid in (
        (mat_p, "mix-steel", "materials", u_kg),
        (root_p, "mix-vehicle-root", "assembly", u_item),
    ):
        conn.execute(
            text("""
                INSERT INTO mobius.process(
                    id, dataset_version_id, code, name, stage, boundary, gas_basis,
                    embeds_electricity, geography, reference_year, source_type, verification,
                    origin, origin_geography, origin_year, transformation, estimation_basis,
                    publication_status
                ) VALUES (
                    :id, :dv, :code, :code, :stage, 'cradle_to_gate', 'co2', false, 'IN', 2026,
                    'industry', 'verified', 'india', 'IN', 2026, 'none', 'measured', 'draft'
                )
            """),
            {"id": pid, "dv": dv_id, "code": pcode, "stage": pstage},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.exchange("
                "id, process_id, direction, flow_code, is_reference, is_elementary, amount, unit_id"
                ") VALUES (:id, :pid, 'output', :code, true, false, 1.0, :uid)"
            ),
            {"id": uuid.uuid4(), "pid": pid, "code": pcode, "uid": ref_uid},
        )
    ex_mat_co2 = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO mobius.exchange("
            "id, process_id, direction, flow_code, is_reference, is_elementary, amount, unit_id"
            ") VALUES (:id, :pid, 'output', 'co2_fossil_air', false, true, 2.0, :uid)"
        ),
        {"id": ex_mat_co2, "pid": mat_p, "uid": u_kg},
    )
    conn.execute(
        text(
            "INSERT INTO mobius.exchange_source("
            "exchange_id, source_id, role, source_document_id, locator) "
            "VALUES (:eid, :sid, 'primary', :sdid, 'p. 1')"
        ),
        {"eid": ex_mat_co2, "sid": src_id, "sdid": doc_id},
    )
    conn.execute(
        text(
            "INSERT INTO mobius.exchange("
            "id, process_id, direction, flow_code, is_reference, is_elementary, amount, unit_id, "
            "provider_id, required_boundary_tag) "
            "VALUES ("
            ":id, :pid, 'input', 'mix-steel', false, false, 100.0, :uid, :prov, 'cradle_to_gate')"
        ),
        {"id": uuid.uuid4(), "pid": root_p, "uid": u_kg, "prov": mat_p},
    )
    for st_code, st_stage, st_uid in (
        ("mix-comp", "components", u_item),
        ("mix-dist", "distribution", u_item),
        ("mix-maint", "maintenance", u_km),
        ("mix-eol", "end_of_life", u_item),
    ):
        sp = uuid.uuid4()
        conn.execute(
            text("""
                INSERT INTO mobius.process(
                    id, dataset_version_id, code, name, stage, boundary, gas_basis,
                    embeds_electricity, geography, reference_year, source_type, verification,
                    origin, origin_geography, origin_year, transformation, estimation_basis,
                    publication_status
                ) VALUES (
                    :id, :dv, :code, :code, :stage, 'cradle_to_gate', 'co2', false, 'IN', 2026,
                    'industry', 'verified', 'india', 'IN', 2026, 'none', 'measured', 'draft'
                )
            """),
            {"id": sp, "dv": dv_id, "code": st_code, "stage": st_stage},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.exchange("
                "id, process_id, direction, flow_code, is_reference, is_elementary, amount, unit_id"
                ") VALUES (:id, :pid, 'output', :code, true, false, 1.0, :uid)"
            ),
            {"id": uuid.uuid4(), "pid": sp, "code": st_code, "uid": st_uid},
        )
        se = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO mobius.exchange("
                "id, process_id, direction, flow_code, is_reference, is_elementary, amount, unit_id"
                ") VALUES (:id, :pid, 'output', 'co2_fossil_air', false, true, 0.5, :uid)"
            ),
            {"id": se, "pid": sp, "uid": u_kg},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.exchange_source("
                "exchange_id, source_id, role, source_document_id, locator) "
                "VALUES (:eid, :sid, 'primary', :sdid, 'p. 1')"
            ),
            {"eid": se, "sid": src_id, "sdid": doc_id},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.exchange("
                "id, process_id, direction, flow_code, is_reference, is_elementary, amount, "
                "unit_id, provider_id, required_boundary_tag) "
                "VALUES (:id, :pid, 'input', :code, false, false, 1.0, :uid, :prov, "
                "'cradle_to_gate')"
            ),
            {"id": uuid.uuid4(), "pid": root_p, "code": st_code, "uid": st_uid, "prov": sp},
        )

    ps_obj = load_product_system(conn, dv_id, "mix-vehicle-root")
    ps_hash = model_content_hash(ps_obj)

    # Insert all fuel-specific, shared, and CEEW cohort parameters (NO dataset-level fe_test!)
    params = [
        ("petrol_density", "kg/m3", 747.5, 720.0, 775.0),
        ("density", "kg/L", 0.7475, 0.45, 0.90),
        ("petrol_ncv", "MJ/kg", 44.3, 42.5, 44.8),
        ("ncv", "MJ/kg", 44.3, 35.0, 52.0),
        ("petrol_co2_ef", "kg CO2/TJ", 69300.0, 67500.0, 73000.0),
        ("ef_fuel", "kg CO2/GJ", 69.3, 50.0, 80.0),
        ("diesel_density", "kg/m3", 827.5, 810.0, 845.0),
        ("diesel_ncv_india_ghgpi", "MJ/kg", 43.0, 42.0, 44.0),
        ("research-canonical-diesel-combustion-co2", "kg CO2/TJ", 74100.0, 72000.0, 76000.0),
        ("cng_ncv_india_ghgpi", "MJ/kg", 48.0, 46.0, 50.0),
        ("research-canonical-cng-combustion-co2", "kg CO2/TJ", 56100.0, 54000.0, 58000.0),
        ("grid_ef", "kg CO2/kWh", 0.675, 0.55, 0.75),
        ("eta_chg", "fraction", 0.87, 0.75, 0.96),
        ("lambda_td", "fraction", 0.1763, 0.05, 0.25),
        ("uf_ev", "fraction", 0.5, 0.0, 1.0),
        ("k_rw", "ratio", 0.833333, 0.5, 1.0),
        ("research-ceew-2025-2w-bev-economy", "km/kWh", 38.0, 30.0, 45.0),
        ("research-ceew-2025-suv-bev-economy", "km/kWh", 5.0, 4.0, 7.0),
        ("research-ceew-2025-suv-ice-petrol-economy", "km/L", 9.0, 7.0, 12.0),
        ("research-ceew-2025-bus-fcev-economy", "km/kg", 16.6, 12.0, 20.0),
    ]
    for pcode, punit, pbase, plow, phigh in params:
        conn.execute(
            text("""
                INSERT INTO mobius.parameter(
                    id, dataset_version_id, code, description, unit_symbol,
                    base_value, low_value, high_value, source_id, locator,
                    publication_status, verification, estimation_basis
                ) VALUES (
                    :id, :dv, :code, :code, :unit, :base, :low, :high,
                    :sid, 'p. 1', 'draft', 'verified', 'estimated'
                )
            """),
            {
                "id": uuid.uuid4(),
                "dv": dv_id,
                "code": pcode,
                "unit": punit,
                "base": pbase,
                "low": plow,
                "high": phigh,
                "sid": src_id,
            },
        )

    # Ensure subcategories & category profiles exist
    for sc, seg, nm, fu in (
        ("LGV_VAN", "LGV", "Van", "tonne_km"),
        ("MHGV_RIGID", "MHGV", "Rigid Truck", "tonne_km"),
    ):
        conn.execute(
            text(
                "INSERT INTO mobius.subcategory(code, segment_code, name, functional_unit) "
                "VALUES (:c, :s, :n, :fu) ON CONFLICT (code) DO NOTHING"
            ),
            {"c": sc, "s": seg, "n": nm, "fu": fu},
        )
        for pt in ("BEV", "ICE_DIESEL"):
            conn.execute(
                text(
                    "INSERT INTO mobius.category_powertrain("
                    "subcategory_code, powertrain_code, tier) "
                    "VALUES (:c, :pt, 'C') ON CONFLICT DO NOTHING"
                ),
                {"c": sc, "pt": pt},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.category_profile("
                    "subcategory_code, powertrain_code, required_parameters) "
                    "VALUES (:c, :pt, ARRAY['grid_ef']) ON CONFLICT DO NOTHING"
                ),
                {"c": sc, "pt": pt},
            )

    for sub_c, pt_c, req_p, req_s in (
        (
            "2W_SCOOTER",
            "BEV",
            ["grid_ef", "eta_batt", "eta_chg", "lambda_td"],
            ["kerb_weight_kg"],
        ),
        (
            "3W_PASSENGER",
            "CNG",
            ["fe_test", "k_rw", "ef_fuel", "ncv"],
            ["kerb_weight_kg", "arai_fuel_efficiency_km_per_kg"],
        ),
        (
            "CAR_COMPACT_SUV",
            "ICE_DIESEL",
            ["fe_test", "k_rw", "ef_fuel", "ncv", "density"],
            ["kerb_weight_kg", "arai_fuel_efficiency_kmpl"],
        ),
        (
            "CAR_COMPACT_SUV",
            "HEV",
            ["fe_test", "k_rw", "ef_fuel", "ncv", "density"],
            ["kerb_weight_kg", "arai_fuel_efficiency_kmpl"],
        ),
        (
            "BUS_CITY",
            "FCEV",
            ["fe_test", "k_rw", "h2_wtt_kg_co2e_per_kg"],
            ["kerb_weight_kg"],
        ),
        (
            "CAR_SEDAN",
            "FCEV",
            ["fe_test", "k_rw", "h2_wtt_kg_co2e_per_kg"],
            ["kerb_weight_kg"],
        ),
    ):
        conn.execute(
            text(
                "INSERT INTO mobius.category_powertrain(subcategory_code, powertrain_code, tier) "
                "VALUES (:c, :pt, 'B') ON CONFLICT DO NOTHING"
            ),
            {"c": sub_c, "pt": pt_c},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.category_profile(subcategory_code, powertrain_code, "
                "required_parameters, required_specifications) "
                "VALUES (:c, :pt, :rp, :rs) "
                "ON CONFLICT (subcategory_code, powertrain_code) DO UPDATE "
                "SET required_parameters = EXCLUDED.required_parameters, "
                "required_specifications = EXCLUDED.required_specifications"
            ),
            {"c": sub_c, "pt": pt_c, "rp": req_p, "rs": req_s},
        )

    # Vehicles covering all 6 categories & all 6 powertrains
    vehicles = [
        ("bev_2w", "2W_SCOOTER", "BEV", "Hero", "Vida", "V1", 125.0, None, None),
        ("bev_car", "CAR_COMPACT_SUV", "BEV", "Tata", "Nexon.ev", "Empowered", 1420.0, None, None),
        (
            "cng_3w",
            "3W_PASSENGER",
            "CNG",
            "Bajaj",
            "RE",
            "CNG",
            400.0,
            "arai_fuel_efficiency_km_per_kg",
            (26.5, "km/kg"),
        ),
        (
            "petrol_a",
            "CAR_COMPACT_SUV",
            "ICE_PETROL",
            "Tata",
            "Nexon",
            "Smart",
            1229.0,
            "arai_fuel_efficiency_kmpl",
            (17.857, "km/L"),
        ),
        (
            "petrol_b",
            "CAR_COMPACT_SUV",
            "ICE_PETROL",
            "Maruti",
            "Brezza",
            "ZXi",
            1180.0,
            "arai_fuel_efficiency_kmpl",
            (22.5, "km/L"),
        ),
        (
            "petrol_cohort",
            "CAR_COMPACT_SUV",
            "ICE_PETROL",
            "Kia",
            "Sonet",
            "HTE",
            1200.0,
            None,
            None,
        ),
        (
            "diesel_car",
            "CAR_COMPACT_SUV",
            "ICE_DIESEL",
            "Tata",
            "Nexon",
            "Diesel",
            1310.0,
            "arai_fuel_efficiency_kmpl",
            (20.5, "km/L"),
        ),
        (
            "hev_car",
            "CAR_COMPACT_SUV",
            "HEV",
            "Toyota",
            "Hyryder",
            "Strong",
            1280.0,
            "arai_fuel_efficiency_kmpl",
            (25.0, "km/L"),
        ),
        ("fcev_starbus", "BUS_CITY", "FCEV", "Tata", "Starbus", "H2", 12000.0, None, None),
        ("fcev_mirai", "CAR_SEDAN", "FCEV", "Toyota", "Mirai", "XLE", 1900.0, None, None),
        ("bev_lgv", "LGV_VAN", "BEV", "Tata", "Ace", "EV", 1800.0, None, None),
        ("diesel_mhgv", "MHGV_RIGID", "ICE_DIESEL", "Tata", "Prima", "2830", 9000.0, None, None),
    ]
    vids: dict[str, uuid.UUID] = {}
    qual_ok = (
        '{"verification":"verified","origin":"india","source_type":"manufacturer",'
        '"publication_status":"draft","transformation":"none","estimation_basis":"measured"}'
    )
    for key, sub, pt, mk, md, var, kerb, eco_code, eco_val in vehicles:
        vid = uuid.uuid4()
        vids[key] = vid
        conn.execute(
            text(
                "INSERT INTO mobius.vehicle_variant("
                "id, dataset_version_id, subcategory_code, powertrain_code, make, model, variant, "
                "model_year, kerb_weight_kg, source_id, source_locator) "
                "VALUES (:id, :dv, :sub, :pt, :mk, :md, :var, 2026, :kerb, :sid, 'p. 1')"
            ),
            {
                "id": vid,
                "dv": dv_id,
                "sub": sub,
                "pt": pt,
                "mk": mk,
                "md": md,
                "var": var,
                "kerb": kerb,
                "sid": src_id,
            },
        )
        conn.execute(
            text(
                "INSERT INTO mobius.vehicle_specification("
                "id, variant_id, code, value, unit_symbol, source_id, locator, "
                "evidence_class, source_observation_status, derivation_status, "
                "evidence_grade, quality) "
                "VALUES (:id, :vid, 'kerb_weight_kg', :val, 'kg', :sid, 'p. 1', "
                "'manufacturer_declared', 'source_observation_verified', 'not_derived', "
                "'exact_oem_declared', CAST(:q AS jsonb))"
            ),
            {"id": uuid.uuid4(), "vid": vid, "val": kerb, "sid": src_id, "q": qual_ok},
        )
        if pt == "BEV":
            conn.execute(
                text(
                    "INSERT INTO mobius.vehicle_specification("
                    "id, variant_id, code, value, unit_symbol, source_id, locator, "
                    "evidence_class, source_observation_status, derivation_status, "
                    "evidence_grade, quality) "
                    "VALUES (:id, :vid, 'battery_capacity_kwh', 30.0, 'kWh', :sid, 'p. 2', "
                    "'manufacturer_declared', 'source_observation_verified', 'not_derived', "
                    "'exact_oem_declared', CAST(:q AS jsonb))"
                ),
                {"id": uuid.uuid4(), "vid": vid, "sid": src_id, "q": qual_ok},
            )
        if eco_code and eco_val:
            conn.execute(
                text(
                    "INSERT INTO mobius.vehicle_specification("
                    "id, variant_id, code, value, unit_symbol, source_id, locator, "
                    "evidence_class, source_observation_status, derivation_status, "
                    "evidence_grade, quality) "
                    "VALUES (:id, :vid, :code, :val, :unit, :sid, 'p. 2', "
                    "'manufacturer_declared', 'source_observation_verified', 'not_derived', "
                    "'exact_oem_declared', CAST(:q AS jsonb))"
                ),
                {
                    "id": uuid.uuid4(),
                    "vid": vid,
                    "code": eco_code,
                    "val": eco_val[0],
                    "unit": eco_val[1],
                    "sid": src_id,
                    "q": qual_ok,
                },
            )
        conn.execute(
            text(
                "INSERT INTO mobius.vehicle_composition("
                "id, variant_id, component, material_process_id, mass_kg, basis, origin, "
                "source_id, locator) "
                "VALUES (:id, :vid, 'body', :mpid, :mass, 'measured', 'india', :sid, 'p. 3')"
            ),
            {"id": uuid.uuid4(), "vid": vid, "mpid": mat_p, "mass": kerb, "sid": src_id},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.vehicle_product_system("
                "variant_id, engine, engine_version, model_ref, boundary, characterisation, "
                "synthetic, model_content_sha256) "
                "VALUES (:vid, 'numpy-fallback', 'numpy-2.5.5', 'mix-vehicle-root', "
                "'cradle_to_gate', 'IPCC-AR6-GWP100', false, :mhash)"
            ),
            {"vid": vid, "mhash": ps_hash},
        )

    # Register inactive canonical release mapping all 6 categories
    rel_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO mobius.canonical_release("
            "id, release_key, label, release_role, dataset_version_id, is_active) "
            "VALUES (:id, :rk, 'Mixed Canonical Test', 'candidate', :dv, false)"
        ),
        {"id": rel_id, "rk": rel_key, "dv": dv_id},
    )
    for seg in ("2W", "3W", "CAR", "BUS", "LGV", "MHGV"):
        conn.execute(
            text(
                "INSERT INTO mobius.canonical_release_category("
                "release_id, segment_code, dataset_version_id) "
                "VALUES (:rid, :seg, :dv)"
            ),
            {"rid": rel_id, "seg": seg, "dv": dv_id},
        )
    return dv_id, lbl, vids


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="Requires isolated disposable PostgreSQL (MOBIUS_TEST_DATABASE=1)",
)
def test_mixed_powertrain_scoped_resolution_and_api_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"]
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    try:
        with engine.begin() as conn:
            dv_id, lbl, vids = _seed_mixed_canonical_dataset(conn)
            approved, research = active_characterisation_sets(
                allow_internal_educational_use=True, allow_research_characterisation=True
            )
            adapter = ProductionNumpyAdapter(
                approved_methods=tuple(approved.keys()),
                approved_factor_sets=approved,
                research_factor_sets=research,
            )
            base_scen = Scenario(
                dataset_version=lbl,
                lifetime_km=150000.0,
                years=15,
                grid_scenario="constant",
                blend="E0",
                full_chain=False,
                occupancy=1.0,
                battery_replacement=0,
                cell_country="IN",
                validation_mode="HACKATHON",
            )

            # 1. Two petrol cars in same dataset resolve DIFFERENT vehicle-specific fe_test
            _, snap_pa = resolve_snapshot(
                conn, vids["petrol_a"], base_scen, adapter, allow_internal_educational_use=True
            )
            _, snap_pb = resolve_snapshot(
                conn, vids["petrol_b"], base_scen, adapter, allow_internal_educational_use=True
            )
            assert snap_pa["parameters"]["fe_test"] == pytest.approx(17.857)
            assert snap_pb["parameters"]["fe_test"] == pytest.approx(22.5)
            assert snap_pa["parameter_defs"]["density"]["original_code"] == "petrol_density"
            assert (
                snap_pa["parameter_defs"]["density"]["conversion_expression"]
                == "value * 0.001 (kg/m3 -> kg/L)"
            )
            assert snap_pa["parameters"]["density"] == pytest.approx(0.7475)
            assert snap_pa["parameters"]["ef_fuel"] == pytest.approx(69.3)

            # 2. Diesel & CNG resolve their own fuel factors (never petrol's)
            _, snap_diesel = resolve_snapshot(
                conn, vids["diesel_car"], base_scen, adapter, allow_internal_educational_use=True
            )
            assert snap_diesel["parameters"]["density"] == pytest.approx(0.8275)
            assert snap_diesel["parameters"]["ncv"] == pytest.approx(43.0)
            assert snap_diesel["parameters"]["ef_fuel"] == pytest.approx(74.1)

            _, snap_cng = resolve_snapshot(
                conn, vids["cng_3w"], base_scen, adapter, allow_internal_educational_use=True
            )
            assert snap_cng["parameters"]["fe_test"] == pytest.approx(26.5)
            assert snap_cng["parameters"]["ncv"] == pytest.approx(48.0)
            assert snap_cng["parameters"]["ef_fuel"] == pytest.approx(56.1)
            assert "density" not in snap_cng["parameters"]

            # 3. Cohort fallback works in HACKATHON with warning, rejected in RESEARCH
            _, snap_cohort = resolve_snapshot(
                conn, vids["petrol_cohort"], base_scen, adapter, allow_internal_educational_use=True
            )
            assert snap_cohort["parameters"]["fe_test"] == pytest.approx(9.0)
            assert any(
                w["rule_code"] == "CONDITIONAL_SEGMENT_AVERAGE_PROXY"
                for w in snap_cohort["validation_warnings"]
            )
            with pytest.raises(MobiusError):
                resolve_snapshot(
                    conn,
                    vids["petrol_cohort"],
                    base_scen.model_copy(update={"validation_mode": "RESEARCH"}),
                    adapter,
                    allow_internal_educational_use=True,
                )

            # 4. BEV cohort km/kWh resolves with boundary disclosure
            _, snap_bev = resolve_snapshot(
                conn, vids["bev_2w"], base_scen, adapter, allow_internal_educational_use=True
            )
            assert snap_bev["parameters"]["eta_batt"] == pytest.approx(38.0)
            assert any(
                w["rule_code"] == "BEV_BOUNDARY_AND_COHORT_DISCLOSURE"
                for w in snap_bev["validation_warnings"]
            )

            # 5. Hydrogen: Starbus & Mirai fail closed without WTT; Starbus runs conditionally
            with pytest.raises(MobiusError, match="Hydrogen WTT"):
                resolve_snapshot(
                    conn,
                    vids["fcev_starbus"],
                    base_scen,
                    adapter,
                    allow_internal_educational_use=True,
                )
            with pytest.raises(MobiusError):
                resolve_snapshot(
                    conn,
                    vids["fcev_mirai"],
                    base_scen,
                    adapter,
                    allow_internal_educational_use=True,
                )
            scen_h2 = base_scen.model_copy(
                update={
                    "user_assumptions": ["h2_wtt_kg_co2e_per_kg"],
                    "overrides": {"h2_wtt_kg_co2e_per_kg": 10.5},
                }
            )
            _, snap_starbus = resolve_snapshot(
                conn, vids["fcev_starbus"], scen_h2, adapter, allow_internal_educational_use=True
            )
            assert snap_starbus["parameters"]["fe_test"] == pytest.approx(16.6)

            # 6. Audit readiness dimensions distinguish missing H2 WTT & cohort proxies
            aud = audit_dataset_version_operational(
                conn,
                dataset_version_id=dv_id,
                dataset_label=lbl,
                mode="HACKATHON",
                allowed_internal=True,
            )
            assert aud["readiness_dimensions"]["catalogue_coverage"] == 12
            assert aud["readiness_dimensions"]["hash_verified"] == 12
            assert aud["root_cause_counts"].get("HYDROGEN_WTT_MISSING", 0) >= 2

            # 6b. Mirai conditional US EPA/DOE reference + partial H2 WTG/delivery factors
            for pcode, punit, pval in (
                ("research-canonical-mirai-2024-us-xle-economy", "km/kg", 115.872768),
                ("research-canonical-h2-us-smr-wtg-co2e", "kg CO2e/kg", 9.3),
                ("research-canonical-h2-us-pipeline-station-co2e", "kg CO2e/kg", 1.2),
            ):
                conn.execute(
                    text("""
                        INSERT INTO mobius.parameter(
                            id, dataset_version_id, code, description, unit_symbol,
                            base_value, low_value, high_value, source_id, locator,
                            publication_status, verification, estimation_basis
                        ) VALUES (
                            :id, :dv, :code, :code, :unit, :val, :val, :val,
                            (SELECT id FROM mobius.source LIMIT 1), 'p. 1',
                            'draft', 'verified', 'estimated'
                        )
                    """),
                    {"id": uuid.uuid4(), "dv": dv_id, "code": pcode, "unit": punit, "val": pval},
                )
            with pytest.raises(MobiusError, match="partial"):
                resolve_snapshot(
                    conn,
                    vids["fcev_mirai"],
                    base_scen,
                    adapter,
                    allow_internal_educational_use=True,
                )
            _, snap_mirai = resolve_snapshot(
                conn, vids["fcev_mirai"], scen_h2, adapter, allow_internal_educational_use=True
            )
            assert snap_mirai["parameters"]["fe_test"] == pytest.approx(115.872768)
            assert any(
                w["rule_code"] == "FOREIGN_MARKET_ECONOMY_PROXY"
                for w in snap_mirai["validation_warnings"]
            )

            # 6c. Superseded ineligible economy + unconsumed metadata
            # (may_transform_values=False) must NOT block HACKATHON calculation.
            nt_lic = uuid.uuid4()
            nt_src = uuid.uuid4()
            nt_code = f"NO-TRANS-{nt_lic.hex[:8]}"
            conn.execute(
                text(
                    "INSERT INTO mobius.licence(id, code, original_licence, may_store_values, "
                    "may_transform_values, may_redistribute_values, may_redistribute_documents, "
                    "attribution, reviewed_on) "
                    "VALUES (:id, :code, 'No Transform', true, false, false, false, "
                    "'Restricted', CURRENT_DATE)"
                ),
                {"id": nt_lic, "code": nt_code},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.source(id, citation_key, title, publisher, source_type, "
                    "licence_id) "
                    "VALUES (:id, :ckey, 'Restricted Source', 'OEM', "
                    "'peer_reviewed', :lid)"
                ),
                {"id": nt_src, "ckey": f"no-trans-src-{nt_src.hex[:8]}", "lid": nt_lic},
            )
            for scode, sval, sunit in (
                ("max_power_kw", 99.0, "kW"),
                ("arai_fuel_efficiency_kmpl", 11.1, "km/L"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO mobius.vehicle_specification("
                        "id, variant_id, code, value, unit_symbol, source_id, locator, quality, "
                        "evidence_class, evidence_grade, source_observation_status, "
                        "derivation_status) "
                        "VALUES (:id, :vid, :code, :val, :unit, :sid, 'p. 9', "
                        '\'{"verification":"verified","estimation_basis":"declared"}\'::jsonb, '
                        "'manufacturer_declared', 'exact_oem_declared', "
                        "'source_observation_verified', 'not_derived')"
                    ),
                    {
                        "id": uuid.uuid4(),
                        "vid": vids["petrol_cohort"],
                        "code": scode,
                        "val": sval,
                        "unit": sunit,
                        "sid": nt_src,
                    },
                )
            _, snap_proxy = resolve_snapshot(
                conn,
                vids["petrol_cohort"],
                base_scen,
                adapter,
                allow_internal_educational_use=True,
            )
            assert snap_proxy["parameters"]["fe_test"] == pytest.approx(9.0)
            assert "max_power_kw" not in snap_proxy["specifications"]
            assert "arai_fuel_efficiency_kmpl" not in snap_proxy["specifications"]

            # 6d. PUBLICATION mode still rejects non-OEM/restricted vehicle
            with pytest.raises(MobiusError):
                resolve_snapshot(
                    conn,
                    vids["petrol_cohort"],
                    base_scen.model_copy(update={"validation_mode": "PUBLICATION"}),
                    adapter,
                    allow_internal_educational_use=True,
                )

            # 6e. Consumed input (kerb_weight_kg) with forbidden transform rights fails closed
            orig_kw_src = conn.execute(
                text(
                    "SELECT source_id FROM mobius.vehicle_specification "
                    "WHERE variant_id = :vid AND code = 'kerb_weight_kg'"
                ),
                {"vid": vids["petrol_cohort"]},
            ).scalar_one()
            conn.execute(
                text(
                    "UPDATE mobius.vehicle_specification SET source_id = :sid "
                    "WHERE variant_id = :vid AND code = 'kerb_weight_kg'"
                ),
                {"sid": nt_src, "vid": vids["petrol_cohort"]},
            )
            with pytest.raises(MobiusError, match="kerb_weight_kg"):
                resolve_snapshot(
                    conn,
                    vids["petrol_cohort"],
                    base_scen,
                    adapter,
                    allow_internal_educational_use=True,
                )
            conn.execute(
                text(
                    "UPDATE mobius.vehicle_specification SET source_id = :sid "
                    "WHERE variant_id = :vid AND code = 'kerb_weight_kg'"
                ),
                {"sid": orig_kw_src, "vid": vids["petrol_cohort"]},
            )

        # 7. Real API end-to-end execution + comparison + tornado sensitivity
        monkeypatch.setenv("MOBIUS_DATABASE_URL", sa_url)
        monkeypatch.setenv("MOBIUS_ENGINE", "numpy")
        monkeypatch.setenv("MOBIUS_INTERNAL_ACCESS_TOKEN", "mix-secret")
        monkeypatch.setenv("MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE", "true")
        monkeypatch.setenv("MOBIUS_ALLOW_RESEARCH_CHARACTERISATION", "true")
        get_settings.cache_clear()

        with TestClient(create_app()) as client:
            assert (
                client.post("/api/v1/internal/session", json={"token": "mix-secret"}).status_code
                == 200
            )
            scen_json = {
                "dataset_version": lbl,
                "lifetime_km": 150000.0,
                "years": 15,
                "grid_scenario": "constant",
                "blend": "E0",
                "full_chain": False,
                "occupancy": 1.0,
                "battery_replacement": 0,
                "cell_country": "IN",
                "validation_mode": "HACKATHON",
            }
            r_pa = client.post(
                "/api/v1/runs", json={"variant_id": str(vids["petrol_a"]), "scenario": scen_json}
            )
            r_pb = client.post(
                "/api/v1/runs", json={"variant_id": str(vids["petrol_b"]), "scenario": scen_json}
            )
            r_ds = client.post(
                "/api/v1/runs", json={"variant_id": str(vids["diesel_car"]), "scenario": scen_json}
            )
            r_bev = client.post(
                "/api/v1/runs", json={"variant_id": str(vids["bev_car"]), "scenario": scen_json}
            )
            assert (
                r_pa.status_code == 202
                and r_pb.status_code == 202
                and r_ds.status_code == 202
                and r_bev.status_code == 202
            )
            id_pa, id_pb, id_ds, id_bev = (
                r_pa.json()["id"],
                r_pb.json()["id"],
                r_ds.json()["id"],
                r_bev.json()["id"],
            )

            for _ in range(40):
                client.app.state.execution.process_once()  # type: ignore[attr-defined]
                statuses = [
                    client.get(f"/api/v1/runs/{rid}").json()["status"]
                    for rid in (id_pa, id_pb, id_ds, id_bev)
                ]
                if all(s in {"succeeded", "failed"} for s in statuses):
                    break
                time.sleep(0.1)
            assert statuses == ["succeeded", "succeeded", "succeeded", "succeeded"]

            res_pa = client.get(f"/api/v1/runs/{id_pa}/results").json()
            res_pb = client.get(f"/api/v1/runs/{id_pb}/results").json()
            assert (
                res_pa["total_kg_co2e"] > res_pb["total_kg_co2e"]
            )  # 17.857 km/L emits more than 22.5 km/L
            assert len(res_pa["stages"]) == 7
            assert sum(s["kg_co2e"] for s in res_pa["stages"]) == pytest.approx(
                res_pa["total_kg_co2e"], rel=1e-6
            )

            r_sens = client.post("/api/v1/sensitivity/tornado", json={"run_ids": [id_bev, id_pa]})
            assert r_sens.status_code == 200, r_sens.text
            assert len(r_sens.json()["bars"]) >= 1

            # 8. Hydrogen pathway explicit scenarios (ICCT 2021 passenger & ICCT 2024 HDV)
            with engine.begin() as conn:
                for pcode, pval in (
                    ("research-canonical-h2-india-icct2021-passenger-blue", 4.1),
                    ("research-canonical-h2-india-icct2021-passenger-green", 0.8),
                    ("research-canonical-h2-india-icct2021-passenger-grey", 11.4),
                    ("research-canonical-h2-india-icct2024-hdv-green", 1.1),
                    ("research-canonical-h2-india-icct2024-hdv-grey", 12.2),
                ):
                    conn.execute(
                        text("""
                            INSERT INTO mobius.parameter(
                                id, dataset_version_id, code, description, unit_symbol,
                                base_value, low_value, high_value, source_id, locator,
                                publication_status, verification, estimation_basis
                            ) VALUES (
                                :id, :dv, :code, :code, 'kg CO2e/kg H2', :val, :val, :val,
                                (
                                    SELECT id FROM mobius.source
                                    WHERE citation_key != 'no-trans-src' LIMIT 1
                                ),
                                'Table 2', 'draft', 'verified', 'estimated'
                            )
                        """),
                        {"id": uuid.uuid4(), "dv": dv_id, "code": pcode, "val": pval},
                    )

            # Fail closed without explicit hydrogen_pathway
            r_mirai_fail = client.post(
                "/api/v1/runs", json={"variant_id": str(vids["fcev_mirai"]), "scenario": scen_json}
            )
            assert r_mirai_fail.status_code == 409

            # Scenario-aware coverage must use the same effective parameter
            # resolution as submission, not retain obsolete static alias gaps.
            for name, pathway, expected_complete in (
                ("fcev_mirai", None, False),
                ("fcev_mirai", "green", True),
                ("fcev_starbus", "green", True),
                ("fcev_starbus", "blue", False),
            ):
                coverage_scenario = {**scen_json, "hydrogen_pathway": pathway}
                response = client.get(
                    f"/api/v1/variants/{vids[name]}/coverage",
                    params={"scenario": json.dumps(coverage_scenario)},
                )
                assert response.status_code == 200, response.text
                coverage_report = response.json()
                assert coverage_report["complete"] is expected_complete, coverage_report

            # Explicit Mirai green vs grey, and Starbus green vs grey
            r_mirai_green = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(vids["fcev_mirai"]),
                    "scenario": {**scen_json, "hydrogen_pathway": "green"},
                },
            )
            r_mirai_grey = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(vids["fcev_mirai"]),
                    "scenario": {**scen_json, "hydrogen_pathway": "grey"},
                },
            )
            r_starbus_green = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(vids["fcev_starbus"]),
                    "scenario": {**scen_json, "hydrogen_pathway": "green"},
                },
            )
            r_starbus_blue = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(vids["fcev_starbus"]),
                    "scenario": {**scen_json, "hydrogen_pathway": "blue"},
                },
            )
            assert r_mirai_green.status_code == 202
            assert r_mirai_grey.status_code == 202
            assert r_starbus_green.status_code == 202
            assert r_starbus_blue.status_code == 409  # no HDV blue pathway

            h2_ids = [
                r_mirai_green.json()["id"],
                r_mirai_grey.json()["id"],
                r_starbus_green.json()["id"],
            ]
            for _ in range(40):
                client.app.state.execution.process_once()  # type: ignore[attr-defined]
                h2_statuses = [client.get(f"/api/v1/runs/{rid}").json()["status"] for rid in h2_ids]
                if all(s in {"succeeded", "failed"} for s in h2_statuses):
                    break
                time.sleep(0.1)
            assert h2_statuses == ["succeeded", "succeeded", "succeeded"]

            res_mg = client.get(f"/api/v1/runs/{h2_ids[0]}/results").json()
            res_mgr = client.get(f"/api/v1/runs/{h2_ids[1]}/results").json()
            res_sg = client.get(f"/api/v1/runs/{h2_ids[2]}/results").json()
            assert res_mgr["total_kg_co2e"] > res_mg["total_kg_co2e"]
            assert "HYDROGEN_PATHWAY_SCENARIO" in res_mg["limitation_codes"]
            assert any(
                "not represent actual pilot fuel supply measurements" in lim
                for lim in res_mg["limitations"]
            )
            assert "HYDROGEN_PATHWAY_SCENARIO" in res_sg["limitation_codes"]
            assert sum(s["kg_co2e"] for s in res_mg["stages"]) == pytest.approx(
                res_mg["total_kg_co2e"], rel=1e-6
            )
            assert sum(s["kg_co2e"] for s in res_sg["stages"]) == pytest.approx(
                res_sg["total_kg_co2e"], rel=1e-6
            )
    finally:
        get_settings.cache_clear()
        engine.dispose()


def test_hydrogen_pathway_explicit_selection_and_rights() -> None:
    """Explicit hydrogen pathway selection enforces segment, rights, provenance, and disclosures."""
    from app.parameter_resolution import resolve_scoped_parameters

    base_params = [
        {
            "code": "research-canonical-h2-india-icct2021-passenger-blue",
            "description": "ICCT 2021 passenger blue H2",
            "unit_symbol": "kg CO2e/kg H2",
            "base_value": 4.1,
            "low_value": 3.5,
            "high_value": 5.0,
            "source_id": "src-icct-2021",
            "citation_key": "icct-india-h2-2021",
            "locator": "Table 2",
            "verification": "verified",
            "may_store_values": True,
            "may_transform_values": True,
            "may_redistribute_values": True,
        },
        {
            "code": "research-canonical-h2-india-icct2021-passenger-green",
            "description": "ICCT 2021 passenger green H2",
            "unit_symbol": "kg CO2e/kg H2",
            "base_value": 0.8,
            "low_value": 0.5,
            "high_value": 1.2,
            "source_id": "src-icct-2021",
            "citation_key": "icct-india-h2-2021",
            "locator": "Table 2",
            "verification": "verified",
            "may_store_values": True,
            "may_transform_values": True,
            "may_redistribute_values": False,
        },
        {
            "code": "research-canonical-h2-india-icct2021-passenger-grey",
            "description": "ICCT 2021 passenger grey H2",
            "unit_symbol": "kg CO2e/kg H2",
            "base_value": 11.4,
            "low_value": 10.0,
            "high_value": 13.0,
            "source_id": "src-icct-2021",
            "citation_key": "icct-india-h2-2021",
            "locator": "Table 2",
            "verification": "verified",
            "may_store_values": True,
            "may_transform_values": True,
            "may_redistribute_values": True,
        },
        {
            "code": "research-canonical-h2-india-icct2024-hdv-green",
            "description": "ICCT 2024 HDV green H2",
            "unit_symbol": "kg CO2e/kg H2",
            "base_value": 1.1,
            "low_value": 0.8,
            "high_value": 1.5,
            "source_id": "src-icct-2024",
            "citation_key": "icct-india-hdv-2024",
            "locator": "Table 4",
            "verification": "verified",
            "may_store_values": True,
            "may_transform_values": True,
            "may_redistribute_values": True,
        },
        {
            "code": "research-canonical-h2-india-icct2024-hdv-grey",
            "description": "ICCT 2024 HDV grey H2",
            "unit_symbol": "kg CO2e/kg H2",
            "base_value": 12.2,
            "low_value": 11.0,
            "high_value": 13.5,
            "source_id": "src-icct-2024",
            "citation_key": "icct-india-hdv-2024",
            "locator": "Table 4",
            "verification": "verified",
            "may_store_values": True,
            "may_transform_values": True,
            "may_redistribute_values": True,
        },
    ]

    # Never silently choose a pathway when hydrogen_pathway is None
    idx_none, _, _ = resolve_scoped_parameters(
        raw_parameters=base_params,
        variant_specs=[],
        powertrain_code="FCEV",
        subcategory_code="CAR_SEDAN",
        validation_mode="HACKATHON",
        allow_internal_educational_use=True,
        user_assumptions=[],
        hydrogen_pathway=None,
    )
    assert "h2_wtt_kg_co2e_per_kg" not in idx_none

    # Explicit passenger pathways
    for pw, expected_code, expected_val in (
        ("blue", "research-canonical-h2-india-icct2021-passenger-blue", 4.1),
        ("green", "research-canonical-h2-india-icct2021-passenger-green", 0.8),
        ("grey", "research-canonical-h2-india-icct2021-passenger-grey", 11.4),
    ):
        idx, warn, prov = resolve_scoped_parameters(
            raw_parameters=base_params,
            variant_specs=[],
            powertrain_code="FCEV",
            subcategory_code="CAR_SEDAN",
            validation_mode="HACKATHON",
            allow_internal_educational_use=True,
            user_assumptions=[],
            hydrogen_pathway=pw,
        )
        assert idx["h2_wtt_kg_co2e_per_kg"]["base_value"] == pytest.approx(expected_val)
        assert prov["h2_wtt_kg_co2e_per_kg"]["original_code"] == expected_code
        assert prov["h2_wtt_kg_co2e_per_kg"]["hydrogen_pathway"] == pw
        assert any(w["rule_code"] == "HYDROGEN_PATHWAY_SCENARIO_DISCLOSURE" for w in warn)

    # Source rights enforcement: non-redistributable green pathway rejected in PUBLICATION mode
    with pytest.raises(ValueError, match="source-rights"):
        resolve_scoped_parameters(
            raw_parameters=base_params,
            variant_specs=[],
            powertrain_code="FCEV",
            subcategory_code="CAR_SEDAN",
            validation_mode="PUBLICATION",
            allow_internal_educational_use=True,
            user_assumptions=[],
            hydrogen_pathway="green",
        )

    # HDV green/grey work; HDV blue fails closed
    idx_hdv, _, prov_hdv = resolve_scoped_parameters(
        raw_parameters=base_params,
        variant_specs=[],
        powertrain_code="FCEV",
        subcategory_code="BUS_CITY",
        validation_mode="HACKATHON",
        allow_internal_educational_use=True,
        user_assumptions=[],
        hydrogen_pathway="green",
    )
    assert idx_hdv["h2_wtt_kg_co2e_per_kg"]["base_value"] == pytest.approx(1.1)
    assert prov_hdv["h2_wtt_kg_co2e_per_kg"]["original_code"] == (
        "research-canonical-h2-india-icct2024-hdv-green"
    )
    with pytest.raises(ValueError, match="not available"):
        resolve_scoped_parameters(
            raw_parameters=base_params,
            variant_specs=[],
            powertrain_code="FCEV",
            subcategory_code="BUS_CITY",
            validation_mode="HACKATHON",
            allow_internal_educational_use=True,
            user_assumptions=[],
            hydrogen_pathway="blue",
        )
