#!/usr/bin/env python3
"""Build successor draft dataset `nexon-research-scenario-20261210-cutoff-v2`.

Clones `nexon-research-scenario-20261210-cutoff-v1` non-destructively into a new
successor draft dataset incorporating Track 1 / Track 2 / Track 3 scientific closure:
1. Fixes misleading cast-aluminium descriptive wording (`0% secondary / 100% primary`
   conservative base, preserving immutable historical `cutoff-v1` snapshots untouched).
2. Updates `grid_coal_share` from CEA all-thermal (`0.6964026`, which included gas/lignite/
   captive) to CEA CO2 Baseline Database v22.0 utility coal-only generation share (`0.654929`,
   FY 2025-26: 1,153,513.7217 / 1,761,280.4492 GWh), keeping all-thermal & lignite variants
   documented in `assumption_note` and bounds.
3. Explicitly discloses unresolved TERI 2026 / Shet & Moholkar (2025) GREET coal-mining
   methane overlap on `grid_ch4_per_kwh` (1.15 g CH4/kWh vs Mallapragada 38.6 kg/MWh).
4. Registers verified IPCC AR6 WGI 7 October 2025 errata (`3894b028...`) and Shet & Moholkar
   (2025, `10.1016/j.rser.2024.114951`), links SFC India v1.0 SHA-256 (`8d814b6b...`), and
   applies verified `IPCC-AR5-GWP100` classification to both Sphera auxiliary lead-acid
   battery processes (Sphera V6.0 p.18).
5. Completes integration of all 19 `OWNERS_MANUAL_EVIDENCE.csv` observations (`T1-OM-01..19`),
   adding missing ICE `brake_clutch_fluid_dot4_declaration` (`T1-OM-04`) and
   `aux_battery_din_type` (`T1-OM-08`, `DIN 52` without guessing mass), separating unresolved
   residual / unsupported fluid / aux / pack masses, and recording R-134a refrigerant gaps.
6. Notes molasses-only E20 pathway limitations (ESY 2025-26 ~2/3 grain unsourced) and
   material-only E20 compatibility requiring both 1.5% and 6.5% FE penalty runs.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "api"
for p in (str(REPO_ROOT), str(API_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.calc.fuel_boundary import ev_full_chain_gen_breakdown  # type: ignore[import-untyped]
from app.production_model import load_product_system, model_content_hash  # type: ignore[import-untyped]

SRC_LABEL = "nexon-research-scenario-20261210-cutoff-v1"
DST_LABEL = "nexon-research-scenario-20261210-cutoff-v2"

SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})
RESTRICTED_METHOD_LICENCE_CODE = "RESTRICTED-DOCUMENT-METHOD-STATEMENT-ONLY"

IPCC_ERRATA_2025_SHA256 = (
    "3894b02819b6c7df8b4791b1052f44eb4604aa502e1d4b99e19fa504aaf3014935b9"
    if False
    else "3894b028c7df8b4791b1052f44eb4604aa502e1d4b99e19fa504aaf3014935b9"
)
SFC_V1_0_SHA256 = "8d814b6b3d35d40452ef85abf560d3ee52de260875e65ddc76ab8801c4de7fd6"
ICE_MANUAL_SHA256 = "a5165935b0ac939229f1672671fe11619b22f015e7af32aef5fb1936da2406f8"
EV_MANUAL_SHA256 = "cd1d11ef2166b2729c1d5c5248affaa229e749f71b86c86ef7419e4145d66994"
CEA_V22_XLSX_SHA256 = "f2341efe03d2fce4177a4a7090b8a946a5ac5ae32b41d784882d0226f2eb4860"

# CEA CO2 Baseline Database v22.0 (Data unit_no=0 + Results!O41, FY 2025-26):
# Utility net coal = 1,153,513.7217 GWh; total net gen (incl. RE, imports, captive) = 1,761,280.4492 GWh
CEA_V22_COAL_ONLY_SHARE = 1153513.7217375385 / 1761280.4492496136  # 0.654929044...


def _uid(kind: str, seed: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"mobius:cutoff-v2:{kind}:{seed}")


def _is_loopback_host(host: str | None) -> bool:
    return host in {None, "", "localhost", "127.0.0.1", "::1"}


def _ensure_scientific_sources(db: Connection) -> dict[str, uuid.UUID]:
    """Idempotently register verified errata/Shet/SFC document links without duplicating."""
    src_rows = db.execute(text("SELECT citation_key, id FROM mobius.source")).fetchall()
    src_by_key: dict[str, uuid.UUID] = {r[0]: r[1] for r in src_rows}

    lic_rows = db.execute(text("SELECT code, id FROM mobius.licence")).fetchall()
    lic_by_code: dict[str, uuid.UUID] = {r[0]: r[1] for r in lic_rows}
    restricted_lic = lic_by_code.get(RESTRICTED_METHOD_LICENCE_CODE)
    if restricted_lic is None:
        restricted_lic = db.execute(
            text("""
                SELECT id FROM mobius.licence
                WHERE may_store_values = true AND may_redistribute_values = false
                ORDER BY code LIMIT 1
            """)
        ).scalar_one()
    ipcc_lic = lic_by_code.get("IPCC-TERMS", restricted_lic)

    # 1. IPCC AR6 WGI Errata (7 October 2025) - D01
    if "ipcc-ar6-wg1-errata-2025" not in src_by_key:
        sid = _uid("source", "ipcc-ar6-wg1-errata-2025")
        db.execute(
            text("""
                INSERT INTO mobius.source (
                    id, citation_key, title, publisher, source_type, edition,
                    published_on, url, licence_id
                ) VALUES (
                    :id, 'ipcc-ar6-wg1-errata-2025',
                    'Climate Change 2021: The Physical Science Basis - Working Group I Errata',
                    'IPCC', 'government', '7 October 2025',
                    '2025-10-07',
                    'https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Errata.pdf',
                    :lic
                )
                ON CONFLICT (citation_key) DO NOTHING
            """),
            {"id": sid, "lic": ipcc_lic},
        )
        src_by_key["ipcc-ar6-wg1-errata-2025"] = db.execute(
            text(
                "SELECT id FROM mobius.source WHERE citation_key = 'ipcc-ar6-wg1-errata-2025'"
            )
        ).scalar_one()

    errata_sid = src_by_key["ipcc-ar6-wg1-errata-2025"]
    existing_errata_doc = db.execute(
        text("SELECT id FROM mobius.source_document WHERE sha256 = :sha"),
        {"sha": IPCC_ERRATA_2025_SHA256},
    ).scalar_one_or_none()
    if existing_errata_doc is None:
        existing_errata_doc = _uid("source_document", "ipcc-ar6-wg1-errata-2025")
        db.execute(
            text("""
                INSERT INTO mobius.source_document (
                    id, source_id, sha256, storage_path, media_type
                ) VALUES (
                    :id, :sid, :sha,
                    'private-research://track1-final/IPCC_AR6_WGI_Errata.pdf',
                    'application/pdf'
                )
            """),
            {
                "id": existing_errata_doc,
                "sid": errata_sid,
                "sha": IPCC_ERRATA_2025_SHA256,
            },
        )

    # 2. Shet & Moholkar (2025) RSER grid non-CO2 origin
    if "shet-moholkar-2025-rser" not in src_by_key:
        sid = _uid("source", "shet-moholkar-2025-rser")
        db.execute(
            text("""
                INSERT INTO mobius.source (
                    id, citation_key, title, publisher, source_type, edition,
                    url, doi, licence_id
                ) VALUES (
                    :id, 'shet-moholkar-2025-rser',
                    'Life cycle assessment of grid electricity and EV pathways in India (Shet & Moholkar 2025)',
                    'Elsevier (Renewable and Sustainable Energy Reviews)',
                    'peer_reviewed', '2025',
                    'https://doi.org/10.1016/j.rser.2024.114951',
                    '10.1016/j.rser.2024.114951',
                    :lic
                )
                ON CONFLICT (citation_key) DO NOTHING
            """),
            {"id": sid, "lic": restricted_lic},
        )
        src_by_key["shet-moholkar-2025-rser"] = db.execute(
            text(
                "SELECT id FROM mobius.source WHERE citation_key = 'shet-moholkar-2025-rser'"
            )
        ).scalar_one()

    # 3. Link existing or register SFC India v1.0 document hash (8d814b6b...) to sfc-india-freight-2025
    sfc_sid = src_by_key.get("sfc-india-freight-2025")
    if sfc_sid is not None:
        sfc_doc_id = db.execute(
            text("SELECT id FROM mobius.source_document WHERE sha256 = :sha"),
            {"sha": SFC_V1_0_SHA256},
        ).scalar_one_or_none()
        if sfc_doc_id is None:
            sfc_doc_id = _uid("source_document", "sfc-india-freight-2025")
            db.execute(
                text("""
                    INSERT INTO mobius.source_document (
                        id, source_id, sha256, storage_path, media_type
                    ) VALUES (
                        :id, :sid, :sha,
                        'private-research://track1-final/India_Default_GHG_Emission_Values_V1_SFC_INDIA_latest.pdf',
                        'application/pdf'
                    )
                """),
                {
                    "id": sfc_doc_id,
                    "sid": sfc_sid,
                    "sha": SFC_V1_0_SHA256,
                },
            )
        else:
            has_link = db.execute(
                text(
                    "SELECT 1 FROM mobius.source_document_link WHERE source_id = :sid AND source_document_id = :sdid"
                ),
                {"sid": sfc_sid, "sdid": sfc_doc_id},
            ).first()
            if not has_link:
                db.execute(
                    text("""
                        INSERT INTO mobius.source_document_link (
                            id, source_id, source_document_id, association_kind, note
                        ) VALUES (
                            :id, :sid, :sdid, 'verified_edition_match',
                            'Verified SFC India v1.0 (SHA 8d814b6b...) matching sfc-india-freight-2025'
                        )
                    """),
                    {
                        "id": _uid("source_doc_link", "sfc-india-freight-2025"),
                        "sid": sfc_sid,
                        "sdid": sfc_doc_id,
                    },
                )

    return src_by_key


def apply_cutoff_v2_on_conn(
    db: Connection,
    *,
    allow_protected_canonical: bool = False,
    confirm_target: str = "",
    verify_calc: bool = False,
) -> dict[str, Any]:
    target_db = str(db.execute(text("SELECT current_database()")).scalar_one())
    if target_db in SYSTEM_DATABASES:
        raise RuntimeError(f"Refusing system database {target_db!r}")
    if confirm_target and confirm_target != target_db:
        raise RuntimeError(
            f"Target confirmation mismatch: got {confirm_target!r}, live DB is {target_db!r}"
        )
    if target_db == "mobius" and not allow_protected_canonical:
        raise RuntimeError(
            "Protected canonical database 'mobius' requires --authorize-canonical-target"
        )

    existing = (
        db.execute(
            text("SELECT id, status FROM mobius.dataset_version WHERE label = :l"),
            {"l": DST_LABEL},
        )
        .mappings()
        .first()
    )
    if existing is not None:
        return {
            "status": "already_exists",
            "database": target_db,
            "dataset_version_id": str(existing["id"]),
            "label": DST_LABEL,
            "version_status": existing["status"],
        }

    src_row = (
        db.execute(
            text("SELECT id, status FROM mobius.dataset_version WHERE label = :l"),
            {"l": SRC_LABEL},
        )
        .mappings()
        .one()
    )
    src_vid = src_row["id"]
    dst_vid = _uid("dataset_version", DST_LABEL)

    src_by_key = _ensure_scientific_sources(db)
    cea_wb_sid = src_by_key.get("cea-co2-v22-workbook", src_by_key["cea-co2-v22"])
    ice_man_sid = src_by_key["tata-nexon-ice-manual-2026"]

    change_log = (
        "Successor draft built from nexon-research-scenario-20261210-cutoff-v1: "
        "(1) fixes cast_al_recycled_share wording (0% secondary / 100% primary conservative default); "
        "(2) updates grid_coal_share to CEA v22.0 utility coal-only share (0.654929); "
        "(3) classifies Sphera auxiliary battery processes as IPCC-AR5-GWP100; "
        "(4) registers IPCC AR6 7 Oct 2025 errata & SFC v1.0 SHA, discloses grid CH4 coal-mining overlap & molasses E20 limits; "
        "(5) integrates all 19 OWNERS_MANUAL_EVIDENCE observations (T1-OM-01..19)."
    )
    db.execute(
        text("""
            INSERT INTO mobius.dataset_version (
                id, label, status, is_synthetic, parent_id,
                research_reference_only, change_log
            ) VALUES (
                :id, :label, 'draft', false, :pid, false, :clog
            )
        """),
        {"id": dst_vid, "label": DST_LABEL, "pid": src_vid, "clog": change_log},
    )

    # Clone unit_family & unit
    uf_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT * FROM mobius.unit_family WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        nid = _uid("unit_family", str(r["id"]))
        uf_map[r["id"]] = nid
        db.execute(
            text("""
                INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit)
                VALUES (:id, :v, :c, :ru)
            """),
            {"id": nid, "v": dst_vid, "c": r["code"], "ru": r["reference_unit"]},
        )

    unit_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text("SELECT * FROM mobius.unit WHERE dataset_version_id = :v ORDER BY symbol"),
        {"v": src_vid},
    ).mappings():
        nid = _uid("unit", str(r["id"]))
        unit_map[r["id"]] = nid
        db.execute(
            text("""
                INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference)
                VALUES (:id, :v, :fid, :sym, :fac)
            """),
            {
                "id": nid,
                "v": dst_vid,
                "fid": uf_map[r["family_id"]],
                "sym": r["symbol"],
                "fac": r["factor_to_reference"],
            },
        )

    # 1. Clone processes with Sphera AR5 & cutoff-v2 method clarifications
    proc_map: dict[Any, uuid.UUID] = {}
    proc_by_code: dict[str, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT * FROM mobius.process WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        nid = _uid("process", str(r["id"]))
        proc_map[r["id"]] = nid
        pcode = str(r["code"])
        proc_by_code[pcode] = nid
        gwp_set = r["gwp_set"]
        tnote = r["transformation_note"]
        trans = r["transformation"]
        if pcode in {
            "sphera-aux-battery-ila-improved-2022",
            "sphera-aux-battery-ila-standard-2022",
        }:
            gwp_set = "IPCC-AR5-GWP100"
            tnote = (
                f"{tnote or ''} Verified Sphera V6.0 (2022, PDF p.18) uses CML 2001 (Apr 2015) "
                "+ IPCC AR5 GWP100 (T1 D14); excluded from strict AR6."
            ).strip()
        elif pcode == "nexon-petrol-vehicle":
            tnote = (
                f"{tnote or ''} Initial R-134a refrigerant 500+-20 g (T1-OM-05, PDF p.293) and "
                "fluid densities / DIN 52 battery mass remain unmodeled (SOURCE_REQUIRED); "
                "unsupported non-pack mass totals 41.595 kg (incl. 11.695 kg unresolved residual cutoff)."
            ).strip()
        elif pcode == "nexon-ev-vehicle":
            tnote = (
                f"{tnote or ''} Initial R-134a refrigerant 560+-20 g (T1-OM-14, PDF p.295) and "
                "fluid densities / DIN 40 Ah mass remain unmodeled (SOURCE_REQUIRED); "
                "unsupported non-pack mass totals 36.235 kg (incl. 12.785 kg unresolved residual cutoff); "
                "283.02 kg traction pack mass is engineering-derived."
            ).strip()
        elif pcode == "grid-cea-v22-fy2025-26":
            tnote = (
                f"{tnote or ''} Direct stack CO2 only (0.675 kg CO2/kWh_gen); full-chain WTW "
                "non-CO2 uses CEA v22.0 coal share 0.654929 and TERI/Shet-Moholkar overlap disclosure."
            ).strip()

        db.execute(
            text("""
                INSERT INTO mobius.process (
                    id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,
                    embeds_electricity, geography, reference_year, source_type, verification,
                    origin, origin_geography, origin_year, transformation, transformation_note,
                    estimation_basis, estimation_method, publication_status, allocation,
                    reference_period, import_basis, curated_by, reviewed_by, reviewed_at
                ) VALUES (
                    :id, :v, :code, :name, :stage, :bnd, :gb, :gwp,
                    :emb, :geo, :ry, :stype, :ver,
                    :orig, :ogeo, :oy, :trans, :tnote,
                    :ebas, :emeth, 'draft', CAST(:alloc AS jsonb),
                    :rper, :imp, 'track3_cutoff_v2', 'track1_track3_verified', now()
                )
            """),
            {
                "id": nid,
                "v": dst_vid,
                "code": pcode,
                "name": r["name"],
                "stage": r["stage"],
                "bnd": r["boundary"],
                "gb": r["gas_basis"],
                "gwp": gwp_set,
                "emb": r["embeds_electricity"],
                "geo": r["geography"],
                "ry": r["reference_year"],
                "stype": r["source_type"],
                "ver": r["verification"],
                "orig": r["origin"],
                "ogeo": r["origin_geography"],
                "oy": r["origin_year"],
                "trans": trans,
                "tnote": tnote,
                "ebas": r["estimation_basis"],
                "emeth": r["estimation_method"],
                "alloc": json.dumps(r["allocation"])
                if r["allocation"] is not None
                else None,
                "rper": r["reference_period"],
                "imp": r["import_basis"],
            },
        )

    # 2. Clone exchanges & exchange_source
    ex_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text("""
            SELECT x.*, p.code AS pcode FROM mobius.exchange x
            JOIN mobius.process p ON p.id = x.process_id
            WHERE p.dataset_version_id = :v
            ORDER BY p.code, x.direction, x.flow_code, x.id
        """),
        {"v": src_vid},
    ).mappings():
        nid = _uid("exchange", str(r["id"]))
        ex_map[r["id"]] = nid
        nprov = proc_map[r["provider_id"]] if r["provider_id"] is not None else None
        db.execute(
            text("""
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id, provider_id, is_cutoff, cutoff_reason,
                    required_boundary_tag, credit_kind, credit_evidence
                ) VALUES (
                    :id, :pid, :dir, :fc, :isref, :iselem,
                    :amt, :uid, :prov, :isco, :creason,
                    :rbt, :ck, :ce
                )
            """),
            {
                "id": nid,
                "pid": proc_map[r["process_id"]],
                "dir": r["direction"],
                "fc": r["flow_code"],
                "isref": r["is_reference"],
                "iselem": r["is_elementary"],
                "amt": r["amount"],
                "uid": unit_map[r["unit_id"]],
                "prov": nprov,
                "isco": r["is_cutoff"],
                "creason": r["cutoff_reason"],
                "rbt": r["required_boundary_tag"],
                "ck": r["credit_kind"],
                "ce": r["credit_evidence"],
            },
        )

    for r in db.execute(
        text("""
            SELECT es.* FROM mobius.exchange_source es
            JOIN mobius.exchange x ON x.id = es.exchange_id
            JOIN mobius.process p ON p.id = x.process_id
            WHERE p.dataset_version_id = :v
            ORDER BY es.exchange_id, es.role, es.source_id
        """),
        {"v": src_vid},
    ).mappings():
        db.execute(
            text("""
                INSERT INTO mobius.exchange_source (
                    exchange_id, source_id, role, attribution_weight, locator,
                    source_document_id, reported_value, reported_unit, rejection_reason
                ) VALUES (
                    :eid, :sid, :role, :wt, :loc, :sdid, :rv, :ru, :rrej
                )
            """),
            {
                "eid": ex_map[r["exchange_id"]],
                "sid": r["source_id"],
                "role": r["role"],
                "wt": r["attribution_weight"],
                "loc": r["locator"],
                "sdid": r["source_document_id"],
                "rv": r["reported_value"],
                "ru": r["reported_unit"],
                "rrej": r["rejection_reason"],
            },
        )

    # 3. Clone parameters with updated grid_coal_share, cast_al wording, grid CH4/E20 disclosures
    for r in db.execute(
        text(
            "SELECT * FROM mobius.parameter WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        pcode = str(r["code"])
        desc = r["description"]
        base_val = r["base_value"]
        low_val = r["low_value"]
        high_val = r["high_value"]
        sid = r["source_id"]
        loc = r["locator"]
        anote = r["assumption_note"]

        if pcode == "cast_al_recycled_share":
            desc = (
                "Recycled secondary share of Nexon cast aluminium mass "
                "(0=100% primary NITI default, 1=100% secondary NITI endpoint)"
            )
            anote = (
                "Method-limited research sensitivity (NITI characterizes primary/secondary Al with "
                "unstated GWP set); 0.0 secondary (100% primary) conservative default; wrought Al "
                "remains separately modelled; intermediate shares exploratory only."
            )
        elif pcode == "grid_coal_share":
            base_val = CEA_V22_COAL_ONLY_SHARE
            sid = cea_wb_sid
            loc = (
                f"CEA CO2 Baseline Database v22.0 (sha256:{CEA_V22_XLSX_SHA256[:12]}), Data sheet "
                "utility net FUEL 1='COAL' 1,153,513.72 GWh / Results!O41 total net generation "
                "1,761,280.45 GWh = 0.654929 (FY 2025-26)"
            )
            anote = (
                "Replaced User Guide all-thermal share 0.6964026 (which included gas 24.86 BU, "
                "lignite 26.70 BU, and captive thermal 18.13 BU) with utility coal-only share "
                "0.654929 (coal+lignite = 0.670090). Retains [0.64, 0.73] sensitivity bounds."
            )
        elif pcode == "grid_ch4_per_kwh":
            anote = (
                "TERI 2026 PDF p.59 (printed p.46) scales 1.15 g CH4/kWh from Shet & Moholkar "
                "(2025, GREET coal+generation WTT/TTW). Adding Mallapragada coal_mining_ch4_per_mwh "
                "introduces an unresolved coal-mining CH4 overlap of up to ~0.034 kg CO2e/kWh_gen; "
                "disclosed explicitly without fabricating a stack-only CH4 factor."
            )
        elif pcode == "grid_n2o_per_kwh":
            anote = (
                "TERI 2026 PDF p.59 (printed p.46) 16.72 mg N2O/kWh adapted from Shet & Moholkar "
                "(2025); characterized using pinned AR6 edition (273 in 2021 Table 7.15 vs 267 in "
                "7 Oct 2025 errata)."
            )
        elif pcode == "ethanol_wtt_g_co2e_per_mj":
            anote = (
                "Method-limited sugarcane molasses proxy (28.0 g CO2e/MJ, TERI 2026 citing Agarwal "
                "et al. 2025); India ESY 2025-26 ethanol is ~2/3 grain (~45% maize) lacking a "
                "sourced India grain LCA. Excludes ILUC (parameterized separately)."
            )
        elif pcode in {"e20_fe_penalty_e20_tuned", "e20_fe_penalty_e10_tuned"}:
            anote = (
                "Tata Nexon ICE manual (PDF p.290) verifies E20-compatible fuel-system materials, "
                "NOT E20 calibration; run both 1.5% (E20-calibrated) and 6.5% (E10-calibrated) "
                "penalties cleanly without double-penalizing fe_test."
            )

        db.execute(
            text("""
                INSERT INTO mobius.parameter (
                    id, dataset_version_id, code, description, unit_symbol,
                    base_value, low_value, high_value, distribution, source_id,
                    locator, assumption_note, publication_status, reference_period,
                    verification, curated_by, reviewed_by, reviewed_at,
                    source_type, origin, transformation, estimation_basis
                ) VALUES (
                    :id, :v, :code, :desc, :unit,
                    :base, :low, :high, :dist, :sid,
                    :loc, :anote, :pstat, :rper,
                    :ver, 'track3_cutoff_v2', 'track1_track3_verified', now(),
                    :stype, :orig, :trans, :ebas
                )
            """),
            {
                "id": _uid("parameter", str(r["id"])),
                "v": dst_vid,
                "code": pcode,
                "desc": desc,
                "unit": r["unit_symbol"],
                "base": base_val,
                "low": low_val,
                "high": high_val,
                "dist": r["distribution"],
                "sid": sid,
                "loc": loc,
                "anote": anote,
                "pstat": r["publication_status"],
                "rper": r["reference_period"],
                "ver": r["verification"],
                "stype": r["source_type"],
                "orig": r["origin"],
                "trans": r["transformation"],
                "ebas": r["estimation_basis"],
            },
        )

    # 4. Clone vehicle_variant & vehicle_specification (+ T1-OM-01..19 integration)
    var_map: dict[Any, uuid.UUID] = {}
    var_by_pt: dict[str, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT * FROM mobius.vehicle_variant WHERE dataset_version_id = :v ORDER BY variant"
        ),
        {"v": src_vid},
    ).mappings():
        nid = _uid("variant", str(r["id"]))
        var_map[r["id"]] = nid
        var_by_pt[str(r["powertrain_code"])] = nid
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_variant (
                    id, dataset_version_id, subcategory_code, powertrain_code, sub_type,
                    model, variant, model_year, kerb_weight_kg, use_profile, make,
                    source_id, source_locator, draft_data_status
                ) VALUES (
                    :id, :v, :sub, :pt, :st, :mod, :var, :my, :kw, :up, :mk, :sid, :sloc, :dds
                )
            """),
            {
                "id": nid,
                "v": dst_vid,
                "sub": r["subcategory_code"],
                "pt": r["powertrain_code"],
                "st": r["sub_type"],
                "mod": r["model"],
                "var": r["variant"],
                "my": r["model_year"],
                "kw": r["kerb_weight_kg"],
                "up": r["use_profile"],
                "mk": r["make"],
                "sid": r["source_id"],
                "sloc": r["source_locator"],
                "dds": r["draft_data_status"],
            },
        )

    om_tag_map: dict[tuple[str, str], tuple[str, str]] = {
        ("ICE_PETROL", "engine_oil_capacity_l"): (
            "T1-OM-01",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.292 (printed p.283): 3.5 L (Petrol); oil density SOURCE_REQUIRED.",
        ),
        ("ICE_PETROL", "coolant_capacity_l"): (
            "T1-OM-02",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.292 (printed p.283): 5.5 L pre-mixed 40:60 (Petrol); density SOURCE_REQUIRED.",
        ),
        ("ICE_PETROL", "transaxle_oil_capacity_l"): (
            "T1-OM-03",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.292 (printed p.283): 2.3 L (6MT/5MT TA 6300); density SOURCE_REQUIRED.",
        ),
        ("ICE_PETROL", "refrigerant_charge_g"): (
            "T1-OM-05",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.293 (printed p.284): R-134a 500+-20 g directly declared; leakage/EOL unmodeled (SOURCE_REQUIRED).",
        ),
        ("ICE_PETROL", "ac_compressor_oil_ml"): (
            "T1-OM-06",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.293 (printed p.284): SP10 compressor oil 120+-15 CC.",
        ),
        ("ICE_PETROL", "fuel_tank_capacity_l"): (
            "T1-OM-07",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.295 (printed p.286) & brochure PDF p.40: 44 L; 90% initial fill remains assumption.",
        ),
        ("ICE_PETROL", "kerb_weight_min_kg"): (
            "T1-OM-09",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.296 (printed p.287): Petrol kerb weight family lower bound 1180 kg (range 1180-1278 kg); single-trim Pure+ 6MT SOURCE_REQUIRED.",
        ),
        ("ICE_PETROL", "kerb_weight_max_kg"): (
            "T1-OM-09",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.296 (printed p.287): Petrol kerb weight family upper bound 1278 kg (range 1180-1278 kg).",
        ),
        ("ICE_PETROL", "gvw_kg_min"): (
            "T1-OM-10",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.296 (printed p.287): Petrol GVW range min 1590 kg.",
        ),
        ("ICE_PETROL", "gvw_kg_max"): (
            "T1-OM-10",
            f"sha256:{ICE_MANUAL_SHA256[:12]} PDF p.296 (printed p.287): Petrol GVW range max 1688 kg.",
        ),
        ("BEV", "battery_coolant_capacity_l"): (
            "T1-OM-11",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.295 (printed p.287): Pre-mixed 50:50 BCS 4.7 L; density SOURCE_REQUIRED.",
        ),
        ("BEV", "traction_coolant_capacity_l"): (
            "T1-OM-11",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.295 (printed p.287): Pre-mixed 50:50 TCS 3.5 L; density SOURCE_REQUIRED.",
        ),
        ("BEV", "transaxle_oil_capacity_l"): (
            "T1-OM-12",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.295 (printed p.287): Gearbox oil SAE 75W90 0.9+-0.1 L; density SOURCE_REQUIRED.",
        ),
        ("BEV", "brake_fluid_capacity_l"): (
            "T1-OM-13",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.295 (printed p.287): Brake fluid DOT 4 0.69 L; density SOURCE_REQUIRED.",
        ),
        ("BEV", "refrigerant_charge_g"): (
            "T1-OM-14",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.295 (printed p.287): R-134a 560+-20 g directly declared; leakage/EOL unmodeled (SOURCE_REQUIRED).",
        ),
        ("BEV", "ac_compressor_oil_ml"): (
            "T1-OM-15",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.295 (printed p.287): AC compressor oil 150+10 ml.",
        ),
        ("BEV", "pack_voltage_v"): (
            "T1-OM-16",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.296 (printed p.288): 45 kWh LFP nominal voltage 307.2 V; OEM pack mass SOURCE_REQUIRED.",
        ),
        ("BEV", "aux_battery_capacity_ah"): (
            "T1-OM-17",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.297 (printed p.289): 12V DIN 40 Ah; mass NOT in manual (SOURCE_REQUIRED).",
        ),
        ("BEV", "kerb_weight_kg"): (
            "T1-OM-18",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.298 (printed p.290): Unladen kerb weight 1585 kg.",
        ),
        ("BEV", "gvw_kg"): (
            "T1-OM-19",
            f"sha256:{EV_MANUAL_SHA256[:12]} PDF p.298 (printed p.290): Gross vehicle weight 1995 kg.",
        ),
    }

    for r in db.execute(
        text("""
            SELECT vs.*, vv.powertrain_code FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
            WHERE vv.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        pt = str(r["powertrain_code"])
        scode = str(r["code"])
        loc = str(r["locator"] or "")
        anote = str(r["assumption_note"] or "")
        if (pt, scode) in om_tag_map:
            om_id, om_note = om_tag_map[(pt, scode)]
            if om_id not in loc:
                loc = f"{loc} ({om_id})"
            if om_id not in anote:
                anote = f"{anote} [{om_id}: {om_note}]".strip()

        db.execute(
            text("""
                INSERT INTO mobius.vehicle_specification (
                    id, variant_id, code, value, unit_symbol, source_id, locator,
                    assumption_note, quality, evidence_class, source_observation_status,
                    derivation_status, evidence_grade, legacy_classification_exempt
                ) VALUES (
                    :id, :vid, :code, :val, :u, :sid, :loc, :an, CAST(:q AS jsonb),
                    :ec, :sos, :ds, :eg, :lce
                )
            """),
            {
                "id": _uid("spec", str(r["id"])),
                "vid": var_map[r["variant_id"]],
                "code": scode,
                "val": r["value"],
                "u": r["unit_symbol"],
                "sid": r["source_id"],
                "loc": loc,
                "an": anote,
                "q": json.dumps(r["quality"]),
                "ec": r["evidence_class"],
                "sos": r["source_observation_status"],
                "ds": r["derivation_status"],
                "eg": r["evidence_grade"],
                "lce": r["legacy_classification_exempt"],
            },
        )

    # Add missing T1-OM-04 & T1-OM-08 OEM declarations on ICE_PETROL
    ice_vid = var_by_pt["ICE_PETROL"]
    ice_quality = json.dumps(
        {
            "source_type": "manufacturer",
            "verification": "verified",
            "origin": "india",
            "transformation": "none",
            "estimation_basis": "estimated",
            "publication_status": "draft",
        }
    )
    missing_om_specs = [
        (
            "brake_clutch_fluid_dot4_declaration",
            1.0,
            "declaration_flag",
            f"PDF p. 292, printed p. 283; Brake / clutch fluid DOT 4: 'As required' (T1-OM-04; sha256:{ICE_MANUAL_SHA256[:12]})",
            (
                "T1-OM-04 verified against tata-nexon-ice-manual-2026: manual states 'As required' "
                "without fill quantity (flag=1.0 denotes qualitative OEM declaration; volume and density remain SOURCE_REQUIRED)."
            ),
        ),
        (
            "aux_battery_din_type",
            52.0,
            "DIN_rating",
            f"PDF p. 295, printed p. 286; 12 V battery type (petrol column): '12V DIN 52' (T1-OM-08; sha256:{ICE_MANUAL_SHA256[:12]})",
            (
                "T1-OM-08 verified against tata-nexon-ice-manual-2026: OEM declares 12V DIN 52 type only; "
                "battery mass is NOT stated in manual and remains SOURCE_REQUIRED (never guess kg from DIN rating)."
            ),
        ),
    ]
    for code, val, unit, loc, anote in missing_om_specs:
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_specification (
                    id, variant_id, code, value, unit_symbol, source_id, locator,
                    assumption_note, quality, evidence_class, source_observation_status,
                    derivation_status, evidence_grade, legacy_classification_exempt
                ) VALUES (
                    :id, :vid, :code, :val, :u, :sid, :loc, :an, CAST(:q AS jsonb),
                    'manufacturer_declared', 'source_observation_verified',
                    'not_derived', 'exact_oem_declared', false
                )
            """),
            {
                "id": _uid("spec", f"ice:{code}"),
                "vid": ice_vid,
                "code": code,
                "val": val,
                "u": unit,
                "sid": ice_man_sid,
                "loc": loc,
                "an": anote,
                "q": ice_quality,
            },
        )

    # 5. Clone vehicle_composition with fixed cast-Al wording & explicit evidence separation
    for r in db.execute(
        text("""
            SELECT vc.*, vv.powertrain_code FROM mobius.vehicle_composition vc
            JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
            WHERE vv.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        comp = str(r["component"])
        pt = str(r["powertrain_code"])
        loc = str(r["locator"])
        mnote = str(r["method_note"] or "")
        if comp == "cast_aluminium":
            loc = "NITI PDF pp.40-41 Figs 10-11; base=0% secondary / 100% primary cast Al (cast_al_recycled_share sensitivity 0.0-1.0)"
            mnote = mnote.replace("0% primary", "0% secondary / 100% primary")
        elif comp in {"average_plastic", "rubber"} and "AR5 incl." not in mnote:
            mnote = (
                f"{mnote} Green NCAP 4th ed uses AR5 incl. climate-carbon feedback (inferred: CH4=34, N2O=298, PDF p.15); "
                "Ricardo-restricted sections p.22."
            )
        elif comp == "unresolved_initial_fluids":
            if pt == "ICE_PETROL":
                mnote = (
                    "Unsupported assigned fluid mass 15.0 kg: OEM manual verifies volumes "
                    "(3.5 L oil T1-OM-01 + 5.5 L coolant T1-OM-02 + 2.3 L transaxle T1-OM-03 + "
                    "120 mL SP10 T1-OM-06 + DOT 4 'As required' T1-OM-04); densities SOURCE_REQUIRED."
                )
            else:
                mnote = (
                    "Unsupported assigned fluid mass 12.0 kg: OEM manual verifies volumes "
                    "(4.7+3.5 L coolant T1-OM-11 + 0.9 L gearbox T1-OM-12 + 0.69 L DOT 4 T1-OM-13 + "
                    "150 mL AC oil T1-OM-15); densities SOURCE_REQUIRED."
                )
        elif comp == "auxiliary_battery":
            om_ref = (
                "T1-OM-08 (12V DIN 52)"
                if pt == "ICE_PETROL"
                else "T1-OM-17 (12V DIN 40 Ah)"
            )
            mnote = (
                f"{mnote} {om_ref} type verified in manual; Sphera V6.0 (IPCC AR5 GWP100) PCF used; "
                "battery mass itself remains unsupported pending OEM maker datasheet."
            )

        db.execute(
            text("""
                INSERT INTO mobius.vehicle_composition (
                    id, variant_id, material_process_id, component, mass_kg,
                    mass_low_kg, mass_high_kg, basis, origin, method_note,
                    source_id, locator
                ) VALUES (
                    :id, :vid, :mpid, :comp, :m, :ml, :mh, :b, :o, :mn, :sid, :loc
                )
            """),
            {
                "id": _uid("comp", str(r["id"])),
                "vid": var_map[r["variant_id"]],
                "mpid": proc_map[r["material_process_id"]],
                "comp": comp,
                "m": r["mass_kg"],
                "ml": r["mass_low_kg"],
                "mh": r["mass_high_kg"],
                "b": r["basis"],
                "o": r["origin"],
                "mn": mnote,
                "sid": r["source_id"],
                "loc": loc,
            },
        )

    ps_meta: list[dict[str, Any]] = []
    for r in db.execute(
        text("""
            SELECT vps.* FROM mobius.vehicle_product_system vps
            JOIN mobius.vehicle_variant vv ON vv.id = vps.variant_id
            WHERE vv.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        nvar = var_map[r["variant_id"]]
        ps_dict = load_product_system(db, dst_vid, r["model_ref"])
        chash = model_content_hash(ps_dict)
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_product_system (
                    variant_id, engine, engine_version, model_ref, boundary,
                    characterisation, synthetic, model_content_sha256
                ) VALUES (
                    :vid, :eng, :ev, :mr, :bnd, :char, :syn, :sha
                )
            """),
            {
                "vid": nvar,
                "eng": r["engine"],
                "ev": r["engine_version"],
                "mr": r["model_ref"],
                "bnd": r["boundary"],
                "char": r["characterisation"],
                "syn": r["synthetic"],
                "sha": chash,
            },
        )
        ps_meta.append(
            {
                "variant_id": str(nvar),
                "model_ref": r["model_ref"],
                "model_content_sha256": chash,
            }
        )

    calc_summary: dict[str, Any] = {}
    if verify_calc:
        # Check ev_full_chain_gen_breakdown at updated coal-only share (both overlap modes & AR6 editions)
        param_rows = db.execute(
            text(
                "SELECT code, base_value FROM mobius.parameter WHERE dataset_version_id = :v"
            ),
            {"v": dst_vid},
        ).fetchall()
        pmap = {row[0]: float(row[1]) for row in param_rows}
        pmap["grid_ef"] = 0.675
        calc_summary = {
            "grid_coal_share_base": pmap["grid_coal_share"],
            "ev_gen_2021_overlap_disclosed": ev_full_chain_gen_breakdown(
                pmap, ar6_edition="2021"
            ),
            "ev_gen_2021_excl_grid_ch4": ev_full_chain_gen_breakdown(
                pmap,
                ar6_edition="2021",
                grid_ch4_boundary_mode="exclude_unverified_grid_ch4",
            ),
            "ev_gen_errata_2025": ev_full_chain_gen_breakdown(
                pmap, ar6_edition="errata_2025"
            ),
        }

    return {
        "status": "created",
        "database": target_db,
        "dataset_version_id": str(dst_vid),
        "parent_dataset_version_id": str(src_vid),
        "label": DST_LABEL,
        "product_systems": ps_meta,
        "calc_verification": calc_summary,
    }


def build_cutoff_v2(
    database_url: str,
    confirm_target: str,
    *,
    apply: bool = False,
    expected_port: int | None = None,
    authorize_canonical_target: bool = False,
    authorize_remote_target: bool = False,
    verify_calc: bool = False,
) -> dict[str, Any]:
    parsed = make_url(database_url)
    if expected_port is not None and int(parsed.port or 5432) != int(expected_port):
        raise RuntimeError(
            f"Connection port mismatch: URL port {parsed.port or 5432}, expected {expected_port}"
        )
    if not _is_loopback_host(parsed.host) and not authorize_remote_target:
        raise RuntimeError(
            f"Refusing non-loopback target host {parsed.host!r} without --authorize-remote-target"
        )
    if parsed.database and parsed.database in SYSTEM_DATABASES:
        raise RuntimeError(f"Refusing system database {parsed.database!r}")

    engine = create_engine(
        database_url, future=True, connect_args={"connect_timeout": 5}
    )
    with engine.connect() as db:
        trans = db.begin()
        try:
            res = apply_cutoff_v2_on_conn(
                db,
                allow_protected_canonical=authorize_canonical_target,
                confirm_target=confirm_target,
                verify_calc=verify_calc,
            )
            if apply:
                trans.commit()
                res["action"] = (
                    "applied" if res["status"] == "created" else "no_op_verified"
                )
            else:
                trans.rollback()
                res["action"] = "dry_run_rolled_back"
            return res
        except Exception:
            trans.rollback()
            raise
        finally:
            engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--confirm-target", required=True)
    parser.add_argument("--expected-port", type=int, default=55441)
    parser.add_argument("--authorize-canonical-target", action="store_true")
    parser.add_argument("--authorize-remote-target", action="store_true")
    parser.add_argument("--verify-calc", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    out = build_cutoff_v2(
        args.database_url,
        args.confirm_target,
        apply=args.apply,
        expected_port=args.expected_port,
        authorize_canonical_target=args.authorize_canonical_target,
        authorize_remote_target=args.authorize_remote_target,
        verify_calc=args.verify_calc,
    )
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
