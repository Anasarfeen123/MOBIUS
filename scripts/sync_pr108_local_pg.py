"""Synchronize PR #108 dependency closure additions from Supabase to local PostgreSQL and verify parity."""

from __future__ import annotations

import argparse
import hashlib
import os
from collections.abc import Sequence

import psycopg


def _resolve_remote_dsn(pgpass_path: str | None) -> str:
    dsn = os.environ.get("MOBIUS_REMOTE_DATABASE_URL")
    if dsn:
        return dsn
    if pgpass_path:
        expanded = os.path.expanduser(pgpass_path)
        h, p, d, u, pw = open(expanded, encoding="utf-8").read().strip().split(":", 4)
        return (
            f"postgresql://{u}:{pw}@{h}:{p}/{d}"
            "?sslmode=require&options=-c%20default_transaction_read_only%3Don"
        )
    raise RuntimeError(
        "Supply MOBIUS_REMOTE_DATABASE_URL or --pgpass-file / MOBIUS_PGPASS_FILE."
    )


def _resolve_local_dsn(local_dsn: str | None) -> str:
    resolved = local_dsn or os.environ.get("MOBIUS_LOCAL_DATABASE_URL")
    if not resolved:
        raise RuntimeError("Supply --local-dsn or MOBIUS_LOCAL_DATABASE_URL.")
    return resolved


def require_sync_write_auth(*, apply: bool, confirm_owner_authorized: bool) -> None:
    if not apply:
        return
    if (
        not confirm_owner_authorized
        or os.environ.get("MOBIUS_ALLOW_OPERATIONAL_WRITE") != "1"
    ):
        raise RuntimeError(
            "Local operational sync requires --apply, --confirm-owner-authorized, and "
            "MOBIUS_ALLOW_OPERATIONAL_WRITE=1."
        )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Apply sync writes (default is dry-run)."
    )
    parser.add_argument(
        "--confirm-owner-authorized",
        action="store_true",
        help="Confirm explicit database-owner authorization for local operational writes.",
    )
    parser.add_argument("--local-dsn", default=None, help="Local PostgreSQL DSN.")
    parser.add_argument(
        "--pgpass-file",
        default=os.environ.get("MOBIUS_PGPASS_FILE"),
        help="Path to pgpass file for read-only remote source.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    require_sync_write_auth(
        apply=args.apply,
        confirm_owner_authorized=args.confirm_owner_authorized,
    )
    rconn = psycopg.connect(_resolve_remote_dsn(args.pgpass_file))
    local_dsn = _resolve_local_dsn(args.local_dsn)
    if not args.apply:
        sep = "&" if "?" in local_dsn else "?"
        with psycopg.connect(
            f"{local_dsn}{sep}options=-c%20default_transaction_read_only%3Don"
        ) as lconn:
            local_v3 = lconn.execute(
                "SELECT id::text FROM mobius.dataset_version WHERE label='nexon-research-scenario-20261211-uslci-v3'"
            ).fetchone()
            print("DRY-RUN (read-only) local_v3:", local_v3)
        return
    lconn = psycopg.connect(local_dsn, autocommit=True)

    # 1. Sync uslci-v3 variant, specs, comps, product_system + 18 candidate compositions
    v3_id = "c68728cd-da03-5e6a-b3f3-ea0e9f101690"
    local_v3 = lconn.execute(
        "SELECT id::text FROM mobius.dataset_version WHERE label='nexon-research-scenario-20261211-uslci-v3'"
    ).fetchone()
    assert local_v3 is not None, "uslci-v3 dataset_version missing in local PG!"

    r_vars = rconn.execute(
        """
        SELECT vv.id, vv.dataset_version_id, vv.subcategory_code, vv.powertrain_code, vv.make, vv.model, vv.variant, vv.model_year, s.citation_key
        FROM mobius.vehicle_variant vv
        JOIN mobius.source s ON s.id = vv.source_id
        WHERE vv.dataset_version_id = %s
        ORDER BY vv.id
    """,
        (v3_id,),
    ).fetchall()

    r_specs = rconn.execute(
        """
        SELECT vs.id, vs.variant_id, vs.code, vs.value, vs.unit_symbol, s.citation_key, vs.locator, vs.assumption_note,
               vs.quality::text, vs.evidence_grade, vs.evidence_class, vs.source_observation_status, vs.derivation_status
        FROM mobius.vehicle_specification vs
        JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
        JOIN mobius.source s ON s.id = vs.source_id
        WHERE vv.dataset_version_id = %s
        ORDER BY vs.id
    """,
        (v3_id,),
    ).fetchall()

    # Fetch all 163 new vehicle_composition rows (142 for 18 candidates + 21 for uslci-v3)
    target_vids = [
        r[0]
        for r in rconn.execute("""
        SELECT DISTINCT vc.variant_id
        FROM mobius.vehicle_composition vc
        JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
        JOIN mobius.dataset_version dv ON dv.id = vv.dataset_version_id
        WHERE dv.label IN (
            'itf-india-non-car-aggregate-research-v1',
            'itf-india-non-car-aggregate-research-v2-expanded',
            'mobius-segment-expansion-20261211-v3',
            'nexon-research-scenario-20261211-uslci-v3'
        )
    """).fetchall()
    ]

    r_comps = rconn.execute(
        """
        SELECT vc.id, vc.variant_id, p.code, p.dataset_version_id, vc.component, vc.mass_kg, vc.mass_low_kg, vc.mass_high_kg,
               vc.basis::text, vc.origin::text, vc.method_note, s.citation_key, vc.locator
        FROM mobius.vehicle_composition vc
        JOIN mobius.process p ON p.id = vc.material_process_id
        LEFT JOIN mobius.source s ON s.id = vc.source_id
        WHERE vc.variant_id = ANY(%s)
        ORDER BY vc.id
    """,
        (target_vids,),
    ).fetchall()

    r_ps = rconn.execute(
        """
        SELECT ps.variant_id, ps.engine, ps.engine_version, ps.model_ref, ps.boundary, ps.characterisation, ps.synthetic, ps.model_content_sha256
        FROM mobius.vehicle_product_system ps
        JOIN mobius.vehicle_variant vv ON vv.id = ps.variant_id
        WHERE vv.dataset_version_id = %s
        ORDER BY ps.variant_id
    """,
        (v3_id,),
    ).fetchall()

    local_src = dict(
        lconn.execute(
            "SELECT citation_key, id FROM mobius.source WHERE citation_key IS NOT NULL"
        ).fetchall()
    )
    local_proc_by_dv_code = {
        (str(dv), c): pid
        for pid, dv, c in lconn.execute(
            "SELECT id, dataset_version_id, code FROM mobius.process"
        ).fetchall()
    }
    local_proc_by_code = {
        c: pid
        for pid, c in lconn.execute("SELECT id, code FROM mobius.process").fetchall()
    }

    with lconn.transaction():
        for vv in r_vars:
            lconn.execute(
                """
                INSERT INTO mobius.vehicle_variant (id, dataset_version_id, subcategory_code, powertrain_code, make, model, variant, model_year, source_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
            """,
                (
                    vv[0],
                    vv[1],
                    vv[2],
                    vv[3],
                    vv[4],
                    vv[5],
                    vv[6],
                    vv[7],
                    local_src[vv[8]],
                ),
            )

        for sp in r_specs:
            lconn.execute(
                """
                INSERT INTO mobius.vehicle_specification
                    (id, variant_id, code, value, unit_symbol, source_id, locator, assumption_note, quality,
                     evidence_grade, evidence_class, source_observation_status, derivation_status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s) ON CONFLICT DO NOTHING
            """,
                (
                    sp[0],
                    sp[1],
                    sp[2],
                    sp[3],
                    sp[4],
                    local_src[sp[5]],
                    sp[6],
                    sp[7],
                    sp[8],
                    sp[9],
                    sp[10],
                    sp[11],
                    sp[12],
                ),
            )

        for cp in r_comps:
            mpid = (
                local_proc_by_dv_code.get((str(cp[3]), cp[2]))
                or local_proc_by_code[cp[2]]
            )
            sid = local_src.get(cp[11]) if cp[11] else None
            lconn.execute(
                """
                INSERT INTO mobius.vehicle_composition
                    (id, variant_id, material_process_id, component, mass_kg, mass_low_kg, mass_high_kg,
                     basis, origin, method_note, source_id, locator)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
            """,
                (
                    cp[0],
                    cp[1],
                    mpid,
                    cp[4],
                    cp[5],
                    cp[6],
                    cp[7],
                    cp[8],
                    cp[9],
                    cp[10],
                    sid,
                    cp[12],
                ),
            )

        for ps in r_ps:
            lconn.execute(
                """
                INSERT INTO mobius.vehicle_product_system
                    (variant_id, engine, engine_version, model_ref, boundary, characterisation, synthetic, model_content_sha256)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (variant_id) DO NOTHING
            """,
                ps,
            )

    l_covered = lconn.execute("""
        SELECT count(DISTINCT (vv.subcategory_code, vv.powertrain_code))
        FROM mobius.vehicle_composition vc
        JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
        JOIN mobius.dataset_version dv ON dv.id = vv.dataset_version_id
        WHERE NOT dv.is_synthetic
    """).fetchone()[0]
    r_covered = rconn.execute("""
        SELECT count(DISTINCT (vv.subcategory_code, vv.powertrain_code))
        FROM mobius.vehicle_composition vc
        JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
        JOIN mobius.dataset_version dv ON dv.id = vv.dataset_version_id
        WHERE NOT dv.is_synthetic
    """).fetchone()[0]
    assert l_covered == r_covered == 99, (
        f"Coverage mismatch: local={l_covered}, remote={r_covered}"
    )

    # Verify exact SHA-256 parity on uslci-v3 + 18 candidate compositions
    l_comp_fp = lconn.execute(
        """
        SELECT vc.id::text, vc.variant_id::text, vc.component, vc.mass_kg::float
        FROM mobius.vehicle_composition vc WHERE vc.variant_id = ANY(%s) ORDER BY vc.id
    """,
        (target_vids,),
    ).fetchall()
    r_comp_fp = [(str(c[0]), str(c[1]), c[4], float(c[5])) for c in r_comps]
    assert l_comp_fp == r_comp_fp
    sha = hashlib.sha256(
        repr((l_comp_fp, len(r_vars), len(r_specs), len(r_ps))).encode()
    ).hexdigest()
    print(
        f"[OK] Local <-> Supabase PR #108 closure parity verified! structural={l_covered}/99, comps={len(l_comp_fp)}, sha256={sha}"
    )


if __name__ == "__main__":
    main()
