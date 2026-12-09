"""Isolated mobius_test tests proving build_nexon_research_scenario is non-destructive & atomic."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import psycopg
import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build_nexon_research_scenario as bnrs  # noqa: E402


def _test_db_url() -> str:
    return os.environ.get(
        "MOBIUS_TEST_DATABASE_URL",
        "postgresql+psycopg://mobius:mobius@127.0.0.1:55441/mobius_test",
    ).strip()


def _db_ready(url: str) -> bool:
    if os.environ.get("MOBIUS_TEST_DATABASE", "") != "1":
        return False
    try:
        with (
            psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://")) as conn,
            conn.cursor() as cur,
        ):
            cur.execute("SELECT to_regclass('mobius.dataset_version') IS NOT NULL")
            return bool(cur.fetchone()[0])
    except Exception:
        return False


def _seed_minimal_source_version(pg_url: str, src_label: str) -> None:
    src_vid = bnrs.mobius_uuid5(f"{src_label}:dv")
    with psycopg.connect(pg_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO mobius.licence
              (id, code, original_licence, may_store_values, may_transform_values,
               may_redistribute_values, may_redistribute_documents, attribution, reviewed_on)
            VALUES (%s, 'TEST-OPEN', 'test licence', true, true, true, false,
                    'test', '2026-12-08')
            ON CONFLICT (code) DO NOTHING
            """,
            (bnrs.mobius_uuid5("test:lic"),),
        )
        cur.execute("SELECT id FROM mobius.licence WHERE code='TEST-OPEN'")
        lic_id = cur.fetchone()[0]

        needed_sources = [
            "abdul-manan-natcomm-2022",
            "cea-co2-v22",
            "tata-nexon-ev-brochure-2026",
            "tata-nexon-ice-manual-2026",
            "tata-pv-annual-report-fy26",
            "epd-tata-steel-crca",
            "niti-aluminium-roadmap",
            "ica-copper-2023",
            "epd-sg-parsol-4mm",
            "hao-lfp-pack-china-2017",
            "epa-ghg-hub-2025",
            "ghgpi-transport-2016",
            "moefcc-bwm-rules-2022",
            "tata-nexon-ev-manual-2026",
        ]
        src_ids: dict[str, UUID] = {}
        for ck in needed_sources:
            sid = bnrs.mobius_uuid5(f"test:src:{ck}")
            cur.execute(
                """
                INSERT INTO mobius.source
                  (id, citation_key, title, publisher, source_type, url, licence_id, accessed_on)
                VALUES (%s, %s, %s, 'Test', 'team', 'https://example.test', %s, '2026-12-08')
                ON CONFLICT (citation_key) DO UPDATE SET title = EXCLUDED.title
                RETURNING id
                """,
                (sid, ck, f"Test source {ck}", lic_id),
            )
            src_ids[ck] = cur.fetchone()[0]

        cur.execute(
            "INSERT INTO mobius.dataset_version "
            "(id, label, status, is_synthetic, research_reference_only) "
            "VALUES (%s, %s, 'draft', true, false)",
            (src_vid, src_label),
        )
        u_by_sym: dict[str, UUID] = {}
        for fcode, syms in [
            ("mass", [("kg", 1.0), ("t", 1000.0)]),
            ("energy", [("kWh", 1.0), ("TJ", 277777.777778)]),
            ("transport", [("t*km", 1.0)]),
            ("volume", [("L", 1.0)]),
        ]:
            fid = bnrs.mobius_uuid5(f"{src_label}:uf:{fcode}")
            cur.execute(
                "INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit) "
                "VALUES (%s, %s, %s, %s)",
                (fid, src_vid, fcode, syms[0][0]),
            )
            for sym, fac in syms:
                uid_v = bnrs.mobius_uuid5(f"{src_label}:u:{sym}")
                cur.execute(
                    "INSERT INTO mobius.unit "
                    "(id, dataset_version_id, family_id, symbol, factor_to_reference) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (uid_v, src_vid, fid, sym, fac),
                )
                u_by_sym[sym] = uid_v

        base_procs = [
            (
                "steel-crca-tata",
                "materials",
                "cradle_to_gate",
                "t",
                3250.0,
                "ghg_co2e_air",
                "epd-tata-steel-crca",
            ),
            (
                "aluminium-primary-india",
                "materials",
                "cradle_to_gate",
                "t",
                20500.0,
                "ghg_co2e_air",
                "niti-aluminium-roadmap",
            ),
            (
                "aluminium-secondary-india",
                "materials",
                "cradle_to_gate",
                "t",
                500.0,
                "ghg_co2e_air",
                "niti-aluminium-roadmap",
            ),
            (
                "copper-cathode-global",
                "materials",
                "cradle_to_gate",
                "t",
                3965.0,
                "ghg_co2e_air",
                "ica-copper-2023",
            ),
            (
                "glass-parsol-4mm-sg",
                "materials",
                "cradle_to_gate",
                "kg",
                1.36,
                "ghg_co2e_air",
                "epd-sg-parsol-4mm",
            ),
            (
                "abdul-manan-india-gasoline-wtt",
                "materials",
                "well_to_tank",
                "TJ",
                17300.0,
                "ghg_co2e_air",
                "abdul-manan-natcomm-2022",
            ),
            (
                "battery-pack-lfp-hao-china-2017",
                "components",
                "cradle_to_gate",
                "kWh",
                109.3,
                "ghg_co2e_air",
                "hao-lfp-pack-china-2017",
            ),
            (
                "epa-eol-structural-steel-recycled-2025",
                "end_of_life",
                "end_of_life",
                "kg",
                0.02,
                "ghg_co2e_air",
                "epa-ghg-hub-2025",
            ),
            (
                "epa-eol-aluminum-ingot-recycled-2025",
                "end_of_life",
                "end_of_life",
                "kg",
                0.02,
                "ghg_co2e_air",
                "epa-ghg-hub-2025",
            ),
            (
                "epa-eol-copper-wire-recycled-2025",
                "end_of_life",
                "end_of_life",
                "kg",
                0.02,
                "ghg_co2e_air",
                "epa-ghg-hub-2025",
            ),
            (
                "epa-eol-glass-landfilled-2025",
                "end_of_life",
                "end_of_life",
                "kg",
                0.02,
                "ghg_co2e_air",
                "epa-ghg-hub-2025",
            ),
            (
                "epa-eol-mixed-plastics-landfilled-2025",
                "end_of_life",
                "end_of_life",
                "kg",
                0.02,
                "ghg_co2e_air",
                "epa-ghg-hub-2025",
            ),
            (
                "epa-eol-tires-recycled-2025",
                "end_of_life",
                "end_of_life",
                "kg",
                0.02,
                "ghg_co2e_air",
                "epa-ghg-hub-2025",
            ),
        ]
        for code, stage, boundary, ref_u, ef_val, elem, skey in base_procs:
            pid = bnrs.mobius_uuid5(f"{src_label}:p:{code}")
            cur.execute(
                """
                INSERT INTO mobius.process
                  (id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,
                   embeds_electricity, geography, reference_year, source_type, verification,
                   origin, origin_geography, origin_year, transformation, estimation_basis,
                   publication_status)
                VALUES (%s, %s, %s, %s, %s::mobius.lca_stage, %s::mobius.boundary_tag,
                        'co2e', 'TEST-GWP', false, 'IN', 2025, 'team', 'verified',
                        'india', 'India', 2025, 'none', 'measured', 'draft')
                """,
                (pid, src_vid, code, code, stage, boundary),
            )
            ref_eid = bnrs.mobius_uuid5(f"{src_label}:e:{code}:ref")
            cur.execute(
                "INSERT INTO mobius.exchange (id, process_id, direction, flow_code, "
                "is_reference, is_elementary, amount, unit_id) "
                "VALUES (%s, %s, 'output', %s, true, false, 1.0, %s)",
                (ref_eid, pid, code, u_by_sym[ref_u]),
            )
            el_eid = bnrs.mobius_uuid5(f"{src_label}:e:{code}:el")
            cur.execute(
                "INSERT INTO mobius.exchange (id, process_id, direction, flow_code, "
                "is_reference, is_elementary, amount, unit_id) "
                "VALUES (%s, %s, 'output', %s, false, true, %s, %s)",
                (el_eid, pid, elem, ef_val, u_by_sym["kg"]),
            )
            cur.execute(
                "INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator) "
                "VALUES (%s, %s, 'primary', 'test')",
                (el_eid, src_ids[skey]),
            )

        for pt, var_name, kw in [
            ("ICE_PETROL", "1.2L Revotron 6MT", None),
            ("BEV", "45 kWh LFP", 1585.0),
        ]:
            cur.execute(
                """
                INSERT INTO mobius.vehicle_variant
                  (id, dataset_version_id, subcategory_code, powertrain_code, model, variant,
                   kerb_weight_kg, use_profile, make, source_id, source_locator)
                VALUES (%s, %s, 'CAR_COMPACT_SUV', %s, 'Nexon', %s, %s,
                        'test', 'Tata Motors', %s, 'test')
                """,
                (
                    bnrs.mobius_uuid5(f"{src_label}:v:{pt}"),
                    src_vid,
                    pt,
                    var_name,
                    kw,
                    src_ids["tata-nexon-ice-manual-2026"],
                ),
            )
        conn.commit()


def test_builder_non_destructive_and_atomic_on_mobius_test() -> None:
    db_url = _test_db_url()
    if not _db_ready(db_url):
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 with initialized mobius_test DB.")

    pg_url = db_url.replace("postgresql+psycopg://", "postgresql://")
    tag = uuid.uuid4().hex[:8]
    src_label = f"test-src-nexon-pair-{tag}"
    dst_label = f"test-dst-nexon-scenario-{tag}"
    _seed_minimal_source_version(pg_url, src_label)

    # This test checks transactions and versioning using only its synthetic database.
    with (
        patch.object(bnrs, "SRC_LABEL", src_label),
        patch.object(bnrs, "get_real_source_files", return_value={}),
    ):
        with (
            patch.object(bnrs, "model_content_hash", side_effect=RuntimeError("simulated crash")),
            pytest.raises(RuntimeError, match="simulated crash"),
        ):
            bnrs.populate_nexon_research_scenario(db_url, apply=True, target_label=dst_label)
        with psycopg.connect(pg_url) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM mobius.dataset_version WHERE label = %s",
                (dst_label,),
            )
            assert cur.fetchone()[0] == 0

        r1 = bnrs.populate_nexon_research_scenario(db_url, apply=True, target_label=dst_label)
        assert r1["action"] == "built"
        v1_id = r1["version_id"]

        run_id = str(uuid.uuid4())
        snap_hash = uuid.uuid4().hex + uuid.uuid4().hex
        with psycopg.connect(pg_url) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM mobius.vehicle_variant "
                "WHERE dataset_version_id=%s AND powertrain_code='BEV'",
                (v1_id,),
            )
            bev_vid = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO mobius.calc_run "
                "(id, dataset_version_id, variant_id, status, engine, snapshot, snapshot_hash) "
                "VALUES (%s, %s, %s, 'succeeded', 'numpy-fallback', '{\"ok\":true}'::jsonb, %s)",
                (run_id, v1_id, bev_vid, snap_hash),
            )
            cur.execute(
                "SELECT count(*) FROM mobius.process WHERE dataset_version_id=%s",
                (v1_id,),
            )
            proc_cnt_before = cur.fetchone()[0]
            cur.execute(
                "SELECT variant_id, model_content_sha256 "
                "FROM mobius.vehicle_product_system WHERE variant_id=%s",
                (bev_vid,),
            )
            pin_before = cur.fetchone()
            conn.commit()

        r2 = bnrs.populate_nexon_research_scenario(db_url, apply=True, target_label=dst_label)
        assert r2["action"] == "noop"
        assert r2["version_id"] == v1_id
        assert r2["runs_preserved"] == 1

        r3 = bnrs.populate_nexon_research_scenario(
            db_url, apply=True, target_label=dst_label, force_new_version=True
        )
        assert r3["action"] == "built"
        assert r3["dataset_version"] == f"{dst_label}-v2"

        with psycopg.connect(pg_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT id, snapshot_hash FROM mobius.calc_run WHERE id=%s", (run_id,))
            row = cur.fetchone()
            assert row is not None and row[1] == snap_hash
            cur.execute(
                "SELECT count(*) FROM mobius.process WHERE dataset_version_id=%s",
                (v1_id,),
            )
            assert cur.fetchone()[0] == proc_cnt_before
            cur.execute(
                "SELECT variant_id, model_content_sha256 "
                "FROM mobius.vehicle_product_system WHERE variant_id=%s",
                (bev_vid,),
            )
            assert cur.fetchone() == pin_before
            cur.execute(
                "SELECT count(*) FROM mobius.source_document "
                "WHERE storage_path LIKE 'private/research-scenario/%%'"
            )
            assert cur.fetchone()[0] == 0
