#!/usr/bin/env python3
"""Apply explicitly classified UK DESNZ 2025 OGL v3.0 waste/wastewater proxies on a disposable DB.

Resolves 6 of the 16 unresolved canonical cut-off identifiers (198 occurrences across 33 vehicles),
using one flow-matched provider process per flow_code:
- lfp-hydrometallurgy-output-wastewater (33) -> 0.00017088 kg CO2e/kg (UK DESNZ 2025 Water treatment)
- lfp-pretreatment-output-waste-water (33) -> 0.00017088 kg CO2e/kg (UK DESNZ 2025 Water treatment)
- lfp-hydrometallurgy-output-solid-waste (33) -> 0.5205327 kg CO2e/kg (UK DESNZ 2025 C&I Landfill)
- lfp-pretreatment-output-solid-waste (33) -> 0.5205327 kg CO2e/kg (UK DESNZ 2025 C&I Landfill)
- uslci-h2so4-msw-landfill-minor-cutoff (33) -> 0.5205327 kg CO2e/kg (UK DESNZ 2025 C&I Landfill)
- uslci-sulfur-msw-landfill-minor-cutoff (33) -> 0.5205327 kg CO2e/kg (UK DESNZ 2025 C&I Landfill)

Preserves lfp-pretreatment-output-flue-dust (33), lfp-mfg-cell-pvdf (2), and all maintenance cut-offs (324)
as explicit unresolved cut-offs. Never runs against remote/Supabase hosts or system databases.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "api"
for _p in (str(REPO_ROOT), str(API_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.production_model import load_product_system, model_content_hash  # type: ignore[import-untyped]

SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})
DATASET_LABEL = "mobius-canonical-candidate-v1"
DESNZ_SOURCE_KEY = "desnz-ghg-conversion-factors-2025"

WASTE_PROXIES = (
    {
        "code": "desnz-2025-water-treatment-hydromet",
        "flow_code": "lfp-hydrometallurgy-output-wastewater",
        "name": "Wastewater treatment, LFP hydrometallurgy (UK DESNZ 2025 OGL v3.0 proxy)",
        "stage": "end_of_life",
        "ef_kg_co2e_per_kg": 0.00017088,
        "estimation_method": (
            "UK DESNZ 2025 OGL v3.0 Water treatment (0.17088 kg CO2e/m3 = 0.00017088 kg CO2e/L "
            "at 1 kg/L density) applied as foreign_or_generic proxy for LFP hydrometallurgy wastewater."
        ),
    },
    {
        "code": "desnz-2025-water-treatment-pretreat",
        "flow_code": "lfp-pretreatment-output-waste-water",
        "name": "Wastewater treatment, LFP pretreatment (UK DESNZ 2025 OGL v3.0 proxy)",
        "stage": "end_of_life",
        "ef_kg_co2e_per_kg": 0.00017088,
        "estimation_method": (
            "UK DESNZ 2025 OGL v3.0 Water treatment (0.17088 kg CO2e/m3 = 0.00017088 kg CO2e/L "
            "at 1 kg/L density) applied as foreign_or_generic proxy for LFP pretreatment wastewater."
        ),
    },
    {
        "code": "desnz-2025-landfill-hydromet-solid-waste",
        "flow_code": "lfp-hydrometallurgy-output-solid-waste",
        "name": "Solid waste landfill, LFP hydrometallurgy (UK DESNZ 2025 OGL v3.0 proxy)",
        "stage": "end_of_life",
        "ef_kg_co2e_per_kg": 0.5205327,
        "estimation_method": (
            "UK DESNZ 2025 OGL v3.0 Commercial and industrial waste: Landfill "
            "(520.5327 kg CO2e/tonne = 0.5205327 kg CO2e/kg) applied as foreign_or_generic proxy."
        ),
    },
    {
        "code": "desnz-2025-landfill-pretreat-solid-waste",
        "flow_code": "lfp-pretreatment-output-solid-waste",
        "name": "Solid waste landfill, LFP pretreatment (UK DESNZ 2025 OGL v3.0 proxy)",
        "stage": "end_of_life",
        "ef_kg_co2e_per_kg": 0.5205327,
        "estimation_method": (
            "UK DESNZ 2025 OGL v3.0 Commercial and industrial waste: Landfill "
            "(520.5327 kg CO2e/tonne = 0.5205327 kg CO2e/kg) applied as foreign_or_generic proxy."
        ),
    },
    {
        "code": "desnz-2025-landfill-uslci-h2so4-msw",
        "flow_code": "uslci-h2so4-msw-landfill-minor-cutoff",
        "name": "MSW landfill minor waste, USLCI H2SO4 (UK DESNZ 2025 OGL v3.0 proxy)",
        "stage": "materials",
        "ef_kg_co2e_per_kg": 0.5205327,
        "estimation_method": (
            "UK DESNZ 2025 OGL v3.0 Commercial and industrial waste: Landfill "
            "(520.5327 kg CO2e/tonne = 0.5205327 kg CO2e/kg) applied as foreign_or_generic proxy."
        ),
    },
    {
        "code": "desnz-2025-landfill-uslci-sulfur-msw",
        "flow_code": "uslci-sulfur-msw-landfill-minor-cutoff",
        "name": "MSW landfill minor waste, USLCI sulfur (UK DESNZ 2025 OGL v3.0 proxy)",
        "stage": "materials",
        "ef_kg_co2e_per_kg": 0.5205327,
        "estimation_method": (
            "UK DESNZ 2025 OGL v3.0 Commercial and industrial waste: Landfill "
            "(520.5327 kg CO2e/tonne = 0.5205327 kg CO2e/kg) applied as foreign_or_generic proxy."
        ),
    },
)


def _uid(kind: str, seed: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"mobius:desnz-waste-closure:{kind}:{seed}")


def _validate_target(database_url: str, confirm_db: str | None) -> str:
    url = make_url(database_url)
    if url.host not in {None, "", "localhost", "127.0.0.1", "::1"}:
        raise SystemExit(f"Refusing non-loopback host {url.host!r}; run only on disposable local DBs.")
    db_name = (url.database or "").strip("/")
    if db_name in SYSTEM_DATABASES or not db_name:
        raise SystemExit(f"Refusing system/empty database {db_name!r}.")
    if confirm_db is not None and confirm_db != db_name:
        raise SystemExit(f"--confirm-disposable-db {confirm_db!r} does not match {db_name!r}.")
    return db_name


def apply_closure(db: Connection, *, dry_run: bool) -> dict[str, int]:
    dv_id = db.execute(
        text("SELECT id FROM mobius.dataset_version WHERE label = :label"),
        {"label": DATASET_LABEL},
    ).scalar_one()
    source_id = db.execute(
        text("SELECT id FROM mobius.source WHERE citation_key = :key"),
        {"key": DESNZ_SOURCE_KEY},
    ).scalar_one()
    kg_unit_id = db.execute(
        text("SELECT id FROM mobius.unit WHERE symbol = 'kg' AND dataset_version_id = :dv_id LIMIT 1"),
        {"dv_id": dv_id},
    ).scalar_one()

    processes_created = 0
    exchanges_linked = 0

    for spec in WASTE_PROXIES:
        existing_pid = db.execute(
            text("""
                SELECT id FROM mobius.process
                WHERE dataset_version_id = :dv_id AND code = :code
            """),
            {"dv_id": dv_id, "code": spec["code"]},
        ).scalar_one_or_none()

        pid = existing_pid or _uid("process", spec["code"])
        if existing_pid is None:
            processes_created += 1
            if not dry_run:
                db.execute(
                    text("""
                        INSERT INTO mobius.process (
                            id, dataset_version_id, code, name, stage, boundary,
                            gas_basis, gwp_set, embeds_electricity, geography,
                            reference_year, source_type, verification, origin,
                            origin_geography, origin_year, transformation,
                            estimation_basis, estimation_method, publication_status,
                            curated_by
                        ) VALUES (
                            :id, :dv_id, :code, :name, CAST(:stage AS mobius.lca_stage),
                            'cradle_to_gate', 'co2e', 'RESEARCH-SCENARIO-MIXED-GWP100',
                            false, 'IN', 2025, 'peer_reviewed', 'verified',
                            'foreign_or_generic', 'GB', 2025, 'none',
                            'estimated', :estimation_method, 'draft', 'canonical-waste-closure'
                        )
                    """),
                    {
                        "id": pid,
                        "dv_id": dv_id,
                        "code": spec["code"],
                        "name": spec["name"],
                        "stage": spec["stage"],
                        "estimation_method": spec["estimation_method"],
                    },
                )
                ref_ex_id = _uid("ref-exchange", spec["code"])
                ef_ex_id = _uid("ef-exchange", spec["code"])
                db.execute(
                    text("""
                        INSERT INTO mobius.exchange (
                            id, process_id, direction, flow_code, is_reference,
                            is_elementary, amount, unit_id, is_cutoff
                        ) VALUES
                        (:ref_id, :pid, 'output', :flow_code, true, false, 1.0, :unit_id, false),
                        (:ef_id, :pid, 'output', 'ghg_co2e_air', false, true, :ef, :unit_id, false)
                    """),
                    {
                        "ref_id": ref_ex_id,
                        "ef_id": ef_ex_id,
                        "pid": pid,
                        "flow_code": spec["flow_code"],
                        "unit_id": kg_unit_id,
                        "ef": spec["ef_kg_co2e_per_kg"],
                    },
                )
                db.execute(
                    text("""
                        INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator)
                        VALUES (:ef_id, :source_id, 'primary', 'UK DESNZ 2025 GHG Conversion Factors (OGL v3.0)')
                        ON CONFLICT DO NOTHING
                    """),
                    {"ef_id": ef_ex_id, "source_id": source_id},
                )

        target_rows = db.execute(
            text("""
                SELECT ex.id
                FROM mobius.exchange ex
                JOIN mobius.process p ON p.id = ex.process_id
                WHERE p.dataset_version_id = :dv_id
                  AND ex.flow_code = :flow_code
                  AND ex.direction = 'input'
            """),
            {"dv_id": dv_id, "flow_code": spec["flow_code"]},
        ).scalars().all()

        exchanges_linked += len(target_rows)
        if not dry_run and target_rows:
            db.execute(
                text("""
                    UPDATE mobius.exchange
                    SET is_cutoff = false,
                        cutoff_reason = NULL,
                        provider_id = :pid,
                        required_boundary_tag = 'cradle_to_gate'
                    WHERE id = ANY(:ids)
                """),
                {"pid": pid, "ids": target_rows},
            )
            for ex_id in target_rows:
                db.execute(
                    text("""
                        INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator)
                        VALUES (:ex_id, :source_id, 'primary', 'UK DESNZ 2025 GHG Conversion Factors (OGL v3.0)')
                        ON CONFLICT DO NOTHING
                    """),
                    {"ex_id": ex_id, "source_id": source_id},
                )

    hashes_updated = 0
    if not dry_run:
        vps_rows = db.execute(
            text("""
                SELECT ps.variant_id, ps.model_ref, ps.model_content_sha256
                FROM mobius.vehicle_product_system ps
                JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
                WHERE v.dataset_version_id = :dv_id
            """),
            {"dv_id": dv_id},
        ).fetchall()
        for vid, model_ref, old_hash in vps_rows:
            ps = load_product_system(db, dv_id, model_ref)
            new_hash = model_content_hash(ps)
            if new_hash != old_hash:
                db.execute(
                    text("""
                        UPDATE mobius.vehicle_product_system
                        SET model_content_sha256 = :new_hash
                        WHERE variant_id = :vid
                    """),
                    {"new_hash": new_hash, "vid": vid},
                )
                hashes_updated += 1

    return {
        "processes_created": processes_created,
        "exchanges_linked": exchanges_linked,
        "hashes_updated": hashes_updated,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--confirm-disposable-db", required=False)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    _validate_target(args.database_url, args.confirm_disposable_db if args.apply else None)
    engine = create_engine(args.database_url)
    with engine.begin() as db:
        summary = apply_closure(db, dry_run=not args.apply)
        print({"mode": "apply" if args.apply else "dry-run", **summary})


if __name__ == "__main__":
    main()
