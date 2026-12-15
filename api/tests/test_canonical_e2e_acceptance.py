"""End-to-end acceptance tests for canonical multi-dataset construction and validation modes."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.compare_canonical_datasets import compare_datasets  # noqa: E402
from scripts.consolidate_canonical_release import (  # noqa: E402
    consolidate_multi_dataset_release,
)

from app.config import get_settings  # noqa: E402
from app.engine_adapter import ProductionNumpyAdapter  # noqa: E402
from app.errors import MobiusError  # noqa: E402
from app.execution import active_characterisation_sets, resolve_snapshot  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas import Scenario  # noqa: E402


def _seed_legacy_multi_source_fixture(conn) -> tuple[str, str, dict[str, uuid.UUID]]:
    """Create two overlapping legacy datasets covering all 6 vehicle categories."""
    ds_a = uuid.uuid4()
    ds_b = uuid.uuid4()
    lbl_a = f"legacy-src-a-{ds_a.hex[:6]}"
    lbl_b = f"legacy-src-b-{ds_b.hex[:6]}"

    for dv_id, lbl in [(ds_a, lbl_a), (ds_b, lbl_b)]:
        conn.execute(
            text("""
                INSERT INTO mobius.dataset_version(
                    id, label, status, is_synthetic, research_reference_only
                ) VALUES (:id, :lbl, 'draft', false, false)
            """),
            {"id": dv_id, "lbl": lbl},
        )

    lic_pub = uuid.uuid4()
    lic_rest = uuid.uuid4()
    conn.execute(
        text("""
            INSERT INTO mobius.licence(
                id, code, original_licence, may_store_values, may_transform_values,
                may_redistribute_values, may_redistribute_documents, attribution, reviewed_on
            ) VALUES (
                :id, :code, 'Open Test', true, true, true, true, 'Open Test Attribution',
                CURRENT_DATE
            )
        """),
        {"id": lic_pub, "code": f"OPEN-{lic_pub.hex[:6]}"},
    )
    conn.execute(
        text("""
            INSERT INTO mobius.licence(
                id, code, original_licence, may_store_values, may_transform_values,
                may_redistribute_values, may_redistribute_documents, attribution, reviewed_on
            ) VALUES (
                :id, :code, 'Restricted Test', true, true, false, false,
                'Restricted Test Attribution', CURRENT_DATE
            )
        """),
        {"id": lic_rest, "code": f"REST-{lic_rest.hex[:6]}"},
    )
    src_pub = uuid.uuid4()
    src_rest = uuid.uuid4()
    conn.execute(
        text("""
            INSERT INTO mobius.source(id, citation_key, title, publisher, source_type, licence_id)
            VALUES (:id, :ck, 'Public OEM Spec', 'OEM', 'manufacturer', :lid)
        """),
        {"id": src_pub, "ck": f"pub-src-{src_pub.hex[:6]}", "lid": lic_pub},
    )
    conn.execute(
        text("""
            INSERT INTO mobius.source(id, citation_key, title, publisher, source_type, licence_id)
            VALUES (:id, :ck, 'Restricted Spec', 'Internal', 'industry', :lid)
        """),
        {"id": src_rest, "ck": f"rest-src-{src_rest.hex[:6]}", "lid": lic_rest},
    )
    doc_pub = uuid.uuid4()
    conn.execute(
        text("""
            INSERT INTO mobius.source_document(id, source_id, sha256, storage_path, media_type)
            VALUES (:id, :sid, :sha, 'sanitized://pub.pdf', 'application/pdf')
        """),
        {"id": doc_pub, "sid": src_pub, "sha": doc_pub.hex * 2},
    )

    # Unit families, units, minimal process & material per dataset
    mats: dict[uuid.UUID, uuid.UUID] = {}
    for dv_id in (ds_a, ds_b):
        uf_mass = uuid.uuid4()
        u_kg = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO mobius.unit_family(id, dataset_version_id, code, reference_unit) "
                "VALUES (:id, :dv, 'mass', 'kg')"
            ),
            {"id": uf_mass, "dv": dv_id},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.unit("
                "id, dataset_version_id, family_id, symbol, factor_to_reference"
                ") VALUES (:id, :dv, :fid, 'kg', 1.0)"
            ),
            {"id": u_kg, "dv": dv_id, "fid": uf_mass},
        )
        mat_p = uuid.uuid4()
        mats[dv_id] = mat_p
        conn.execute(
            text("""
                INSERT INTO mobius.process(
                    id, dataset_version_id, code, name, stage, boundary, gas_basis,
                    embeds_electricity, geography, reference_year, source_type, verification,
                    origin, origin_geography, origin_year, transformation, estimation_basis,
                    estimation_method, publication_status
                ) VALUES (
                    :id, :dv, 'steel-test-mat', 'Steel Test Material', 'materials',
                    'cradle_to_gate', 'co2', false, 'IN', 2026, 'industry', 'verified',
                    'india', 'IN', 2026, 'none', 'measured', NULL, 'draft'
                )
            """),
            {"id": mat_p, "dv": dv_id},
        )
        ex_ref = uuid.uuid4()
        ex_co2 = uuid.uuid4()
        conn.execute(
            text("""
                INSERT INTO mobius.exchange(
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id
                ) VALUES (:id, :pid, 'output', 'steel-test-mat', true, false, 1.0, :uid)
            """),
            {"id": ex_ref, "pid": mat_p, "uid": u_kg},
        )
        conn.execute(
            text("""
                INSERT INTO mobius.exchange(
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id
                ) VALUES (:id, :pid, 'output', 'co2_fossil_air', false, true, 2.0, :uid)
            """),
            {"id": ex_co2, "pid": mat_p, "uid": u_kg},
        )
        conn.execute(
            text("""
                INSERT INTO mobius.exchange_source(
                    exchange_id, source_id, role, source_document_id, locator
                )
                VALUES (:eid, :sid, 'primary', :sdid, 'p. 1')
            """),
            {"eid": ex_co2, "sid": src_pub, "sdid": doc_pub},
        )
        uf_cnt = uuid.uuid4()
        u_item = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO mobius.unit_family(id, dataset_version_id, code, reference_unit) "
                "VALUES (:id, :dv, 'count', 'item')"
            ),
            {"id": uf_cnt, "dv": dv_id},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.unit("
                "id, dataset_version_id, family_id, symbol, factor_to_reference"
                ") VALUES (:id, :dv, :fid, 'item', 1.0)"
            ),
            {"id": u_item, "dv": dv_id, "fid": uf_cnt},
        )
        root_p = uuid.uuid4()
        conn.execute(
            text("""
                INSERT INTO mobius.process(
                    id, dataset_version_id, code, name, stage, boundary, gas_basis,
                    embeds_electricity, geography, reference_year, source_type, verification,
                    origin, origin_geography, origin_year, transformation, estimation_basis,
                    estimation_method, publication_status
                ) VALUES (
                    :id, :dv, 'vehicle-root', 'Vehicle Root Assembly', 'assembly',
                    'cradle_to_gate', 'co2', false, 'IN', 2026, 'industry', 'verified',
                    'india', 'IN', 2026, 'none', 'measured', NULL, 'draft'
                )
            """),
            {"id": root_p, "dv": dv_id},
        )
        conn.execute(
            text("""
                INSERT INTO mobius.exchange(
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id
                ) VALUES (:id, :pid, 'output', 'vehicle-root', true, false, 1.0, :uid)
            """),
            {"id": uuid.uuid4(), "pid": root_p, "uid": u_item},
        )
        conn.execute(
            text("""
                INSERT INTO mobius.exchange(
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id, provider_id, required_boundary_tag
                ) VALUES (
                    :id, :pid, 'input', 'steel-test-mat', false, false, 100.0, :uid, :prov,
                    'cradle_to_gate'
                )
            """),
            {"id": uuid.uuid4(), "pid": root_p, "uid": u_kg, "prov": mat_p},
        )
        uf_dist = uuid.uuid4()
        u_km = uuid.uuid4()
        conn.execute(
            text(
                "INSERT INTO mobius.unit_family(id, dataset_version_id, code, reference_unit) "
                "VALUES (:id, :dv, 'distance', 'km')"
            ),
            {"id": uf_dist, "dv": dv_id},
        )
        conn.execute(
            text(
                "INSERT INTO mobius.unit("
                "id, dataset_version_id, family_id, symbol, factor_to_reference"
                ") VALUES (:id, :dv, :fid, 'km', 1.0)"
            ),
            {"id": u_km, "dv": dv_id, "fid": uf_dist},
        )
        for st_code, st_stage, st_uid in [
            ("comp-test", "components", u_item),
            ("dist-test", "distribution", u_item),
            ("maint-test", "maintenance", u_km),
            ("eol-test", "end_of_life", u_item),
        ]:
            sp_id = uuid.uuid4()
            conn.execute(
                text("""
                    INSERT INTO mobius.process(
                        id, dataset_version_id, code, name, stage, boundary, gas_basis,
                        embeds_electricity, geography, reference_year, source_type, verification,
                        origin, origin_geography, origin_year, transformation, estimation_basis,
                        estimation_method, publication_status
                    ) VALUES (
                        :id, :dv, :code, :code, :stage,
                        'cradle_to_gate', 'co2', false, 'IN', 2026, 'industry', 'verified',
                        'india', 'IN', 2026, 'none', 'measured', NULL, 'draft'
                    )
                """),
                {"id": sp_id, "dv": dv_id, "code": st_code, "stage": st_stage},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.exchange(
                        id, process_id, direction, flow_code, is_reference, is_elementary,
                        amount, unit_id
                    ) VALUES (:id, :pid, 'output', :code, true, false, 1.0, :uid)
                """),
                {"id": uuid.uuid4(), "pid": sp_id, "code": st_code, "uid": st_uid},
            )
            sp_co2 = uuid.uuid4()
            conn.execute(
                text("""
                    INSERT INTO mobius.exchange(
                        id, process_id, direction, flow_code, is_reference, is_elementary,
                        amount, unit_id
                    ) VALUES (:id, :pid, 'output', 'co2_fossil_air', false, true, 0.5, :uid)
                """),
                {"id": sp_co2, "pid": sp_id, "uid": u_kg},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.exchange_source(
                        exchange_id, source_id, role, source_document_id, locator
                    )
                    VALUES (:eid, :sid, 'primary', :sdid, 'p. 1')
                """),
                {"eid": sp_co2, "sid": src_pub, "sdid": doc_pub},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.exchange(
                        id, process_id, direction, flow_code, is_reference, is_elementary,
                        amount, unit_id, provider_id, required_boundary_tag
                    ) VALUES (
                        :id, :pid, 'input', :code, false, false, 1.0, :uid, :prov, 'cradle_to_gate'
                    )
                """),
                {"id": uuid.uuid4(), "pid": root_p, "code": st_code, "uid": st_uid, "prov": sp_id},
            )
        for pcode, punit, pbase, plow, phigh in [
            ("density", "kg/L", 0.75, 0.72, 0.78),
            ("ef_fuel", "kg CO2/GJ", 70.0, 65.0, 75.0),
            ("fe_test", "km/L", 15.0, 12.0, 18.0),
            ("k_rw", "ratio", 0.8, 0.7, 0.9),
            ("ncv", "MJ/kg", 44.0, 43.0, 45.0),
            ("grid_ef", "kg CO2/kWh", 0.675, 0.55, 0.75),
            ("eta_batt", "ratio", 0.9, 0.85, 0.95),
            ("eta_chg", "fraction", 0.9, 0.85, 0.95),
            ("lambda_td", "fraction", 0.15, 0.10, 0.20),
            ("uf_ev", "fraction", 0.8, 0.6, 0.9),
        ]:
            conn.execute(
                text("""
                    INSERT INTO mobius.parameter(
                        id, dataset_version_id, code, description, unit_symbol,
                        base_value, low_value, high_value, source_id, locator,
                        publication_status, verification
                    ) VALUES (
                        :id, :dv, :code, :code, :unit,
                        :base, :low, :high, :sid, 'p. 1',
                        'draft', 'verified'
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
                    "sid": src_pub,
                },
            )

    # Seed vehicles across all 6 segments: 2W, 3W, CAR, BUS, LGV, MHGV
    # Note: CAR is present in BOTH ds_a and ds_b with conflicting kerb_weight_kg (1229 vs 1250)
    defs = [
        (ds_a, "2W_SCOOTER", "BEV", "Hero", "Vida", "V1", 125.0, src_pub),
        (ds_a, "3W_PASSENGER", "CNG", "Bajaj", "RE", "Compact", 400.0, src_pub),
        (ds_a, "CAR_COMPACT_SUV", "ICE_PETROL", "Tata", "Nexon", "Smart", 1229.0, src_pub),
        (ds_b, "CAR_COMPACT_SUV", "ICE_PETROL", "Tata", "Nexon", "Smart", 1250.0, src_rest),
        (ds_b, "CAR_COMPACT_SUV", "BEV", "Tata", "Nexon.ev", "Empowered", 1420.0, src_pub),
        (ds_b, "BUS_CITY", "FCEV", "Tata", "Starbus", "H2", 12000.0, src_pub),
        (ds_b, "LGV_VAN", "BEV", "Tata", "Ace", "EV", 1800.0, src_pub),
        (ds_b, "MHGV_RIGID", "ICE_DIESEL", "Tata", "Prima", "2830", 9000.0, src_pub),
    ]
    created_vids: dict[str, uuid.UUID] = {}
    for dv_id, sub, pt, make, model, var, kerb, sid in defs:
        vid = uuid.uuid4()
        created_vids[f"{dv_id}:{sub}:{pt}"] = vid
        conn.execute(
            text("""
                INSERT INTO mobius.vehicle_variant(
                    id, dataset_version_id, subcategory_code, powertrain_code, make, model, variant,
                    model_year, kerb_weight_kg, source_id, source_locator
                ) VALUES (
                    :id, :dv, :sub, :pt, :make, :model, :var, 2026, :kerb, :sid, 'p. 1'
                )
            """),
            {
                "id": vid,
                "dv": dv_id,
                "sub": sub,
                "pt": pt,
                "make": make,
                "model": model,
                "var": var,
                "kerb": kerb,
                "sid": sid,
            },
        )
        # Kerb spec (ds_a CAR uses model_family_range so HACKATHON passes, PUBLICATION fails)
        ev_class = (
            "model_family_range"
            if (dv_id == ds_a and sub == "CAR_COMPACT_SUV")
            else "manufacturer_declared"
        )
        ev_grade = (
            "model_family_range"
            if (dv_id == ds_a and sub == "CAR_COMPACT_SUV")
            else "exact_oem_declared"
        )
        deriv = (
            "derivation_verified" if (dv_id == ds_a and sub == "CAR_COMPACT_SUV") else "not_derived"
        )
        kerb_qual = (
            '{"verification":"verified","origin":"india","source_type":"manufacturer",'
            '"publication_status":"draft",'
            '"transformation":"none","estimation_basis":"estimated","spec_grade":"model_family_range"}'
            if (dv_id == ds_a and sub == "CAR_COMPACT_SUV")
            else '{"verification":"verified","origin":"india","source_type":"manufacturer",'
            '"publication_status":"draft","transformation":"none","estimation_basis":"measured"}'
        )
        conn.execute(
            text("""
                INSERT INTO mobius.vehicle_specification(
                    id, variant_id, code, value, unit_symbol, source_id, locator,
                    evidence_class, source_observation_status, derivation_status,
                    evidence_grade, quality
                ) VALUES (
                    :id, :vid, 'kerb_weight_kg', :val, 'kg', :sid, 'p. 1',
                    :evc, 'source_observation_verified', :ds, :evg,
                    CAST(:qual AS jsonb)
                )
            """),
            {
                "id": uuid.uuid4(),
                "vid": vid,
                "val": kerb,
                "sid": sid,
                "evc": ev_class,
                "ds": deriv,
                "evg": ev_grade,
                "qual": kerb_qual,
            },
        )
        # Energy/fuel spec
        fe_code = "energy_consumption_wh_per_km" if pt == "BEV" else "arai_fuel_efficiency_kmpl"
        fe_unit = "Wh/km" if pt == "BEV" else "km/L"
        conn.execute(
            text("""
                INSERT INTO mobius.vehicle_specification(
                    id, variant_id, code, value, unit_symbol, source_id, locator,
                    evidence_class, source_observation_status, derivation_status,
                    evidence_grade, quality
                ) VALUES (
                    :id, :vid, :code, 18.0, :unit, :sid, 'p. 2',
                    'manufacturer_declared', 'source_observation_verified', 'not_derived',
                    'exact_oem_declared',
                    '{"verification":"verified","origin":"india","source_type":"manufacturer","publication_status":"draft","transformation":"none","estimation_basis":"measured"}'::jsonb
                )
            """),
            {"id": uuid.uuid4(), "vid": vid, "code": fe_code, "unit": fe_unit, "sid": src_pub},
        )
        if pt == "BEV":
            conn.execute(
                text("""
                    INSERT INTO mobius.vehicle_specification(
                        id, variant_id, code, value, unit_symbol, source_id, locator,
                        evidence_class, source_observation_status, derivation_status,
                        evidence_grade, quality
                    ) VALUES (
                        :id, :vid, 'battery_capacity_kwh', 30.0, 'kWh', :sid, 'p. 3',
                        'manufacturer_declared', 'source_observation_verified', 'not_derived',
                        'exact_oem_declared',
                        '{"verification":"verified","origin":"india","source_type":"manufacturer","publication_status":"draft","transformation":"none","estimation_basis":"measured"}'::jsonb
                    )
                """),
                {"id": uuid.uuid4(), "vid": vid, "sid": src_pub},
            )
        # Composition matching kerb mass (0% error -> within 3% tolerance)
        conn.execute(
            text("""
                INSERT INTO mobius.vehicle_composition(
                    id, variant_id, component, material_process_id, mass_kg,
                    basis, origin, source_id, locator
                ) VALUES (:id, :vid, 'body', :mpid, :mass, 'measured', 'india', :sid, 'p. 4')
            """),
            {"id": uuid.uuid4(), "vid": vid, "mpid": mats[dv_id], "mass": kerb, "sid": src_pub},
        )
        # Product system pin
        conn.execute(
            text("""
                INSERT INTO mobius.vehicle_product_system(
                    variant_id, engine, engine_version, model_ref, boundary,
                    characterisation, synthetic, model_content_sha256
                ) VALUES (
                    :vid, 'numpy-fallback', 'numpy-2.5.5', 'vehicle-root', 'cradle_to_gate',
                    'IPCC-AR6-GWP100', false, :mhash
                )
            """),
            {"vid": vid, "mhash": uuid.uuid4().hex * 2},
        )
    return lbl_a, lbl_b, created_vids


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="Requires isolated disposable PostgreSQL (MOBIUS_TEST_DATABASE=1)",
)
def test_canonical_e2e_multi_dataset_construction_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"]
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    rel_key = f"e2e-canon-{uuid.uuid4().hex[:6]}"
    target_lbl = f"e2e-canon-ds-{uuid.uuid4().hex[:6]}"
    prev_rel_key = f"e2e-prev-{uuid.uuid4().hex[:6]}"

    try:
        with engine.begin() as conn:
            # Ensure subcategories exist for LGV_VAN and MHGV_RIGID if not seeded
            for sc, seg, nm, fu in [
                ("LGV_VAN", "LGV", "Van", "tonne_km"),
                ("MHGV_RIGID", "MHGV", "Rigid Truck", "tonne_km"),
            ]:
                conn.execute(
                    text("""
                        INSERT INTO mobius.subcategory(code, segment_code, name, functional_unit)
                        VALUES (:c, :s, :n, :fu) ON CONFLICT (code) DO NOTHING
                    """),
                    {"c": sc, "s": seg, "n": nm, "fu": fu},
                )
                for pt in ("BEV", "ICE_DIESEL"):
                    conn.execute(
                        text("""
                            INSERT INTO mobius.category_powertrain(
                                subcategory_code, powertrain_code, tier
                            ) VALUES (:c, :pt, 'C') ON CONFLICT DO NOTHING
                        """),
                        {"c": sc, "pt": pt},
                    )
                    conn.execute(
                        text("""
                            INSERT INTO mobius.category_profile(
                                subcategory_code, powertrain_code, required_parameters
                            ) VALUES (:c, :pt, ARRAY['grid_ef']) ON CONFLICT DO NOTHING
                        """),
                        {"c": sc, "pt": pt},
                    )
            conn.execute(
                text("""
                    INSERT INTO mobius.category_profile(
                        subcategory_code, powertrain_code, required_parameters,
                        required_specifications
                    ) VALUES (
                        '2W_SCOOTER', 'BEV',
                        ARRAY['grid_ef', 'eta_batt', 'eta_chg', 'lambda_td'],
                        ARRAY[
                            'kerb_weight_kg',
                            'energy_consumption_wh_per_km',
                            'battery_capacity_kwh'
                        ]
                    ) ON CONFLICT DO NOTHING
                """)
            )

            lbl_a, lbl_b, _ = _seed_legacy_multi_source_fixture(conn)

            # 1-2. Dry-run consolidation & conflict detection
            dry = consolidate_multi_dataset_release(
                conn,
                source_dataset_labels=[lbl_a, lbl_b],
                target_dataset_label=target_lbl,
                release_key=rel_key,
                release_label="E2E Canonical Release",
                dry_run=True,
            )
            assert dry["dry_run"] is True
            assert dry["unique_vehicles"] == 7
            assert all(
                dry["category_counts"][c] >= 1 for c in ("2W", "3W", "CAR", "BUS", "LGV", "MHGV")
            )
            assert any(
                c["type"] == "CONFLICTING_SPEC_EVIDENCE" and c["field"] == "kerb_weight_kg"
                for c in dry["conflicts"]
            )

            # 3-5. Build genuinely new candidate dataset & verify idempotent re-run
            for _ in range(2):
                applied = consolidate_multi_dataset_release(
                    conn,
                    source_dataset_labels=[lbl_a, lbl_b],
                    target_dataset_label=target_lbl,
                    release_key=rel_key,
                    release_label="E2E Canonical Release",
                    dry_run=False,
                )
                assert applied["dry_run"] is False
                assert applied["unique_vehicles"] == 7

            # 6. Verify copied specs, compositions, and lineage
            cand_dv_id = uuid.UUID(applied["target_dataset_id"])
            cand_v_cnt = conn.execute(
                text("SELECT count(*) FROM mobius.vehicle_variant WHERE dataset_version_id = :dv"),
                {"dv": cand_dv_id},
            ).scalar_one()
            assert cand_v_cnt == 7

            # 10. Reject unapproved candidate activation
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text("SELECT mobius.activate_canonical_release(:rk, 'pytest')"),
                    {"rk": rel_key},
                )

            # 11. Approve & activate candidate, then rollback to previous release
            conn.execute(
                text("SELECT mobius.approve_canonical_release(:rk, 'pytest')"), {"rk": rel_key}
            )
            conn.execute(
                text("SELECT mobius.activate_canonical_release(:rk, 'pytest')"), {"rk": rel_key}
            )

            # Seed & activate previous release for rollback test, then restore
            consolidate_multi_dataset_release(
                conn,
                source_dataset_labels=[lbl_a, lbl_b],
                target_dataset_label=f"{target_lbl}-prev",
                release_key=prev_rel_key,
                release_label="Prev Canonical",
                dry_run=False,
            )
            conn.execute(
                text("SELECT mobius.approve_canonical_release(:rk, 'pytest')"), {"rk": prev_rel_key}
            )
            conn.execute(
                text("SELECT mobius.activate_canonical_release(:rk, 'pytest')"),
                {"rk": prev_rel_key},
            )
            active_now = conn.execute(
                text("SELECT release_key FROM mobius.canonical_release WHERE is_active")
            ).scalar_one()
            assert active_now == prev_rel_key

            # Re-activate rel_key & verify content-bound approval + Python hash verifier
            conn.execute(
                text("SELECT mobius.activate_canonical_release(:rk, 'pytest')"), {"rk": rel_key}
            )
            from scripts.consolidate_canonical_release import discover_eligible_source_datasets
            from scripts.verify_canonical_hashes import verify_release_hashes

            discovered = discover_eligible_source_datasets(conn, exclude_labels=[target_lbl])
            assert any(d["label"] == lbl_a for d in discovered)
            assert all(d["label"] != target_lbl for d in discovered)

            hv = verify_release_hashes(conn, release_key=rel_key, write=False)
            assert hv["total_variants"] == 7
            assert hv["all_valid"] is True

            with (
                pytest.raises(DBAPIError, match="content changed after approval"),
                conn.begin_nested(),
            ):
                conn.execute(
                    text("""
                        UPDATE mobius.vehicle_variant
                           SET kerb_weight_kg = kerb_weight_kg + 1.0
                         WHERE dataset_version_id = :dv
                    """),
                    {"dv": cand_dv_id},
                )
                conn.execute(
                    text("SELECT mobius.activate_canonical_release(:rk, 'pytest')"),
                    {"rk": rel_key},
                )

            # 13. Historical legacy datasets remain untouched
            legacy_a_cnt = conn.execute(
                text(
                    "SELECT count(*) FROM mobius.vehicle_variant v "
                    "JOIN mobius.dataset_version d ON d.id = v.dataset_version_id "
                    "WHERE d.label = :l"
                ),
                {"l": lbl_a},
            ).scalar_one()
            assert legacy_a_cnt == 3

            # 15. Comparison tool
            cmp_out = compare_datasets(conn, old_label=lbl_a, new_label=target_lbl)
            assert cmp_out["old_vehicle_count"] == 3
            assert cmp_out["new_vehicle_count"] == 7

        # 7-9. Test non-superuser public runtime fail-closed on draft candidate,
        # then authenticated audit and full API calculation flow
        rt_dsn = os.environ.get("MOBIUS_RUNTIME_DATABASE_URL")
        if rt_dsn:
            rt_sa = (
                "postgresql+psycopg://" + rt_dsn[len("postgresql://") :]
                if rt_dsn.startswith("postgresql://")
                else rt_dsn
            )
            monkeypatch.setenv("MOBIUS_DATABASE_URL", rt_sa)
            monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_ENABLED", "true")
            monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_KEY", rel_key)
            get_settings.cache_clear()
            with TestClient(create_app()) as rt_client:
                r_rt_draft = rt_client.get("/api/v1/audit/canonical?mode=HACKATHON")
                assert r_rt_draft.status_code in {403, 503}

        monkeypatch.setenv("MOBIUS_DATABASE_URL", sa_url)
        monkeypatch.setenv("MOBIUS_ENGINE", "numpy")
        monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_ENABLED", "true")
        monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_KEY", rel_key)
        monkeypatch.setenv("MOBIUS_INTERNAL_ACCESS_TOKEN", "e2e-internal-secret")
        monkeypatch.setenv("MOBIUS_ALLOW_INTERNAL_EDUCATIONAL_USE", "true")
        monkeypatch.setenv("MOBIUS_ALLOW_RESEARCH_CHARACTERISATION", "true")
        get_settings.cache_clear()

        with TestClient(create_app()) as client:
            r_unauth = client.get("/api/v1/audit/canonical?mode=HACKATHON")
            assert r_unauth.status_code == 403, r_unauth.text

            r_cats = client.get("/api/v1/categories")
            assert r_cats.status_code == 200
            assert len(r_cats.json()) == 6

            # Authenticate internal session & run authenticated canonical audit
            r_sess = client.post("/api/v1/internal/session", json={"token": "e2e-internal-secret"})
            assert r_sess.status_code == 200
            r_aud = client.get("/api/v1/audit/canonical?mode=HACKATHON")
            assert r_aud.status_code == 200
            aud_json = r_aud.json()
            assert aud_json["active_release"]["release_key"] == rel_key
            assert len(aud_json["active_release"]["categories"]) == 6

            # Select CAR ICE_PETROL and CAR BEV via API, submit runs, execute worker, compare
            r_car_vars = client.get("/api/v1/variants?category=CAR&include_internal=true")
            assert r_car_vars.status_code == 200
            car_items = r_car_vars.json()
            car_api_vid = next(
                it["id"] for it in car_items if it["powertrain_code"] == "ICE_PETROL"
            )
            bev_api_vid = next(it["id"] for it in car_items if it["powertrain_code"] == "BEV")

            scen_body = {
                "dataset_version": target_lbl,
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
            r_sub_car = client.post(
                "/api/v1/runs", json={"variant_id": car_api_vid, "scenario": scen_body}
            )
            r_sub_bev = client.post(
                "/api/v1/runs", json={"variant_id": bev_api_vid, "scenario": scen_body}
            )
            assert r_sub_car.status_code == 202, r_sub_car.text
            assert r_sub_bev.status_code == 202, r_sub_bev.text
            car_run_id = r_sub_car.json()["id"]
            bev_run_id = r_sub_bev.json()["id"]

            # Execute worker / wait briefly for background worker to complete both runs
            import time

            for _ in range(30):
                client.app.state.execution.process_once()  # type: ignore[attr-defined]
                r_car_status = client.get(f"/api/v1/runs/{car_run_id}")
                r_bev_status = client.get(f"/api/v1/runs/{bev_run_id}")
                if r_car_status.json()["status"] in {"succeeded", "failed"} and r_bev_status.json()[
                    "status"
                ] in {"succeeded", "failed"}:
                    break
                time.sleep(0.1)
            assert r_car_status.json()["status"] == "succeeded", r_car_status.json()
            assert r_bev_status.json()["status"] == "succeeded", r_bev_status.json()

            r_car_res = client.get(f"/api/v1/runs/{car_run_id}/results")
            assert r_car_res.status_code == 200
            car_res = r_car_res.json()
            assert len(car_res["stages"]) == 7
            assert car_res["validation_mode"] == "HACKATHON"
            assert any(w["field"] == "kerb_weight_kg" for w in car_res["validation_warnings"])

            # 7-stage comparison & tornado sensitivity analysis
            r_cmp = client.post("/api/v1/comparisons", json={"run_ids": [bev_run_id, car_run_id]})
            assert r_cmp.status_code == 200
            cmp_data = r_cmp.json()
            assert cmp_data["comparable"] is True
            assert "difference_kg_co2e" in cmp_data
            assert "breakeven" in cmp_data

            r_sens = client.post(
                "/api/v1/sensitivity/tornado", json={"run_ids": [bev_run_id, car_run_id]}
            )
            assert r_sens.status_code == 200
            assert "bars" in r_sens.json()

            # Feature-flag disabled preserves legacy behavior
            monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_ENABLED", "false")
            get_settings.cache_clear()
            r_legacy_rel = client.get("/api/v1/canonical-release")
            assert r_legacy_rel.status_code == 200
            assert r_legacy_rel.json()["canonical_release_enabled"] is False
            monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_ENABLED", "true")
            get_settings.cache_clear()

        # Verify HACKATHON vs PUBLICATION mode on CAR_COMPACT_SUV (model_family_range)
        with engine.begin() as conn:
            car_vid = conn.execute(
                text("""
                    SELECT v.id FROM mobius.vehicle_variant v
                    WHERE v.dataset_version_id = :dv
                      AND v.subcategory_code = 'CAR_COMPACT_SUV'
                      AND v.powertrain_code = 'ICE_PETROL'
                """),
                {"dv": cand_dv_id},
            ).scalar_one()
            approved, research = active_characterisation_sets(
                allow_internal_educational_use=True, allow_research_characterisation=True
            )
            adapter = ProductionNumpyAdapter(
                approved_methods=tuple(approved.keys()),
                approved_factor_sets=approved,
                research_factor_sets=research,
            )
            scen_pub = Scenario(
                dataset_version=target_lbl,
                lifetime_km=150000.0,
                years=15,
                grid_scenario="constant",
                blend="E0",
                full_chain=False,
                occupancy=1.0,
                battery_replacement=0,
                cell_country="IN",
                validation_mode="PUBLICATION",
            )
            # PUBLICATION rejects model_family_range kerb_weight_kg
            with pytest.raises(MobiusError):
                resolve_snapshot(
                    conn,
                    car_vid,
                    scen_pub,
                    adapter,
                    allow_internal_educational_use=False,
                )

            # HACKATHON accepts sourced model_family_range kerb_weight_kg and persists warnings
            scen_hack = scen_pub.model_copy(update={"validation_mode": "HACKATHON"})
            _, snap = resolve_snapshot(
                conn,
                car_vid,
                scen_hack,
                adapter,
                allow_internal_educational_use=True,
                allow_research_characterisation=True,
            )
            assert snap["validation_mode"] == "HACKATHON"
            assert any(w["field"] == "kerb_weight_kg" for w in snap["validation_warnings"])
    finally:
        get_settings.cache_clear()
        engine.dispose()
