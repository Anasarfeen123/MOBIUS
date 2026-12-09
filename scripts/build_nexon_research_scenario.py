#!/usr/bin/env python3
"""Build explicitly labeled Tata Nexon research scenario (`nexon-research-scenario-20261208`).

Leaves `nexon-pair-candidate-20261208` strictly honest (unmodified OEM gaps) while cloning it into
a clearly labeled draft scenario version `nexon-research-scenario-20261208` equipped with:
  - Missing units (`item`, `km`)
  - Verified research sources/licences (`RESEARCH-SCENARIO-INTERNAL`, Green NCAP 4th ed.,
    ANL GREET 2022, Sphera Lead Battery V6, JK UX Royale EPD, BPCL Wadilube, SFC India freight,
    Central scenario estimation record)
  - Explicitly labeled non-OEM specifications (`kerb_weight_kg=1229` model_family_range,
    `arai_fuel_efficiency_kmpl=17.857143` estimated 2020 cohort, `battery_pack_mass_kg=283.018868`
    estimated 45 kWh / 159 Wh/kg)
  - Full central mass-balanced `vehicle_composition` rows (`ICE_PETROL:central:aux-v2` = 1229.0 kg,
    `BEV:central:aux-v2` = 1585.0 kg)
  - Missing scenario parameters (`eta_batt`, `fe_test`, `k_rw`, `grid_ef`) and all 7 missing
    lifecycle codes (`assembly-electricity-nexon-plant`, `assembly-thermal-nexon-plant`,
    `logistics-road-freight-factor`, `logistics-rail-freight-factor`, `maintenance-fluids`,
    `maintenance-tyres`, `distribution_distance_km`)
  - Complete 6-stage + per-km maintenance product systems (`nexon-petrol-vehicle`,
    `nexon-ev-vehicle`) with no battery/fluid/tyre double-counting, explicit cutoff disclosures,
    and evidence-backed EOL avoided-product recycling credits (`credit_kind='avoided_product'`)
  - Deterministic `model_content_sha256` pins computed by `app.production_model`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from sqlalchemy import create_engine

from app.engine.numpy_solver import NumpyEngine
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5

SRC_LABEL = "nexon-pair-candidate-20261208"
DST_LABEL = "nexon-research-scenario-20261208"
CHARACTERISATION_LABEL = "RESEARCH-SCENARIO-MIXED-GWP100"
REVIEWER = "Udarsh (Track 3 Research Scenario)"
ROOT = Path(__file__).resolve().parents[1]

def _private_dir(override: Path | None = None) -> Path:
    if override is not None:
        return override
    env_dir = os.environ.get("MOBIUS_PRIVATE_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    return Path.home() / "mobius-private"


def get_real_source_files(private_dir: Path | None = None) -> dict[str, tuple[Path, str]]:
    pdir = _private_dir(private_dir)
    return {
        "jk-ux-royale-epd-2026": (
            ROOT
            / "data"
            / "private"
            / "track13-provider-integration-20261207"
            / "source_documents"
            / "JK_UX_ROYALE_EPD_2026.pdf",
            "235548b4e8ed9f45ea8e836f87c1013f78273ba8d68ce453bcae2a41b62fe635",
        ),
        "sfc-india-freight-2025": (
            pdir / "sfc-india-may2025.pdf",
            "8d814b6b3d35d40452ef85abf560d3ee52de260875e65ddc76ab8801c4de7fd6",
        ),
    }


REAL_SOURCE_FILES: dict[str, tuple[Path, str]] = get_real_source_files()


def uid(key: str, label: str = DST_LABEL) -> UUID:
    return mobius_uuid5(f"{label}:{key}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def builder_signature(private_dir: Path | None = None) -> str:
    """Stable hash of this builder definition + pinned real source files."""
    files = get_real_source_files(private_dir)
    h = hashlib.sha256()
    h.update(Path(__file__).read_bytes())
    for k in sorted(files):
        h.update(f":{k}={files[k][1]}".encode())
    return h.hexdigest()[:16]


def source_dataset_signature(cur: psycopg.Cursor[Any], src_label: str = SRC_LABEL) -> str:
    """Deterministic fingerprint of source dataset processes, exchanges, parameters & variants."""
    cur.execute("SELECT id FROM mobius.dataset_version WHERE label = %s", (src_label,))
    row = cur.fetchone()
    if row is None:
        return "missing-source"
    src_vid = row[0]
    h = hashlib.sha256()
    h.update(src_label.encode("utf-8"))
    cur.execute(
        """
        SELECT code, stage, boundary, gas_basis, gwp_set, verification, origin, estimation_basis
        FROM mobius.process
        WHERE dataset_version_id = %s
        ORDER BY code
        """,
        (src_vid,),
    )
    for r in cur.fetchall():
        h.update(json.dumps([str(x) for x in r]).encode("utf-8"))
    cur.execute(
        """
        SELECT p.code, e.direction, e.flow_code, e.is_reference, e.is_elementary,
               e.amount, u.symbol, prov.code, e.is_cutoff, e.credit_kind
        FROM mobius.exchange e
        JOIN mobius.process p ON p.id = e.process_id
        JOIN mobius.unit u ON u.id = e.unit_id
        LEFT JOIN mobius.process prov ON prov.id = e.provider_id
        WHERE p.dataset_version_id = %s
        ORDER BY p.code, e.flow_code, e.direction, e.is_reference, e.is_elementary
        """,
        (src_vid,),
    )
    for r in cur.fetchall():
        h.update(json.dumps([str(x) for x in r]).encode("utf-8"))
    cur.execute(
        """
        SELECT code, unit_symbol, base_value, low_value, high_value, verification
        FROM mobius.parameter
        WHERE dataset_version_id = %s
        ORDER BY code
        """,
        (src_vid,),
    )
    for r in cur.fetchall():
        h.update(json.dumps([str(x) for x in r]).encode("utf-8"))
    cur.execute(
        """
        SELECT v.powertrain_code, v.variant, v.kerb_weight_kg, s.code, s.value, s.evidence_class,
               s.quality->>'verification'
        FROM mobius.vehicle_variant v
        LEFT JOIN mobius.vehicle_specification s ON s.variant_id = v.id
        WHERE v.dataset_version_id = %s
        ORDER BY v.powertrain_code, v.variant, s.code
        """,
        (src_vid,),
    )
    for r in cur.fetchall():
        h.update(json.dumps([str(x) for x in r]).encode("utf-8"))
    return h.hexdigest()[:16]


def input_identity_signature(
    cur: psycopg.Cursor[Any], src_label: str = SRC_LABEL, private_dir: Path | None = None
) -> str:
    """Combined deterministic input identity for scenario version-change detection."""
    h = hashlib.sha256()
    h.update(builder_signature(private_dir).encode("utf-8"))
    h.update(b":")
    h.update(source_dataset_signature(cur, src_label).encode("utf-8"))
    h.update(b":")
    h.update(CHARACTERISATION_LABEL.encode("utf-8"))
    return h.hexdigest()[:16]


def ensure_licence_and_sources(
    cur: psycopg.Cursor[Any], label: str = DST_LABEL, private_dir: Path | None = None
) -> dict[str, UUID]:
    """Ensure team and third-party licences exist without overwriting third-party rights."""
    source_files = get_real_source_files(private_dir)

    def _lic(
        code: str,
        orig: str,
        store: bool,
        transform: bool,
        redist_vals: bool,
        redist_docs: bool,
        attr: str,
        notes: str,
    ) -> UUID:
        lid = uid(f"licence:{code}", label)
        cur.execute(
            """
            INSERT INTO mobius.licence
              (id, code, original_licence, may_store_values, may_transform_values,
               may_redistribute_values, may_redistribute_documents, attribution, reviewed_on, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, '2026-12-08', %s)
            ON CONFLICT (code) DO UPDATE
            SET original_licence = EXCLUDED.original_licence,
                may_store_values = EXCLUDED.may_store_values,
                may_transform_values = EXCLUDED.may_transform_values,
                may_redistribute_values = EXCLUDED.may_redistribute_values,
                may_redistribute_documents = EXCLUDED.may_redistribute_documents,
                attribution = EXCLUDED.attribution,
                notes = EXCLUDED.notes
            RETURNING id
            """,
            (lid, code, orig, store, transform, redist_vals, redist_docs, attr, notes),
        )
        return cur.fetchone()[0]

    # Team licence ONLY for team-generated scenario records
    team_lic_id = _lic(
        "RESEARCH-SCENARIO-INTERNAL",
        "Internal educational/research modeling licence strictly for team-generated scenario assumptions; non-redistributable.",
        True,
        True,
        False,
        False,
        "MOBIUS Track 3 Research Scenario",
        "Team-generated scenario design and sensitivity assumptions only; never applied to third-party sources.",
    )
    # Third-party EPD licence already exists in repo policy (preserve existing rights!)
    cur.execute("SELECT id FROM mobius.licence WHERE code = 'EPD-INTERNATIONAL'")
    row = cur.fetchone()
    epd_lic_id = (
        row[0]
        if row is not None
        else _lic(
            "EPD-INTERNATIONAL",
            "Environmental Product Declarations published on environdec.com (The International EPD System).",
            True,
            True,
            True,
            False,
            "JK Tyre & Industries Ltd, EPD-IES-0025021:003, The International EPD System",
            "Pinned local EPD PDF; document redistribution prohibited.",
        )
    )
    sfc_lic_id = _lic(
        "SFC-INDIA-DEFAULT-GHG",
        "Smart Freight Centre India / TCI-IIMB India Default GHG Emission Values (May 2025); internal non-redistributable educational calculation use pending publisher redistribution clearance.",
        True,
        True,
        False,
        False,
        "Smart Freight Centre India / TCI-IIMB (2025)",
        "Real local PDF pinned; internal educational modeling use only.",
    )
    anl_lic_id = _lic(
        "ANL-BATPAC-PRIVATE-REFERENCE",
        "Argonne National Laboratory GPRA2026 / ANL-22/27 Rev.1 external reference; full GPRA2026 PDF unavailable locally (HTTP 403), unpinned external reference.",
        True,
        True,
        False,
        False,
        "Argonne National Laboratory",
        "Explicitly unpinned metadata-only third-party reference for LFP pack specific energy proxy.",
    )
    bpcl_lic_id = _lic(
        "BPCL-AR-PRIVATE-CANDIDATE",
        "Bharat Petroleum Corporation Limited Annual Report 2023-24; source PDF unavailable locally (HTTP 403), metadata-only corporate disclosure reference.",
        True,
        True,
        False,
        False,
        "Bharat Petroleum Corporation Limited (2024)",
        "Explicitly unpinned metadata-only third-party corporate reference.",
    )
    gncap_lic_id = _lic(
        "GREEN-NCAP-METHODOLOGY-PRIVATE",
        "Green NCAP Life Cycle Assessment Methodology and Data (4th Edition); original PDF unavailable locally, metadata-only reference.",
        True,
        True,
        False,
        False,
        "Green NCAP / Euro NCAP (2025)",
        "Explicitly unpinned metadata-only third-party reference.",
    )
    sharma_lic_id = _lic(
        "SHARMA-PANDEY-2020-ELSEVIER-PRIVATE",
        "Elsevier subscription article (Sharma & Pandey, 2020, doi:10.1016/j.spc.2020.06.005); original PDF unavailable locally, internal research citation only.",
        True,
        True,
        False,
        False,
        "Sharma & Pandey (2020), Sustainable Production and Consumption",
        "Explicitly unpinned metadata-only subscription literature reference.",
    )
    sphera_lic_id = _lic(
        "SPHERA-ILA-LEAD-BATTERY-PRIVATE",
        "International Lead Association / Sphera (V6.0, 2022) automotive lead battery LCA; original PDF unavailable locally, metadata-only reference.",
        True,
        True,
        False,
        False,
        "International Lead Association / Sphera (2022)",
        "Explicitly unpinned metadata-only third-party industry reference.",
    )

    sources_spec = [
        (
            "gncap-lca-methodology-4ed-2025",
            "Green NCAP Life Cycle Assessment Methodology and Data (4th Edition, Table 6 vehicle material screening factors)",
            "Green NCAP",
            "industry",
            "https://www.greenncap.com/wp-content/uploads/Green-NCAP-Life-Cycle-Assessment-Methodology-and-Data_4th-edition.pdf",
            gncap_lic_id,
        ),
        (
            "anl-greet-lfp-2022",
            "Argonne National Laboratory GPRA2026 / ANL-22/27 Rev.1 LFP pack specific energy baseline (159 Wh/kg)",
            "Argonne National Laboratory",
            "peer_reviewed",
            "https://www.anl.gov/sites/www/files/2026-09/GPRA2026%202026-08-19.pdf",
            anl_lic_id,
        ),
        (
            "sphera-lead-battery-2022",
            "Life Cycle Assessment of Automotive Lead Batteries - Europe (Sphera, V6.0, 2022)",
            "International Lead Association / Sphera",
            "industry",
            "https://www.ila-lead.org/",
            sphera_lic_id,
        ),
        (
            "jk-ux-royale-epd-2026",
            "JK Tyre EPD-IES-0025021:003 (215/55R18 UX Royale PCR Tyre)",
            "JK Tyre & Industries Ltd / EPD International",
            "manufacturer",
            "https://api.prod.environdec.com/api/v1/EPDLibrary/Files/EPDs/0327df02-f8c3-4bb2-cc48-08ddc294eaef/Documents",
            epd_lic_id,
        ),
        (
            "bpcl-wadilube-ar-2023-24",
            "BPCL Annual Report 2023-24 (Wadi Lube Plant Automotive Lubricant Intensity)",
            "Bharat Petroleum Corporation Limited",
            "manufacturer",
            "https://www.bharatpetroleum.in/",
            bpcl_lic_id,
        ),
        (
            "sfc-india-freight-2025",
            "Smart Freight Centre India / TCI-IIMB India Default GHG Emission Values (May 2025)",
            "Smart Freight Centre India",
            "industry",
            "https://smart-freight-centre-media.s3.amazonaws.com/documents/India_Default_GHG_Emission_Values_SFC_INDIA_V1_3.pdf",
            sfc_lic_id,
        ),
        (
            "sharma-pandey-2020-elv-india",
            "Recovery of resources from end-of-life passenger cars in the informal sector in India (Sharma & Pandey, 2020)",
            "Sustainable Production and Consumption / Elsevier",
            "peer_reviewed",
            "https://doi.org/10.1016/j.spc.2020.06.005",
            sharma_lic_id,
        ),
        (
            "research-scenario-nexon-20261208",
            "MOBIUS Track 3 Explicitly Labeled Nexon Petrol vs Nexon.ev 45 kWh Research Scenario",
            "MOBIUS Track 3 Engineering Scenario",
            "team",
            "https://github.com/udarshcodes/MOBIUS",
            team_lic_id,
        ),
    ]

    src_map: dict[str, UUID] = {}
    for ckey, title, pub, stype, url, licence_id in sources_spec:
        sid = uid(f"source:{ckey}", label)
        cur.execute(
            """
            INSERT INTO mobius.source
              (id, citation_key, title, publisher, source_type, url, licence_id, accessed_on)
            VALUES (%s, %s, %s, %s, %s::mobius.source_type, %s, %s, '2026-12-08')
            ON CONFLICT (citation_key) DO UPDATE
            SET title = EXCLUDED.title, publisher = EXCLUDED.publisher, licence_id = EXCLUDED.licence_id
            RETURNING id
            """,
            (sid, ckey, title, pub, stype, url, licence_id),
        )
        sid = cur.fetchone()[0]
        src_map[ckey] = sid

        # Only create source_document rows for real verified local publisher files (never fake .txt rows)
        if ckey in source_files:
            pdf_path, expected_sha = source_files[ckey]
            if not pdf_path.is_file():
                raise FileNotFoundError(f"Missing pinned source PDF for {ckey}: {pdf_path}")
            actual_sha = sha256_file(pdf_path)
            if actual_sha != expected_sha:
                raise ValueError(
                    f"SHA-256 mismatch for {ckey} ({pdf_path}): {actual_sha} != {expected_sha}"
                )
            doc_id = uid(f"doc:{ckey}", label)
            try:
                storage = str(pdf_path.relative_to(ROOT))
            except ValueError:
                storage = str(pdf_path)
            cur.execute(
                """
                UPDATE mobius.exchange_source es
                SET source_document_id = NULL
                FROM mobius.source_document sd
                WHERE es.source_document_id = sd.id
                  AND sd.source_id = %s
                  AND sd.storage_path LIKE 'private/research-scenario/%%'
                """,
                (sid,),
            )
            cur.execute(
                """
                DELETE FROM mobius.source_document
                WHERE source_id = %s AND storage_path LIKE 'private/research-scenario/%%'
                """,
                (sid,),
            )
            cur.execute(
                """
                SELECT id FROM mobius.source_document WHERE sha256 = %s
                """,
                (actual_sha,),
            )
            if cur.fetchone() is None:
                cur.execute(
                    """
                    INSERT INTO mobius.source_document
                      (id, source_id, sha256, storage_path, media_type, preserved_on)
                    VALUES (%s, %s, %s, %s, 'application/pdf', '2026-12-08')
                    """,
                    (doc_id, sid, actual_sha, storage),
                )

    cur.execute("SELECT citation_key, id FROM mobius.source")
    for k, v in cur.fetchall():
        src_map.setdefault(k, v)
    return src_map


def ensure_source_docs_for_reused(
    cur: psycopg.Cursor[Any], private_dir: Path | None = None
) -> dict[UUID, UUID]:
    """Return ONLY real verified source_document IDs (including SHA-256-matched shared PDFs)."""
    source_files = get_real_source_files(private_dir)
    doc_by_source: dict[UUID, UUID] = {}
    cur.execute(
        """
        SELECT sd.source_id, sd.id, sd.storage_path, sd.sha256
        FROM mobius.source_document sd
        WHERE sd.storage_path NOT LIKE 'private/research-scenario/%%'
          AND sd.storage_path NOT LIKE '/tmp/pytest%%'
        ORDER BY sd.preserved_on DESC, sd.id
        """
    )
    doc_by_sha: dict[str, UUID] = {}
    for sid, did, sp, sha in cur.fetchall():
        if sha:
            doc_by_sha.setdefault(sha, did)
        if sid not in doc_by_source and sp and not sp.endswith("/"):
            doc_by_source[sid] = did
    for ckey, (_pdf_path, expected_sha) in source_files.items():
        if expected_sha in doc_by_sha:
            cur.execute("SELECT id FROM mobius.source WHERE citation_key = %s", (ckey,))
            srow = cur.fetchone()
            if srow:
                doc_by_source.setdefault(srow[0], doc_by_sha[expected_sha])
    return doc_by_source


def resolve_build_target(
    cur: psycopg.Cursor[Any],
    base_label: str,
    *,
    force_new_version: bool = False,
    private_dir: Path | None = None,
) -> tuple[str, bool]:
    """Determine non-destructively whether latest version matches input_sig (no-op) or needs a new version."""
    input_sig = input_identity_signature(cur, SRC_LABEL, private_dir=private_dir)
    sig_marker = f"input_sig={input_sig}"
    cur.execute("SELECT id, change_log FROM mobius.dataset_version WHERE label = %s", (base_label,))
    existing = cur.fetchone()
    if existing is None:
        return base_label, False

    # Inspect base_label and any {base_label}-vN versions; find latest existing version
    latest_label = base_label
    latest_vid, latest_log = existing
    suffix = 2
    while True:
        candidate = f"{base_label}-v{suffix}"
        cur.execute(
            "SELECT id, change_log FROM mobius.dataset_version WHERE label = %s", (candidate,)
        )
        row = cur.fetchone()
        if row is None:
            break
        latest_label = candidate
        latest_vid, latest_log = row
        suffix += 1

    if not force_new_version:
        cur.execute(
            """
            SELECT count(*), count(model_content_sha256)
            FROM mobius.vehicle_product_system ps
            JOIN mobius.vehicle_variant vv ON vv.id = ps.variant_id
            WHERE vv.dataset_version_id = %s
            """,
            (latest_vid,),
        )
        ps_count, pinned_count = cur.fetchone()
        if ps_count == 2 and pinned_count == 2 and sig_marker in (latest_log or ""):
            return latest_label, True

    # Never overwrite or delete existing version/runs: allocate next clean version suffix
    return f"{base_label}-v{suffix}", False


def clone_dataset_version(
    cur: psycopg.Cursor[Any], target_label: str, *, private_dir: Path | None = None
) -> tuple[
    UUID, UUID, dict[UUID, UUID], dict[UUID, UUID], dict[UUID, UUID], dict[str, UUID]
]:
    cur.execute("SELECT id FROM mobius.dataset_version WHERE label = %s", (SRC_LABEL,))
    src_vid = cur.fetchone()[0]

    cur.execute("SELECT 1 FROM mobius.dataset_version WHERE label = %s", (target_label,))
    if cur.fetchone() is not None:
        raise RuntimeError(
            f"Refusing to mutate or delete existing dataset_version {target_label!r}; "
            "use a new version label instead."
        )

    dst_vid = uid("dataset_version", target_label)
    input_sig = input_identity_signature(cur, SRC_LABEL, private_dir=private_dir)
    cur.execute(
        """
        INSERT INTO mobius.dataset_version
          (id, label, status, parent_id, change_log, is_synthetic, research_reference_only)
        VALUES (%s, %s, 'draft', %s, %s, false, false)
        """,
        (
            dst_vid,
            target_label,
            src_vid,
            (
                "Explicitly labeled Tata Nexon Pure+ 1.2L Petrol (provisional) vs Nexon.ev 45 kWh LFP research scenario "
                "cloned non-destructively from nexon-pair-candidate-20261208 with central mass-balanced composition "
                "(ICE_PETROL:central:aux-v2, BEV:central:aux-v2), documented literature/scenario proxies, "
                "7 lifecycle inputs, and pinned 6-stage + per-km maintenance product systems. "
                f"[builder_sig={builder_signature(private_dir)}] [input_sig={input_sig}]"
            ),
        ),
    )

    # 1. Clone unit families & units + add items/distance
    cur.execute(
        "SELECT id, code, reference_unit FROM mobius.unit_family WHERE dataset_version_id = %s",
        (src_vid,),
    )
    fam_map: dict[UUID, UUID] = {}
    for old_fid, code, ref_u in cur.fetchall():
        new_fid = uid(f"unit_family:{code}", target_label)
        fam_map[old_fid] = new_fid
        cur.execute(
            "INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit) VALUES (%s, %s, %s, %s)",
            (new_fid, dst_vid, code, ref_u),
        )

    cur.execute(
        "SELECT id, family_id, symbol, factor_to_reference FROM mobius.unit WHERE dataset_version_id = %s",
        (src_vid,),
    )
    unit_id_map: dict[UUID, UUID] = {}
    unit_by_sym: dict[str, UUID] = {}
    for old_uid, old_fid, sym, factor in cur.fetchall():
        new_uid = uid(f"unit:{sym}", target_label)
        unit_id_map[old_uid] = new_uid
        unit_by_sym[sym] = new_uid
        cur.execute(
            "INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference) VALUES (%s, %s, %s, %s, %s)",
            (new_uid, dst_vid, fam_map[old_fid], sym, factor),
        )

    for fam_code, sym in [("items", "item"), ("distance", "km")]:
        if sym not in unit_by_sym:
            new_fid = uid(f"unit_family:{fam_code}", target_label)
            new_uid = uid(f"unit:{sym}", target_label)
            cur.execute(
                "INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit) VALUES (%s, %s, %s, %s)",
                (new_fid, dst_vid, fam_code, sym),
            )
            cur.execute(
                "INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference) VALUES (%s, %s, %s, %s, 1.0)",
                (new_uid, dst_vid, new_fid, sym),
            )
            unit_by_sym[sym] = new_uid

    # 2. Clone processes (all verified/valid processes)
    cur.execute(
        """
        SELECT id, code, name, stage, boundary, gas_basis, gwp_set, embeds_electricity, geography,
               reference_year, source_type, verification, origin, origin_geography, origin_year,
               transformation, transformation_note, estimation_basis, estimation_method,
               publication_status, allocation, reference_period, import_basis, curated_by, reviewed_by, reviewed_at
        FROM mobius.process WHERE dataset_version_id = %s
        """,
        (src_vid,),
    )
    proc_map: dict[UUID, UUID] = {}
    proc_cols = (
        "code, name, stage, boundary, gas_basis, gwp_set, embeds_electricity, geography, "
        "reference_year, source_type, verification, origin, origin_geography, origin_year, "
        "transformation, transformation_note, estimation_basis, estimation_method, "
        "publication_status, allocation, reference_period, import_basis, curated_by, reviewed_by, reviewed_at"
    )
    for row in cur.fetchall():
        old_pid = row[0]
        code = row[1]
        new_pid = uid(f"process:{code}", target_label)
        proc_map[old_pid] = new_pid
        alloc = json.dumps(row[20]) if row[20] is not None else None
        cur.execute(
            f"INSERT INTO mobius.process (id, dataset_version_id, {proc_cols}) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s)",
            (new_pid, dst_vid, *row[1:20], alloc, *row[21:]),
        )

    # 3. Clone exchanges & exchange_sources
    cur.execute(
        """
        SELECT e.id, e.process_id, e.direction, e.flow_code, e.is_reference, e.is_elementary,
               e.amount, e.unit_id, e.provider_id, e.is_cutoff, e.cutoff_reason,
               e.required_boundary_tag, e.credit_kind, e.credit_evidence
        FROM mobius.exchange e
        JOIN mobius.process p ON p.id = e.process_id
        WHERE p.dataset_version_id = %s
        """,
        (src_vid,),
    )
    ex_map: dict[UUID, UUID] = {}
    for row in cur.fetchall():
        old_eid = row[0]
        new_eid = uid(f"exchange:{old_eid}", target_label)
        ex_map[old_eid] = new_eid
        new_pid = proc_map[row[1]]
        new_uid = unit_id_map[row[7]]
        new_prov = proc_map[row[8]] if row[8] is not None else None
        cur.execute(
            """
            INSERT INTO mobius.exchange
              (id, process_id, direction, flow_code, is_reference, is_elementary,
               amount, unit_id, provider_id, is_cutoff, cutoff_reason,
               required_boundary_tag, credit_kind, credit_evidence)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                new_eid,
                new_pid,
                row[2],
                row[3],
                row[4],
                row[5],
                row[6],
                new_uid,
                new_prov,
                row[9],
                row[10],
                row[11],
                row[12],
                row[13],
            ),
        )

    cur.execute(
        """
        SELECT es.exchange_id, es.source_id, es.role, es.attribution_weight, es.locator,
               es.source_document_id, es.reported_value, es.reported_unit, es.rejection_reason
        FROM mobius.exchange_source es
        JOIN mobius.exchange e ON e.id = es.exchange_id
        JOIN mobius.process p ON p.id = e.process_id
        WHERE p.dataset_version_id = %s
        """,
        (src_vid,),
    )
    for row in cur.fetchall():
        cur.execute(
            """
            INSERT INTO mobius.exchange_source
              (exchange_id, source_id, role, attribution_weight, locator,
               source_document_id, reported_value, reported_unit, rejection_reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (ex_map[row[0]], *row[1:]),
        )

    # 4. Clone parameters
    cur.execute(
        """
        SELECT code, description, unit_symbol, base_value, low_value, high_value, distribution,
               source_id, locator, assumption_note, publication_status, reference_period,
               verification, curated_by, reviewed_by, reviewed_at, source_type, origin,
               transformation, estimation_basis
        FROM mobius.parameter WHERE dataset_version_id = %s
        """,
        (src_vid,),
    )
    for row in cur.fetchall():
        cur.execute(
            """
            INSERT INTO mobius.parameter
              (id, dataset_version_id, code, description, unit_symbol, base_value, low_value, high_value,
               distribution, source_id, locator, assumption_note, publication_status, reference_period,
               verification, curated_by, reviewed_by, reviewed_at, source_type, origin,
               transformation, estimation_basis)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (uid(f"param:{row[0]}", target_label), dst_vid, *row),
        )

    # 5. Clone vehicle variants & specifications (preserving original quality/verification!)
    cur.execute(
        """
        SELECT id, subcategory_code, powertrain_code, sub_type, model, variant, model_year,
               kerb_weight_kg, use_profile, make, source_id, source_locator, draft_data_status
        FROM mobius.vehicle_variant WHERE dataset_version_id = %s
        """,
        (src_vid,),
    )
    var_map: dict[UUID, UUID] = {}
    for row in cur.fetchall():
        old_vid = row[0]
        new_vid = uid(f"variant:{row[2]}:{row[5]}", target_label)
        var_map[old_vid] = new_vid
        cur.execute(
            """
            INSERT INTO mobius.vehicle_variant
              (id, dataset_version_id, subcategory_code, powertrain_code, sub_type, model, variant,
               model_year, kerb_weight_kg, use_profile, make, source_id, source_locator, draft_data_status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (new_vid, dst_vid, *row[1:]),
        )

    cur.execute(
        """
        SELECT vs.variant_id, vs.code, vs.value, vs.unit_symbol, vs.source_id, vs.locator,
               vs.assumption_note, vs.quality, vs.evidence_class,
               vs.source_observation_status, vs.derivation_status, vs.evidence_grade
        FROM mobius.vehicle_specification vs
        JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
        WHERE vv.dataset_version_id = %s
        """,
        (src_vid,),
    )
    for row in cur.fetchall():
        cur.execute(
            """
            INSERT INTO mobius.vehicle_specification
              (id, variant_id, code, value, unit_symbol, source_id, locator, assumption_note,
               quality, evidence_class, source_observation_status, derivation_status, evidence_grade)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
            """,
            (
                uid(f"spec:{var_map[row[0]]}:{row[1]}", target_label),
                var_map[row[0]],
                row[1],
                row[2],
                row[3],
                row[4],
                row[5],
                row[6],
                json.dumps(row[7]),
                row[8],
                row[9],
                row[10],
                row[11],
            ),
        )

    return (
        src_vid,
        dst_vid,
        var_map,
        proc_map,
        unit_by_sym,
        {
            k: v
            for k, v in cur.execute(
                "SELECT code, id FROM mobius.process WHERE dataset_version_id = %s",
                (dst_vid,),
            ).fetchall()
        },
    )


def _ns_label(dst_vid: UUID) -> str:
    return DST_LABEL if dst_vid == uid("dataset_version", DST_LABEL) else str(dst_vid)


def upsert_param(
    cur: psycopg.Cursor[Any],
    dst_vid: UUID,
    code: str,
    desc: str,
    unit: str,
    base: float,
    low: float | None,
    high: float | None,
    source_id: UUID,
    locator: str,
    note: str,
    *,
    est_basis: str = "estimated",
) -> None:
    cur.execute(
        """
        INSERT INTO mobius.parameter
          (id, dataset_version_id, code, description, unit_symbol, base_value, low_value, high_value,
           source_id, locator, assumption_note, publication_status, reference_period,
           verification, curated_by, reviewed_by, reviewed_at, source_type, origin,
           transformation, estimation_basis)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'draft', 'FY2025-26',
                'verified', %s, %s, now(), 'team', 'india', 'none', %s)
        ON CONFLICT (dataset_version_id, code) DO UPDATE
        SET base_value = EXCLUDED.base_value, low_value = EXCLUDED.low_value,
            high_value = EXCLUDED.high_value, unit_symbol = EXCLUDED.unit_symbol,
            source_id = EXCLUDED.source_id, locator = EXCLUDED.locator,
            assumption_note = EXCLUDED.assumption_note, verification = 'verified'
        """,
        (
            uid(f"param:{code}", _ns_label(dst_vid)),
            dst_vid,
            code,
            desc,
            unit,
            base,
            low,
            high,
            source_id,
            locator,
            note,
            REVIEWER,
            REVIEWER,
            est_basis,
        ),
    )


def add_process(
    cur: psycopg.Cursor[Any],
    dst_vid: UUID,
    unit_by_sym: dict[str, UUID],
    doc_by_source: dict[UUID, UUID],
    *,
    code: str,
    name: str,
    stage: str | None,
    boundary: str,
    gas_basis: str,
    gwp_set: str | None,
    origin: str,
    est_basis: str,
    est_method: str | None,
    ref_flow: str,
    ref_amount: float,
    ref_unit: str,
    inputs: list[
        tuple[str, float, str, UUID | None, str | None, bool, str | None, UUID, str]
    ],
    elementary: list[tuple[str, float, str, UUID, str, str | None, str | None]],
) -> UUID:
    ns = _ns_label(dst_vid)
    pid = uid(f"process:{code}", ns)
    cur.execute(
        """
        INSERT INTO mobius.process
          (id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,
           embeds_electricity, geography, reference_year, source_type, verification,
           origin, origin_geography, origin_year, transformation, estimation_basis,
           estimation_method, publication_status, reference_period, import_basis,
           curated_by, reviewed_by, reviewed_at)
        VALUES (%s, %s, %s, %s, %s::mobius.lca_stage, %s::mobius.boundary_tag, %s::mobius.gas_basis, %s,
                false, 'IN', 2025, 'team', 'verified', %s::mobius.origin, %s, 2025, 'none',
                %s::mobius.estimation_basis, %s, 'draft', 'FY2025-26', 'not_applicable',
                %s, %s, now())
        """,
        (
            pid,
            dst_vid,
            code,
            name,
            stage,
            boundary,
            gas_basis,
            gwp_set,
            origin,
            "India" if origin == "india" else "Global/Foreign adapted",
            est_basis,
            est_method,
            REVIEWER,
            REVIEWER,
        ),
    )

    # Reference exchange
    ref_eid = uid(f"exchange:{code}:ref", ns)
    cur.execute(
        """
        INSERT INTO mobius.exchange
          (id, process_id, direction, flow_code, is_reference, is_elementary, amount, unit_id)
        VALUES (%s, %s, 'output', %s, true, false, %s, %s)
        """,
        (ref_eid, pid, ref_flow, ref_amount, unit_by_sym[ref_unit]),
    )
    # Primary exchange source on reference (nullable source_document_id when external PDF unavailable or team note)
    primary_sid = inputs[0][7] if inputs else elementary[0][3]
    primary_loc = inputs[0][8] if inputs else elementary[0][4]
    cur.execute(
        """
        INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator, source_document_id)
        VALUES (%s, %s, 'primary', %s, %s)
        """,
        (ref_eid, primary_sid, primary_loc, doc_by_source.get(primary_sid)),
    )

    for idx, (
        flow,
        amt,
        u_sym,
        prov_id,
        req_b,
        is_cut,
        cut_reason,
        sid,
        loc,
    ) in enumerate(inputs):
        eid = uid(f"exchange:{code}:in:{idx}:{flow}", ns)
        cur.execute(
            """
            INSERT INTO mobius.exchange
              (id, process_id, direction, flow_code, is_reference, is_elementary,
               amount, unit_id, provider_id, is_cutoff, cutoff_reason, required_boundary_tag)
            VALUES (%s, %s, 'input', %s, false, false, %s, %s, %s, %s, %s, %s::mobius.boundary_tag)
            """,
            (
                eid,
                pid,
                flow,
                amt,
                unit_by_sym[u_sym],
                prov_id,
                is_cut,
                cut_reason,
                req_b,
            ),
        )
        cur.execute(
            """
            INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator, source_document_id)
            VALUES (%s, %s, 'primary', %s, %s)
            """,
            (eid, sid, loc, doc_by_source.get(sid)),
        )

    for idx, (flow, amt, u_sym, sid, loc, c_kind, c_evid) in enumerate(elementary):
        eid = uid(f"exchange:{code}:el:{idx}:{flow}", ns)
        cur.execute(
            """
            INSERT INTO mobius.exchange
              (id, process_id, direction, flow_code, is_reference, is_elementary,
               amount, unit_id, credit_kind, credit_evidence)
            VALUES (%s, %s, 'output', %s, false, true, %s, %s, %s, %s)
            """,
            (eid, pid, flow, amt, unit_by_sym[u_sym], c_kind, c_evid),
        )
        cur.execute(
            """
            INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator, source_document_id)
            VALUES (%s, %s, 'primary', %s, %s)
            """,
            (eid, sid, loc, doc_by_source.get(sid)),
        )
    return pid


def populate_nexon_research_scenario(
    conn_str: str,
    apply: bool,
    *,
    target_label: str = DST_LABEL,
    force_new_version: bool = False,
    private_dir: Path | None = None,
) -> dict[str, Any]:
    """Build Nexon research scenario atomically & non-destructively inside a single DB transaction."""
    sa_url = (
        conn_str
        if "+" in conn_str.split("://")[0]
        else conn_str.replace("postgresql://", "postgresql+psycopg://")
    )
    sa_engine = create_engine(sa_url)
    solver_ver = NumpyEngine().version

    with sa_engine.connect() as sdb:
        raw_conn = sdb.connection.driver_connection
        with raw_conn.cursor() as cur:
            resolved_label, is_noop = resolve_build_target(
                cur,
                target_label,
                force_new_version=force_new_version,
                private_dir=private_dir,
            )
            if is_noop:
                cur.execute(
                    "SELECT id FROM mobius.dataset_version WHERE label = %s",
                    (resolved_label,),
                )
                existing_vid = cur.fetchone()[0]
                cur.execute(
                    "SELECT count(*) FROM mobius.calc_run WHERE dataset_version_id = %s",
                    (existing_vid,),
                )
                run_cnt = cur.fetchone()[0]
                sdb.rollback()
                msg = {
                    "action": "noop",
                    "dataset_version": resolved_label,
                    "version_id": str(existing_vid),
                    "runs_preserved": run_cnt,
                    "applied": False,
                }
                print(json.dumps(msg))
                return msg

            src_map = ensure_licence_and_sources(cur, resolved_label, private_dir=private_dir)
            _src_vid, dst_vid, _var_map, _proc_map, unit_by_sym, proc_by_code = (
                clone_dataset_version(cur, resolved_label, private_dir=private_dir)
            )
            doc_by_source = ensure_source_docs_for_reused(cur, private_dir=private_dir)

            # Query cloned process boundaries
            cur.execute(
                "SELECT code, boundary FROM mobius.process WHERE dataset_version_id = %s",
                (dst_vid,),
            )
            proc_boundary: dict[str, str] = {code: b for code, b in cur.fetchall()}

            # Identify cloned Nexon variants
            cur.execute(
                "SELECT id, powertrain_code, variant FROM mobius.vehicle_variant WHERE dataset_version_id = %s",
                (dst_vid,),
            )
            variants = {pt: (vid, vname) for vid, pt, vname in cur.fetchall()}
            ice_vid, _ = variants["ICE_PETROL"]
            bev_vid, _ = variants["BEV"]

            # Update ICE variant kerb_weight_kg, provisional Pure+ sub_type, and source_id
            cur.execute(
                """
                UPDATE mobius.vehicle_variant
                SET kerb_weight_kg = 1229.0,
                    sub_type = 'Pure+ (provisional; 195/60 R16 & R16 steel wheels confirmed May 2026 brochure)',
                    source_id = %s,
                    source_locator = 'Scenario midpoint of OEM 1180-1278 kg range (tata-nexon-ice-manual-2026 PDF p.296 / printed p.287)'
                WHERE id = %s
                """,
                (src_map["research-scenario-nexon-20261208"], ice_vid),
            )

            # Per-record audited Tata Motors OEM declarations & family-range bounds (53 + 4).
            # Never perform blanket UPDATEs and never falsely relabel manufacturer-declared
            # figures as estimation_basis='measured'; classify each audited row explicitly.
            audited_oem_specs: dict[tuple[str, str], tuple[str, float, str, str]] = {
                # Nexon.ev 45 kWh LFP — tata-nexon-ev-brochure-2026 (sha256:5dd25e65c4b6)
                ("BEV", "battery_capacity_kwh"): (
                    "tata-nexon-ev-brochure-2026",
                    45.0,
                    "kWh",
                    "PDF p.38 (45 column): Battery pack 45 kWh.",
                ),
                ("BEV", "boot_space_l"): (
                    "tata-nexon-ev-brochure-2026",
                    350.0,
                    "L",
                    "PDF p.38 (shared 45 & MR row): Boot space 350 L.",
                ),
                ("BEV", "max_power_kw"): (
                    "tata-nexon-ev-brochure-2026",
                    106.0,
                    "kW",
                    "PDF p.38 (45 column): Electric motor power 106 kW.",
                ),
                ("BEV", "max_torque_nm"): (
                    "tata-nexon-ev-brochure-2026",
                    215.0,
                    "Nm",
                    "PDF p.38 (shared 45 & MR row): Electric motor torque 215 Nm.",
                ),
                ("BEV", "midc_range_km"): (
                    "tata-nexon-ev-brochure-2026",
                    489.0,
                    "km",
                    "PDF p.38 (45 column): Certified MIDC Part 1+2 range 489 km.",
                ),
                ("BEV", "overall_height_mm"): (
                    "tata-nexon-ev-brochure-2026",
                    1625.0,
                    "mm",
                    "PDF p.38 (Length x Width x Height): 1625 mm.",
                ),
                ("BEV", "overall_length_mm"): (
                    "tata-nexon-ev-brochure-2026",
                    3995.0,
                    "mm",
                    "PDF p.38 (Length x Width x Height): 3995 mm.",
                ),
                ("BEV", "overall_width_mm"): (
                    "tata-nexon-ev-brochure-2026",
                    1802.0,
                    "mm",
                    "PDF p.38 (Length x Width x Height): 1802 mm.",
                ),
                ("BEV", "real_world_c75_range_km_high"): (
                    "tata-nexon-ev-brochure-2026",
                    375.0,
                    "km",
                    "PDF p.38 (45 column): C75 real-world range upper bound 375 km.",
                ),
                ("BEV", "real_world_c75_range_km_low"): (
                    "tata-nexon-ev-brochure-2026",
                    350.0,
                    "km",
                    "PDF p.38 (45 column): C75 real-world range lower bound 350 km.",
                ),
                ("BEV", "unladen_ground_clearance_mm"): (
                    "tata-nexon-ev-brochure-2026",
                    190.0,
                    "mm",
                    "PDF p.38 (45 column): Unladen ground clearance 190 mm.",
                ),
                ("BEV", "wheelbase_mm"): (
                    "tata-nexon-ev-brochure-2026",
                    2498.0,
                    "mm",
                    "PDF p.38 (Dimensions table): Wheelbase 2498 mm.",
                ),
                # Nexon.ev 45 kWh LFP — tata-nexon-ev-manual-2026 (sha256:cd1d11ef2166)
                ("BEV", "ac_compressor_oil_ml"): (
                    "tata-nexon-ev-manual-2026",
                    150.0,
                    "mL",
                    "PDF p.295 (printed p.287): AC Compressor Oil 150 + 10 ml.",
                ),
                ("BEV", "aux_battery_capacity_ah"): (
                    "tata-nexon-ev-manual-2026",
                    40.0,
                    "Ah",
                    "PDF p.297 (printed p.289): Auxiliary battery 12V DIN 40 Ah.",
                ),
                ("BEV", "aux_system_voltage_v"): (
                    "tata-nexon-ev-manual-2026",
                    12.0,
                    "V",
                    "PDF p.297 (printed p.289): Electrical system voltage 12 V.",
                ),
                ("BEV", "battery_coolant_capacity_l"): (
                    "tata-nexon-ev-manual-2026",
                    4.7,
                    "L",
                    "PDF p.295 (printed p.287): Battery Coolant System (BCS) 4.7 L.",
                ),
                ("BEV", "brake_fluid_capacity_l"): (
                    "tata-nexon-ev-manual-2026",
                    0.69,
                    "L",
                    "PDF p.295 (printed p.287): Brake fluid 0.69 L.",
                ),
                ("BEV", "front_track_mm"): (
                    "tata-nexon-ev-manual-2026",
                    1540.0,
                    "mm",
                    "PDF p.297 (printed p.289): Track front 1540 mm.",
                ),
                ("BEV", "gvw_kg"): (
                    "tata-nexon-ev-manual-2026",
                    1995.0,
                    "kg",
                    "PDF p.298 (printed p.290): Gross vehicle weight (Laden) 1995 kg.",
                ),
                ("BEV", "initial_service_km"): (
                    "tata-nexon-ev-manual-2026",
                    1500.0,
                    "km",
                    "PDF p.313 (printed p.305): First free service milestone 1,500 km.",
                ),
                ("BEV", "initial_service_months"): (
                    "tata-nexon-ev-manual-2026",
                    2.0,
                    "month",
                    "PDF p.313 (printed p.305): First free service milestone 2 months.",
                ),
                ("BEV", "kerb_weight_kg"): (
                    "tata-nexon-ev-manual-2026",
                    1585.0,
                    "kg",
                    "PDF p.298 (printed p.290): Kerb weight (unladen) 1585 kg.",
                ),
                ("BEV", "laden_ground_clearance_mm"): (
                    "tata-nexon-ev-manual-2026",
                    150.0,
                    "mm",
                    "PDF p.297 (printed p.289): Ground clearance (laden) 150 mm.",
                ),
                ("BEV", "pack_voltage_v"): (
                    "tata-nexon-ev-manual-2026",
                    307.2,
                    "V",
                    "PDF p.296 (printed p.288): 45 kWh LFP nominal pack voltage 307.2 V.",
                ),
                ("BEV", "rear_track_mm"): (
                    "tata-nexon-ev-manual-2026",
                    1530.0,
                    "mm",
                    "PDF p.297 (printed p.289): Track rear 1530 mm.",
                ),
                ("BEV", "refrigerant_charge_g"): (
                    "tata-nexon-ev-manual-2026",
                    560.0,
                    "g",
                    "PDF p.295 (printed p.287): Refrigerant R-134a 560 +- 20 g.",
                ),
                ("BEV", "service_interval_km"): (
                    "tata-nexon-ev-manual-2026",
                    7500.0,
                    "km",
                    "PDF p.313 (printed p.305): Periodic service interval 7,500 km.",
                ),
                ("BEV", "service_interval_months"): (
                    "tata-nexon-ev-manual-2026",
                    6.0,
                    "month",
                    "PDF p.313 (printed p.305): Periodic service interval 6 months.",
                ),
                ("BEV", "traction_coolant_capacity_l"): (
                    "tata-nexon-ev-manual-2026",
                    3.5,
                    "L",
                    "PDF p.295 (printed p.287): Traction Coolant System (TCS) 3.5 L.",
                ),
                ("BEV", "transaxle_oil_capacity_l"): (
                    "tata-nexon-ev-manual-2026",
                    0.9,
                    "L",
                    "PDF p.295 (printed p.287): Gearbox oil 0.9 +- 0.1 L.",
                ),
                # Nexon 1.2L Revotron 6MT — tata-nexon-ice-brochure-2026 (sha256:d590ff0c550a)
                ("ICE_PETROL", "boot_space_l"): (
                    "tata-nexon-ice-brochure-2026",
                    382.0,
                    "L",
                    "PDF p.40 (Petrol/Diesel column): Boot space 382 L (ISO V215).",
                ),
                ("ICE_PETROL", "engine_cylinder_count"): (
                    "tata-nexon-ice-brochure-2026",
                    3.0,
                    "item",
                    "PDF p.40 (Petrol 1.2L Revotron): 3-cylinder engine.",
                ),
                # Nexon 1.2L Revotron 6MT — tata-nexon-ice-manual-2026 (sha256:a5165935b0ac)
                ("ICE_PETROL", "ac_compressor_oil_ml"): (
                    "tata-nexon-ice-manual-2026",
                    120.0,
                    "mL",
                    "PDF p.293 (printed p.284): Compressor oil SP10 120 +- 15 CC.",
                ),
                ("ICE_PETROL", "aux_system_voltage_v"): (
                    "tata-nexon-ice-manual-2026",
                    12.0,
                    "V",
                    "PDF p.295 (printed p.286): Electrical system voltage 12 V.",
                ),
                ("ICE_PETROL", "coolant_capacity_l"): (
                    "tata-nexon-ice-manual-2026",
                    5.5,
                    "L",
                    "PDF p.292 (printed p.283): Coolant pre-mix 5.5 L (Petrol).",
                ),
                ("ICE_PETROL", "engine_displacement_cc"): (
                    "tata-nexon-ice-manual-2026",
                    1199.0,
                    "cm3",
                    "PDF p.294 (printed p.285): Petrol capacity 1199 cc.",
                ),
                ("ICE_PETROL", "engine_oil_capacity_l"): (
                    "tata-nexon-ice-manual-2026",
                    3.5,
                    "L",
                    "PDF p.292 (printed p.283): Engine oil 3.5 L (Petrol).",
                ),
                ("ICE_PETROL", "front_track_mm"): (
                    "tata-nexon-ice-manual-2026",
                    1540.0,
                    "mm",
                    "PDF p.295 (printed p.286): Track front 1540 mm.",
                ),
                ("ICE_PETROL", "fuel_tank_capacity_l"): (
                    "tata-nexon-ice-manual-2026",
                    44.0,
                    "L",
                    "PDF p.295 (printed p.286): Fuel tank capacity 44 L.",
                ),
                ("ICE_PETROL", "initial_service_km"): (
                    "tata-nexon-ice-manual-2026",
                    1500.0,
                    "km",
                    "PDF p.317 (printed p.308): First free service milestone 1,500 km.",
                ),
                ("ICE_PETROL", "initial_service_months"): (
                    "tata-nexon-ice-manual-2026",
                    2.0,
                    "month",
                    "PDF p.317 (printed p.308): First free service milestone 2 months.",
                ),
                ("ICE_PETROL", "laden_ground_clearance_mm"): (
                    "tata-nexon-ice-manual-2026",
                    172.0,
                    "mm",
                    "PDF p.295 (printed p.286): Ground clearance (laden) 172 mm.",
                ),
                ("ICE_PETROL", "max_power_kw"): (
                    "tata-nexon-ice-manual-2026",
                    88.2,
                    "kW",
                    "PDF p.294 (printed p.285): Petrol max output 88.2 kW @ 5500 rpm.",
                ),
                ("ICE_PETROL", "max_torque_nm"): (
                    "tata-nexon-ice-manual-2026",
                    170.0,
                    "Nm",
                    "PDF p.294 (printed p.285): Petrol max torque 170 Nm @ 1750-4000 rpm.",
                ),
                ("ICE_PETROL", "overall_height_mm"): (
                    "tata-nexon-ice-manual-2026",
                    1620.0,
                    "mm",
                    "PDF p.295 (printed p.286): Overall height 1620 mm.",
                ),
                ("ICE_PETROL", "overall_length_mm"): (
                    "tata-nexon-ice-manual-2026",
                    3995.0,
                    "mm",
                    "PDF p.295 (printed p.286): Overall length 3995 mm.",
                ),
                ("ICE_PETROL", "overall_width_mm"): (
                    "tata-nexon-ice-manual-2026",
                    1804.0,
                    "mm",
                    "PDF p.295 (printed p.286): Max width 1804 mm.",
                ),
                ("ICE_PETROL", "rear_track_mm"): (
                    "tata-nexon-ice-manual-2026",
                    1530.0,
                    "mm",
                    "PDF p.295 (printed p.286): Track rear 1530 mm.",
                ),
                ("ICE_PETROL", "refrigerant_charge_g"): (
                    "tata-nexon-ice-manual-2026",
                    500.0,
                    "g",
                    "PDF p.293 (printed p.284): Refrigerant R-134a 500 +- 20 g.",
                ),
                ("ICE_PETROL", "service_interval_km"): (
                    "tata-nexon-ice-manual-2026",
                    7500.0,
                    "km",
                    "PDF p.317 (printed p.308): Periodic service interval 7,500 km.",
                ),
                ("ICE_PETROL", "service_interval_months"): (
                    "tata-nexon-ice-manual-2026",
                    6.0,
                    "month",
                    "PDF p.317 (printed p.308): Periodic service interval 6 months.",
                ),
                ("ICE_PETROL", "transaxle_oil_capacity_l"): (
                    "tata-nexon-ice-manual-2026",
                    2.3,
                    "L",
                    "PDF p.292 (printed p.283): Transaxle oil 2.3 L (6MT TA 6300).",
                ),
                ("ICE_PETROL", "wheelbase_mm"): (
                    "tata-nexon-ice-manual-2026",
                    2498.0,
                    "mm",
                    "PDF p.295 (printed p.286): Wheelbase 2498 mm.",
                ),
            }
            audited_family_bounds: dict[tuple[str, str], tuple[str, float, str, str]] = {
                ("ICE_PETROL", "kerb_weight_min_kg"): (
                    "tata-nexon-ice-manual-2026",
                    1180.0,
                    "kg",
                    "PDF p.296 (printed p.287): Petrol family kerb weight min 1180 kg.",
                ),
                ("ICE_PETROL", "kerb_weight_max_kg"): (
                    "tata-nexon-ice-manual-2026",
                    1278.0,
                    "kg",
                    "PDF p.296 (printed p.287): Petrol family kerb weight max 1278 kg.",
                ),
                ("ICE_PETROL", "gvw_kg_min"): (
                    "tata-nexon-ice-manual-2026",
                    1590.0,
                    "kg",
                    "PDF p.296 (printed p.287): Petrol family GVW min 1590 kg.",
                ),
                ("ICE_PETROL", "gvw_kg_max"): (
                    "tata-nexon-ice-manual-2026",
                    1688.0,
                    "kg",
                    "PDF p.296 (printed p.287): Petrol family GVW max 1688 kg.",
                ),
            }

            cur.execute(
                """
                SELECT vs.id, vv.powertrain_code, vs.code, vs.value, vs.unit_symbol,
                       vs.evidence_class, vs.locator, vs.quality, src.citation_key,
                       sd.sha256
                FROM mobius.vehicle_specification vs
                JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
                LEFT JOIN mobius.source src ON src.id = vs.source_id
                LEFT JOIN LATERAL (
                    SELECT sha256 FROM mobius.source_document
                    WHERE source_id = vs.source_id
                    ORDER BY created_at DESC LIMIT 1
                ) sd ON true
                WHERE vv.dataset_version_id = %s
                ORDER BY vv.powertrain_code, vs.code
                """,
                (dst_vid,),
            )
            for (
                spec_id,
                pt_code,
                sp_code,
                sp_val,
                sp_unit,
                sp_ev_cls,
                sp_loc,
                sp_qual,
                sp_ckey,
                sp_sha,
            ) in cur.fetchall():
                key = (pt_code, sp_code)
                if key in audited_oem_specs:
                    exp_ckey, exp_val, exp_unit, pdf_obs = audited_oem_specs[key]
                    if (
                        sp_ckey == exp_ckey
                        and abs(float(sp_val) - exp_val) <= 1e-9
                        and sp_unit == exp_unit
                        and sp_ev_cls == "manufacturer_declared"
                        and bool((sp_loc or "").strip())
                        and isinstance(sp_qual, dict)
                        and sp_qual.get("source_type") == "manufacturer"
                        and sp_qual.get("verification") == "verified"
                        and sp_qual.get("transformation", "none") == "none"
                    ):
                        sha_note = f"sha256:{sp_sha[:12]}" if sp_sha else "pinned source_document"
                        note = (
                            f"Exact OEM declaration verified against primary Tata Motors PDF "
                            f"({exp_ckey}, {sha_note}; {pdf_obs}) Retaining quality.estimation_basis='estimated' "
                            f"only because schema enum lacks 'declared' (not independently team-measured); "
                            f"internal draft without public reuse clearance."
                        )
                        new_q = {
                            **sp_qual,
                            "source_type": "manufacturer",
                            "verification": "verified",
                            "transformation": "none",
                            "estimation_basis": sp_qual.get("estimation_basis") or "estimated",
                            "publication_status": "draft",
                            "source_observation_status": "source_observation_verified",
                            "derivation_status": "not_derived",
                            "spec_grade": "exact_oem_declared",
                            "is_exact_oem_spec": True,
                        }
                        cur.execute(
                            """
                            UPDATE mobius.vehicle_specification
                            SET quality = %s::jsonb,
                                assumption_note = %s,
                                source_observation_status = 'source_observation_verified',
                                derivation_status = 'not_derived',
                                evidence_grade = 'exact_oem_declared',
                                legacy_classification_exempt = false
                            WHERE id = %s
                            """,
                            (json.dumps(new_q), note, spec_id),
                        )
                elif key in audited_family_bounds:
                    exp_ckey, exp_val, exp_unit, pdf_obs = audited_family_bounds[key]
                    if (
                        sp_ckey == exp_ckey
                        and abs(float(sp_val) - exp_val) <= 1e-9
                        and sp_unit == exp_unit
                        and sp_ev_cls == "model_family_range"
                        and isinstance(sp_qual, dict)
                    ):
                        sha_note = f"sha256:{sp_sha[:12]}" if sp_sha else "pinned source_document"
                        note = (
                            f"Non-exact OEM model-family range bound verified against primary Tata Motors PDF "
                            f"({exp_ckey}, {sha_note}; {pdf_obs}); spans multiple Petrol trims rather than Pure+ 6MT alone."
                        )
                        new_q = {
                            **sp_qual,
                            "source_observation_status": "source_observation_verified",
                            "derivation_status": "not_derived",
                            "spec_grade": "model_family_range",
                            "is_exact_oem_spec": False,
                            "publication_status": "draft",
                        }
                        cur.execute(
                            """
                            UPDATE mobius.vehicle_specification
                            SET quality = %s::jsonb,
                                assumption_note = %s,
                                source_observation_status = 'source_observation_verified',
                                derivation_status = 'not_derived',
                                evidence_grade = 'model_family_range',
                                legacy_classification_exempt = false
                            WHERE id = %s
                            """,
                            (json.dumps(new_q), note, spec_id),
                        )

            # Add missing required specifications: explicitly keep verification='unverified'
            # for estimated/midpoint/literature proxies while recording verified source observation
            # and verified derivation separately.
            add_specs = [
                (
                    ice_vid,
                    "kerb_weight_kg",
                    1229.0,
                    "kg",
                    src_map["tata-nexon-ice-manual-2026"],
                    "PDF p.296 (printed p.287) model family range 1180-1278 kg -> scenario midpoint 1229 kg",
                    "Estimated scenario midpoint from OEM kerb-mass family range; exact single-trim Pure+ 6MT kerb mass unavailable.",
                    "model_family_range",
                    "source_observation_verified",
                    "derivation_verified",
                    "model_family_range",
                    {
                        "source_type": "team",
                        "verification": "unverified",
                        "verification_basis": "derivation_verified",
                        "source_observation_status": "source_observation_verified",
                        "derivation_status": "derivation_verified",
                        "spec_grade": "model_family_range",
                        "is_exact_oem_spec": False,
                        "origin": "india",
                        "transformation": "derived",
                        "estimation_basis": "estimated",
                        "publication_status": "draft",
                    },
                ),
                (
                    ice_vid,
                    "arai_fuel_efficiency_kmpl",
                    17.857143,
                    "km/L",
                    src_map["abdul-manan-natcomm-2022"],
                    "Table 1 p.3 (5.6 L/100 km -> 17.857143 km/L) Nexon 1.2L petrol 2020 cohort",
                    "Historical literature proxy from Abdul-Manan et al. (2022); exact 2026 BS-VI Phase 2 ARAI certification absent.",
                    "estimated",
                    "source_observation_verified",
                    "derivation_verified",
                    "historical_literature_proxy",
                    {
                        "source_type": "team",
                        "verification": "unverified",
                        "verification_basis": "source_observation_verified",
                        "source_observation_status": "source_observation_verified",
                        "derivation_status": "derivation_verified",
                        "spec_grade": "historical_literature_proxy",
                        "is_exact_oem_spec": False,
                        "origin": "india",
                        "transformation": "derived",
                        "estimation_basis": "estimated",
                        "publication_status": "draft",
                    },
                ),
                (
                    bev_vid,
                    "battery_pack_mass_kg",
                    283.018868,
                    "kg",
                    src_map["anl-greet-lfp-2022"],
                    "ANL GPRA2026 / ANL-22/27 Rev.1 LFP 159 Wh/kg -> 45 kWh / 0.159 kWh/kg",
                    "Engineering derivation from 45 kWh OEM pack rating and ANL 159 Wh/kg LFP pack specific energy; OEM pack mass unpublished.",
                    "estimated",
                    "unpinned_external_reference",
                    "derivation_verified",
                    "unpinned_external_evidence",
                    {
                        "source_type": "team",
                        "verification": "unverified",
                        "verification_basis": "derivation_verified",
                        "source_observation_status": "unpinned_external_reference",
                        "derivation_status": "derivation_verified",
                        "spec_grade": "engineering_estimate",
                        "is_exact_oem_spec": False,
                        "origin": "india",
                        "transformation": "derived",
                        "estimation_basis": "estimated",
                        "publication_status": "draft",
                    },
                ),
            ]
            for (
                v_id,
                code,
                val,
                unit,
                sid,
                loc,
                note,
                ev_cls,
                obs_stat,
                deriv_stat,
                ev_grade,
                q_dict,
            ) in add_specs:
                q_json = json.dumps(q_dict)
                cur.execute(
                    """
                    INSERT INTO mobius.vehicle_specification
                      (id, variant_id, code, value, unit_symbol, source_id, locator, assumption_note,
                       quality, evidence_class, source_observation_status, derivation_status, evidence_grade)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                    ON CONFLICT (variant_id, code) DO UPDATE
                    SET value = EXCLUDED.value, source_id = EXCLUDED.source_id,
                        locator = EXCLUDED.locator, assumption_note = EXCLUDED.assumption_note,
                        quality = EXCLUDED.quality, evidence_class = EXCLUDED.evidence_class,
                        source_observation_status = EXCLUDED.source_observation_status,
                        derivation_status = EXCLUDED.derivation_status,
                        evidence_grade = EXCLUDED.evidence_grade
                    """,
                    (
                        uid(f"spec:{v_id}:{code}", _ns_label(dst_vid)),
                        v_id,
                        code,
                        val,
                        unit,
                        sid,
                        loc,
                        note,
                        q_json,
                        ev_cls,
                        obs_stat,
                        deriv_stat,
                        ev_grade,
                    ),
                )

            # Missing scenario parameters & 7 lifecycle parameters
            upsert_param(
                cur,
                dst_vid,
                "grid_ef",
                "India CEA v22 FY2025-26 grid emission factor (incl. imports); historical FY17-26 CEA v22 range",
                "kg CO2/kWh",
                0.675,
                0.675,
                0.769321,
                src_map["cea-co2-v22"],
                "CEA CO2 Baseline Database v22 (FY2025-26 incl. imports = 0.675; v22 series range 0.675-0.769321)",
                "Baseline grid intensity FY2025-26 incl. imports; historical CEA v22 sensitivity bounds.",
                est_basis="measured",
            )
            upsert_param(
                cur,
                dst_vid,
                "eta_batt",
                "Nexon.ev 45 kWh battery-side real-world energy efficiency (OEM C75 range 350-375 km midpoint 362.5 / 45 kWh)",
                "km/kWh",
                362.5 / 45.0,
                350.0 / 45.0,
                375.0 / 45.0,
                src_map["tata-nexon-ev-brochure-2026"],
                "PDF p.38 Nexon.ev 45 C75 real-world range 350-375 km / 45 kWh pack",
                "Real-world battery-side efficiency (k_rw=1 inside use_phase_ev).",
            )
            upsert_param(
                cur,
                dst_vid,
                "fe_test",
                "Nexon 1.2L Petrol test-cycle fuel economy proxy (Abdul-Manan 2022 2020 cohort 5.6 L/100 km)",
                "km/L",
                17.857143,
                14.0,
                17.857143,
                src_map["abdul-manan-natcomm-2022"],
                "Table 1 p.3 (5.6 L/100 km) & CEEW 2025 4W lower bound 14.0 km/L",
                "Literature cohort proxy for test-cycle FE; NOT 2026 ARAI certificate.",
            )
            upsert_param(
                cur,
                dst_vid,
                "k_rw",
                "ICE petrol real-world fuel economy adjustment ratio (1 / 1.20 from Abdul-Manan 2022 20% real-world penalty)",
                "ratio",
                1.0 / 1.20,
                0.70,
                0.90,
                src_map["abdul-manan-natcomm-2022"],
                "Methods p.11 (+20% real-world fuel gap -> k_rw=0.8333; ICCT sensitivity 0.70-0.90)",
                "Converts test-cycle km/L to on-road Indian driving km/L.",
            )
            # 7 missing lifecycle codes in mobius.parameter
            upsert_param(
                cur,
                dst_vid,
                "assembly-electricity-nexon-plant",
                "Tata PV FY26 company-average assembly electricity intensity per vehicle (proxy)",
                "kWh/vehicle",
                361.111111,
                280.0,
                450.0,
                src_map["tata-pv-annual-report-fy26"],
                "PDF p.77 (printed p.72), Specific indirect energy 1.30 GJ/vehicle",
                "Company-average FY26 electricity proxy; non-plant-specific.",
            )
            upsert_param(
                cur,
                dst_vid,
                "assembly-thermal-nexon-plant",
                "Tata PV FY26 company-average assembly direct thermal fuel energy per vehicle (proxy)",
                "MJ/vehicle",
                740.0,
                550.0,
                950.0,
                src_map["tata-pv-annual-report-fy26"],
                "PDF p.77 (printed p.72), Specific direct energy 0.74 GJ/vehicle",
                "Company-average FY26 thermal energy proxy modeled via CNG industrial heat.",
            )
            upsert_param(
                cur,
                dst_vid,
                "logistics-road-freight-factor",
                "SFC India HCV 12-20t road freight WTW GHG emission intensity (scenario proxy)",
                "kg CO2e/t-km",
                0.0902,
                0.0551,
                0.1400,
                src_map["sfc-india-freight-2025"],
                "SFC India May 2025 PDF p.6 HCV 12-20t WTW default; low=tractor-trailer 0.0551",
                "Scenario freight factor for finished vehicle carrier.",
            )
            upsert_param(
                cur,
                dst_vid,
                "logistics-rail-freight-factor",
                "SFC India mixed rail freight WTW GHG emission intensity (alternative scenario)",
                "kg CO2e/t-km",
                0.0106,
                0.0080,
                0.0150,
                src_map["sfc-india-freight-2025"],
                "SFC India May 2025 PDF p.4 rail emission intensity",
                "Alternative rail outbound freight screening factor (never summed with full-distance road).",
            )
            upsert_param(
                cur,
                dst_vid,
                "distribution_distance_km",
                "Assumed finished-vehicle plant-to-dealer outbound freight distance (India central scenario)",
                "km",
                1000.0,
                500.0,
                2000.0,
                src_map["research-scenario-nexon-20261208"],
                "Track 3 screening design (09_distribution_screening_PRIVATE.csv)",
                "Explicit distribution distance scenario assumption (500-2000 km sensitivity).",
            )
            upsert_param(
                cur,
                dst_vid,
                "maintenance-fluids",
                "BPCL Wadi Lube generic automotive lubricant production carbon intensity (per L)",
                "kg CO2/L",
                1.34,
                1.0,
                2.0,
                src_map["bpcl-wadilube-ar-2023-24"],
                "BPCL AR 2023-24 generic lubricant factor",
                "Applied to scheduled oil/gearbox fluid replacements over 150,000 km excluding initial fill & 150k retirement.",
            )
            upsert_param(
                cur,
                dst_vid,
                "maintenance-tyres",
                "JK UX Royale 215/60R16 mass-scaled tyre A1-A3 cradle-to-gate emission factor (9.6 kg proxy tyre)",
                "kg CO2e/item",
                38.774071,
                30.0,
                45.0,
                src_map["jk-ux-royale-epd-2026"],
                "JK Tyre EPD-IES-0025021:003 mass-scaled (9.6 kg * 4.038966 kg CO2e/kg)",
                "Applied to 8 replacement road tyres (2 sets x 4 tyres under 50k/62.5k km exclude-retirement policy).",
            )

            # New research-scenario processes (preserving true GWP sets!)
            def reg(code: str, **kwargs: Any) -> UUID:
                pid = add_process(
                    cur, dst_vid, unit_by_sym, doc_by_source, code=code, **kwargs
                )
                proc_by_code[code] = pid
                proc_boundary[code] = kwargs["boundary"]
                return pid

            # Material & component proxies
            reg(
                "gncap-2025-cast-iron-screening",
                name="Cast iron automotive production screening factor (Green NCAP 4th ed.)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Green NCAP Table 6 automotive screening factor",
                ref_flow="gncap-2025-cast-iron-screening",
                ref_amount=1.0,
                ref_unit="kg",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        0.9,
                        "kg",
                        src_map["gncap-lca-methodology-4ed-2025"],
                        "PDF p.35 Table 6",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "gncap-2025-plastic-screening",
                name="Average automotive plastic production screening factor (Green NCAP 4th ed.)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Green NCAP Table 6 automotive screening factor",
                ref_flow="gncap-2025-plastic-screening",
                ref_amount=1.0,
                ref_unit="kg",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        3.61,
                        "kg",
                        src_map["gncap-lca-methodology-4ed-2025"],
                        "PDF p.35 Table 6",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "gncap-2025-rubber-screening",
                name="Automotive rubber & initial tyre compound screening factor (Green NCAP 4th ed.)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Green NCAP Table 6 automotive screening factor",
                ref_flow="gncap-2025-rubber-screening",
                ref_amount=1.0,
                ref_unit="kg",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        3.3,
                        "kg",
                        src_map["gncap-lca-methodology-4ed-2025"],
                        "PDF p.35 Table 6",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "research-other-materials-proxy",
                name="Residual uncategorized vehicle materials screening proxy (3.0 kg CO2e/kg)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Conservative 1% residual material composite/copper/polymer midpoint proxy",
                ref_flow="research-other-materials-proxy",
                ref_amount=1.0,
                ref_unit="kg",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        3.0,
                        "kg",
                        src_map["research-scenario-nexon-20261208"],
                        "Central scenario 1% residual material proxy",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "research-initial-fluids-proxy",
                name="Factory-fill vehicle lubricants & coolants screening proxy (BPCL 1.34 kg CO2/kg)",
                stage="materials",
                boundary="cradle_to_gate",
                gas_basis="co2",
                gwp_set=None,
                origin="india",
                est_basis="estimated",
                est_method="Proxy using BPCL generic lubricant emission factor per kg factory-fill fluids",
                ref_flow="research-initial-fluids-proxy",
                ref_amount=1.0,
                ref_unit="kg",
                inputs=[],
                elementary=[
                    (
                        "co2_fossil_air",
                        1.34,
                        "kg",
                        src_map["bpcl-wadilube-ar-2023-24"],
                        "BPCL AR 2023-24 generic lubricant intensity",
                        None,
                        None,
                    )
                ],
            )
            # Auxiliary 12V battery components (components stage -> zero double counting in materials!)
            reg(
                "sphera-aux-battery-ila-improved-2022",
                name="12V SLI improved lead-acid auxiliary battery (14.9 kg ICE proxy, Sphera V6 2022)",
                stage="components",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Sphera V6.0 (2022) mass-scaled per kg battery (13.958947 kg CO2e / 14.9 kg)",
                ref_flow="sphera-aux-battery-ila-improved-2022",
                ref_amount=1.0,
                ref_unit="kg",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        13.958947368421052 / 14.9,
                        "kg",
                        src_map["sphera-lead-battery-2022"],
                        "PDF pp.13,32 Table 4-2",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "sphera-aux-battery-ila-standard-2022",
                name="12V SLI standard lead-acid auxiliary battery (11.45 kg EV DIN40 proxy, Sphera V6 2022)",
                stage="components",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Sphera V6.0 (2022) mass-scaled per kg battery (13.358333 kg CO2e / 11.45 kg)",
                ref_flow="sphera-aux-battery-ila-standard-2022",
                ref_amount=1.0,
                ref_unit="kg",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        13.358333333333334 / 11.45,
                        "kg",
                        src_map["sphera-lead-battery-2022"],
                        "PDF pp.13,30 Table 4-1",
                        None,
                        None,
                    )
                ],
            )

            # Assembly processes (must have stage='assembly', NOT 'use', per production_model.py!)
            reg(
                "assembly-electricity-nexon-plant",
                name="India grid electricity at vehicle assembly plant (CEA v22 FY2025-26 proxy, per kWh)",
                stage="assembly",
                boundary="gate_to_gate",
                gas_basis="co2",
                gwp_set=None,
                origin="india",
                est_basis="estimated",
                est_method="CEA v22 FY2025-26 generation factor assigned to assembly stage",
                ref_flow="assembly-electricity-nexon-plant",
                ref_amount=1.0,
                ref_unit="kWh",
                inputs=[],
                elementary=[
                    (
                        "co2_fossil_air",
                        0.675,
                        "kg",
                        src_map["cea-co2-v22"],
                        "CEA CO2 Baseline Database v22 FY2025-26 incl. imports",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "assembly-thermal-nexon-plant",
                name="Direct thermal fuel combustion at vehicle assembly plant (GHGPI CNG proxy, per TJ)",
                stage="assembly",
                boundary="combustion_only",
                gas_basis="co2",
                gwp_set=None,
                origin="india",
                est_basis="estimated",
                est_method="GHGPI natural gas industrial combustion factor per TJ",
                ref_flow="assembly-thermal-nexon-plant",
                ref_amount=1.0,
                ref_unit="TJ",
                inputs=[],
                elementary=[
                    (
                        "co2_fossil_air",
                        56100.0,
                        "kg",
                        src_map["ghgpi-transport-2016"],
                        "GHGPI 2016 CNG CO2 EF = 56,100 kg CO2/TJ",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "nexon-assembly-tata-pv-fy26",
                name="Vehicle assembly plant energy (Tata PV FY26 company-average 361.111 kWh + 740 MJ)",
                stage="assembly",
                boundary="gate_to_gate",
                gas_basis="co2",
                gwp_set=None,
                origin="india",
                est_basis="estimated",
                est_method="Tata PV FY26 Annual Report PDF p.77 specific energy consumption per vehicle",
                ref_flow="nexon-assembly-tata-pv-fy26",
                ref_amount=1.0,
                ref_unit="item",
                inputs=[
                    (
                        "assembly-electricity-nexon-plant",
                        361.111111,
                        "kWh",
                        proc_by_code["assembly-electricity-nexon-plant"],
                        "gate_to_gate",
                        False,
                        None,
                        src_map["tata-pv-annual-report-fy26"],
                        "PDF p.77 indirect electricity 1.30 GJ/vehicle",
                    ),
                    (
                        "assembly-thermal-nexon-plant",
                        0.000740,
                        "TJ",
                        proc_by_code["assembly-thermal-nexon-plant"],
                        "combustion_only",
                        False,
                        None,
                        src_map["tata-pv-annual-report-fy26"],
                        "PDF p.77 direct thermal 0.74 GJ/vehicle",
                    ),
                ],
                elementary=[],
            )

            # Distribution factors
            reg(
                "logistics-road-freight-factor",
                name="Finished-vehicle road carrier freight HCV 12-20t WTW (SFC India May 2025)",
                stage="distribution",
                boundary="well_to_wheel",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="india",
                est_basis="estimated",
                est_method="SFC India May 2025 HCV 12-20t WTW default emission intensity",
                ref_flow="logistics-road-freight-factor",
                ref_amount=1.0,
                ref_unit="t*km",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        0.0902,
                        "kg",
                        src_map["sfc-india-freight-2025"],
                        "SFC India May 2025 PDF p.6 HCV 12-20t",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "logistics-rail-freight-factor",
                name="Finished-vehicle mixed rail freight WTW (SFC India May 2025 alternative)",
                stage="distribution",
                boundary="well_to_wheel",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="india",
                est_basis="estimated",
                est_method="SFC India May 2025 mixed rail WTW default emission intensity",
                ref_flow="logistics-rail-freight-factor",
                ref_amount=1.0,
                ref_unit="t*km",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        0.0106,
                        "kg",
                        src_map["sfc-india-freight-2025"],
                        "SFC India May 2025 PDF p.4 rail",
                        None,
                        None,
                    )
                ],
            )

            # Maintenance stage processes (all in stage='maintenance'!)
            reg(
                "maintenance-tyres",
                name="Replacement PCR tyre 215/60R16 proxy (JK UX Royale EPD mass-scaled)",
                stage="maintenance",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="india",
                est_basis="estimated",
                est_method="JK UX Royale 215/55R18 EPD (4.038966 kg/kg) scaled to 9.6 kg 215/60R16 tyre",
                ref_flow="maintenance-tyres",
                ref_amount=1.0,
                ref_unit="item",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        38.774070543374634,
                        "kg",
                        src_map["jk-ux-royale-epd-2026"],
                        "JK UX Royale EPD pp.4,5,8 scaled to 9.6 kg",
                        None,
                        None,
                    )
                ],
            )
            reg(
                "maintenance-fluids",
                name="Scheduled maintenance lubricant replacement (BPCL Wadi Lube 1.34 kg CO2/L)",
                stage="maintenance",
                boundary="cradle_to_gate",
                gas_basis="co2",
                gwp_set=None,
                origin="india",
                est_basis="estimated",
                est_method="BPCL AR 2023-24 generic lubricant factor",
                ref_flow="maintenance-fluids",
                ref_amount=1.0,
                ref_unit="L",
                inputs=[],
                elementary=[
                    (
                        "co2_fossil_air",
                        1.34,
                        "kg",
                        src_map["bpcl-wadilube-ar-2023-24"],
                        "BPCL AR 2023-24",
                        None,
                        None,
                    )
                ],
            )
            # Per-km maintenance composite processes (root buys 1.0 km -> scaled by lifetime_km=150,000)
            # Petrol: 8 replacement tyres (2 sets x 4 tyres) + 33.8 L oils (9x3.5L engine + 1x2.3L transaxle, excl 150k EOL)
            reg(
                "nexon-petrol-maintenance",
                name="Nexon 1.2L Petrol scheduled maintenance per km (8 tyres + 33.8 L lubricants over 150k km)",
                stage="maintenance",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="india",
                est_basis="estimated",
                est_method="8 replacement tyres (05_tyre_scenarios exclude_retirement) + 9x3.5L engine + 1x2.3L transaxle oil / 150000 km",
                ref_flow="nexon-petrol-maintenance",
                ref_amount=1.0,
                ref_unit="km",
                inputs=[
                    (
                        "maintenance-tyres",
                        8.0 / 150000.0,
                        "item",
                        proc_by_code["maintenance-tyres"],
                        "cradle_to_gate",
                        False,
                        None,
                        src_map["jk-ux-royale-epd-2026"],
                        "8 tyres / 150000 km",
                    ),
                    (
                        "maintenance-fluids",
                        33.8 / 150000.0,
                        "L",
                        proc_by_code["maintenance-fluids"],
                        "cradle_to_gate",
                        False,
                        None,
                        src_map["tata-nexon-ice-manual-2026"],
                        "33.8 L scheduled oil / 150000 km",
                    ),
                    (
                        "petrol-filters-and-coolant-cutoff",
                        1.0 / 150000.0,
                        "item",
                        None,
                        None,
                        True,
                        "Scheduled filters, spark plugs, and coolant replacements excluded pending Tier-1 component EFs (avoid zero-fill masking)",
                        src_map["tata-nexon-ice-manual-2026"],
                        "Service schedule pp.320-322",
                    ),
                ],
                elementary=[],
            )
            # EV: 8 replacement tyres + 4.5 L gearbox oil (5 replacements: 7.5k,30k,60k,90k,120k @ 0.9 L excl 150k EOL)
            reg(
                "nexon-ev-maintenance",
                name="Nexon.ev 45 kWh scheduled maintenance per km (8 tyres + 4.5 L gearbox oil over 150k km)",
                stage="maintenance",
                boundary="cradle_to_gate",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="india",
                est_basis="estimated",
                est_method="8 replacement tyres + 5x0.9L gearbox oil replacements excl 150k EOL / 150000 km",
                ref_flow="nexon-ev-maintenance",
                ref_amount=1.0,
                ref_unit="km",
                inputs=[
                    (
                        "maintenance-tyres",
                        8.0 / 150000.0,
                        "item",
                        proc_by_code["maintenance-tyres"],
                        "cradle_to_gate",
                        False,
                        None,
                        src_map["jk-ux-royale-epd-2026"],
                        "8 tyres / 150000 km",
                    ),
                    (
                        "maintenance-fluids",
                        4.5 / 150000.0,
                        "L",
                        proc_by_code["maintenance-fluids"],
                        "cradle_to_gate",
                        False,
                        None,
                        src_map["tata-nexon-ev-manual-2026"],
                        "4.5 L scheduled gearbox oil / 150000 km",
                    ),
                    (
                        "ev-coolant-and-filters-cutoff",
                        1.0 / 150000.0,
                        "item",
                        None,
                        None,
                        True,
                        "Scheduled battery/traction coolant, brake fluid, and cabin filter replacements cut off pending fluid EFs",
                        src_map["tata-nexon-ev-manual-2026"],
                        "Service schedule pp.314-318",
                    ),
                ],
                elementary=[],
            )

            # End-of-life vehicle treatment (gross processing) & separate avoided-product metal recycling credit
            # Steel credit: -1.2 kg CO2e/kg * 85% * 90% recovery = -0.918 kg/kg steel;
            # Aluminium credit: -8.0 * 85% * 90% = -6.12 kg/kg Al;
            # Copper credit: -2.5 * 85% * 90% = -1.9125 kg/kg Cu.
            ice_credit = -(
                690.00441 * 0.918 + (58.47495 + 70.16994) * 6.12 + 35.08497 * 1.9125
            )
            bev_credit = -(
                792.6893018865 * 0.918
                + (38.35593396225 + 76.7118679245) * 6.12
                + 51.141245283 * 1.9125
            )
            reg(
                "nexon-petrol-eol-treatment",
                name="Nexon Petrol ELV dismantling, shredding & sorting processing (EPA EOL factors)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="IPCC-AR4-GWP100",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Material-weighted EPA GHG Hub EOL recycling/landfilling burdens",
                ref_flow="nexon-petrol-eol-treatment",
                ref_amount=1.0,
                ref_unit="item",
                inputs=[
                    (
                        "epa-eol-structural-steel-recycled-2025",
                        690.00441 + 23.38998,
                        "kg",
                        proc_by_code["epa-eol-structural-steel-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 steel/iron recycling",
                    ),
                    (
                        "epa-eol-aluminum-ingot-recycled-2025",
                        58.47495 + 70.16994,
                        "kg",
                        proc_by_code["epa-eol-aluminum-ingot-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 Al recycling",
                    ),
                    (
                        "epa-eol-copper-wire-recycled-2025",
                        35.08497,
                        "kg",
                        proc_by_code["epa-eol-copper-wire-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 Cu recycling",
                    ),
                    (
                        "epa-eol-glass-landfilled-2025",
                        23.38998,
                        "kg",
                        proc_by_code["epa-eol-glass-landfilled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 glass landfill",
                    ),
                    (
                        "epa-eol-mixed-plastics-landfilled-2025",
                        187.11984,
                        "kg",
                        proc_by_code["epa-eol-mixed-plastics-landfilled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 plastics landfill",
                    ),
                    (
                        "epa-eol-tires-recycled-2025",
                        70.16994,
                        "kg",
                        proc_by_code["epa-eol-tires-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 tyre/rubber recovery",
                    ),
                ],
                elementary=[],
            )
            reg(
                "nexon-ev-eol-treatment",
                name="Nexon.ev 45 kWh ELV dismantling, shredding & sorting processing (EPA EOL + cut-off LFP pack)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="IPCC-AR4-GWP100",
                origin="foreign_or_generic",
                est_basis="estimated",
                est_method="Glider material-weighted EPA EOL burdens; LFP battery hydrometallurgical EOL cut off",
                ref_flow="nexon-ev-eol-treatment",
                ref_amount=1.0,
                ref_unit="item",
                inputs=[
                    (
                        "epa-eol-structural-steel-recycled-2025",
                        792.6893018865,
                        "kg",
                        proc_by_code["epa-eol-structural-steel-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 steel recycling",
                    ),
                    (
                        "epa-eol-aluminum-ingot-recycled-2025",
                        38.35593396225 + 76.7118679245,
                        "kg",
                        proc_by_code["epa-eol-aluminum-ingot-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 Al recycling",
                    ),
                    (
                        "epa-eol-copper-wire-recycled-2025",
                        51.141245283,
                        "kg",
                        proc_by_code["epa-eol-copper-wire-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 Cu recycling",
                    ),
                    (
                        "epa-eol-glass-landfilled-2025",
                        38.35593396225,
                        "kg",
                        proc_by_code["epa-eol-glass-landfilled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 glass landfill",
                    ),
                    (
                        "epa-eol-mixed-plastics-landfilled-2025",
                        191.77966981125,
                        "kg",
                        proc_by_code["epa-eol-mixed-plastics-landfilled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 plastics landfill",
                    ),
                    (
                        "epa-eol-tires-recycled-2025",
                        76.7118679245,
                        "kg",
                        proc_by_code["epa-eol-tires-recycled-2025"],
                        "end_of_life",
                        False,
                        None,
                        src_map["epa-ghg-hub-2025"],
                        "EPA GHG Hub 2025 tyre/rubber recovery",
                    ),
                    (
                        "lfp-pack-eol-cutoff",
                        283.018867925,
                        "kg",
                        None,
                        None,
                        True,
                        "LFP traction battery hydrometallurgical/pyrometallurgical EOL burden cut off per BWM Rules 2022 data gap",
                        src_map["moefcc-bwm-rules-2022"],
                        "BWM Rules 2022 Schedule II",
                    ),
                ],
                elementary=[],
            )
            reg(
                "nexon-petrol-eol-recycling-credit",
                name="Avoided primary steel, aluminium & copper scrap credit (Nexon Petrol ELV)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="india",
                est_basis="estimated",
                est_method="76.5% net scrap yield (85% collection x 90% recovery) substituting primary metal",
                ref_flow="nexon-petrol-eol-recycling-credit",
                ref_amount=1.0,
                ref_unit="item",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        ice_credit,
                        "kg",
                        src_map["sharma-pandey-2020-elv-india"],
                        "Sharma & Pandey 2020 + MOEFCC ELV Rules 2025 metal substitution scenario credit",
                        "avoided_product",
                        "Scenario avoided-product credit (steel -0.918, Al -6.12, Cu -1.9125 kg CO2e/kg recovered); reported separate from gross total.",
                    )
                ],
            )
            reg(
                "nexon-ev-eol-recycling-credit",
                name="Avoided primary steel, aluminium & copper scrap credit (Nexon.ev glider ELV)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="study-reported-GWP100-method-unconfirmed",
                origin="india",
                est_basis="estimated",
                est_method="76.5% net scrap yield on glider structural metals (LFP pack excluded)",
                ref_flow="nexon-ev-eol-recycling-credit",
                ref_amount=1.0,
                ref_unit="item",
                inputs=[],
                elementary=[
                    (
                        "ghg_co2e_air",
                        bev_credit,
                        "kg",
                        src_map["sharma-pandey-2020-elv-india"],
                        "Sharma & Pandey 2020 + MOEFCC ELV Rules 2025 glider metal substitution scenario credit",
                        "avoided_product",
                        "Scenario avoided-product credit on EV glider steel/Al/Cu (LFP battery excluded); reported separate from gross total.",
                    )
                ],
            )

            # Vehicle composition rows (BEV:central:aux-v2 and ICE_PETROL:central:aux-v2)
            # Note: materials_composition matches exact total kerb weight (<= 3% trigger pass).
            ice_comp = [
                (
                    "steel",
                    690.00441000059,
                    "steel-crca-tata",
                    src_map["epd-tata-steel-crca"],
                    "ICE_PETROL:central:aux-v2; Tata Steel CRCA EPD",
                ),
                (
                    "cast_iron",
                    23.38998000002,
                    "gncap-2025-cast-iron-screening",
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "ICE_PETROL:central:aux-v2; Green NCAP Table 6",
                ),
                (
                    "wrought_aluminium",
                    58.47495000005,
                    "aluminium-primary-india",
                    src_map["niti-aluminium-roadmap"],
                    "ICE_PETROL:central:aux-v2; NITI primary Al",
                ),
                (
                    "cast_aluminium",
                    70.16994000006,
                    "aluminium-secondary-india",
                    src_map["niti-aluminium-roadmap"],
                    "ICE_PETROL:central:aux-v2; NITI secondary Al",
                ),
                (
                    "copper",
                    35.08497000003,
                    "copper-cathode-global",
                    src_map["ica-copper-2023"],
                    "ICE_PETROL:central:aux-v2; ICA global cathode",
                ),
                (
                    "glass",
                    23.38998000002,
                    "glass-parsol-4mm-sg",
                    src_map["epd-sg-parsol-4mm"],
                    "ICE_PETROL:central:aux-v2; Saint-Gobain float glass EPD",
                ),
                (
                    "average_plastic",
                    187.11984000016,
                    "gncap-2025-plastic-screening",
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "ICE_PETROL:central:aux-v2; Green NCAP Table 6",
                ),
                (
                    "rubber",
                    70.16994000006,
                    "gncap-2025-rubber-screening",
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "ICE_PETROL:central:aux-v2; Green NCAP Table 6",
                ),
                (
                    "other",
                    11.69499000001,
                    "research-other-materials-proxy",
                    src_map["research-scenario-nexon-20261208"],
                    "ICE_PETROL:central:aux-v2; 1% residual material proxy",
                ),
                (
                    "auxiliary_battery",
                    14.9,
                    "sphera-aux-battery-ila-improved-2022",
                    src_map["sphera-lead-battery-2022"],
                    "ICE_PETROL:central:aux-v2; DIN 52 SLI proxy (modeled in components stage)",
                ),
                (
                    "initial_fuel",
                    29.601,
                    "abdul-manan-india-gasoline-wtt",
                    src_map["abdul-manan-natcomm-2022"],
                    "ICE_PETROL:central:aux-v2; 90% x 44 L @ 0.7475 kg/L gasoline WTT",
                ),
                (
                    "unresolved_initial_fluids",
                    15.0,
                    "research-initial-fluids-proxy",
                    src_map["bpcl-wadilube-ar-2023-24"],
                    "ICE_PETROL:central:aux-v2; initial factory fluids mass reserve",
                ),
            ]
            bev_comp = [
                (
                    "steel",
                    792.6893018865,
                    "steel-crca-tata",
                    src_map["epd-tata-steel-crca"],
                    "BEV:central:aux-v2; Tata Steel CRCA EPD",
                ),
                (
                    "wrought_aluminium",
                    38.35593396225,
                    "aluminium-primary-india",
                    src_map["niti-aluminium-roadmap"],
                    "BEV:central:aux-v2; NITI primary Al",
                ),
                (
                    "cast_aluminium",
                    76.7118679245,
                    "aluminium-secondary-india",
                    src_map["niti-aluminium-roadmap"],
                    "BEV:central:aux-v2; NITI secondary Al",
                ),
                (
                    "copper",
                    51.141245283,
                    "copper-cathode-global",
                    src_map["ica-copper-2023"],
                    "BEV:central:aux-v2; ICA global cathode",
                ),
                (
                    "glass",
                    38.35593396225,
                    "glass-parsol-4mm-sg",
                    src_map["epd-sg-parsol-4mm"],
                    "BEV:central:aux-v2; Saint-Gobain float glass EPD",
                ),
                (
                    "average_plastic",
                    191.77966981125,
                    "gncap-2025-plastic-screening",
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "BEV:central:aux-v2; Green NCAP Table 6",
                ),
                (
                    "rubber",
                    76.7118679245,
                    "gncap-2025-rubber-screening",
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "BEV:central:aux-v2; Green NCAP Table 6",
                ),
                (
                    "other",
                    12.78531132075,
                    "research-other-materials-proxy",
                    src_map["research-scenario-nexon-20261208"],
                    "BEV:central:aux-v2; 1% residual material proxy",
                ),
                (
                    "auxiliary_battery",
                    11.45,
                    "sphera-aux-battery-ila-standard-2022",
                    src_map["sphera-lead-battery-2022"],
                    "BEV:central:aux-v2; DIN 40 Ah aux battery (modeled in components stage)",
                ),
                (
                    "unresolved_initial_fluids",
                    12.0,
                    "research-initial-fluids-proxy",
                    src_map["bpcl-wadilube-ar-2023-24"],
                    "BEV:central:aux-v2; initial factory fluids mass reserve",
                ),
                (
                    "traction_pack",
                    283.018867925,
                    "battery-pack-lfp-hao-china-2017",
                    src_map["anl-greet-lfp-2022"],
                    "BEV:central:aux-v2; 45 kWh LFP pack mass (modeled in components stage via 45 kWh rated energy, no double count)",
                ),
            ]

            for v_id, comp_rows, pt_tag in [
                (ice_vid, ice_comp, "ICE"),
                (bev_vid, bev_comp, "BEV"),
            ]:
                for comp_name, mass_kg, p_code, sid, loc in comp_rows:
                    cur.execute(
                        """
                        INSERT INTO mobius.vehicle_composition
                          (id, variant_id, material_process_id, component, mass_kg, basis, origin, method_note, source_id, locator)
                        VALUES (%s, %s, %s, %s, %s, 'estimated', 'india', %s, %s, %s)
                        """,
                        (
                            uid(f"comp:{pt_tag}:{comp_name}", _ns_label(dst_vid)),
                            v_id,
                            proc_by_code[p_code],
                            comp_name,
                            mass_kg,
                            f"Central research scenario {pt_tag} BOM ({comp_name})",
                            sid,
                            loc,
                        ),
                    )

            # Root product system processes: nexon-petrol-vehicle and nexon-ev-vehicle
            ice_inputs = [
                (
                    "steel-crca-tata",
                    690.00441000059 / 1000.0,
                    "t",
                    proc_by_code["steel-crca-tata"],
                    proc_boundary["steel-crca-tata"],
                    False,
                    None,
                    src_map["epd-tata-steel-crca"],
                    "690.00441 kg steel",
                ),
                (
                    "gncap-2025-cast-iron-screening",
                    23.38998000002,
                    "kg",
                    proc_by_code["gncap-2025-cast-iron-screening"],
                    proc_boundary["gncap-2025-cast-iron-screening"],
                    False,
                    None,
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "23.38998 kg cast iron",
                ),
                (
                    "aluminium-primary-india",
                    58.47495000005 / 1000.0,
                    "t",
                    proc_by_code["aluminium-primary-india"],
                    proc_boundary["aluminium-primary-india"],
                    False,
                    None,
                    src_map["niti-aluminium-roadmap"],
                    "58.47495 kg wrought Al",
                ),
                (
                    "aluminium-secondary-india",
                    70.16994000006 / 1000.0,
                    "t",
                    proc_by_code["aluminium-secondary-india"],
                    proc_boundary["aluminium-secondary-india"],
                    False,
                    None,
                    src_map["niti-aluminium-roadmap"],
                    "70.16994 kg cast Al",
                ),
                (
                    "copper-cathode-global",
                    35.08497000003 / 1000.0,
                    "t",
                    proc_by_code["copper-cathode-global"],
                    proc_boundary["copper-cathode-global"],
                    False,
                    None,
                    src_map["ica-copper-2023"],
                    "35.08497 kg Cu",
                ),
                (
                    "glass-parsol-4mm-sg",
                    23.38998000002,
                    "kg",
                    proc_by_code["glass-parsol-4mm-sg"],
                    proc_boundary["glass-parsol-4mm-sg"],
                    False,
                    None,
                    src_map["epd-sg-parsol-4mm"],
                    "23.38998 kg glass",
                ),
                (
                    "gncap-2025-plastic-screening",
                    187.11984000016,
                    "kg",
                    proc_by_code["gncap-2025-plastic-screening"],
                    proc_boundary["gncap-2025-plastic-screening"],
                    False,
                    None,
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "187.11984 kg plastic",
                ),
                (
                    "gncap-2025-rubber-screening",
                    70.16994000006,
                    "kg",
                    proc_by_code["gncap-2025-rubber-screening"],
                    proc_boundary["gncap-2025-rubber-screening"],
                    False,
                    None,
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "70.16994 kg rubber & factory tyres",
                ),
                (
                    "research-other-materials-proxy",
                    11.69499000001,
                    "kg",
                    proc_by_code["research-other-materials-proxy"],
                    proc_boundary["research-other-materials-proxy"],
                    False,
                    None,
                    src_map["research-scenario-nexon-20261208"],
                    "11.69499 kg residual",
                ),
                (
                    "abdul-manan-india-gasoline-wtt",
                    29.601 * 44.3 / 1e6,
                    "TJ",
                    proc_by_code["abdul-manan-india-gasoline-wtt"],
                    proc_boundary["abdul-manan-india-gasoline-wtt"],
                    False,
                    None,
                    src_map["abdul-manan-natcomm-2022"],
                    "29.601 kg initial tank fuel @ 44.3 MJ/kg",
                ),
                (
                    "research-initial-fluids-proxy",
                    15.0,
                    "kg",
                    proc_by_code["research-initial-fluids-proxy"],
                    proc_boundary["research-initial-fluids-proxy"],
                    False,
                    None,
                    src_map["bpcl-wadilube-ar-2023-24"],
                    "15.0 kg factory fluids",
                ),
                (
                    "sphera-aux-battery-ila-improved-2022",
                    14.9,
                    "kg",
                    proc_by_code["sphera-aux-battery-ila-improved-2022"],
                    proc_boundary["sphera-aux-battery-ila-improved-2022"],
                    False,
                    None,
                    src_map["sphera-lead-battery-2022"],
                    "14.9 kg 12V starter battery (components stage)",
                ),
                (
                    "nexon-assembly-tata-pv-fy26",
                    1.0,
                    "item",
                    proc_by_code["nexon-assembly-tata-pv-fy26"],
                    proc_boundary["nexon-assembly-tata-pv-fy26"],
                    False,
                    None,
                    src_map["tata-pv-annual-report-fy26"],
                    "1 vehicle assembly",
                ),
                (
                    "logistics-road-freight-factor",
                    1.229 * 1000.0,
                    "t*km",
                    proc_by_code["logistics-road-freight-factor"],
                    proc_boundary["logistics-road-freight-factor"],
                    False,
                    None,
                    src_map["sfc-india-freight-2025"],
                    "1.229 t x 1000 km road HCV",
                ),
                (
                    "nexon-petrol-maintenance",
                    1.0,
                    "km",
                    proc_by_code["nexon-petrol-maintenance"],
                    proc_boundary["nexon-petrol-maintenance"],
                    False,
                    None,
                    src_map["tata-nexon-ice-manual-2026"],
                    "Per-km maintenance (scaled by lifetime_km)",
                ),
                (
                    "nexon-petrol-eol-treatment",
                    1.0,
                    "item",
                    proc_by_code["nexon-petrol-eol-treatment"],
                    proc_boundary["nexon-petrol-eol-treatment"],
                    False,
                    None,
                    src_map["epa-ghg-hub-2025"],
                    "ELV gross treatment",
                ),
                (
                    "nexon-petrol-eol-recycling-credit",
                    1.0,
                    "item",
                    proc_by_code["nexon-petrol-eol-recycling-credit"],
                    proc_boundary["nexon-petrol-eol-recycling-credit"],
                    False,
                    None,
                    src_map["sharma-pandey-2020-elv-india"],
                    "ELV separate avoided-product metal credit",
                ),
            ]
            bev_inputs = [
                (
                    "steel-crca-tata",
                    792.6893018865 / 1000.0,
                    "t",
                    proc_by_code["steel-crca-tata"],
                    proc_boundary["steel-crca-tata"],
                    False,
                    None,
                    src_map["epd-tata-steel-crca"],
                    "792.6893 kg steel",
                ),
                (
                    "aluminium-primary-india",
                    38.35593396225 / 1000.0,
                    "t",
                    proc_by_code["aluminium-primary-india"],
                    proc_boundary["aluminium-primary-india"],
                    False,
                    None,
                    src_map["niti-aluminium-roadmap"],
                    "38.3559 kg wrought Al",
                ),
                (
                    "aluminium-secondary-india",
                    76.7118679245 / 1000.0,
                    "t",
                    proc_by_code["aluminium-secondary-india"],
                    proc_boundary["aluminium-secondary-india"],
                    False,
                    None,
                    src_map["niti-aluminium-roadmap"],
                    "76.7119 kg cast Al",
                ),
                (
                    "copper-cathode-global",
                    51.141245283 / 1000.0,
                    "t",
                    proc_by_code["copper-cathode-global"],
                    proc_boundary["copper-cathode-global"],
                    False,
                    None,
                    src_map["ica-copper-2023"],
                    "51.1412 kg Cu",
                ),
                (
                    "glass-parsol-4mm-sg",
                    38.35593396225,
                    "kg",
                    proc_by_code["glass-parsol-4mm-sg"],
                    proc_boundary["glass-parsol-4mm-sg"],
                    False,
                    None,
                    src_map["epd-sg-parsol-4mm"],
                    "38.3559 kg glass",
                ),
                (
                    "gncap-2025-plastic-screening",
                    191.77966981125,
                    "kg",
                    proc_by_code["gncap-2025-plastic-screening"],
                    proc_boundary["gncap-2025-plastic-screening"],
                    False,
                    None,
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "191.7797 kg plastic",
                ),
                (
                    "gncap-2025-rubber-screening",
                    76.7118679245,
                    "kg",
                    proc_by_code["gncap-2025-rubber-screening"],
                    proc_boundary["gncap-2025-rubber-screening"],
                    False,
                    None,
                    src_map["gncap-lca-methodology-4ed-2025"],
                    "76.7119 kg rubber & factory tyres",
                ),
                (
                    "research-other-materials-proxy",
                    12.78531132075,
                    "kg",
                    proc_by_code["research-other-materials-proxy"],
                    proc_boundary["research-other-materials-proxy"],
                    False,
                    None,
                    src_map["research-scenario-nexon-20261208"],
                    "12.7853 kg residual",
                ),
                (
                    "research-initial-fluids-proxy",
                    12.0,
                    "kg",
                    proc_by_code["research-initial-fluids-proxy"],
                    proc_boundary["research-initial-fluids-proxy"],
                    False,
                    None,
                    src_map["bpcl-wadilube-ar-2023-24"],
                    "12.0 kg factory fluids",
                ),
                (
                    "sphera-aux-battery-ila-standard-2022",
                    11.45,
                    "kg",
                    proc_by_code["sphera-aux-battery-ila-standard-2022"],
                    proc_boundary["sphera-aux-battery-ila-standard-2022"],
                    False,
                    None,
                    src_map["sphera-lead-battery-2022"],
                    "11.45 kg 12V aux battery (components stage)",
                ),
                (
                    "battery-pack-lfp-hao-china-2017",
                    45.0,
                    "kWh",
                    proc_by_code["battery-pack-lfp-hao-china-2017"],
                    proc_boundary["battery-pack-lfp-hao-china-2017"],
                    False,
                    None,
                    src_map["hao-lfp-pack-china-2017"],
                    "45.0 kWh LFP traction pack (no double count in materials)",
                ),
                (
                    "nexon-assembly-tata-pv-fy26",
                    1.0,
                    "item",
                    proc_by_code["nexon-assembly-tata-pv-fy26"],
                    proc_boundary["nexon-assembly-tata-pv-fy26"],
                    False,
                    None,
                    src_map["tata-pv-annual-report-fy26"],
                    "1 vehicle assembly",
                ),
                (
                    "logistics-road-freight-factor",
                    1.585 * 1000.0,
                    "t*km",
                    proc_by_code["logistics-road-freight-factor"],
                    proc_boundary["logistics-road-freight-factor"],
                    False,
                    None,
                    src_map["sfc-india-freight-2025"],
                    "1.585 t x 1000 km road HCV",
                ),
                (
                    "nexon-ev-maintenance",
                    1.0,
                    "km",
                    proc_by_code["nexon-ev-maintenance"],
                    proc_boundary["nexon-ev-maintenance"],
                    False,
                    None,
                    src_map["tata-nexon-ev-manual-2026"],
                    "Per-km maintenance (scaled by lifetime_km)",
                ),
                (
                    "nexon-ev-eol-treatment",
                    1.0,
                    "item",
                    proc_by_code["nexon-ev-eol-treatment"],
                    proc_boundary["nexon-ev-eol-treatment"],
                    False,
                    None,
                    src_map["epa-ghg-hub-2025"],
                    "ELV gross treatment",
                ),
                (
                    "nexon-ev-eol-recycling-credit",
                    1.0,
                    "item",
                    proc_by_code["nexon-ev-eol-recycling-credit"],
                    proc_boundary["nexon-ev-eol-recycling-credit"],
                    False,
                    None,
                    src_map["sharma-pandey-2020-elv-india"],
                    "ELV separate avoided-product metal credit",
                ),
            ]

            reg(
                "nexon-petrol-vehicle",
                name="Tata Nexon 1.2L Revotron 6MT (Research Scenario Product System)",
                stage=None,
                boundary="cradle_to_grave",
                gas_basis="co2e",
                gwp_set=CHARACTERISATION_LABEL,
                origin="india",
                est_basis="estimated",
                est_method="Research scenario 6-stage + per-km maintenance product system",
                ref_flow="nexon-petrol-vehicle",
                ref_amount=1.0,
                ref_unit="item",
                inputs=ice_inputs,
                elementary=[],
            )
            reg(
                "nexon-ev-vehicle",
                name="Tata Nexon.ev 45 kWh LFP (Research Scenario Product System)",
                stage=None,
                boundary="cradle_to_grave",
                gas_basis="co2e",
                gwp_set=CHARACTERISATION_LABEL,
                origin="india",
                est_basis="estimated",
                est_method="Research scenario 6-stage + per-km maintenance product system",
                ref_flow="nexon-ev-vehicle",
                ref_amount=1.0,
                ref_unit="item",
                inputs=bev_inputs,
                elementary=[],
            )

            # Atomic single-transaction product-system pinning & DB integrity check
            hashes = {}
            for root_code, v_id in [
                ("nexon-petrol-vehicle", ice_vid),
                ("nexon-ev-vehicle", bev_vid),
            ]:
                ps = load_product_system(sdb, dst_vid, root_code)
                h = model_content_hash(ps)
                hashes[root_code] = h
                cur.execute(
                    """
                    INSERT INTO mobius.vehicle_product_system
                      (variant_id, engine, engine_version, model_ref, boundary, characterisation, synthetic, model_content_sha256)
                    VALUES (%s, 'numpy-fallback', %s, %s, 'cradle_to_grave', %s, false, %s)
                    ON CONFLICT (variant_id) DO UPDATE
                    SET engine = EXCLUDED.engine, engine_version = EXCLUDED.engine_version,
                        model_ref = EXCLUDED.model_ref, boundary = EXCLUDED.boundary,
                        characterisation = EXCLUDED.characterisation, synthetic = EXCLUDED.synthetic,
                        model_content_sha256 = EXCLUDED.model_content_sha256
                    """,
                    (v_id, solver_ver, root_code, CHARACTERISATION_LABEL, h),
                )

            cur.execute("SELECT * FROM mobius.boundary_violations(%s)", (dst_vid,))
            b_viol = cur.fetchall()
            cur.execute(
                "SELECT * FROM mobius.internal_calculation_blockers(%s)", (dst_vid,)
            )
            i_block = cur.fetchall()
            if b_viol:
                raise RuntimeError(f"Boundary violations in {resolved_label}: {b_viol}")
            if i_block:
                raise RuntimeError(f"Internal calculation blockers in {resolved_label}: {i_block}")

            if apply:
                sdb.commit()
            else:
                sdb.rollback()

            out = {
                "action": "built" if apply else "dry_run",
                "dataset_version": resolved_label,
                "version_id": str(dst_vid),
                "hashes": hashes,
                "boundary_violations": len(b_viol),
                "internal_blockers": len(i_block),
                "applied": apply,
            }
            print(json.dumps(out, indent=2))
            return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-db", action="store_true")
    parser.add_argument("--target-label", default=DST_LABEL)
    parser.add_argument("--force-new-version", action="store_true")
    parser.add_argument("--private-dir", type=Path, default=None)
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if args.apply and not args.confirm_db:
        raise SystemExit("Refusing to write without --confirm-db.")
    populate_nexon_research_scenario(
        args.database_url,
        args.apply,
        target_label=args.target_label,
        force_new_version=args.force_new_version,
        private_dir=args.private_dir,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
