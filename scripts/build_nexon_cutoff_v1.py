#!/usr/bin/env python3
"""Build successor draft dataset `nexon-research-scenario-20261210-cutoff-v1`.

Clones `nexon-research-scenario-20261210-closure-v3` non-destructively into a new
successor draft dataset implementing:
1. Agreed default cut-off EOL allocation (removing avoided-product scrap credits
   -1058.39 kg ICE / -1060.23 kg BEV while preserving EPA 2025 AR4 & Verma 2026
   treatment burdens and marking the 5+ statutory rules strictly as regulatory targets).
2. Explicit unresolved residual vehicle material mass cutoff (`11.69499 kg` ICE /
   `12.78531132075 kg` BEV), removing the unsupported `research-other-materials-proxy`
   (3.0 kg CO2e/kg) and flagging provisional integer BOM shares without fabricated sources.
3. Conservative primary cast-aluminium default (`cast_al_recycled_share = 0.0`, bounds
   `[0.0, 1.0]`) keeping both `aluminium-primary-india` and `aluminium-secondary-india`
   wired for transparent 0% vs 100% sensitivity runs.
4. Latest Track 1 scientific provenance and GWP corrections (`T1-CM-001..006`,
   `T1-LOC-001..006`, `jing-2020-natclimchange` & `masnadi-2018-science-osti` support,
   SFC India v1.0 GLEC uplift verification note, keeping 3 OEM `SOURCE_REQUIRED` blockers).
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

from app.production_model import load_product_system, model_content_hash  # type: ignore[import-untyped]

SRC_LABEL = "nexon-research-scenario-20261210-closure-v3"
DST_LABEL = "nexon-research-scenario-20261210-cutoff-v1"

SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})
RESTRICTED_METHOD_LICENCE_CODE = "RESTRICTED-DOCUMENT-METHOD-STATEMENT-ONLY"

JING_SHA256 = "fd72adb3efefa52eba11d9c4742a7f8d370473dbed4ec4e5d4b8c883398baac8"
MASNADI_SHA256 = "64737eb8a3a986c4c2f153d63f0f8be962ef7ae4d3db519f6bfd3e256556d400"
NEXON_BROCHURE_SHA256 = (
    "d590ff0c550a3de3ae7f77683a474cc7400fb319c16bf0e10a5e0e6cd70f738f"
)
NITI_AL_SHA256 = "2f63108be41a31e02ca9155bd929fd21125590cbcefb79590739e7496985d6c6"

# Wrought and cast aluminium masses (in tonnes) from MOBIUS Track 13 / closure-v3 BOMs
CAST_AL_MASSES_T: dict[str, tuple[float, float]] = {
    "nexon-petrol-vehicle": (0.05847495000005, 0.07016994000006),
    "nexon-ev-vehicle": (0.03835593396225, 0.0767118679245),
}

UNRESOLVED_CUTOFF_MASSES_KG: dict[str, tuple[float, str]] = {
    "nexon-petrol-vehicle": (
        11.69499000001,
        (
            "1% residual unmodeled vehicle material mass (11.69499 kg; part of 41.59499 kg total "
            "unsourced ICE mass including 15 kg initial_fluids & 14.9 kg aux battery in "
            "03_revised_mass_scenarios_PRIVATE.csv). Unsupported 3.0 kg CO2e/kg proxy removed."
        ),
    ),
    "nexon-ev-vehicle": (
        12.78531132075,
        (
            "1% residual unmodeled vehicle material mass (12.78531 kg; part of 36.2353 kg unsourced "
            "BEV mass excl. uncertain traction pack in 03_revised_mass_scenarios_PRIVATE.csv). "
            "Unsupported 3.0 kg CO2e/kg proxy removed."
        ),
    ),
}

STATUTORY_EOL_NOTE = (
    "STATUTORY REGULATORY TARGET ONLY (not observed Indian EOL physical recycling rate). "
    "S.O. 4669(E) (25 Oct 2023) omitted BWM Rule 10(4); obsolete targets excluded from calculation."
)


def _uid(namespace: str, key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"mobius://cutoff-v1/{namespace}/{key}")


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return True
    normalized = host.strip().lower()
    return normalized in {"localhost", "127.0.0.1", "::1"} or normalized.startswith("/")


def _verify_target_db(
    db: Connection,
    *,
    allow_protected_canonical: bool,
    confirm_target: str | None,
) -> str:
    actual_db = str(db.execute(text("SELECT current_database()")).scalar_one())
    if actual_db in SYSTEM_DATABASES:
        raise RuntimeError(f"Refusing system database {actual_db!r}")
    if confirm_target and actual_db != confirm_target:
        raise RuntimeError(
            f"Target DB mismatch: current_database()={actual_db!r}, confirm_target={confirm_target!r}"
        )
    if actual_db == "mobius" and not allow_protected_canonical:
        raise RuntimeError(
            "Canonical `mobius` database modification requires --authorize-canonical-target"
        )
    return actual_db


def _ensure_supporting_wtt_sources(db: Connection) -> tuple[uuid.UUID, uuid.UUID]:
    """Ensure Jing 2020 & Masnadi 2018 method-statement sources exist with restricted licences."""
    lic_row = (
        db.execute(
            text("SELECT id FROM mobius.licence WHERE code = :c"),
            {"c": RESTRICTED_METHOD_LICENCE_CODE},
        )
        .mappings()
        .first()
    )
    if lic_row is not None:
        lic_id = lic_row["id"]
    else:
        lic_id = _uid("licence", RESTRICTED_METHOD_LICENCE_CODE)
        db.execute(
            text("""
                INSERT INTO mobius.licence (
                    id, code, original_licence, may_store_values, may_transform_values,
                    may_redistribute_values, may_redistribute_documents, attribution,
                    reviewed_on, notes
                ) VALUES (
                    :id, :code,
                    'Publisher / Accepted-Manuscript Restrictions (GWP Method Statement Only)',
                    true, true, false, false,
                    'Cite Jing et al. (2020) Nature Climate Change & Masnadi et al. (2018) Science; PDF private.',
                    current_date,
                    'Per T1-CM-004: numeric values not reproduced; GWP method statement only; docs private.'
                )
            """),
            {"id": lic_id, "code": RESTRICTED_METHOD_LICENCE_CODE},
        )

    sources = (
        (
            "jing-2020-natclimchange",
            "Carbon intensity of global crude oil refining and mitigation potential",
            "Nature Climate Change 10, 526-532",
            "2020",
            "https://doi.org/10.1038/s41558-020-0775-3",
            "peer_reviewed",
            JING_SHA256,
            "private-research://track1-final/jing-2020-natclimchange.pdf",
        ),
        (
            "masnadi-2018-science-osti",
            "Global carbon intensity of crude oil production (OSTI accepted manuscript 1485127)",
            "Science 361, 851-853",
            "2018",
            "https://doi.org/10.1126/science.aar6859",
            "peer_reviewed",
            MASNADI_SHA256,
            "private-research://track1-final/masnadi-2018-science-osti.pdf",
        ),
    )
    ids: list[uuid.UUID] = []
    for ckey, title, pub, ed, url, stype, sha, spath in sources:
        srow = (
            db.execute(
                text("SELECT id FROM mobius.source WHERE citation_key = :k"),
                {"k": ckey},
            )
            .mappings()
            .first()
        )
        if srow is not None:
            sid = srow["id"]
        else:
            sid = _uid("source", ckey)
            db.execute(
                text("""
                    INSERT INTO mobius.source (
                        id, citation_key, title, publisher, edition, url, source_type, licence_id
                    ) VALUES (
                        :id, :k, :title, :pub, :ed, :url, :stype, :lid
                    )
                """),
                {
                    "id": sid,
                    "k": ckey,
                    "title": title,
                    "pub": pub,
                    "ed": ed,
                    "url": url,
                    "stype": stype,
                    "lid": lic_id,
                },
            )
        doc_row = (
            db.execute(
                text("SELECT id FROM mobius.source_document WHERE sha256 = :sha"),
                {"sha": sha},
            )
            .mappings()
            .first()
        )
        if doc_row is None:
            did = _uid("source_document", sha)
            db.execute(
                text("""
                    INSERT INTO mobius.source_document (
                        id, source_id, sha256, storage_path, media_type, preserved_on
                    ) VALUES (
                        :id, :sid, :sha, :path, 'application/pdf', current_date
                    )
                """),
                {"id": did, "sid": sid, "sha": sha, "path": spath},
            )
            did_use = did
        else:
            did_use = doc_row["id"]
        db.execute(
            text("""
                INSERT INTO mobius.source_document_link (
                    source_id, source_document_id, association_kind, note
                ) VALUES (
                    :sid, :did, 'primary_owned', 'T1-CM-004 GWP method-statement verification'
                )
                ON CONFLICT (source_id, source_document_id) DO NOTHING
            """),
            {"sid": sid, "did": did_use},
        )
        ids.append(sid)
    return ids[0], ids[1]


def _verify_existing_cutoff_v1(db: Connection, dst_vid: uuid.UUID) -> dict[str, Any]:
    ps_rows = (
        db.execute(
            text("""
                SELECT vps.model_ref, vps.model_content_sha256
                FROM mobius.vehicle_product_system vps
                JOIN mobius.vehicle_variant vv ON vv.id = vps.variant_id
                WHERE vv.dataset_version_id = :v
                ORDER BY vps.model_ref
            """),
            {"v": dst_vid},
        )
        .mappings()
        .all()
    )
    if len(ps_rows) != 2:
        raise RuntimeError(
            f"Existing {DST_LABEL} expected 2 product systems, found {len(ps_rows)}"
        )
    verified_ps: list[dict[str, str]] = []
    for row in ps_rows:
        ps_dict = load_product_system(db, dst_vid, row["model_ref"])
        computed = model_content_hash(ps_dict)
        if computed != row["model_content_sha256"]:
            raise RuntimeError(
                f"Existing {DST_LABEL} product system {row['model_ref']} hash drift: "
                f"pinned={row['model_content_sha256']}, computed={computed}"
            )
        root_proc = next(
            p for p in ps_dict["processes"] if p["code"] == ps_dict["root"]
        )
        prov_codes = {item.get("provider") for item in root_proc.get("inputs", ())}
        if (
            "nexon-petrol-eol-recycling-credit" in prov_codes
            or "nexon-ev-eol-recycling-credit" in prov_codes
        ):
            raise RuntimeError(
                f"Existing {DST_LABEL} unexpectedly retains avoided EOL credit"
            )
        if "research-other-materials-proxy" in prov_codes:
            raise RuntimeError(
                f"Existing {DST_LABEL} unexpectedly retains 3.0 kg/kg residual proxy"
            )
        verified_ps.append(
            {"model_ref": row["model_ref"], "model_content_sha256": computed}
        )

    sec_gwp = db.execute(
        text(
            "SELECT gwp_set FROM mobius.process WHERE dataset_version_id = :v "
            "AND code = 'aluminium-secondary-india'"
        ),
        {"v": dst_vid},
    ).scalar_one()
    if sec_gwp != "as reported by NITI (tCO2e)":
        raise RuntimeError(f"Unexpected NITI secondary Al gwp_set: {sec_gwp!r}")

    cast_base = db.execute(
        text(
            "SELECT base_value FROM mobius.parameter WHERE dataset_version_id = :v "
            "AND code = 'cast_al_recycled_share'"
        ),
        {"v": dst_vid},
    ).scalar_one()
    if float(cast_base) != 0.0:
        raise RuntimeError(
            f"Unexpected cast_al_recycled_share base_value: {cast_base!r}"
        )

    return {
        "status": "already_exists_verified",
        "dataset_version": DST_LABEL,
        "dataset_version_id": str(dst_vid),
        "product_systems": verified_ps,
    }


def apply_cutoff_v1_on_conn(
    db: Connection,
    *,
    allow_protected_canonical: bool = False,
    confirm_target: str | None = None,
    verify_calc: bool = False,
) -> dict[str, Any]:
    """Clone `closure-v3` into `cutoff-v1` with Track 1 & cut-off EOL fixes."""
    actual_db = _verify_target_db(
        db,
        allow_protected_canonical=allow_protected_canonical,
        confirm_target=confirm_target,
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
        res = _verify_existing_cutoff_v1(db, existing["id"])
        res["database"] = actual_db
        return res

    src_row = (
        db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
            {"l": SRC_LABEL},
        )
        .mappings()
        .first()
    )
    if src_row is None:
        raise RuntimeError(f"Source dataset {SRC_LABEL!r} not found in {actual_db!r}")
    src_vid = src_row["id"]

    jing_sid, masnadi_sid = _ensure_supporting_wtt_sources(db)
    jing_doc = db.execute(
        text("SELECT id FROM mobius.source_document WHERE sha256 = :s LIMIT 1"),
        {"s": JING_SHA256},
    ).scalar_one_or_none()
    masnadi_doc = db.execute(
        text("SELECT id FROM mobius.source_document WHERE sha256 = :s LIMIT 1"),
        {"s": MASNADI_SHA256},
    ).scalar_one_or_none()

    # Lookup helpful existing source IDs
    src_rows = (
        db.execute(
            text("""
                SELECT id, citation_key FROM mobius.source WHERE citation_key IN (
                    'abdul-manan-natcomm-2022',
                    'ceew-tco-india-2025-nc',
                    'niti-aluminium-roadmap',
                    'tata-nexon-ice-brochure-2026',
                    'research-scenario-nexon-20261208'
                )
            """)
        )
        .mappings()
        .all()
    )
    src_by_key = {r["citation_key"]: r["id"] for r in src_rows}
    brochure_doc = db.execute(
        text("SELECT id FROM mobius.source_document WHERE sha256 = :s LIMIT 1"),
        {"s": NEXON_BROCHURE_SHA256},
    ).scalar_one_or_none()
    niti_doc = db.execute(
        text("SELECT id FROM mobius.source_document WHERE sha256 = :s LIMIT 1"),
        {"s": NITI_AL_SHA256},
    ).scalar_one_or_none()

    dst_vid = _uid("dataset_version", DST_LABEL)
    change_log = (
        "Successor draft built from nexon-research-scenario-20261210-closure-v3: "
        "(1) default cut-off EOL excluding avoided scrap credits (-1058.39/-1060.23 kg CO2e) while retaining "
        "EPA 2025 AR4 & Verma 2026 treatment burdens; "
        "(2) removed unsupported 3.0 kg CO2e/kg residual proxy and exposed unresolved mass (11.695 kg ICE / 12.785 kg BEV) as explicit cutoff; "
        "(3) added cast_al_recycled_share (base 0.0 primary Al, range 0.0-1.0 endpoint sensitivity); "
        "(4) integrated Track 1 WTT (Jing 2020 & Masnadi 2018 AR5 support), NITI Al (tCO2e, pp.40-41), SFC v1.0 GLEC note, & May 2026 44L tank locator."
    )
    db.execute(
        text("""
            INSERT INTO mobius.dataset_version (
                id, label, status, is_synthetic, parent_id,
                research_reference_only, change_log
            ) VALUES (
                :id, :lbl, 'draft', false, :parent, false, :clog
            )
        """),
        {"id": dst_vid, "lbl": DST_LABEL, "parent": src_vid, "clog": change_log},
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
    unit_by_symbol: dict[str, uuid.UUID] = {}
    for r in db.execute(
        text("SELECT * FROM mobius.unit WHERE dataset_version_id = :v ORDER BY symbol"),
        {"v": src_vid},
    ).mappings():
        nid = _uid("unit", str(r["id"]))
        unit_map[r["id"]] = nid
        unit_by_symbol[r["symbol"]] = nid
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

    # Clone processes with Track 1 provenance & GWP adjustments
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
        code = str(r["code"])
        proc_by_code[code] = nid

        gwp_set = r["gwp_set"]
        est_method = r["estimation_method"]
        trans_note = r["transformation_note"]

        if code == "aluminium-primary-india":
            gwp_set = "as reported by NITI (tCO2e)"
            est_method = (
                "Midpoint of 20-21 tCO2e/t (NITI PDF p.40 text; p.41/printed p.17 Figs 10-11: "
                "83 MtCO2e / 4.1 Mt FY23, incl. ~0.3 t non-CO2 GHGs/PFCs); Scope 1+2 mining-to-casting; "
                "GWP characterization set unstated (T1-CM-005)."
            )
        elif code == "aluminium-secondary-india":
            gwp_set = "as reported by NITI (tCO2e)"
            est_method = (
                "Midpoint of 0.4-0.6 tCO2e/t (NITI PDF p.40 text 'only 0.4-0.6 tCO2/t'; p.41/printed p.17 "
                "Fig 10 title tCO2e/t Al, ~0.8 MtCO2e / 1.7 Mt FY23); Scope 1+2; GWP set unstated (T1-CM-006)."
            )
        elif code in {"abdul-manan-india-gasoline-wtt", "abdul-manan-india-diesel-wtt"}:
            gwp_set = "study-reported-GWP100-method-unconfirmed"
            fuel_tag = "gasoline 17.3" if "gasoline" in code else "diesel 16.4"
            est_method = (
                f"Abdul-Manan et al. (2022) PDF p.10 ({fuel_tag} gCO2eq/MJ) derived from Masnadi 2018 "
                "(AR5/GWP100, OSTI PDF p.4) & Jing 2020 (AR5 CH4=30/N2O=265, PDF pp.4,8); "
                "study-reported, AR5 GWP100 inferred (Abdul-Manan names no set; T1-CM-001..004)."
            )
            trans_note = "AR5 GWP100 inferred from verified Masnadi 2018 + Jing 2020 method statements; excluded from strict-AR6 totals."
        elif code == "road-freight-diesel-fuel-based-2026":
            est_method = (
                f"{est_method}; Verified against SFC India v1.0–Complementing GLEC v3.01 "
                "(SHA 8d814b6b: AR6 combustion CH4=27.9/N2O=273, HCV 12-20t 0.0209/0.0692/0.0902, "
                "GLEC v3.1 European 0.8058 TTW/WTW uplift at L76; active GIZ/TERI+Abdul-Manan 0.0632932 retained)."
            )
        elif code in {"nexon-petrol-vehicle", "nexon-ev-vehicle"}:
            est_method = (
                "Cut-off EOL baseline (avoided-product scrap credits omitted); conservative 0% recycled "
                "cast-Al base (cast_al_recycled_share sensitivity 0.0-1.0); unresolved residual BOM mass "
                "tracked as explicit inventory cutoff instead of 3.0 kg/kg proxy."
            )

        db.execute(
            text("""
                INSERT INTO mobius.process (
                    id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,
                    embeds_electricity, geography, reference_year, source_type, verification,
                    origin, origin_geography, origin_year, transformation, transformation_note,
                    estimation_basis, estimation_method, publication_status, allocation,
                    reference_period, import_basis, curated_by, reviewed_by, reviewed_at
                ) VALUES (
                    :id, :v, :code, :name, :stage, :boundary, :gas_basis, :gwp_set,
                    :embeds_electricity, :geography, :reference_year, :source_type, :verification,
                    :origin, :origin_geography, :origin_year, :transformation, :transformation_note,
                    :estimation_basis, :estimation_method, :publication_status, :allocation,
                    :reference_period, :import_basis, 'track3_cutoff_v1', 'track1_track3_verified', now()
                )
            """),
            {
                "id": nid,
                "v": dst_vid,
                "code": code,
                "name": r["name"],
                "stage": r["stage"],
                "boundary": r["boundary"],
                "gas_basis": r["gas_basis"],
                "gwp_set": gwp_set,
                "embeds_electricity": r["embeds_electricity"],
                "geography": r["geography"],
                "reference_year": r["reference_year"],
                "source_type": r["source_type"],
                "verification": r["verification"],
                "origin": r["origin"],
                "origin_geography": r["origin_geography"],
                "origin_year": r["origin_year"],
                "transformation": r["transformation"],
                "transformation_note": trans_note,
                "estimation_basis": r["estimation_basis"],
                "estimation_method": est_method,
                "publication_status": r["publication_status"],
                "allocation": r["allocation"],
                "reference_period": r["reference_period"],
                "import_basis": r["import_basis"],
            },
        )

    # Clone exchanges, implementing Cut-off EOL + Cast-Al base 0% + unresolved mass removal on roots
    skip_root_providers = {
        "nexon-petrol-eol-recycling-credit",
        "nexon-ev-eol-recycling-credit",
        "research-other-materials-proxy",
    }
    ex_map: dict[Any, uuid.UUID] = {}
    ex_meta: dict[uuid.UUID, tuple[str, str]] = {}
    for r in db.execute(
        text("""
            SELECT x.*, p.code AS pcode, pr.code AS prov_code
            FROM mobius.exchange x
            JOIN mobius.process p ON p.id = x.process_id
            LEFT JOIN mobius.process pr ON pr.id = x.provider_id
            WHERE p.dataset_version_id = :v
            ORDER BY p.code, x.is_reference DESC, x.flow_code
        """),
        {"v": src_vid},
    ).mappings():
        pcode = str(r["pcode"])
        prov_code = str(r["prov_code"]) if r["prov_code"] else None
        if pcode in CAST_AL_MASSES_T and prov_code in skip_root_providers:
            continue

        amount = float(r["amount"])
        if pcode in CAST_AL_MASSES_T and not r["is_cutoff"]:
            wrought_t, cast_t = CAST_AL_MASSES_T[pcode]
            if prov_code == "aluminium-primary-india":
                amount = wrought_t + cast_t
            elif prov_code == "aluminium-secondary-india":
                amount = 0.0

        nid = _uid("exchange", str(r["id"]))
        ex_map[r["id"]] = nid
        ex_meta[nid] = (pcode, str(r["flow_code"]))
        db.execute(
            text("""
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id, provider_id, is_cutoff, cutoff_reason,
                    required_boundary_tag, credit_kind, credit_evidence
                ) VALUES (
                    :id, :pid, :dir, :fc, :isref, :isel,
                    :amt, :uid, :prov, :cut, :creason,
                    :tag, :ckind, :cevid
                )
            """),
            {
                "id": nid,
                "pid": proc_map[r["process_id"]],
                "dir": r["direction"],
                "fc": r["flow_code"],
                "isref": r["is_reference"],
                "isel": r["is_elementary"],
                "amt": amount,
                "uid": unit_map[r["unit_id"]],
                "prov": proc_map[r["provider_id"]] if r["provider_id"] else None,
                "cut": r["is_cutoff"],
                "creason": r["cutoff_reason"],
                "tag": r["required_boundary_tag"],
                "ckind": r["credit_kind"],
                "cevid": r["credit_evidence"],
            },
        )

    # Clone exchange_source rows & apply NITI/Abdul-Manan locator + supporting sources
    wtt_exchanges: list[tuple[uuid.UUID, str]] = []
    for r in db.execute(
        text("""
            SELECT es.*, p.code AS pcode, x.flow_code, x.is_elementary
            FROM mobius.exchange_source es
            JOIN mobius.exchange x ON x.id = es.exchange_id
            JOIN mobius.process p ON p.id = x.process_id
            WHERE p.dataset_version_id = :v
            ORDER BY p.code, x.flow_code, es.role, es.source_id
        """),
        {"v": src_vid},
    ).mappings():
        if r["exchange_id"] not in ex_map:
            continue
        new_ex = ex_map[r["exchange_id"]]
        pcode = str(r["pcode"])
        loc = r["locator"]
        sdoc = r["source_document_id"]
        if pcode == "aluminium-primary-india" and r["is_elementary"]:
            loc = "PDF p.40 text; PDF p.41 (printed p.17) Figures 10 & 11 (20-21 tCO2e/t Al incl. ~0.3 non-CO2 GHGs; T1-CM-005)"
            if niti_doc is not None:
                sdoc = niti_doc
        elif pcode == "aluminium-secondary-india" and r["is_elementary"]:
            loc = "PDF p.40 text ('only 0.4-0.6 tCO2/t'); PDF p.41 (printed p.17) Figure 10 (tCO2e/t Al; T1-CM-006)"
            if niti_doc is not None:
                sdoc = niti_doc
        elif (
            pcode in {"abdul-manan-india-gasoline-wtt", "abdul-manan-india-diesel-wtt"}
            and r["is_elementary"]
        ):
            loc = "PDF p.10, Methods 'Fuel productions (CIe)': gasoline 17.3 & diesel 16.4 gCO2eq/MJ from Masnadi (90) & Jing (91) (T1-LOC-004)"
            wtt_exchanges.append((new_ex, pcode))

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
                "eid": new_ex,
                "sid": r["source_id"],
                "role": r["role"],
                "wt": r["attribution_weight"],
                "loc": loc,
                "sdid": sdoc,
                "rv": r["reported_value"],
                "ru": r["reported_unit"],
                "rrej": r["rejection_reason"],
            },
        )

    for wtt_eid, wtt_code in wtt_exchanges:
        for sup_sid, sup_doc, sup_loc in (
            (
                jing_sid,
                jing_doc,
                "PDF p.4 (printed p.529) & Methods p.8 key setting 7: PRELIM default AR5 CH4=30, N2O=265 (T1-CM-001/004)",
            ),
            (
                masnadi_sid,
                masnadi_doc,
                "OSTI accepted manuscript PDF p.4 (SI 1.2.1): IPCC AR5/GWP100 factors used (T1-CM-002/004)",
            ),
        ):
            db.execute(
                text("""
                    INSERT INTO mobius.exchange_source (
                        exchange_id, source_id, role, attribution_weight, locator, source_document_id
                    ) VALUES (
                        :eid, :sid, 'supporting', 1.0, :loc, :sdid
                    )
                    ON CONFLICT (exchange_id, source_id, role) DO NOTHING
                """),
                {"eid": wtt_eid, "sid": sup_sid, "loc": sup_loc, "sdid": sup_doc},
            )

    # Add explicit unresolved residual material mass cutoff exchanges on root vehicle processes
    kg_unit = unit_by_symbol["kg"]
    team_sid = src_by_key.get("research-scenario-nexon-20261208")
    for pcode, (mass_kg, reason) in UNRESOLVED_CUTOFF_MASSES_KG.items():
        xid = _uid("exchange", f"{pcode}:unresolved-material-cutoff")
        db.execute(
            text("""
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id, provider_id, is_cutoff, cutoff_reason
                ) VALUES (
                    :id, :pid, 'input', 'unresolved-vehicle-material-mass-cutoff',
                    false, false, :amt, :uid, NULL, true, :reason
                )
            """),
            {
                "id": xid,
                "pid": proc_by_code[pcode],
                "amt": mass_kg,
                "uid": kg_unit,
                "reason": reason,
            },
        )
        if team_sid is not None:
            db.execute(
                text("""
                    INSERT INTO mobius.exchange_source (
                        exchange_id, source_id, role, attribution_weight, locator,
                        reported_value, reported_unit
                    ) VALUES (
                        :eid, :sid, 'primary', 1.0, :loc, :rv, 'kg'
                    )
                """),
                {
                    "eid": xid,
                    "sid": team_sid,
                    "loc": "NEXON_COMPOSITION_REVIEW.xlsx / 03_revised_mass_scenarios_PRIVATE.csv 1% residual excluded from CO2e",
                    "rv": mass_kg,
                },
            )

    # Clone parameters and apply Track 1 locator/provenance updates + cast_al_recycled_share
    for r in db.execute(
        text(
            "SELECT * FROM mobius.parameter WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        pcode = str(r["code"])
        loc = r["locator"]
        anote = r["assumption_note"]
        if pcode == "gasoline_wtt_g_co2e_per_mj":
            loc = "PDF p.10 Methods 'Fuel productions (CIe)': 17.3 gCO2eq/MJ (T1-CM-003, T1-LOC-004)"
            anote = (
                "AR5 GWP100 inferred via Masnadi 2018 (OSTI PDF p.4) & Jing 2020 (PDF pp.4,8); "
                "Abdul-Manan names no GWP set. 17.3 g CO2e/MJ preserved."
            )
        elif pcode == "fe_test":
            loc = "PDF p.3 (printed p.3), Table 1: Tata Nexon 1.2L MIDC 5.6 L/100km -> 17.857143 km/L (2020 cohort; T1-LOC-001)"
            anote = (
                "Base 17.857143 km/L is 2020 historical literature proxy (NOT 2026 ARAI certificate). "
                "14.0 km/L lower bound reflects separate CEEW 2025 4W ICE petrol row (ceew-tco-india-2025-nc, "
                "PDF p.21 Table 2, T1-LOC-002), retained strictly for sensitivity range."
            )
        elif pcode == "k_rw":
            loc = "PDF p.11 Methods: +20% ICEV real-world penalty -> 1/1.20 = 0.833333 (T1-LOC-003)"
            anote = (
                "Base 0.833333 verified in Abdul-Manan p.11. Sensitivity bounds 0.70-0.90 are TEAM ASSUMPTION "
                "(spanning alternative ICCT 34% penalty = 0.746269 noted on PDF p.7)."
            )
        elif pcode == "logistics-road-freight-factor":
            anote = (
                f"{anote or ''} SFC India v1.0 GLEC v3.01 checked (SHA 8d814b6b: AR6 combustion + EU GLEC v3.1 "
                "0.8058 uplift L76); GIZ/TERI+Abdul-Manan 0.0632932 retained."
            ).strip()
        elif pcode.startswith("eol-"):
            anote = STATUTORY_EOL_NOTE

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
                    :ver, 'track3_cutoff_v1', 'track1_track3_verified', now(),
                    :stype, :orig, :trans, :ebas
                )
            """),
            {
                "id": _uid("parameter", str(r["id"])),
                "v": dst_vid,
                "code": pcode,
                "desc": r["description"],
                "unit": r["unit_symbol"],
                "base": r["base_value"],
                "low": r["low_value"],
                "high": r["high_value"],
                "dist": r["distribution"],
                "sid": r["source_id"],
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

    # Insert cast_al_recycled_share sensitivity parameter (0.0 base -> 1.0 full secondary)
    db.execute(
        text("""
            INSERT INTO mobius.parameter (
                id, dataset_version_id, code, description, unit_symbol,
                base_value, low_value, high_value, distribution, source_id,
                locator, assumption_note, publication_status, reference_period,
                verification, curated_by, reviewed_by, reviewed_at,
                source_type, origin, transformation, estimation_basis
            ) VALUES (
                :id, :v, 'cast_al_recycled_share',
                'Recycled secondary share of Nexon cast aluminium mass (0=primary NITI, 1=secondary NITI endpoint)',
                'fraction', 0.0, 0.0, 1.0, 'uniform', :sid,
                'PDF p.40 text & p.41 (printed p.17) Figures 10-11: primary 20-21 vs secondary 0.4-0.6 tCO2e/t',
                'Method-limited research sensitivity (NITI characterizes primary/secondary Al with unstated GWP set); 0.0 primary default is conservative; intermediate shares exploratory only.',
                'reviewed', '2023', 'verified', 'track3_cutoff_v1', 'track1_track3_verified', now(),
                'team', 'india', 'derived', 'estimated'
            )
        """),
        {
            "id": _uid("parameter", "cast_al_recycled_share"),
            "v": dst_vid,
            "sid": src_by_key["niti-aluminium-roadmap"],
        },
    )

    # Clone vehicle_variant, vehicle_specification, vehicle_composition, vehicle_product_system
    var_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT * FROM mobius.vehicle_variant WHERE dataset_version_id = :v ORDER BY variant"
        ),
        {"v": src_vid},
    ).mappings():
        nid = _uid("variant", str(r["id"]))
        var_map[r["id"]] = nid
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

    for r in db.execute(
        text("""
            SELECT vs.* FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
            WHERE vv.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        loc = r["locator"]
        anote = r["assumption_note"]
        if str(r["code"]) == "fuel_tank_capacity_l" and brochure_doc is not None:
            loc = f"{loc}; also Tata Nexon ICE Brochure (May 2026) PDF p.40 'Fuel Tank Capacity (L) 44' (T1-LOC-006)"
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
                "code": r["code"],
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

    for r in db.execute(
        text("""
            SELECT vc.* FROM mobius.vehicle_composition vc
            JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
            WHERE vv.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        comp = str(r["component"])
        if comp == "other":
            # Exclude unsupported 1% residual proxy from material_composition (surface via root cutoff exchange)
            continue

        loc = str(r["locator"])
        sid = r["source_id"]
        mnote = str(r["method_note"] or "")
        mpid = proc_map[r["material_process_id"]]

        if comp == "cast_aluminium":
            mpid = proc_by_code["aluminium-primary-india"]
            loc = "NITI PDF pp.40-41 Figs 10-11; base=0% primary Al (cast_al_recycled_share sensitivity 0.0-1.0)"
            mnote = (
                "Provisional BOM integer share (03_revised_mass_scenarios_PRIVATE.csv, derivation vs GREET 2018 SUV "
                "undocumented). Conservative primary-Al base; " + mnote
            )
        elif comp == "initial_fuel":
            sid = src_by_key.get("tata-nexon-ice-brochure-2026", sid)
            loc = (
                "Tata Nexon Brochure (May 2026) PDF p.40 'Fuel Tank Capacity (L) 44' (T1-LOC-006); "
                "90% fill TEAM ASSUMPTION; 0.7475 kg/L petrol_density (BPCL IS 2796); 44.3 MJ/kg petrol_ncv (IPCC 2006); "
                "17.3 g/MJ gasoline WTT (Abdul-Manan 2022) (T1-LOC-005)"
            )
            mnote = (
                "Provisional fluid mass closure with traced component citations + 90% fill ASSUMPTION; "
                + mnote
            )
        elif comp in {"average_plastic", "rubber"}:
            loc = f"{loc}; Green NCAP 4th ed Table 6 is PDF p.36 (BOM fraction provisional)"
            mnote = (
                "Provisional BOM integer share (03_revised_mass_scenarios_PRIVATE.csv, derivation vs GREET 2018 SUV "
                "undocumented; EF from DESNZ 2025); " + mnote
            )
        else:
            mnote = (
                "Provisional engineering composition estimate (03_revised_mass_scenarios_PRIVATE.csv; "
                "mass share derivation undocumented, never treat as measured OEM teardown). "
                + mnote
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
                "mpid": mpid,
                "comp": comp,
                "m": r["mass_kg"],
                "ml": r["mass_low_kg"],
                "mh": r["mass_high_kg"],
                "b": r["basis"],
                "o": r["origin"],
                "mn": mnote,
                "sid": sid,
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

    out: dict[str, Any] = {
        "status": "created",
        "database": actual_db,
        "dataset_version": DST_LABEL,
        "dataset_version_id": str(dst_vid),
        "supporting_sources_registered": [
            "jing-2020-natclimchange",
            "masnadi-2018-science-osti",
        ],
        "product_systems": ps_meta,
    }

    if verify_calc:
        out["calc_verification"] = _verify_calculations_on_conn(db, dst_vid)

    return out


def _verify_calculations_on_conn(db: Connection, dst_vid: uuid.UUID) -> dict[str, Any]:
    """Run in-transaction NumPy checks at cast_al_recycled_share 0.0 / 0.5 / 1.0."""
    from app.engine_adapter import ProductionNumpyAdapter  # type: ignore[import-untyped]
    from app.execution import active_characterisation_sets, resolve_snapshot  # type: ignore[import-untyped]
    from app.production_model import load_characterisation  # type: ignore[import-untyped]
    from app.schemas import Blend, GridScenario, Scenario  # type: ignore[import-untyped]

    approved = load_characterisation(include_research=False)
    all_sets = load_characterisation(include_research=True)
    research = {k: v for k, v in all_sets.items() if k not in approved}
    adapter = ProductionNumpyAdapter(
        approved_methods=tuple(approved),
        approved_factor_sets=approved,
        research_factor_sets=research,
    )
    active_characterisation_sets(
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
        adapter=adapter,
    )

    variants = (
        db.execute(
            text("""
                SELECT vv.id, vv.powertrain_code, vps.model_ref
                FROM mobius.vehicle_variant vv
                JOIN mobius.vehicle_product_system vps ON vps.variant_id = vv.id
                WHERE vv.dataset_version_id = :v
                ORDER BY vv.powertrain_code
            """),
            {"v": dst_vid},
        )
        .mappings()
        .all()
    )
    results: dict[str, Any] = {}
    for var in variants:
        pt = str(var["powertrain_code"])
        vid = var["id"]
        per_share: dict[str, Any] = {}
        for label, share in (
            ("0pct_primary_default", 0.0),
            ("50pct_exploratory", 0.5),
            ("100pct_secondary", 1.0),
        ):
            sc = Scenario(
                dataset_version=DST_LABEL,
                lifetime_km=150000,
                years=15,
                grid_scenario=GridScenario.CONSTANT,
                blend=Blend.E0,
                full_chain=True,
                occupancy=1.0,
                battery_replacement=0,
                cell_country="IN",
                overrides={"cast_al_recycled_share": share},
            )
            _, snap = resolve_snapshot(
                db,
                vid,
                sc,
                adapter,
                allow_internal_educational_use=True,
                allow_research_characterisation=True,
            )
            res = adapter.calculate(snap)
            per_share[label] = {
                "total_kg_co2e": res.engine_result.total_kg_co2e,
                "eol_kg_co2e": res.engine_result.stages.get("end_of_life"),
                "eol_credit_kg_co2e": res.engine_result.eol_credit_kg_co2e,
                "materials_kg_co2e": res.engine_result.stages.get("materials"),
                "use_kg_co2e": res.engine_result.stages.get("use"),
            }
        results[pt] = per_share
    return results


def build_cutoff_v1(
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
            res = apply_cutoff_v1_on_conn(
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
    out = build_cutoff_v1(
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
