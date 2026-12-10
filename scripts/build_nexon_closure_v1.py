#!/usr/bin/env python3
# ruff: noqa: E501
"""Build immutable successor draft `nexon-research-scenario-20261209-closure-v1` from `open-v4`.

Never modifies historical `v4`, `-open-v2`, `-open-v3`, or `-open-v4`, nor any historical
calculation snapshots. Clones `nexon-research-scenario-20261209-open-v4` (`status='draft'`)
inside one atomic transaction with:
  1. PR #76 diesel density alignment (`0.8275 kg/L`, IS 1460 midpoint 810–845 kg/m3):
     `road-freight-diesel-fuel-based-2026` uses `0.0518510 kg CO2/t-km` TTW +
     `0.0114422 kg CO2e/t-km` WTT (`0.0632932 kg CO2e/t-km`), and marks the unconfirmed
     GWP method explicitly via `study-reported-GWP100-method-unconfirmed`.
  2. Resolution of `lfp-hydrometallurgy-input-sulfuric-acid` (0.70258 kg/kWh) using an
     individually inspected Federal LCA Commons USLCI public-domain unit model
     (`1b6afe73` Sulfuric acid; at plant + `dfa7acbc` Sulfur; at plant, Northern America 2007,
     `'All information can be accessed by everybody.'`) adapted to India CEA v22 grid,
     IPCC 2006 / GIZ/TERI / EPA CC0 freight, keeping 0.0005+0.0108 kg MSW <0.1% boundary exclusion.
  3. Resolution of EV & ICE coolants inside the maintenance cutoffs:
     - EV: `open-derived-50-50-meg-water-coolant` (16.4 L = 2x8.2 L BCS+TCS @ 60k km,
       1.072 kg/L = 17.5808 kg / 150,000 km = 1.1720533e-4 kg/km) from OEM EV manual.
     - ICE: `open-derived-40-60-meg-water-coolant` (40% CC BY 4.0 MEG + 60% UK-OGL-V3 water =
       0.45371478 kg CO2e/kg; 11.0 L = 2x5.5 L @ 60k km, 1.058 kg/L = 7.7586667e-5 kg/km).
     - Narrowed remaining maintenance cutoffs to `ev-brake-fluid-and-cabin-filter-cutoff` and
       `petrol-filters-plugs-brake-fluid-cutoff` (genuine missing Tier-1 filter / DOT 4 LCIs).
     - Aligned parameter `maintenance-fluids` (`bpcl` -> `desnz-2025-maintenance-lubricants-l` 1.19085).
  4. Replacement of restricted `gncap-2025-cast-iron-screening` (23.38998 kg on ICE) with
     verified Indian EPD `global-castings-iron-epd-2024` (`EPD-IES-0016507`, 2.98 kg CO2e/kg
     A1-A3 GWP-GHG, `GlobalCastings_7589b96c.pdf`, foundry iron proxy).
  5. Explicit retention + primary document pinning for remaining unclosed LFP cutoffs:
     - `lfp-mfg-cell-pvdf` (`bat4ever-zenodo-12724732-v1`, CC BY 4.0; upstream fluorochemicals
       blocked on restricted ecoinvent `cutoff391` with 0 non-USEEIO Commons providers).
     - 5 `lfp-eol-unrecovered-residues-verma-2026` streams (`cpcb-chwtsdf-protocol-2010` +
       `niti-uk-acc-battery-2022`; municipal sewage/landfill EFs do not cover acidic HF/salt waste).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from contextlib import nullcontext
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from scripts.build_nexon_open_v5 import (  # type: ignore[import-not-found]
    _insert_exchange,
    _insert_process,
    _resolve_primary_doc_id,
    apply_exchange_source_replacement,
    apply_parameter_replacement,
    uid,
)
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

from app.calc.lfp_open_inventory import compute_fuel_based_road_freight
from app.calc.recycling import assert_product_system_no_double_credit
from app.engine_adapter import ProductionNumpyAdapter
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5

SRC_LABEL = "nexon-research-scenario-20261209-open-v4"
DST_LABEL = "nexon-research-scenario-20261209-closure-v1"
CHARACTERISATION_LABEL = "RESEARCH-SCENARIO-MIXED-GWP100"

# Physical & stoichiometric constants (all directly observed in cited documents)
DIESEL_DENSITY_IS1460_KG_PER_L = Decimal("0.8275")  # midpoint of 810-845 kg/m3
DIESEL_NCV_MJ_PER_KG = Decimal("43.0")
HDV_FUEL_L_PER_TKM = Decimal("1") / (Decimal("10") * Decimal("5.10"))
FREIGHT_TTW_KG_CO2_PER_L = Decimal("2.6444")
FREIGHT_WTT_G_CO2E_PER_MJ = Decimal("16.4")

# Coolants (lifetime 150,000 km; replacements at 60k & 120k = 2 replacements)
EV_COOLANT_50_50_L_PER_CHANGE = 4.7 + 3.5  # BCS 4.7 L + TCS 3.5 L (OEM EV manual p.280)
EV_COOLANT_50_50_DENSITY_KG_PER_L = 1.072  # 50% wt MEG/water at 20C
EV_COOLANT_KG_PER_KM = (
    2.0 * EV_COOLANT_50_50_L_PER_CHANGE * EV_COOLANT_50_50_DENSITY_KG_PER_L
) / 150000.0

ICE_COOLANT_40_60_L_PER_CHANGE = 5.5  # 5.5 L Petrol (OEM 2026 manual p.286)
ICE_COOLANT_40_60_DENSITY_KG_PER_L = 1.058  # 40% wt MEG/water at 20C
ICE_COOLANT_KG_PER_KM = (
    2.0 * ICE_COOLANT_40_60_L_PER_CHANGE * ICE_COOLANT_40_60_DENSITY_KG_PER_L
) / 150000.0
MEG_CO2E_PER_KG = 1.134  # schowanek-2018-erasm-ccby (CC BY 4.0)
WATER_SUPPLY_CO2E_PER_L = 0.00019130156  # desnz-2025-water-supply (UK OGL v3.0)
ICE_COOLANT_40_60_CO2E_PER_KG = 0.40 * MEG_CO2E_PER_KG + 0.60 * WATER_SUPPLY_CO2E_PER_L

# Global Castings EPD-IES-0016507 (GlobalCastings_7589b96c.pdf p.12): A1-A3 GWP-GHG = 2.98 kg CO2e/kg
GLOBAL_CASTINGS_GWP_GHG_KG_CO2E_PER_KG = 2.98

DOC_SPECS = [
    (
        "global-castings-epd-2024",
        "EPD-IES-0016507: Ductile and Grey Iron Products (Global Castings Pvt. Ltd., India)",
        "Global Castings Pvt. Ltd. / International EPD System",
        "industry",
        "Version 2024-10-15 (valid 2024-10-15 to 2029-10-14)",
        "EPD-INTERNATIONAL",
        "25b9545e4eff4791044df5ceed83aa4aefa05e1967edef91d6dc31ec99bae9c6",
        "recovered-sources/GlobalCastings_7589b96c.pdf",
        "application/pdf",
    ),
    (
        "uslci-sulfuric-acid-open-reviewed-2007",
        "NREL USLCI Sulfuric acid at plant (1b6afe73) & Sulfur at plant (dfa7acbc) individually reviewed open records",
        "Franklin Associates / NREL USLCI",
        "industry",
        "1991-2007 (FY25 Q2.01 JSON-LD)",
        "USLCI-PUBLIC-DOMAIN-REVIEWED",
        "467fb28c8ae886314710c4e96c336b24b1a88d83f696ebf1f9611b19448af5d4",
        "final-db-closure/archives/Federal_LCA_Commons-commons_merged/processes/1b6afe73-a064-33a3-87b0-265ae10851e9.json",
        "application/json",
    ),
    (
        "bat4ever-zenodo-12724732-v1",
        "BAT4EVER Zenodo LCI Database (bat4everDB.xlsx) — PVDF1/PVDF2 foreground stoichiometry",
        "Zenodo Record 12724732",
        "peer_reviewed",
        "v1 (CC BY 4.0)",
        "ZENODO-CC-BY-4.0",
        "bfa2b1212a458252e788da69dfaf569853af8954ba5574f2e403fc93919a4475",
        "final-db-closure/sources_downloaded/bat4everDB.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    (
        "cpcb-chwtsdf-protocol-2010",
        "CPCB Protocol for Performance Evaluation and Monitoring of Facilities for Common Hazardous Waste TSDFs",
        "Central Pollution Control Board (CPCB), MoEFCC, Government of India",
        "government",
        "2010",
        "GOI-PUBLICATION",
        "ebf168bd89dee4044d6042be6958b30f83bed77d18ffda99cb41386209ff4825",
        "final-db-closure/sources_downloaded/Protocol_for_CHWTSDF.pdf",
        "application/pdf",
    ),
    (
        "niti-uk-acc-battery-2022",
        "ACC Battery Reuse and Recycling Market in India",
        "NITI Aayog & Green Growth Fund (UK Government)",
        "government",
        "2022",
        "GOI-PUBLICATION",
        "38b90038eeb0b5a8924c75f92a84bb05f0fc2a518fb5161883c22dc1ec363ea4",
        "final-db-closure/sources_downloaded/ACC-battery-reuse-and-recycling-market-in-India_Niti-Aayog_UK.pdf",
        "application/pdf",
    ),
]


PROTECTED_SYSTEM_DBS = frozenset({"postgres", "template0", "template1"})
CANONICAL_PROTECTED_DBS = frozenset({"mobius"})


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return True
    normalized = host.strip().lower()
    return normalized in {"localhost", "127.0.0.1", "::1"} or normalized.startswith("/")


def _ensure_closure_licences_and_sources(
    db: Connection,
    *,
    private_dir: Path | None = None,
    verify_documents_on_disk: bool = True,
) -> dict[str, UUID]:
    lic_id = mobius_uuid5("licence:USLCI-PUBLIC-DOMAIN-REVIEWED")
    db.execute(
        text(
            "INSERT INTO mobius.licence ("
            "  id, code, original_licence, may_store_values, may_transform_values, "
            "  may_redistribute_values, may_redistribute_documents, attribution, reviewed_on, notes"
            ") VALUES ("
            "  :id, 'USLCI-PUBLIC-DOMAIN-REVIEWED', "
            "  'All information can be accessed by everybody. (USLCI Public Data)', "
            "  true, true, true, true, "
            "  'Franklin Associates / NREL USLCI (1b6afe73, dfa7acbc)', "
            "  '2026-12-09', "
            "  'Individually reviewed open USLCI records free of proprietary bridges; generic unreviewed USLCI remains blocked.'"
            ") ON CONFLICT (code) DO NOTHING"
        ),
        {"id": lic_id},
    )

    out: dict[str, UUID] = {}
    for ckey, title, pub, stype, edition, lcode, sha, spath, mime in DOC_SPECS:
        file_verified_on_disk = False
        if private_dir is not None:
            priv_file = private_dir / spath
            if not priv_file.is_file():
                if verify_documents_on_disk:
                    raise FileNotFoundError(
                        f"Missing primary source document for {ckey} at {priv_file}; refusing to register as preserved"
                    )
            else:
                actual_sha = hashlib.sha256(priv_file.read_bytes()).hexdigest()
                if actual_sha != sha:
                    raise RuntimeError(
                        f"SHA-256 mismatch for {ckey} ({priv_file}): expected {sha}, got {actual_sha}"
                    )
                file_verified_on_disk = True

        existing_src = (
            db.execute(
                text(
                    "SELECT s.id, l.code AS licence_code, l.may_store_values, l.may_transform_values "
                    "FROM mobius.source s JOIN mobius.licence l ON l.id = s.licence_id "
                    "WHERE s.citation_key = :k"
                ),
                {"k": ckey},
            )
            .mappings()
            .one_or_none()
        )
        if existing_src is None:
            sid = mobius_uuid5(f"source:{ckey}")
            lic_row = (
                db.execute(
                    text(
                        "SELECT id, may_store_values, may_transform_values "
                        "FROM mobius.licence WHERE code = :c"
                    ),
                    {"c": lcode},
                )
                .mappings()
                .one()
            )
            if not lic_row["may_store_values"] or not lic_row["may_transform_values"]:
                raise RuntimeError(
                    f"Incompatible licence {lcode!r} on {ckey}: store/transform must be permitted"
                )
            db.execute(
                text(
                    "INSERT INTO mobius.source ("
                    "  id, citation_key, title, publisher, source_type, edition, licence_id"
                    ") VALUES ("
                    "  :id, :k, :t, :p, CAST(:st AS mobius.source_type), :ed, :lid"
                    ")"
                ),
                {
                    "id": sid,
                    "k": ckey,
                    "t": title,
                    "p": pub,
                    "st": stype,
                    "ed": edition,
                    "lid": lic_row["id"],
                },
            )
        else:
            if existing_src["licence_code"] != lcode:
                raise RuntimeError(
                    f"Existing source {ckey!r} has licence {existing_src['licence_code']!r}, expected {lcode!r}"
                )
            if (
                not existing_src["may_store_values"]
                or not existing_src["may_transform_values"]
            ):
                raise RuntimeError(
                    f"Existing source {ckey!r} licence {existing_src['licence_code']!r} forbids storage or transform"
                )
            sid = UUID(str(existing_src["id"]))
        out[ckey] = sid

        # Register source_document ONLY when verified on disk; never register missing files as preserved
        owner = db.execute(
            text("SELECT source_id FROM mobius.source_document WHERE sha256 = :h"),
            {"h": sha},
        ).scalar_one_or_none()
        if owner is not None:
            if UUID(str(owner)) != sid:
                # Existing source_document belongs to canonical/other source; do not steal ownership
                continue
        elif file_verified_on_disk:
            db.execute(
                text(
                    "INSERT INTO mobius.source_document ("
                    "  id, source_id, sha256, storage_path, media_type, preserved_on"
                    ") VALUES (:id, :sid, :sha, :sp, :mt, CURRENT_DATE)"
                ),
                {
                    "id": mobius_uuid5(f"source_document:{ckey}:{sha}"),
                    "sid": sid,
                    "sha": sha,
                    "sp": spath,
                    "mt": mime,
                },
            )
    return out


def _verify_existing_closure_dataset(
    db: Connection,
    *,
    existing_vid: UUID,
    dst_label: str,
) -> dict[str, Any]:
    """Validate existing dataset model hashes, counts, and provenance instead of label-only checks."""
    counts = (
        db.execute(
            text(
                "SELECT "
                "(SELECT count(*) FROM mobius.process p WHERE p.dataset_version_id = :d) AS processes, "
                "(SELECT count(*) FROM mobius.exchange x JOIN mobius.process p ON p.id = x.process_id WHERE p.dataset_version_id = :d) AS exchanges, "
                "(SELECT count(*) FROM mobius.parameter pa WHERE pa.dataset_version_id = :d) AS parameters"
            ),
            {"d": existing_vid},
        )
        .mappings()
        .one()
    )
    if (
        counts["processes"] == 0
        or counts["exchanges"] == 0
        or counts["parameters"] == 0
    ):
        raise RuntimeError(
            f"Existing dataset {dst_label!r} is incomplete: {dict(counts)}"
        )

    systems = (
        db.execute(
            text(
                "SELECT ps.model_ref, ps.model_content_sha256 "
                "FROM mobius.vehicle_product_system ps "
                "JOIN mobius.vehicle_variant v ON v.id = ps.variant_id "
                "WHERE v.dataset_version_id = :d"
            ),
            {"d": existing_vid},
        )
        .mappings()
        .all()
    )
    if len(systems) < 2:
        raise RuntimeError(
            f"Existing dataset {dst_label!r} missing pinned vehicle_product_system rows"
        )
    hashes: dict[str, str] = {}
    for sys_row in systems:
        mref = str(sys_row["model_ref"])
        expected_h = str(sys_row["model_content_sha256"] or "")
        live_ps = load_product_system(db, existing_vid, mref)
        live_h = model_content_hash(live_ps)
        if live_h != expected_h:
            raise RuntimeError(
                f"Model hash drift on existing {dst_label!r} ({mref}): stored={expected_h}, computed={live_h}"
            )
        hashes[mref] = live_h

    owner_defects = int(
        db.execute(
            text(
                "SELECT count(*) FROM mobius.exchange_source es "
                "JOIN mobius.source_document sd ON sd.id = es.source_document_id "
                "JOIN mobius.exchange x ON x.id = es.exchange_id "
                "JOIN mobius.process p ON p.id = x.process_id "
                "WHERE p.dataset_version_id = :d AND es.source_id <> sd.source_id"
            ),
            {"d": existing_vid},
        ).scalar_one()
    )
    if owner_defects:
        raise RuntimeError(
            f"Existing dataset {dst_label!r} has {owner_defects} source_document owner mismatches"
        )
    return {
        "status": "already_exists_verified",
        "label": dst_label,
        "id": str(existing_vid),
        "hashes": hashes,
        "counts": {k: int(v) for k, v in counts.items()},
    }


def build_nexon_closure_v1(
    database_url: str,
    *,
    apply: bool = False,
    src_label: str = SRC_LABEL,
    dst_label: str = DST_LABEL,
    existing_conn: Connection | None = None,
    confirm_database: str | None = None,
    private_dir: Path | None = None,
    allow_protected_canonical: bool = False,
    allow_remote: bool = False,
    verify_documents_on_disk: bool = True,
) -> dict[str, Any]:
    parsed_url = make_url(
        database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    )
    if not _is_loopback_host(parsed_url.host) and not allow_remote:
        raise RuntimeError(
            f"Refusing remote database host {parsed_url.host!r} without --authorize-remote-target"
        )
    sa_url = parsed_url.render_as_string(hide_password=False)
    solver_ver = ProductionNumpyAdapter().version
    sa_engine = create_engine(sa_url, future=True) if existing_conn is None else None
    try:
        ctx = (
            sa_engine.connect() if sa_engine is not None else nullcontext(existing_conn)
        )
        with ctx as db:
            assert db is not None
            db.execute(text("SET LOCAL search_path = mobius, public"))
            current_db = str(db.execute(text("SELECT current_database()")).scalar_one())
            if current_db in PROTECTED_SYSTEM_DBS:
                raise RuntimeError(f"Refusing system database target: {current_db!r}")
            # Standalone canonical writes are always refused; only caller-owned transactions
            # from an explicitly authorized fingerprint-checked runner may write to canonical.
            if (
                apply
                and current_db in CANONICAL_PROTECTED_DBS
                and (existing_conn is None or not allow_protected_canonical)
            ):
                raise RuntimeError(
                    "Standalone closure builder cannot apply to canonical database; "
                    "use a reviewed fingerprint-checked integration runner"
                )
            if current_db in CANONICAL_PROTECTED_DBS and not allow_protected_canonical:
                raise RuntimeError(
                    f"Refusing protected canonical database {current_db!r} without --authorize-canonical-target"
                )
            if apply and confirm_database != current_db:
                raise RuntimeError(
                    f"Explicit confirm_database={current_db!r} required for apply (got {confirm_database!r})"
                )

            if apply and (private_dir is None or not verify_documents_on_disk):
                raise RuntimeError(
                    "Closure apply requires a private source directory and document verification"
                )

            src_vid = db.execute(
                text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
                {"l": src_label},
            ).scalar_one_or_none()
            if src_vid is None:
                raise RuntimeError(f"Source dataset {src_label} not found")

            existing = db.execute(
                text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
                {"l": dst_label},
            ).scalar_one_or_none()
            if existing is not None:
                return _verify_existing_closure_dataset(
                    db, existing_vid=UUID(str(existing)), dst_label=dst_label
                )

            # Pre-check source IDs we'll need
            def get_sid(ckey: str) -> UUID:
                return UUID(
                    str(
                        db.execute(
                            text(
                                "SELECT id FROM mobius.source WHERE citation_key = :k"
                            ),
                            {"k": ckey},
                        ).scalar_one()
                    )
                )

            ext_sources = _ensure_closure_licences_and_sources(
                db,
                private_dir=private_dir,
                verify_documents_on_disk=verify_documents_on_disk,
            )
            gc_sid = ext_sources["global-castings-epd-2024"]
            uslci_h2so4_sid = ext_sources["uslci-sulfuric-acid-open-reviewed-2007"]
            schowanek_sid = get_sid("schowanek-2018-erasm-ccby")
            desnz_sid = get_sid("desnz-ghg-conversion-factors-2025")
            ev_man_sid = get_sid("tata-nexon-ev-manual-2026")
            ice_man_sid = get_sid("tata-nexon-ice-manual-2026")
            giz_freight_sid = get_sid("giz-teri-freight-calculator-2022")

            dst_vid = mobius_uuid5(f"dataset_version:{dst_label}")
            db.execute(
                text(
                    "INSERT INTO mobius.dataset_version ("
                    "  id, label, status, parent_id, change_log, is_synthetic, research_reference_only"
                    ") VALUES ("
                    "  :id, :l, 'draft', :pid, :cl, false, false"
                    ")"
                ),
                {
                    "id": dst_vid,
                    "l": dst_label,
                    "pid": src_vid,
                    "cl": (
                        "Final scientific closure v1 from open-v4: (1) PR #76 diesel density "
                        "0.8275 kg/L + study-reported-GWP100-method-unconfirmed label on road freight; "
                        "(2) resolves LFP hydrometallurgy sulfuric acid (USLCI 1b6afe73 + dfa7acbc "
                        "adapted to India CEA/transport); (3) resolves EV 50:50 BCS+TCS (16.4 L) and "
                        "ICE 40:60 (11.0 L) maintenance coolants + updates maintenance-fluids param to "
                        "DESNZ 1.19085; (4) replaces GNCAP restricted cast iron screening with Indian "
                        "EPD Global Castings EPD-IES-0016507 (2.98 kg CO2e/kg); (5) pins bat4everDB & "
                        "CPCB CHWTSDF supporting docs for explicit remaining PVDF/LFP waste/filter cutoffs."
                    ),
                },
            )

            # Clone unit families & units
            uf_map: dict[UUID, UUID] = {}
            for r in (
                db.execute(
                    text(
                        "SELECT id, code, reference_unit FROM mobius.unit_family WHERE dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                new_id = uid(f"uf:{r['code']}", dst_label)
                uf_map[r["id"]] = new_id
                db.execute(
                    text(
                        "INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit) VALUES (:id, :d, :c, :ru)"
                    ),
                    {
                        "id": new_id,
                        "d": dst_vid,
                        "c": r["code"],
                        "ru": r["reference_unit"],
                    },
                )

            unit_map: dict[UUID, UUID] = {}
            unit_by_sym: dict[str, UUID] = {}
            for r in (
                db.execute(
                    text(
                        "SELECT id, family_id, symbol, factor_to_reference FROM mobius.unit WHERE dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                new_id = uid(f"u:{r['symbol']}", dst_label)
                unit_map[r["id"]] = new_id
                unit_by_sym[r["symbol"]] = new_id
                db.execute(
                    text(
                        "INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference) "
                        "VALUES (:id, :d, :fid, :sym, :ftr)"
                    ),
                    {
                        "id": new_id,
                        "d": dst_vid,
                        "fid": uf_map[r["family_id"]],
                        "sym": r["symbol"],
                        "ftr": r["factor_to_reference"],
                    },
                )

            u_kg = unit_by_sym["kg"]
            u_kwh = unit_by_sym["kWh"]
            u_tj = unit_by_sym["TJ"]
            u_tkm = unit_by_sym["t*km"]

            # Clone processes from open-v4 (omitting gncap-2025-cast-iron-screening which is replaced)
            proc_map: dict[UUID, UUID] = {}
            proc_by_code: dict[str, UUID] = {}
            for r in (
                db.execute(
                    text(
                        "SELECT id, code, name, stage, boundary, gas_basis, gwp_set, embeds_electricity, "
                        "geography, reference_year, source_type, verification, origin, origin_geography, "
                        "origin_year, transformation, transformation_note, estimation_basis, estimation_method, "
                        "publication_status, allocation, reference_period, import_basis, curated_by, reviewed_by, reviewed_at "
                        "FROM mobius.process WHERE dataset_version_id = :d ORDER BY code"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                p = dict(r)
                if p["code"] == "gncap-2025-cast-iron-screening":
                    continue
                new_pid = uid(f"process:{p['code']}", dst_label)
                proc_map[p["id"]] = new_pid
                proc_by_code[p["code"]] = new_pid

                gwp_set = p["gwp_set"]
                est_method = p["estimation_method"]
                trans_note = p["transformation_note"]
                if p["code"] == "road-freight-diesel-fuel-based-2026":
                    gwp_set = "study-reported-GWP100-method-unconfirmed"
                    freight_calc = compute_fuel_based_road_freight()
                    ttw_per_tkm = float(freight_calc.ttw_kg_co2_per_tkm)
                    diesel_wtt_per_tkm = float(freight_calc.wtt_kg_co2e_per_tkm)
                    est_method = (
                        f"1/(10 t * 5.10 km/L) = {float(freight_calc.fuel_l_per_tkm):.9f} L/t-km * "
                        f"(2.6444 CO2/L TTW + IS 1460 0.8275 kg/L * 43 MJ/kg * 16.4 g/MJ WTT) "
                        f"= {ttw_per_tkm:.7f} TTW + {diesel_wtt_per_tkm:.7f} WTT = {float(freight_calc.wtw_kg_co2e_per_tkm):.7f} kg CO2e/t-km"
                    )
                    trans_note = "GWP basis unconfirmed mix of CO2 TTW and study-reported CO2e WTT (PR #76 diesel_density=827.5 kg/m3)."

                db.execute(
                    text(
                        "INSERT INTO mobius.process ("
                        "  id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set, embeds_electricity, "
                        "  geography, reference_year, source_type, verification, origin, origin_geography, "
                        "  origin_year, transformation, transformation_note, estimation_basis, estimation_method, "
                        "  publication_status, allocation, reference_period, import_basis, curated_by, reviewed_by, reviewed_at"
                        ") VALUES ("
                        "  :new_id, :d, :code, :name, CAST(:stage AS mobius.lca_stage), CAST(:boundary AS mobius.boundary_tag), "
                        "  CAST(:gas_basis AS mobius.gas_basis), :gwp_set, :embeds_electricity, :geography, :reference_year, "
                        "  CAST(:source_type AS mobius.source_type), CAST(:verification AS mobius.verification), "
                        "  CAST(:origin AS mobius.origin), :origin_geography, :origin_year, CAST(:transformation AS mobius.transformation), "
                        "  :tnote, CAST(:estimation_basis AS mobius.estimation_basis), :emethod, "
                        "  CAST(:publication_status AS mobius.publication_status), :allocation, :reference_period, :import_basis, "
                        "  :curated_by, :reviewed_by, :reviewed_at"
                        ")"
                    ),
                    {
                        **p,
                        "new_id": new_pid,
                        "d": dst_vid,
                        "gwp_set": gwp_set,
                        "tnote": trans_note,
                        "emethod": est_method,
                    },
                )

            # New Process A: Global Castings Iron EPD (replacing restricted GNCAP cast iron)
            p_gc = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="global-castings-iron-epd-2024",
                name="Indian Ductile & Grey Iron Foundry EPD (Global Castings EPD-IES-0016507, proxy)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="EN 15804+A2 climate-change total",
                est_method="ISO 14025 / EN 15804+A2 EPD-IES-0016507 A1-A3 GWP-GHG = 2.98 kg CO2e/kg (foundry iron proxy for ICE cast iron)",
                verification="verified",
                origin="india",
                estimation_basis="estimated",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="gc-iron:ref",
                process_id=p_gc,
                direction="output",
                flow_code="global-castings-iron-epd-2024",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kg,
                source_id=gc_sid,
                locator="EPD-IES-0016507 p.3 Declared unit: 1 kg average ductile & grey iron",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="gc-iron:ghg",
                process_id=p_gc,
                direction="output",
                flow_code="ghg_co2e_air",
                is_reference=False,
                is_elementary=True,
                amount=GLOBAL_CASTINGS_GWP_GHG_KG_CO2E_PER_KG,
                unit_id=u_kg,
                source_id=gc_sid,
                locator="EPD-IES-0016507 p.12 Table GWP-GHG A1-A3 = 2.98E+00 kg CO2e/kg",
                reported_value=GLOBAL_CASTINGS_GWP_GHG_KG_CO2E_PER_KG,
                reported_unit="kg",
            )

            # New Process B0: Maintenance-staged 50:50 MEG-water Coolant (so EV maintenance does not pull fixed-stage materials)
            EV_COOLANT_50_50_CO2E_PER_KG = (
                0.50 * MEG_CO2E_PER_KG + 0.50 * WATER_SUPPLY_CO2E_PER_L
            )
            p_ev_coolant = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="open-derived-50-50-meg-water-coolant-maint",
                name="Open derived 50:50 MEG/water coolant for EV maintenance (ERASM CC BY 4.0 + DESNZ water)",
                stage="maintenance",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method="0.50 * 1.134 kg CO2e/kg MEG (Schowanek 2018 CC BY 4.0) + 0.50 * 0.0001913 kg CO2e/L water (DESNZ 2025)",
                verification="verified",
                origin="foreign_or_generic",
                estimation_basis="estimated",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="cool5050m:ref",
                process_id=p_ev_coolant,
                direction="output",
                flow_code="open-derived-50-50-meg-water-coolant-maint",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kg,
                source_id=schowanek_sid,
                locator="Derived 50% MEG (Schowanek et al. 2018) + 50% water (DESNZ 2025)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="cool5050m:ghg",
                process_id=p_ev_coolant,
                direction="output",
                flow_code="ghg_co2e_air",
                is_reference=False,
                is_elementary=True,
                amount=EV_COOLANT_50_50_CO2E_PER_KG,
                unit_id=u_kg,
                source_id=schowanek_sid,
                locator="0.50 * 1.134 + 0.50 * 0.00019130156 = 0.56709565 kg CO2e/kg",
            )

            # New Process B: 40:60 MEG-water Coolant (ICE Petrol manual p.286)
            p_ice_coolant = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="open-derived-40-60-meg-water-coolant",
                name="Open derived 40:60 MEG/water engine coolant (ERASM CC BY 4.0 + DESNZ water)",
                stage="maintenance",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method="0.40 * 1.134 kg CO2e/kg MEG (Schowanek 2018 CC BY 4.0) + 0.60 * 0.0001913 kg CO2e/L water (DESNZ 2025)",
                verification="verified",
                origin="foreign_or_generic",
                estimation_basis="estimated",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="cool4060:ref",
                process_id=p_ice_coolant,
                direction="output",
                flow_code="open-derived-40-60-meg-water-coolant",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kg,
                source_id=schowanek_sid,
                locator="Derived 40% MEG (Schowanek et al. 2018) + 60% water (DESNZ 2025)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="cool4060:ghg",
                process_id=p_ice_coolant,
                direction="output",
                flow_code="ghg_co2e_air",
                is_reference=False,
                is_elementary=True,
                amount=ICE_COOLANT_40_60_CO2E_PER_KG,
                unit_id=u_kg,
                source_id=schowanek_sid,
                locator="0.40 * 1.134 + 0.60 * 0.00019130156 = 0.45371478 kg CO2e/kg",
            )

            # New Processes C & D: Reviewed USLCI Sulfur -> Sulfuric Acid adapted to India energy & transport
            p_sulfur = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="uslci-sulfur-at-plant-open-2007",
                name="Open Sulfur at plant (USLCI dfa7acbc foreground adapted to India CEA/diesel energy)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method="USLCI dfa7acbc direct CO2 (0.214) + AR6 CH4 (0.00634*29.8=0.188932) + NG/CEA/diesel",
                verification="verified",
                origin="foreign_or_generic",
                estimation_basis="estimated",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:ref",
                process_id=p_sulfur,
                direction="output",
                flow_code="uslci-sulfur-at-plant-open-2007",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kg,
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc-4a41-3329-951d-b6cde899c91e Sulfur; at plant (1.0 kg)",
            )
            # Minor gasoline + RFO combustion on Sulfur (0.000866 L gas * 2.288 + 0.00101 L RFO * 2.94 = 0.004954 kg CO2)
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:co2",
                process_id=p_sulfur,
                direction="output",
                flow_code="co2_fossil_air",
                is_reference=False,
                is_elementary=True,
                amount=0.214 + 0.004954,
                unit_id=u_kg,
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc direct CO2 (0.214 kg/kg S) + minor eq gasoline/RFO IPCC CO2 (0.004954 kg)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:ch4",
                process_id=p_sulfur,
                direction="output",
                flow_code="ghg_co2e_air",
                is_reference=False,
                is_elementary=True,
                amount=0.00634 * 29.8,
                unit_id=u_kg,
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc direct CH4 (0.00634 kg/kg S) * AR6 Table 7.15 fossil GWP100 (29.8)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:ng",
                process_id=p_sulfur,
                direction="input",
                flow_code="lfp-eol-natural-gas-heat-2026",
                is_reference=False,
                is_elementary=False,
                amount=(0.113 * 37.3 + 6.0) / 1_000_000.0,
                unit_id=u_tj,
                provider_id=proc_by_code["lfp-eol-natural-gas-heat-2026"],
                required_boundary_tag="end_of_life",
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc NG boiler (0.113 m3 * 37.3 MJ/m3 + 6.0 MJ = 10.2149 MJ/kg S)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:elec",
                process_id=p_sulfur,
                direction="input",
                flow_code="lfp-eol-electricity-cea-v22-2026",
                is_reference=False,
                is_elementary=False,
                amount=0.5724 / 3.6,
                unit_id=u_kwh,
                provider_id=proc_by_code["lfp-eol-electricity-cea-v22-2026"],
                required_boundary_tag="end_of_life",
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc electricity 0.5724 MJ = 0.159 kWh -> India CEA v22",
            )
            s_diesel_tj = (
                0.00164 * float(DIESEL_DENSITY_IS1460_KG_PER_L) * 43.0 / 1_000_000.0
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:diesel_comb",
                process_id=p_sulfur,
                direction="input",
                flow_code="lfp-eol-diesel-combustion-2026",
                is_reference=False,
                is_elementary=False,
                amount=s_diesel_tj,
                unit_id=u_tj,
                provider_id=proc_by_code["lfp-eol-diesel-combustion-2026"],
                required_boundary_tag="end_of_life",
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc industrial diesel 0.00164 L * 0.8275 * 43 MJ/kg",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:diesel_wtt",
                process_id=p_sulfur,
                direction="input",
                flow_code="abdul-manan-india-diesel-wtt",
                is_reference=False,
                is_elementary=False,
                amount=s_diesel_tj,
                unit_id=u_tj,
                provider_id=proc_by_code["abdul-manan-india-diesel-wtt"],
                required_boundary_tag="well_to_tank",
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc diesel WTT",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-s:msw_cut",
                process_id=p_sulfur,
                direction="input",
                flow_code="uslci-sulfur-msw-landfill-minor-cutoff",
                is_reference=False,
                is_elementary=False,
                amount=0.0328,
                unit_id=u_kg,
                provider_id=None,
                is_cutoff=True,
                cutoff_reason="Minor USLCI Sulfur MSW landfill (0.0328 kg/kg S, ~0.0007 kg CO2e) <0.1% boundary exclusion",
                source_id=uslci_h2so4_sid,
                locator="USLCI dfa7acbc waste output 0.0328 kg",
            )

            p_h2so4 = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="uslci-sulfuric-acid-open-2007",
                name="Open Sulfuric acid at plant (USLCI 1b6afe73 adapted to India CEA/freight)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method="USLCI 1b6afe73 (0.33 kg Sulfur + 1.977 MJ NG + 0.069 kWh CEA + 1.642 t-km freight)",
                verification="verified",
                origin="foreign_or_generic",
                estimation_basis="estimated",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:ref",
                process_id=p_h2so4,
                direction="output",
                flow_code="uslci-sulfuric-acid-open-2007",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kg,
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73-a064-33a3-87b0-265ae10851e9 Sulfuric acid; at plant (1.0 kg)",
                reported_value=1.0,
                reported_unit="kg",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:s",
                process_id=p_h2so4,
                direction="input",
                flow_code="uslci-sulfur-at-plant-open-2007",
                is_reference=False,
                is_elementary=False,
                amount=0.33,
                unit_id=u_kg,
                provider_id=p_sulfur,
                required_boundary_tag="cradle_to_gate",
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73 input 0.33 kg Sulfur; at plant",
                reported_value=0.33,
                reported_unit="kg",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:ng",
                process_id=p_h2so4,
                direction="input",
                flow_code="lfp-eol-natural-gas-heat-2026",
                is_reference=False,
                is_elementary=False,
                amount=1.97706701940035 / 1_000_000.0,
                unit_id=u_tj,
                provider_id=proc_by_code["lfp-eol-natural-gas-heat-2026"],
                required_boundary_tag="end_of_life",
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73 NG boiler 1.977067 MJ -> IPCC 2006 NG",
                reported_value=1.97706701940035,
                reported_unit="MJ",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:elec",
                process_id=p_h2so4,
                direction="input",
                flow_code="lfp-eol-electricity-cea-v22-2026",
                is_reference=False,
                is_elementary=False,
                amount=(0.238095238095238 + 0.21557382 * 0.05364) / 3.6,
                unit_id=u_kwh,
                provider_id=proc_by_code["lfp-eol-electricity-cea-v22-2026"],
                required_boundary_tag="end_of_life",
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73 electricity (0.2381 MJ plant + 0.0116 MJ pipeline)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:waterborne",
                process_id=p_h2so4,
                direction="input",
                flow_code="epa-freight-waterborne-2025",
                is_reference=False,
                is_elementary=False,
                amount=1.453689666 + 0.161521074,
                unit_id=u_tkm,
                provider_id=proc_by_code["epa-freight-waterborne-2025"],
                required_boundary_tag="combustion_only",
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73 container ship RFO (1.4537) + distillate (0.1615) t*km -> EPA waterborne",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:truck",
                process_id=p_h2so4,
                direction="input",
                flow_code="road-freight-diesel-fuel-based-2026",
                is_reference=False,
                is_elementary=False,
                amount=0.025698948,
                unit_id=u_tkm,
                provider_id=proc_by_code["road-freight-diesel-fuel-based-2026"],
                required_boundary_tag="well_to_wheel",
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73 combination truck 0.025699 t*km",
                reported_value=0.025698948,
                reported_unit="t*km",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:rail",
                process_id=p_h2so4,
                direction="input",
                flow_code="epa-freight-rail-2025",
                is_reference=False,
                is_elementary=False,
                amount=0.0014123802,
                unit_id=u_tkm,
                provider_id=proc_by_code["epa-freight-rail-2025"],
                required_boundary_tag="combustion_only",
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73 rail 0.001412 t*km -> EPA rail 2025",
                reported_value=0.0014123802,
                reported_unit="t*km",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="uslci-h2so4:msw_cut",
                process_id=p_h2so4,
                direction="input",
                flow_code="uslci-h2so4-msw-landfill-minor-cutoff",
                is_reference=False,
                is_elementary=False,
                amount=0.0005,
                unit_id=u_kg,
                provider_id=None,
                is_cutoff=True,
                cutoff_reason="Minor USLCI H2SO4 MSW landfill (0.0005 kg/kg H2SO4) <0.05% mass/impact boundary exclusion",
                source_id=uslci_h2so4_sid,
                locator="USLCI 1b6afe73 waste 0.0005 kg",
            )

            # Copy & rewire exchanges from open-v4 -> closure-v1
            ex_map: dict[UUID, UUID] = {}
            replaced_exchanges: set[UUID] = set()
            wtt_tj_new = float(
                HDV_FUEL_L_PER_TKM
                * DIESEL_DENSITY_IS1460_KG_PER_L
                * DIESEL_NCV_MJ_PER_KG
                / Decimal("1000000")
            )

            for row in (
                db.execute(
                    text(
                        "SELECT x.id, x.process_id, p.code AS pcode, x.direction, x.flow_code, "
                        "x.is_reference, x.is_elementary, x.amount, x.unit_id, x.provider_id, "
                        "x.is_cutoff, x.cutoff_reason, x.required_boundary_tag, "
                        "x.credit_kind, x.credit_evidence "
                        "FROM mobius.exchange x "
                        "JOIN mobius.process p ON p.id = x.process_id "
                        "WHERE p.dataset_version_id = :d ORDER BY x.id"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                if row["process_id"] not in proc_map:
                    continue
                new_xid = uid(f"exchange:{row['id']}", dst_label)
                ex_map[row["id"]] = new_xid
                x = dict(row)
                new_prov = proc_map.get(x["provider_id"]) if x["provider_id"] else None
                new_flow = x["flow_code"]
                new_amt = float(x["amount"])
                new_uid = unit_map[x["unit_id"]]
                new_cut = bool(x["is_cutoff"])
                new_cut_reason = x["cutoff_reason"]
                new_req_tag = x["required_boundary_tag"]

                # 1. PR #76 diesel_density on road-freight-diesel-fuel-based-2026
                if (
                    x["pcode"] == "road-freight-diesel-fuel-based-2026"
                    and x["flow_code"] == "abdul-manan-india-diesel-wtt"
                ):
                    new_amt = wtt_tj_new
                    replaced_exchanges.add(row["id"])
                # 2. Global Castings EPD replacement on nexon-petrol-vehicle
                elif (
                    x["pcode"] == "nexon-petrol-vehicle"
                    and x["flow_code"] == "gncap-2025-cast-iron-screening"
                ):
                    new_flow = "global-castings-iron-epd-2024"
                    new_prov = p_gc
                    new_req_tag = "cradle_to_gate"
                    replaced_exchanges.add(row["id"])
                # 3. Sulfuric acid resolution on lfp-eol-hydrometallurgy-verma-2026
                elif (
                    x["pcode"] == "lfp-eol-hydrometallurgy-verma-2026"
                    and x["flow_code"] == "lfp-hydrometallurgy-input-sulfuric-acid"
                ):
                    new_flow = "uslci-sulfuric-acid-open-2007"
                    new_prov = p_h2so4
                    new_cut = False
                    new_cut_reason = None
                    new_req_tag = "cradle_to_gate"
                    replaced_exchanges.add(row["id"])
                # 4. Narrow EV coolant/filter cutoff -> DOT4/filter only (coolant wired below)
                elif (
                    x["pcode"] == "nexon-ev-maintenance"
                    and x["flow_code"] == "ev-coolant-and-filters-cutoff"
                ):
                    new_flow = "ev-brake-fluid-and-cabin-filter-cutoff"
                    new_cut_reason = (
                        "EV BCS+TCS 50:50 coolant resolved (16.4L @ 60k km); SAE J1703 DOT 4 brake fluid "
                        "(0.69L @ 45k km) & cabin filter (@ 15k/30k km) retained as cutoffs pending open DOT4/Tier-1 filter LCIs."
                    )
                # 5. Narrow ICE coolant/filter cutoff -> filters/plugs/unmeasured DOT4 only (coolant wired below)
                elif (
                    x["pcode"] == "nexon-petrol-maintenance"
                    and x["flow_code"] == "petrol-filters-and-coolant-cutoff"
                ):
                    new_flow = "petrol-filters-plugs-brake-fluid-cutoff"
                    new_cut_reason = (
                        "ICE 40:60 coolant resolved (11.0L @ 60k km); air/oil/fuel filters, spark plugs & "
                        "'As required' brake/clutch fluid retained as cutoffs pending Tier-1 component LCIs."
                    )

                db.execute(
                    text(
                        "INSERT INTO mobius.exchange ("
                        "  id, process_id, direction, flow_code, is_reference, is_elementary, "
                        "  amount, unit_id, provider_id, is_cutoff, cutoff_reason, "
                        "  required_boundary_tag, credit_kind, credit_evidence"
                        ") VALUES ("
                        "  :new_xid, :new_pid, :direction, :flow_code, :is_reference, "
                        "  :is_elementary, :amount, :new_uid, :new_prov, :is_cutoff, "
                        "  :cutoff_reason, :required_boundary_tag, :credit_kind, :credit_evidence"
                        ")"
                    ),
                    {
                        "new_xid": new_xid,
                        "new_pid": proc_map[x["process_id"]],
                        "direction": x["direction"],
                        "flow_code": new_flow,
                        "is_reference": x["is_reference"],
                        "is_elementary": x["is_elementary"],
                        "amount": new_amt,
                        "new_uid": new_uid,
                        "new_prov": new_prov,
                        "is_cutoff": new_cut,
                        "cutoff_reason": new_cut_reason,
                        "required_boundary_tag": new_req_tag,
                        "credit_kind": x["credit_kind"],
                        "credit_evidence": x["credit_evidence"],
                    },
                )

            # Copy exchange_source with clean replacement metadata
            seen_replaced: set[UUID] = set()
            for row in (
                db.execute(
                    text(
                        "SELECT es.exchange_id, p.code AS pcode, x.flow_code, es.source_id, "
                        "es.role, es.attribution_weight, es.locator, es.source_document_id, "
                        "es.reported_value, es.reported_unit, es.rejection_reason "
                        "FROM mobius.exchange_source es "
                        "JOIN mobius.exchange x ON x.id = es.exchange_id "
                        "JOIN mobius.process p ON p.id = x.process_id "
                        "WHERE p.dataset_version_id = :d "
                        "ORDER BY CASE es.role WHEN 'primary' THEN 0 ELSE 1 END, es.source_id"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                if row["exchange_id"] not in ex_map:
                    continue
                es = dict(row)
                if es["exchange_id"] in replaced_exchanges:
                    if es["exchange_id"] in seen_replaced:
                        continue
                    seen_replaced.add(es["exchange_id"])
                    if es["flow_code"] == "gncap-2025-cast-iron-screening":
                        es = apply_exchange_source_replacement(
                            es,
                            new_source_id=gc_sid,
                            new_source_document_id=_resolve_primary_doc_id(db, gc_sid),
                            new_locator="EPD-IES-0016507 Global Castings India ductile/grey iron foundry proxy (2.98 kg CO2e/kg)",
                            new_reported_value=23.38998,
                            new_reported_unit="kg",
                            expected_document_source_id=gc_sid,
                        )
                    elif es["flow_code"] == "lfp-hydrometallurgy-input-sulfuric-acid":
                        es = apply_exchange_source_replacement(
                            es,
                            new_source_id=uslci_h2so4_sid,
                            new_source_document_id=_resolve_primary_doc_id(
                                db, uslci_h2so4_sid
                            ),
                            new_locator="Verma 2026 Table 5 (0.70258 kg H2SO4/kWh) linked to NREL USLCI 1b6afe73 India-adapted chain",
                            new_reported_value=0.70258,
                            new_reported_unit="kg",
                            expected_document_source_id=uslci_h2so4_sid,
                        )
                    elif es["pcode"] == "road-freight-diesel-fuel-based-2026":
                        es = apply_exchange_source_replacement(
                            es,
                            new_source_id=es["source_id"],
                            new_source_document_id=es["source_document_id"],
                            new_locator="0.019607843 L/t-km * 0.8275 kg/L (IS 1460) * 43 MJ/kg -> Abdul-Manan diesel WTT",
                            new_reported_value=None,
                            new_reported_unit=None,
                            expected_document_source_id=es["source_id"],
                        )
                db.execute(
                    text(
                        "INSERT INTO mobius.exchange_source ("
                        "  exchange_id, source_id, role, attribution_weight, locator, "
                        "  source_document_id, reported_value, reported_unit, rejection_reason"
                        ") VALUES ("
                        "  :new_xid, :source_id, :role, :attribution_weight, :locator, "
                        "  :source_document_id, :reported_value, :reported_unit, :rejection_reason"
                        ")"
                    ),
                    {**es, "new_xid": ex_map[es["exchange_id"]]},
                )

            # Wire newly resolved coolants into maintenance processes
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="ev-maint:coolant-5050",
                process_id=proc_by_code["nexon-ev-maintenance"],
                direction="input",
                flow_code="open-derived-50-50-meg-water-coolant-maint",
                is_reference=False,
                is_elementary=False,
                amount=EV_COOLANT_KG_PER_KM,
                unit_id=u_kg,
                provider_id=p_ev_coolant,
                required_boundary_tag="cradle_to_gate",
                source_id=ev_man_sid,
                locator="Nexon EV manual p.280: 2 x (4.7+3.5 L = 8.2 L) 50:50 coolant at 60k & 120k km / 150k km (1.072 kg/L)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="ice-maint:coolant-4060",
                process_id=proc_by_code["nexon-petrol-maintenance"],
                direction="input",
                flow_code="open-derived-40-60-meg-water-coolant",
                is_reference=False,
                is_elementary=False,
                amount=ICE_COOLANT_KG_PER_KM,
                unit_id=u_kg,
                provider_id=p_ice_coolant,
                required_boundary_tag="cradle_to_gate",
                source_id=ice_man_sid,
                locator="Nexon ICE manual 2026 p.286: 2 x 5.5 L 40:60 coolant at 60k & 120k km / 150k km (1.058 kg/L)",
            )

            # Copy & update parameters (logistics-road-freight-factor & maintenance-fluids) via single helper
            freight_param_calc = compute_fuel_based_road_freight()
            new_wtw = float(freight_param_calc.wtw_kg_co2e_per_tkm)
            new_ttw = float(freight_param_calc.ttw_kg_co2_per_tkm)
            for row in (
                db.execute(
                    text(
                        "SELECT code, description, unit_symbol, base_value, low_value, high_value, "
                        "distribution, source_id, locator, assumption_note, publication_status, "
                        "reference_period, verification, curated_by, reviewed_by, reviewed_at, "
                        "source_type, origin, transformation, estimation_basis "
                        "FROM mobius.parameter WHERE dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                pa = dict(row)
                if pa["code"] == "logistics-road-freight-factor":
                    pa = apply_parameter_replacement(
                        pa,
                        base_value=new_wtw,
                        low_value=new_ttw,
                        high_value=0.0902,
                        source_id=giz_freight_sid,
                        source_type="government",
                        origin="india",
                        transformation="derived",
                        estimation_basis="estimated",
                        locator="GIZ/TERI 2022 TTW (0.0518510) + PR #76 diesel_density=0.8275 Abdul-Manan WTT (0.0114422)",
                        assumption_note="PR #76 IS 1460 midpoint diesel density 827.5 kg/m3 aligned.",
                    )
                elif pa["code"] == "maintenance-fluids":
                    pa = apply_parameter_replacement(
                        pa,
                        base_value=1.19085,
                        low_value=1.19085,
                        high_value=1.401,
                        source_id=desnz_sid,
                        source_type="government",
                        origin="foreign_or_generic",
                        transformation="adapted",
                        estimation_basis="estimated",
                        locator="UK DESNZ 2025 ID 19_500_5036_15_1 mineral oil primary (1401 kg/t * 0.85 kg/L = 1.19085 kg CO2e/L)",
                        assumption_note="Aligned open DESNZ 2025 mineral oil factor replacing restricted BPCL candidate.",
                    )
                db.execute(
                    text(
                        "INSERT INTO mobius.parameter ("
                        "  id, dataset_version_id, code, description, unit_symbol, base_value, "
                        "  low_value, high_value, distribution, source_id, locator, assumption_note, "
                        "  publication_status, reference_period, verification, curated_by, reviewed_by, "
                        "  reviewed_at, source_type, origin, transformation, estimation_basis"
                        ") VALUES ("
                        "  :id, :d, :code, :description, :unit_symbol, :base_value, :low_value, :high_value, "
                        "  :distribution, :source_id, :locator, :assumption_note, :publication_status, "
                        "  :reference_period, :verification, :curated_by, :reviewed_by, :reviewed_at, "
                        "  :source_type, :origin, :transformation, :estimation_basis"
                        ")"
                    ),
                    {
                        **pa,
                        "id": uid(f"parameter:{pa['code']}", dst_label),
                        "d": dst_vid,
                    },
                )

            # Copy variants, specifications, compositions, rebuild product system hashes
            var_map: dict[UUID, UUID] = {}
            var_pt: dict[UUID, str] = {}
            for r in (
                db.execute(
                    text(
                        "SELECT id, subcategory_code, powertrain_code, sub_type, model, variant, "
                        "model_year, kerb_weight_kg, use_profile, make, source_id, source_locator, draft_data_status "
                        "FROM mobius.vehicle_variant WHERE dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                new_vid = uid(
                    f"variant:{r['powertrain_code']}:{r['model']}:{r['variant']}",
                    dst_label,
                )
                var_map[r["id"]] = new_vid
                var_pt[new_vid] = r["powertrain_code"]
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_variant ("
                        "  id, dataset_version_id, subcategory_code, powertrain_code, sub_type, model, "
                        "  variant, model_year, kerb_weight_kg, use_profile, make, source_id, source_locator, draft_data_status"
                        ") VALUES ("
                        "  :new_vid, :dst_vid, :subcategory_code, :powertrain_code, :sub_type, :model, "
                        "  :variant, :model_year, :kerb_weight_kg, :use_profile, :make, :source_id, :source_locator, :draft_data_status"
                        ")"
                    ),
                    {**dict(r), "new_vid": new_vid, "dst_vid": dst_vid},
                )

            for r in (
                db.execute(
                    text(
                        "SELECT s.variant_id, s.code, s.value, s.unit_symbol, s.source_id, s.locator, "
                        "s.assumption_note, s.quality, s.evidence_class, s.source_observation_status, "
                        "s.derivation_status, s.evidence_grade, s.legacy_classification_exempt "
                        "FROM mobius.vehicle_specification s JOIN mobius.vehicle_variant v ON v.id = s.variant_id "
                        "WHERE v.dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                new_vid = var_map[r["variant_id"]]
                sp = dict(r)
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_specification ("
                        "  id, variant_id, code, value, unit_symbol, source_id, locator, assumption_note, "
                        "  quality, evidence_class, source_observation_status, derivation_status, "
                        "  evidence_grade, legacy_classification_exempt"
                        ") VALUES ("
                        "  :id, :new_vid, :code, :value, :unit_symbol, :source_id, :locator, :assumption_note, "
                        "  CAST(:qjson AS jsonb), :evidence_class, :source_observation_status, "
                        "  :derivation_status, :evidence_grade, :legacy_classification_exempt"
                        ")"
                    ),
                    {
                        **sp,
                        "id": uid(f"spec:{var_pt[new_vid]}:{sp['code']}", dst_label),
                        "new_vid": new_vid,
                        "qjson": json.dumps(sp["quality"]),
                    },
                )

            for r in (
                db.execute(
                    text(
                        "SELECT c.variant_id, c.material_process_id, c.component, c.mass_kg, c.mass_low_kg, "
                        "c.mass_high_kg, c.basis, c.origin, c.method_note, c.source_id, c.locator "
                        "FROM mobius.vehicle_composition c JOIN mobius.vehicle_variant v ON v.id = c.variant_id "
                        "WHERE v.dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                new_vid = var_map[r["variant_id"]]
                cp = dict(r)
                if cp["component"] == "cast_iron":
                    mpid = p_gc
                    cp["source_id"] = gc_sid
                    cp["locator"] = (
                        "GNCAP cast-iron mass fraction (2% BOM); EF replaced by Global Castings EPD-IES-0016507"
                    )
                elif cp["component"] == "unresolved_initial_fluids":
                    mpid = proc_map[cp["material_process_id"]]
                    cp["source_id"] = desnz_sid
                    cp["locator"] = (
                        "Initial lubricant/fluid fill mass proxied via DESNZ 2025 mineral oil"
                    )
                else:
                    mpid = proc_map[cp["material_process_id"]]
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_composition ("
                        "  id, variant_id, material_process_id, component, mass_kg, mass_low_kg, "
                        "  mass_high_kg, basis, origin, method_note, source_id, locator"
                        ") VALUES ("
                        "  :id, :new_vid, :mpid, :component, :mass_kg, :mass_low_kg, :mass_high_kg, "
                        "  :basis, :origin, :method_note, :source_id, :locator"
                        ")"
                    ),
                    {
                        **cp,
                        "id": uid(
                            f"comp:{var_pt[new_vid]}:{cp['component']}", dst_label
                        ),
                        "new_vid": new_vid,
                        "mpid": mpid,
                    },
                )

            vid_by_pt = {pt: vid for vid, pt in var_pt.items()}
            hashes: dict[str, str] = {}
            totals: dict[str, dict[str, Any]] = {}
            caps = {
                "steel": 2.40,
                "wrought_aluminium": 16.0,
                "copper": 4.20,
                "cast_aluminium": 0.0,
            }
            for root_code, pt in [
                ("nexon-petrol-vehicle", "ICE_PETROL"),
                ("nexon-ev-vehicle", "BEV"),
            ]:
                ps = load_product_system(db, dst_vid, root_code)
                comp_rows = [
                    {
                        "component": str(c["component"]),
                        "mass_kg": float(c["mass_kg"]),
                        "material_process_code": str(c["mcode"]),
                    }
                    for c in db.execute(
                        text(
                            "SELECT vc.component, vc.mass_kg, p.code AS mcode "
                            "FROM mobius.vehicle_composition vc "
                            "JOIN mobius.process p ON p.id = vc.material_process_id "
                            "WHERE vc.variant_id = :v"
                        ),
                        {"v": vid_by_pt[pt]},
                    ).mappings()
                ]
                v17 = assert_product_system_no_double_credit(
                    ps, comp_rows, max_credit_per_kg_by_material=caps
                )
                h = model_content_hash(ps)
                hashes[root_code] = h
                cutoffs = [
                    {
                        "process": pr["code"],
                        "flow": inp["flow"],
                        "amount": inp["amount"],
                        "unit": inp["unit"],
                    }
                    for pr in ps["processes"]
                    for inp in pr["inputs"]
                    if inp.get("cutoff")
                ]
                totals[root_code] = {
                    "model_content_sha256": h,
                    "process_count": len(ps["processes"]),
                    "cutoff_count": len(cutoffs),
                    "eol_credit_kg_co2e": v17["eol_credit_kg_co2e"],
                    "max_allowed_primary_credit_kg_co2e": v17[
                        "max_allowed_primary_credit_kg_co2e"
                    ],
                }
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_product_system ("
                        "  variant_id, engine, engine_version, model_ref, boundary, "
                        "  characterisation, synthetic, model_content_sha256"
                        ") VALUES (:vid, 'numpy-fallback', :ev, :mref, 'cradle_to_grave', :char, false, :h)"
                    ),
                    {
                        "vid": vid_by_pt[pt],
                        "ev": solver_ver,
                        "mref": root_code,
                        "char": CHARACTERISATION_LABEL,
                        "h": h,
                    },
                )

            if sa_engine is not None:
                if apply:
                    db.commit()
                else:
                    db.rollback()

            return {
                "status": "applied" if apply else "dry_run_rolled_back",
                "label": dst_label,
                "id": str(dst_vid),
                "hashes": hashes,
                "totals_no_use": totals,
                "transaction_owner": "standalone"
                if sa_engine is not None
                else "caller",
            }
    finally:
        if sa_engine is not None:
            sa_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument("--confirm-database", default=None)
    parser.add_argument("--private-dir", type=Path, default=None)
    parser.add_argument("--src-label", default=SRC_LABEL)
    parser.add_argument("--dst-label", default=DST_LABEL)
    parser.add_argument("--authorize-canonical-target", action="store_true")
    parser.add_argument("--authorize-remote-target", action="store_true")
    parser.add_argument("--skip-disk-document-check", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    env_private = os.environ.get("MOBIUS_PRIVATE_DIR", "").strip()
    priv = args.private_dir or (Path(env_private) if env_private else None)
    if args.apply and not args.confirm_database:
        raise SystemExit(
            "Refusing --apply without explicit --confirm-database matching target DB."
        )
    res = build_nexon_closure_v1(
        args.database_url,
        apply=args.apply,
        src_label=args.src_label,
        dst_label=args.dst_label,
        confirm_database=args.confirm_database,
        private_dir=priv,
        allow_protected_canonical=args.authorize_canonical_target,
        allow_remote=args.authorize_remote_target,
        verify_documents_on_disk=not args.skip_disk_document_check,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
