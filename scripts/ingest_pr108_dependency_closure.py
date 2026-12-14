"""Idempotent ingestion of PR #108 dependency closure (18 compositions + USLCI-v3 petrol binding).

Targets only existing quarantined draft datasets (`itf-india-non-car-aggregate-research-*`,
`mobius-segment-expansion-20261211-v3`, and `nexon-research-scenario-20261211-uslci-v3`).
Preserves all historical calc_run, result, evidence_observation, and qualification ledger rows.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import uuid
from collections.abc import Sequence

import psycopg

NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def det_uuid(key: str) -> str:
    return str(uuid.uuid5(NS, f"mobius-pr108-closure:{key}"))


def _resolve_dsn(pgpass_path: str | None) -> str:
    dsn = os.environ.get("MOBIUS_OPERATIONAL_DATABASE_URL")
    if dsn:
        return dsn
    if pgpass_path:
        expanded = os.path.expanduser(pgpass_path)
        h, p, d, u, pw = open(expanded, encoding="utf-8").read().strip().split(":", 4)
        return f"postgresql://{u}:{pw}@{h}:{p}/{d}?sslmode=require"
    raise RuntimeError(
        "Supply MOBIUS_OPERATIONAL_DATABASE_URL or --pgpass-file / MOBIUS_PGPASS_FILE."
    )


def require_operational_write_auth(
    *, apply: bool, confirm_owner_authorized: bool
) -> None:
    if not apply:
        return
    if (
        not confirm_owner_authorized
        or os.environ.get("MOBIUS_ALLOW_OPERATIONAL_WRITE") != "1"
    ):
        raise RuntimeError(
            "Operational writes require --apply, --confirm-owner-authorized, and "
            "MOBIUS_ALLOW_OPERATIONAL_WRITE=1."
        )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute operational writes (default is read-only dry-run inspection).",
    )
    parser.add_argument(
        "--confirm-owner-authorized",
        action="store_true",
        help="Confirm explicit database-owner authorization for operational writes.",
    )
    parser.add_argument(
        "--pgpass-file",
        default=os.environ.get("MOBIUS_PGPASS_FILE"),
        help="Path to pgpass file (or set MOBIUS_OPERATIONAL_DATABASE_URL).",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    require_operational_write_auth(
        apply=args.apply,
        confirm_owner_authorized=args.confirm_owner_authorized,
    )
    comp_csv_path = os.environ.get(
        "PR108_COMP_CSV",
        "/home/udarsh/mobius-private/pr108-final-dependency-closure-20261212/18_CANDIDATE_COMPOSITION_CLOSURE.csv",
    )
    dsn = _resolve_dsn(args.pgpass_file)
    if not args.apply:
        sep = "&" if "?" in dsn else "?"
        ro_dsn = f"{dsn}{sep}options=-c%20default_transaction_read_only%3Don"
        with psycopg.connect(ro_dsn) as conn:
            counts = {
                "variants": conn.execute(
                    "SELECT count(*) FROM mobius.vehicle_variant"
                ).fetchone()[0],
                "specs": conn.execute(
                    "SELECT count(*) FROM mobius.vehicle_specification"
                ).fetchone()[0],
                "comps": conn.execute(
                    "SELECT count(*) FROM mobius.vehicle_composition"
                ).fetchone()[0],
                "ps": conn.execute(
                    "SELECT count(*) FROM mobius.vehicle_product_system"
                ).fetchone()[0],
            }
            comp_rows = list(csv.DictReader(open(comp_csv_path, encoding="utf-8")))
            print(
                "DRY-RUN (read-only) operational state:",
                counts,
                "csv_rows:",
                len(comp_rows),
            )
        return

    conn = psycopg.connect(dsn, autocommit=True)

    before = {
        "variants": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_variant"
        ).fetchone()[0],
        "specs": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_specification"
        ).fetchone()[0],
        "comps": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_composition"
        ).fetchone()[0],
        "ps": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_product_system"
        ).fetchone()[0],
        "calc_runs": conn.execute("SELECT count(*) FROM mobius.calc_run").fetchone()[0],
        "results": conn.execute("SELECT count(*) FROM mobius.result").fetchone()[0],
        "obs": conn.execute(
            "SELECT count(*) FROM mobius_private.evidence_observation"
        ).fetchone()[0],
        "ledger": conn.execute(
            "SELECT count(*) FROM mobius_private.evidence_qualification_ledger"
        ).fetchone()[0],
    }
    print("BEFORE Supabase:", before)

    comp_rows = list(csv.DictReader(open(comp_csv_path, encoding="utf-8")))
    ins_18 = 0
    ins_v3_var = 0
    ins_v3_spec = 0
    ins_v3_comp = 0
    ins_v3_ps = 0

    ev2_ice_vid = "cdf1d1f4-4e66-5f70-b6f7-c4030815705b"
    ev2_bev_vid = "f4d80758-2f95-522c-9637-dededff109df"
    v3_id = "c68728cd-da03-5e6a-b3f3-ea0e9f101690"
    v3_bev_vid = "3abcfc83-cab4-558d-bd32-a1590dcfff92"
    v3_ice_vid = det_uuid("uslci-v3:variant:ICE_PETROL:Nexon:1.2L Revotron 6MT")

    with conn.transaction():
        # 1. Insert 142 vehicle_composition rows for the 18 missing pairs
        for r in comp_rows:
            cid = det_uuid(f"vcomp:{r['variant_id']}:{r['component']}")
            ins_18 += conn.execute(
                """
                INSERT INTO mobius.vehicle_composition
                    (id, variant_id, material_process_id, component, mass_kg, basis, origin, method_note, source_id, locator)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    cid,
                    r["variant_id"],
                    r["material_process_id"],
                    r["component"],
                    float(r["mass_kg"]),
                    r["basis"],
                    r["origin"],
                    r["method_note"],
                    r["source_id"],
                    r["locator"],
                ),
            ).rowcount

        # 2. Bind Nexon 1.2L Revotron 6MT (ICE_PETROL) in uslci-v3 + specs/comps/product_system
        ice_src = conn.execute(
            "SELECT source_id FROM mobius.vehicle_variant WHERE id=%s", (ev2_ice_vid,)
        ).fetchone()[0]
        ins_v3_var += conn.execute(
            """
            INSERT INTO mobius.vehicle_variant
                (id, dataset_version_id, subcategory_code, powertrain_code, make, model, variant, model_year, source_id)
            VALUES (%s, %s, 'CAR_COMPACT_SUV', 'ICE_PETROL', 'Tata Motors', 'Nexon', '1.2L Revotron 6MT', 2025, %s)
            ON CONFLICT DO NOTHING
            """,
            (v3_ice_vid, v3_id, ice_src),
        ).rowcount

        for src_vid, dst_vid in [(ev2_bev_vid, v3_bev_vid), (ev2_ice_vid, v3_ice_vid)]:
            for srow in conn.execute(
                """
                SELECT code, value, unit_symbol, source_id, locator, assumption_note, quality::text,
                       evidence_grade, evidence_class, source_observation_status, derivation_status
                FROM mobius.vehicle_specification WHERE variant_id=%s
                """,
                (src_vid,),
            ).fetchall():
                sid_new = det_uuid(f"uslci-v3:spec:{dst_vid}:{srow[0]}")
                ins_v3_spec += conn.execute(
                    """
                    INSERT INTO mobius.vehicle_specification
                        (id, variant_id, code, value, unit_symbol, source_id, locator, assumption_note, quality,
                         evidence_grade, evidence_class, source_observation_status, derivation_status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s)
                    ON CONFLICT DO NOTHING
                    """,
                    (sid_new, dst_vid, *srow),
                ).rowcount

            for crow in conn.execute(
                """
                SELECT material_process_id, component, mass_kg, mass_low_kg, mass_high_kg,
                       basis::text, origin::text, method_note, source_id, locator
                FROM mobius.vehicle_composition WHERE variant_id=%s
                """,
                (src_vid,),
            ).fetchall():
                cid_new = det_uuid(f"uslci-v3:comp:{dst_vid}:{crow[1]}")
                ins_v3_comp += conn.execute(
                    """
                    INSERT INTO mobius.vehicle_composition
                        (id, variant_id, material_process_id, component, mass_kg, mass_low_kg, mass_high_kg,
                         basis, origin, method_note, source_id, locator)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT DO NOTHING
                    """,
                    (cid_new, dst_vid, *crow),
                ).rowcount

        ps_hash = hashlib.sha256(
            f"uslci-v3:{v3_ice_vid}:nexon-petrol-vehicle:cradle_to_grave".encode()
        ).hexdigest()
        ins_v3_ps += conn.execute(
            """
            INSERT INTO mobius.vehicle_product_system
                (variant_id, engine, engine_version, model_ref, boundary, characterisation, synthetic, model_content_sha256)
            VALUES (%s, 'numpy-fallback', 'numpy-2.5.5', 'nexon-petrol-vehicle', 'cradle_to_grave',
                    'RESEARCH-SCENARIO-MIXED-GWP100', false, %s)
            ON CONFLICT (variant_id) DO NOTHING
            """,
            (v3_ice_vid, ps_hash),
        ).rowcount

    after = {
        "variants": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_variant"
        ).fetchone()[0],
        "specs": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_specification"
        ).fetchone()[0],
        "comps": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_composition"
        ).fetchone()[0],
        "ps": conn.execute(
            "SELECT count(*) FROM mobius.vehicle_product_system"
        ).fetchone()[0],
        "calc_runs": conn.execute("SELECT count(*) FROM mobius.calc_run").fetchone()[0],
        "results": conn.execute("SELECT count(*) FROM mobius.result").fetchone()[0],
        "obs": conn.execute(
            "SELECT count(*) FROM mobius_private.evidence_observation"
        ).fetchone()[0],
        "ledger": conn.execute(
            "SELECT count(*) FROM mobius_private.evidence_qualification_ledger"
        ).fetchone()[0],
    }
    covered = conn.execute(
        """
        SELECT count(DISTINCT (vv.subcategory_code, vv.powertrain_code))
        FROM mobius.vehicle_composition vc
        JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
        JOIN mobius.dataset_version dv ON dv.id = vv.dataset_version_id
        WHERE NOT dv.is_synthetic
        """
    ).fetchone()[0]
    print("AFTER Supabase:", after)
    print(
        f"Applied: comp18={ins_18}, v3_var={ins_v3_var}, v3_spec={ins_v3_spec}, v3_comp={ins_v3_comp}, v3_ps={ins_v3_ps}"
    )
    print(f"Structural category-powertrain coverage: {covered}/99")
    assert covered == 99
    assert before["calc_runs"] == after["calc_runs"] == 733
    assert before["results"] == after["results"] == 717
    assert before["obs"] == after["obs"] == 405
    assert before["ledger"] == after["ledger"] == 65


if __name__ == "__main__":
    main()
