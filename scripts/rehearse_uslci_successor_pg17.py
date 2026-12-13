#!/usr/bin/env python3
"""Reproducibly stage and pin the USLCI-v3 Nexon successor pair in a disposable PG17 database.

Stages ``nexon-research-scenario-20261213-uslci-successor-review-v1`` from
``nexon-research-scenario-20261211-uslci-v3`` using same-version process/unit
cloning and deterministic UUID5 identities, validates deterministic
``model_content_hash(...)`` across repeated loads, and pins both successor
variants in ``mobius.vehicle_product_system``.

Intended strictly for isolated/disposable PostgreSQL 17 rehearsals (never
operational Supabase or operational local PostgreSQL).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

import psycopg
from sqlalchemy import create_engine

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "api"))

from app.production_model import load_product_system, model_content_hash

PARENT_DV = "c68728cd-da03-5e6a-b3f3-ea0e9f101690"
SUCC_DV = "2efbaa12-58d5-53e5-a2e2-37cf3a2314a7"
SUCC_LABEL = "nexon-research-scenario-20261213-uslci-successor-review-v1"

PARENT_BEV = "3abcfc83-cab4-558d-bd32-a1590dcfff92"
PARENT_ICE = "3735f269-5ed5-5df7-a7f7-ec24d1c61c20"
SUCC_BEV = "b761a975-9d66-536d-af39-67af1b48e3ce"
SUCC_ICE = "c8c9c843-fa62-5fac-b447-aba1e29a63d1"


def _to_sqlalchemy_psycopg_url(dsn: str) -> str:
    if dsn.startswith("postgresql+psycopg://"):
        return dsn
    if dsn.startswith("postgresql://"):
        return "postgresql+psycopg://" + dsn[len("postgresql://") :]
    return dsn


def _to_psycopg_url(dsn: str) -> str:
    if dsn.startswith("postgresql+psycopg://"):
        return "postgresql://" + dsn[len("postgresql+psycopg://") :]
    return dsn


def stage_successor(dsn: str, review_manifest: Path | None = None) -> dict[str, str]:
    """Stage the successor dataset version and pin BEV + ICE_PETROL product systems."""
    pg_url = _to_psycopg_url(dsn)
    sa_url = _to_sqlalchemy_psycopg_url(dsn)

    associations: list[dict[str, str]] = []
    if review_manifest is not None:
        review = json.loads(review_manifest.read_text(encoding="utf-8"))
        associations = review.get("associations", [])

    with psycopg.connect(pg_url) as conn:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM mobius.dataset_version WHERE id = %s::uuid", (SUCC_DV,))
        if not cur.fetchone():
            cur.execute(
                """
                INSERT INTO mobius.dataset_version(id, label, status, is_synthetic, parent_id)
                VALUES (%s::uuid, %s, 'draft', false, %s::uuid)
                """,
                (SUCC_DV, SUCC_LABEL, PARENT_DV),
            )

            cur.execute(
                "SELECT id, code, reference_unit FROM mobius.unit_family WHERE dataset_version_id = %s::uuid",
                (PARENT_DV,),
            )
            uf_map: dict[str, str] = {}
            for old_ufid, code, ref_unit in cur.fetchall():
                new_ufid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SUCC_DV}:uf:{code}"))
                uf_map[str(old_ufid)] = new_ufid
                cur.execute(
                    """
                    INSERT INTO mobius.unit_family(id, dataset_version_id, code, reference_unit)
                    VALUES (%s::uuid, %s::uuid, %s, %s) ON CONFLICT (dataset_version_id, code) DO NOTHING
                    """,
                    (new_ufid, SUCC_DV, code, ref_unit),
                )

            cur.execute(
                """
                SELECT u.id, u.family_id, u.symbol, u.factor_to_reference, uf.code, uf.reference_unit
                FROM mobius.unit u JOIN mobius.unit_family uf ON uf.id = u.family_id
                WHERE u.dataset_version_id = %s::uuid
                   OR u.id IN (
                       SELECT DISTINCT e.unit_id FROM mobius.exchange e
                       JOIN mobius.process p ON p.id = e.process_id
                       WHERE p.dataset_version_id = %s::uuid
                   )
                """,
                (PARENT_DV, PARENT_DV),
            )
            unit_map: dict[str, str] = {}
            for old_uid, old_ufid, sym, factor, uf_code, uf_ref in cur.fetchall():
                if str(old_ufid) not in uf_map:
                    new_ufid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SUCC_DV}:uf:{uf_code}"))
                    uf_map[str(old_ufid)] = new_ufid
                    cur.execute(
                        """
                        INSERT INTO mobius.unit_family(id, dataset_version_id, code, reference_unit)
                        VALUES (%s::uuid, %s::uuid, %s, %s) ON CONFLICT (dataset_version_id, code) DO NOTHING
                        """,
                        (new_ufid, SUCC_DV, uf_code, uf_ref),
                    )
                new_ufid = uf_map[str(old_ufid)]
                new_uid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SUCC_DV}:unit:{sym}"))
                unit_map[str(old_uid)] = new_uid
                cur.execute(
                    """
                    INSERT INTO mobius.unit(id, dataset_version_id, family_id, symbol, factor_to_reference)
                    VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s) ON CONFLICT (dataset_version_id, symbol) DO NOTHING
                    """,
                    (new_uid, SUCC_DV, new_ufid, sym, factor),
                )

            cur.execute(
                """
                WITH RECURSIVE needed(id) AS (
                    SELECT id FROM mobius.process WHERE dataset_version_id = %s::uuid
                    UNION
                    SELECT e.provider_id FROM needed n
                    JOIN mobius.exchange e ON e.process_id = n.id
                    WHERE e.provider_id IS NOT NULL
                )
                SELECT p.id, p.code, p.name, p.stage, p.boundary, p.gas_basis, p.gwp_set, p.embeds_electricity,
                       p.geography, p.reference_year, p.source_type, p.verification, p.origin, p.origin_geography,
                       p.origin_year, p.transformation, p.transformation_note, p.estimation_basis, p.estimation_method,
                       p.publication_status, p.allocation, p.reference_period, p.import_basis
                FROM needed n JOIN mobius.process p ON p.id = n.id
                ORDER BY p.code
                """,
                (PARENT_DV,),
            )
            proc_map: dict[str, str] = {}
            for pr in cur.fetchall():
                old_pid = str(pr[0])
                new_pid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SUCC_DV}:process:{pr[1]}"))
                proc_map[old_pid] = new_pid
                cur.execute(
                    """
                    INSERT INTO mobius.process(
                        id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set, embeds_electricity,
                        geography, reference_year, source_type, verification, origin, origin_geography,
                        origin_year, transformation, transformation_note, estimation_basis, estimation_method,
                        publication_status, allocation, reference_period, import_basis
                    ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (dataset_version_id, code) DO NOTHING
                    """,
                    (new_pid, SUCC_DV, *pr[1:]),
                )

            for assoc in associations:
                orig_pid = assoc["original_process"]
                code = assoc["original_code"]
                cur.execute(
                    "SELECT id FROM mobius.process WHERE dataset_version_id = %s::uuid AND code = %s",
                    (SUCC_DV, code),
                )
                row = cur.fetchone()
                if row:
                    proc_map[orig_pid] = str(row[0])

            for old_pid, new_pid in list(proc_map.items()):
                cur.execute("SELECT count(*) FROM mobius.exchange WHERE process_id = %s::uuid", (new_pid,))
                if cur.fetchone()[0] > 0:
                    continue
                cur.execute(
                    """
                    SELECT id, direction, flow_code, is_reference, is_elementary, amount, unit_id,
                           provider_id, is_cutoff, cutoff_reason, required_boundary_tag, credit_kind, credit_evidence
                    FROM mobius.exchange WHERE process_id = %s::uuid ORDER BY id
                    """,
                    (old_pid,),
                )
                for ex in cur.fetchall():
                    old_eid = str(ex[0])
                    new_eid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SUCC_DV}:exchange:{old_eid}"))
                    new_prov = proc_map.get(str(ex[7])) if ex[7] else None
                    new_uid = unit_map[str(ex[6])]
                    cur.execute(
                        """
                        INSERT INTO mobius.exchange(
                            id, process_id, direction, flow_code, is_reference, is_elementary, amount, unit_id,
                            provider_id, is_cutoff, cutoff_reason, required_boundary_tag, credit_kind, credit_evidence
                        ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s::uuid, %s::uuid, %s, %s, %s, %s, %s)
                        """,
                        (new_eid, new_pid, ex[1], ex[2], ex[3], ex[4], ex[5], new_uid, new_prov, ex[8], ex[9], ex[10], ex[11], ex[12]),
                    )
                    cur.execute(
                        """
                        INSERT INTO mobius.exchange_source(
                            exchange_id, source_id, role, attribution_weight, locator,
                            source_document_id, reported_value, reported_unit, rejection_reason
                        )
                        SELECT %s::uuid, source_id, role, attribution_weight, locator,
                               source_document_id, reported_value, reported_unit, rejection_reason
                        FROM mobius.exchange_source WHERE exchange_id = %s::uuid
                        """,
                        (new_eid, old_eid),
                    )

            cur.execute(
                """
                SELECT code, description, unit_symbol, base_value, low_value, high_value,
                       distribution, source_id, locator, assumption_note, publication_status, reference_period,
                       verification, source_type, origin, transformation, estimation_basis
                FROM mobius.parameter WHERE dataset_version_id = %s::uuid
                """,
                (PARENT_DV,),
            )
            for prm in cur.fetchall():
                pid_new = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SUCC_DV}:param:{prm[0]}"))
                cur.execute(
                    """
                    INSERT INTO mobius.parameter(
                        id, dataset_version_id, code, description, unit_symbol, base_value, low_value, high_value,
                        distribution, source_id, locator, assumption_note, publication_status, reference_period,
                        verification, source_type, origin, transformation, estimation_basis
                    ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (pid_new, SUCC_DV, *prm),
                )

            for old_vid, new_vid, kerb_override, loc_override in [
                (PARENT_BEV, SUCC_BEV, None, None),
                (
                    PARENT_ICE,
                    SUCC_ICE,
                    1229.0,
                    "Scenario midpoint of OEM 1180-1278 kg range (tata-nexon-ice-manual-2026 PDF p.296 / printed p.287)",
                ),
            ]:
                cur.execute(
                    """
                    INSERT INTO mobius.vehicle_variant(
                        id, dataset_version_id, subcategory_code, powertrain_code, sub_type, make, model, variant, model_year,
                        kerb_weight_kg, use_profile, source_id, source_locator, draft_data_status
                    )
                    SELECT %s::uuid, %s::uuid, subcategory_code, powertrain_code, sub_type, make, model, variant, model_year,
                           coalesce(%s, kerb_weight_kg), use_profile, source_id, coalesce(%s, source_locator), draft_data_status
                    FROM mobius.vehicle_variant WHERE id = %s::uuid
                    """,
                    (new_vid, SUCC_DV, kerb_override, loc_override, old_vid),
                )

                cur.execute(
                    """
                    SELECT code, value, unit_symbol, quality, evidence_class, evidence_grade,
                           derivation_status, source_observation_status, source_id, locator, assumption_note, legacy_classification_exempt
                    FROM mobius.vehicle_specification WHERE variant_id = %s::uuid
                    """,
                    (old_vid,),
                )
                for sp in cur.fetchall():
                    sid_new = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{new_vid}:spec:{sp[0]}"))
                    sp_list = list(sp)
                    if sp_list[3] is not None:
                        sp_list[3] = psycopg.types.json.Jsonb(sp_list[3])
                    cur.execute(
                        """
                        INSERT INTO mobius.vehicle_specification(
                            id, variant_id, code, value, unit_symbol, quality, evidence_class, evidence_grade,
                            derivation_status, source_observation_status, source_id, locator, assumption_note, legacy_classification_exempt
                        ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (sid_new, new_vid, *sp_list),
                    )

                cur.execute(
                    """
                    SELECT id, material_process_id, component, mass_kg, mass_low_kg, mass_high_kg, basis, origin, source_id, locator, method_note
                    FROM mobius.vehicle_composition WHERE variant_id = %s::uuid
                    """,
                    (old_vid,),
                )
                for cr in cur.fetchall():
                    old_mpid = str(cr[1])
                    if old_mpid in proc_map:
                        new_mpid = proc_map[old_mpid]
                    else:
                        cur.execute(
                            """
                            SELECT p2.id FROM mobius.process p1
                            JOIN mobius.process p2 ON p2.code = p1.code AND p2.dataset_version_id = %s::uuid
                            WHERE p1.id = %s::uuid
                            """,
                            (SUCC_DV, old_mpid),
                        )
                        match = cur.fetchone()
                        if not match:
                            raise RuntimeError(f"Unmapped material_process_id {old_mpid}")
                        new_mpid = str(match[0])
                    new_cid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{new_vid}:comp:{cr[0]}"))
                    cur.execute(
                        """
                        INSERT INTO mobius.vehicle_composition(
                            id, variant_id, material_process_id, component, mass_kg, mass_low_kg, mass_high_kg,
                            basis, origin, source_id, locator, method_note
                        ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (new_cid, new_vid, new_mpid, *cr[2:]),
                    )

        conn.commit()

    hashes: dict[str, str] = {}
    engine = create_engine(sa_url)
    with engine.begin() as sconn:
        for label, vid, mref in [("BEV", SUCC_BEV, "nexon-ev-vehicle"), ("ICE_PETROL", SUCC_ICE, "nexon-petrol-vehicle")]:
            ps1 = load_product_system(sconn, uuid.UUID(SUCC_DV), mref)
            ps2 = load_product_system(sconn, uuid.UUID(SUCC_DV), mref)
            h1 = model_content_hash(ps1)
            h2 = model_content_hash(ps2)
            if h1 != h2:
                raise RuntimeError(f"Non-deterministic hash for {label}: {h1} != {h2}")
            hashes[label] = h1
            with psycopg.connect(pg_url) as pconn:
                pconn.execute(
                    """
                    INSERT INTO mobius.vehicle_product_system(
                        variant_id, engine, engine_version, model_ref, model_content_sha256,
                        boundary, characterisation, synthetic
                    ) VALUES (%s::uuid, 'numpy-fallback', 'numpy-2.5.5', %s, %s, 'cradle_to_grave', 'RESEARCH-SCENARIO-MIXED-GWP100', false)
                    ON CONFLICT (variant_id) DO UPDATE SET model_content_sha256 = EXCLUDED.model_content_sha256
                    """,
                    (vid, mref, h1),
                )
                pconn.commit()
    return hashes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("MOBIUS_TEST_DATABASE_URL", ""),
        help="Disposable PostgreSQL 17 connection URL (or set MOBIUS_TEST_DATABASE_URL).",
    )
    parser.add_argument(
        "--review-manifest",
        type=Path,
        default=None,
        help="Optional USLCI_SUCCESSOR_INGESTION_REVIEW.json manifest path.",
    )
    args = parser.parse_args()
    if not args.database_url:
        parser.error("Provide --database-url or set MOBIUS_TEST_DATABASE_URL")
    hashes = stage_successor(args.database_url, args.review_manifest)
    print(json.dumps({"dataset_version": SUCC_LABEL, "hashes": hashes}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
