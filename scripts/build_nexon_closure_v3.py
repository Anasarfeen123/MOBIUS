#!/usr/bin/env python3
"""Build scientific successor dataset `nexon-research-scenario-20261210-closure-v3`,
register shared source_document_link associations, and sync verified kerb masses
on draft `2026-04-india-v0.1` inside one atomic transaction.

Safety invariants:
- Refuses canonical database `mobius` unless `--confirm-target` explicitly permits
  non-canonical targets (canonical `mobius` is ALWAYS refused by this standalone builder).
- Never modifies historical dataset versions (`nexon-baseline-*`, `20261208*`,
  `-open-v2..v4`, `-closure-v1`, `-closure-v2`).
- Requires verified local private directory containing the registered source files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
API_ROOT = REPO_ROOT / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.production_model import load_product_system, model_content_hash

SRC_LABEL = "nexon-research-scenario-20261210-closure-v2"
DST_LABEL = "nexon-research-scenario-20261210-closure-v3"
SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})
CANONICAL_PROTECTED_DATABASES = frozenset({"mobius"})

# (target_citation_key, owner_citation_key, expected_owner_sha256, note)
SHARED_DOCUMENT_LINKS: list[tuple[str, str, str, str]] = [
    (
        "global-castings-epd-2024",
        "local-ref-9c9a3571bdb94a75c4323980",
        "25b9545e4eff4791044df5ceed83aa4aefa05e1967edef91d6dc31ec99bae9c6",
        "Shared EPD-IES-0016507 GlobalCastings_7589b96c.pdf identity",
    ),
    (
        "goi-e20-ron95-2026",
        "gazette-so-860e-2026",
        "008d98a665b1a2d0c8006134283b69f44b86e5ffad12e394ebe59d99070a5e8d",
        "Shared Gazette of India S.O. 860(E) 270265.pdf identity",
    ),
    (
        "goi-elv-rules-2025",
        "moefcc-elv-rules-2025",
        "13774bfd2c3d67f6b8fe727981447da6f604c7ca7b34c9593e58f0b3c3425b0d",
        "Shared Gazette of India S.O. 98(E) 259977.pdf identity",
    ),
    (
        "tata-nexon-petrol-owners-manual-2026",
        "tata-nexon-ice-manual-2026",
        "a5165935b0ac939229f1672671fe11619b22f015e7af32aef5fb1936da2406f8",
        "Shared Tata Nexon Owner Manual 2026 PDF identity",
    ),
    (
        "local-ref-fe4ae9367867968c426cdc86",
        "jk-ux-royale-epd-2026",
        "235548b4e8ed9f45ea8e836f87c1013f78273ba8d68ce453bcae2a41b62fe635",
        "Shared JK Tyre UX Royale EPD PDF identity",
    ),
    (
        "sfc-india-freight-2025",
        "local-ref-e922f0df03ee5ec87074fbd4",
        "8d814b6b3d35d40452ef85abf560d3ee52de260875e65ddc76ab8801c4de7fd6",
        "Shared SFC India Default GHG Emission Values May 2025 PDF identity",
    ),
    (
        "local-ref-a35af10757bdc280cbc950aa",
        "icct-bieker-2021-global-lca",
        "c09ab087882f193282f786b08cb9aa919749c1d0ddd1b1a625b114dd3fc7af40",
        "Shared ICCT Bieker 2021 Global Passenger Car LCA PDF identity",
    ),
    (
        "ather-energy-specs",
        "local-ref-edd67a5af0b8809ae4de72f9",
        "f089f2b8f6bef2c4263256698487fd83e7e4f64cf1488dbccb7512f9c1ffd206",
        "Shared Ather Energy 450S/450X brochure PDF identity",
    ),
    (
        "maruti-suzuki-india-specs",
        "local-ref-4b6c2cf5329fe6df15f48cbb",
        "db41424a9b8c08bc8ede50ec617dc514ca81e1cdf975f0fd9c675e53b7e633ba",
        "Shared Maruti Suzuki Swift brochure PDF identity",
    ),
    (
        "maruti-suzuki-india-specs",
        "local-ref-8e651c1d1028d80f5121c956",
        "18d02a096869c6643d9dac38da32179ae6d102072bfbd32ce9e3e0809a2fe418",
        "Shared Maruti Suzuki Dzire brochure PDF identity",
    ),
]


def _uid(namespace: str, key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"mobius://closure-v3/{namespace}/{key}")


def _ensure_research_manifest_doc(db: Any, manifest_dir: Path) -> None:
    """Write and register the internal research scenario assumption manifest if absent."""
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "NEXON_RESEARCH_ASSUMPTION_MANIFEST_20261208.json"
    manifest_obj = {
        "schema": "mobius.internal_research_assumption_manifest.v1",
        "source_citation_key": "research-scenario-nexon-20261208",
        "purpose": (
            "Explicit engineering assumptions for MOBIUS Nexon Petrol vs Nexon.ev 45 kWh "
            "internal research scenario (1000 km road freight sensitivity, unmodeled minor BOM "
            "other-materials proxy, mixed-GWP draft framing)."
        ),
        "non_production_notice": (
            "Internal research scenario only; never eligible for public certification without "
            "primary OEM BOM and verified homogeneous GWP100 background."
        ),
        "assumptions": [
            {
                "code": "distribution_distance_km",
                "base_value": 1000.0,
                "unit": "km",
                "note": "Placeholder vehicle dispatch haulage assumption in draft scenarios.",
            },
            {
                "code": "research-other-materials-proxy",
                "amount_kg_per_kg_glider_share": 0.01,
                "ef_kg_co2e_per_kg": 3.0,
                "note": "1% mass residual screening proxy where exact OEM alloy/elastomer LCI is absent.",
            },
        ],
    }
    manifest_bytes = (json.dumps(manifest_obj, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    if manifest_path.is_file() and manifest_path.read_bytes() == manifest_bytes:
        preserved_dt = datetime.fromtimestamp(
            manifest_path.stat().st_mtime, tz=UTC
        ).date()
    else:
        manifest_path.write_bytes(manifest_bytes)
        preserved_dt = datetime.now(UTC).date()
    sha = hashlib.sha256(manifest_bytes).hexdigest()

    src_row = db.execute(
        text(
            "SELECT id FROM mobius.source WHERE citation_key = 'research-scenario-nexon-20261208'"
        )
    ).first()
    if src_row is None:
        return
    src_id = src_row[0]
    existing_doc = db.execute(
        text("SELECT id, sha256 FROM mobius.source_document WHERE source_id = :sid"),
        {"sid": src_id},
    ).first()
    if existing_doc is not None:
        if str(existing_doc[1]) != sha:
            raise RuntimeError(
                f"Assumption manifest SHA-256 mismatch: DB={existing_doc[1]}, disk={sha}"
            )
    else:
        doc_id = _uid("source_document", "research-scenario-nexon-20261208")
        db.execute(
            text("""
                INSERT INTO mobius.source_document (id, source_id, sha256, storage_path, media_type, preserved_on)
                VALUES (:id, :sid, :sha, :path, 'application/json', :dt)
                ON CONFLICT (sha256) DO NOTHING
            """),
            {
                "id": doc_id,
                "sid": src_id,
                "sha": sha,
                "path": str(manifest_path),
                "dt": preserved_dt,
            },
        )
        db.execute(
            text("""
                INSERT INTO mobius.source_document_link (source_id, source_document_id, association_kind, note)
                VALUES (:sid, :did, 'primary_owned', 'Generated engineering assumption manifest')
                ON CONFLICT (source_id, source_document_id) DO NOTHING
            """),
            {"sid": src_id, "did": doc_id},
        )


def _sync_shared_document_links(db: Any) -> int:
    """Create legitimate shared_identical_edition associations matching exact qualified SHA-256."""
    inserted = 0
    for target_key, owner_key, expected_sha, note in SHARED_DOCUMENT_LINKS:
        target_id = db.execute(
            text(
                "SELECT id FROM mobius.source WHERE citation_key = :target_key LIMIT 1"
            ),
            {"target_key": target_key},
        ).scalar_one_or_none()
        if target_id is None:
            continue
        row = db.execute(
            text("""
                SELECT sd.id AS doc_id, sd.sha256
                FROM mobius.source o
                JOIN mobius.source_document sd ON sd.source_id = o.id AND sd.sha256 = :expected_sha
                WHERE o.citation_key = :owner_key
                LIMIT 1
            """),
            {"owner_key": owner_key, "expected_sha": expected_sha},
        ).first()
        if row is None:
            owner_exists = (
                db.execute(
                    text(
                        "SELECT sd.sha256 FROM mobius.source o "
                        "JOIN mobius.source_document sd ON sd.source_id = o.id "
                        "WHERE o.citation_key = :owner_key"
                    ),
                    {"owner_key": owner_key},
                )
                .scalars()
                .all()
            )
            if owner_exists:
                raise RuntimeError(
                    f"Owner source {owner_key!r} has SHA-256s {owner_exists!r}, "
                    f"expected qualified edition {expected_sha!r}"
                )
            continue
        res = db.execute(
            text("""
                INSERT INTO mobius.source_document_link (source_id, source_document_id, association_kind, note)
                VALUES (:tid, :did, 'shared_identical_edition', :note)
                ON CONFLICT (source_id, source_document_id) DO NOTHING
            """),
            {"tid": target_id, "did": row[0], "note": note},
        )
        inserted += res.rowcount or 0
    return inserted


def _verify_existing_closure_v3(
    db: Any, *, dst_vid: Any, manifest_dir: Path
) -> dict[str, Any]:
    """Verify full content hashes and required fuel-boundary parameters on existing closure-v3."""
    counts = (
        db.execute(
            text("""
                SELECT
                    (SELECT count(*) FROM mobius.process p WHERE p.dataset_version_id = :d) AS processes,
                    (SELECT count(*) FROM mobius.exchange e JOIN mobius.process p ON p.id = e.process_id WHERE p.dataset_version_id = :d) AS exchanges,
                    (SELECT count(*) FROM mobius.parameter pa WHERE pa.dataset_version_id = :d) AS parameters
            """),
            {"d": dst_vid},
        )
        .mappings()
        .one()
    )
    if (
        counts["processes"] < 50
        or counts["exchanges"] < 100
        or counts["parameters"] < 100
    ):
        raise RuntimeError(
            f"Existing {DST_LABEL} failed completeness sanity check: {dict(counts)}"
        )
    req_params = {
        "gasoline_wtt_g_co2e_per_mj",
        "grid_coal_share",
        "ethanol_wtt_g_co2e_per_mj",
        "ethanol_lhv_mj_per_l",
        "ethanol_density_kg_per_l",
        "ethanol_iluc_kg_co2e_per_l",
    }
    present = set(
        db.execute(
            text(
                "SELECT code FROM mobius.parameter "
                "WHERE dataset_version_id = :d AND code = ANY(:codes)"
            ),
            {"d": dst_vid, "codes": list(req_params)},
        ).scalars()
    )
    missing_params = req_params - present
    if missing_params:
        raise RuntimeError(
            f"Existing {DST_LABEL} is missing fuel-boundary parameters: {sorted(missing_params)}"
        )

    ps_rows = (
        db.execute(
            text("""
                SELECT vps.model_ref, vps.model_content_sha256
                FROM mobius.vehicle_product_system vps
                JOIN mobius.vehicle_variant v ON v.id = vps.variant_id
                WHERE v.dataset_version_id = :d
                ORDER BY vps.model_ref
            """),
            {"d": dst_vid},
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
        verified_ps.append(
            {"model_ref": row["model_ref"], "model_content_sha256": computed}
        )

    manifest_path = manifest_dir / "NEXON_RESEARCH_ASSUMPTION_MANIFEST_20261208.json"
    if not manifest_path.is_file():
        raise RuntimeError(
            f"Existing {DST_LABEL} missing assumption manifest file on disk: {manifest_path}"
        )
    disk_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    doc_sha = db.execute(
        text(
            "SELECT sd.sha256 FROM mobius.source_document sd "
            "JOIN mobius.source s ON s.id = sd.source_id "
            "WHERE s.citation_key = 'research-scenario-nexon-20261208'"
        )
    ).scalar_one_or_none()
    if doc_sha != disk_sha:
        raise RuntimeError(
            f"Existing {DST_LABEL} assumption manifest SHA mismatch: DB={doc_sha}, disk={disk_sha}"
        )
    return {
        "status": "already_exists_verified",
        "dataset_version": DST_LABEL,
        "dataset_version_id": str(dst_vid),
        "shared_links_added": 0,
        "catalog_kerb_synced": 0,
        "counts": dict(counts),
        "product_systems": verified_ps,
    }


def _sync_catalog_verified_kerb_weights(db: Any) -> int:
    """Populate NULL vehicle_variant.kerb_weight_kg on 2026-04-india-v0.1 from verified manufacturer_declared specs."""
    res = db.execute(
        text("""
            UPDATE mobius.vehicle_variant v
            SET kerb_weight_kg = vs.value
            FROM mobius.dataset_version d,
                 mobius.vehicle_specification vs
            WHERE d.id = v.dataset_version_id
              AND d.label = '2026-04-india-v0.1'
              AND d.status = 'draft'
              AND NOT EXISTS (SELECT 1 FROM mobius.calc_run cr WHERE cr.dataset_version_id = d.id)
              AND vs.variant_id = v.id
              AND vs.code = 'kerb_weight_kg'
              AND vs.evidence_class = 'manufacturer_declared'
              AND vs.quality->>'verification' = 'verified'
              AND coalesce(vs.source_observation_status, 'source_observation_verified')
                  = 'source_observation_verified'
              AND vs.source_id IS NOT NULL
              AND nullif(vs.locator, '') IS NOT NULL
              AND v.kerb_weight_kg IS NULL
        """)
    )
    return res.rowcount or 0


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return True
    normalized = host.strip().lower()
    return normalized in {"localhost", "127.0.0.1", "::1"} or normalized.startswith("/")


def apply_closure_v3_on_conn(
    db: Any,
    *,
    private_dir: Path,
    expected_port: int | None = None,
    allow_protected_canonical: bool = False,
    confirm_target: str | None = None,
    inject_failure: str | None = None,
) -> dict[str, Any]:
    """Execute or verify closure-v3 creation inside a caller-owned transaction."""
    if not private_dir.exists() or not private_dir.is_dir():
        raise RuntimeError(f"Verified private directory required: {private_dir}")

    ident = (
        db.execute(
            text("SELECT current_database() AS db, inet_server_port() AS srv_port")
        )
        .mappings()
        .one()
    )
    current_db = str(ident["db"])
    if current_db in SYSTEM_DATABASES:
        raise RuntimeError(f"Refusing protected system database {current_db!r}")
    if current_db in CANONICAL_PROTECTED_DATABASES and not allow_protected_canonical:
        raise RuntimeError(
            "Standalone closure builder refuses canonical `mobius` database; "
            "use scripts/orchestrate_canonical_integration.py"
        )
    if confirm_target is not None and current_db != confirm_target:
        raise RuntimeError(
            f"Target mismatch: connected to {current_db!r}, expected {confirm_target!r}"
        )
    if expected_port is not None:
        conn_url = getattr(getattr(db, "engine", None), "url", None)
        url_port = int(getattr(conn_url, "port", None) or 0)
        srv_port = int(ident["srv_port"] or 0)
        if url_port:
            if url_port != int(expected_port):
                raise RuntimeError(
                    f"Connection port mismatch: URL port {url_port}, expected {expected_port}"
                )
        elif srv_port != int(expected_port):
            raise RuntimeError(
                f"Server port mismatch: connected to {srv_port}, expected {expected_port}"
            )

    manifest_dir = (
        private_dir / "final-integration"
        if (private_dir / "final-integration").is_dir()
        else (
            private_dir / "final-db-closure" / "final-integration"
            if (private_dir / "final-db-closure" / "final-integration").is_dir()
            else private_dir / "final-integration"
        )
    )

    # Existing-dataset detection MUST occur before any manifest writes, shared link writes, or catalog syncs.
    already = db.execute(
        text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
        {"l": DST_LABEL},
    ).first()
    if already is not None:
        return _verify_existing_closure_v3(
            db, dst_vid=already[0], manifest_dir=manifest_dir
        )

    _ensure_research_manifest_doc(db, manifest_dir)
    links_added = _sync_shared_document_links(db)
    kerb_synced = _sync_catalog_verified_kerb_weights(db)

    src_row = db.execute(
        text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
        {"l": SRC_LABEL},
    ).first()
    if src_row is None:
        raise RuntimeError(f"Source dataset {SRC_LABEL!r} not found")
    src_vid = src_row[0]
    dst_vid = _uid("dataset_version", DST_LABEL)

    db.execute(
        text("""
            INSERT INTO mobius.dataset_version
                (id, label, status, parent_id, change_log, is_synthetic, research_reference_only)
            VALUES (
                :id, :label, 'draft', :pid, :clog, false, false
            )
        """),
        {
            "id": dst_vid,
            "label": DST_LABEL,
            "pid": src_vid,
            "clog": (
                "Scientific successor v3 from closure-v2: (1) adds verified full-chain "
                "fuel-boundary parameters (Abdul-Manan 2022 gasoline_wtt_g_co2e_per_mj=17.3, "
                "CEA v22 grid_coal_share=0.6964, TERI/Agarwal 2026 E20 pathway inputs & "
                "configurable ILUC); (2) unbundles the 2 grouped maintenance cutoffs into "
                "8 OEM-schedule-verified component cutoff exchanges using exact pre-EOL "
                "replacement counts (9 filters/oil @ 15k-135k, 3 air/brake @ 45k-135k, "
                "4 spark-plug sets @ 30k-120k, 1 fuel filter @ 75k); preserves verified "
                "50:50 EV and 40:60 ICE MEG/water coolants."
            ),
        },
    )

    # Clone unit_family and unit
    uf_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT id, code, reference_unit FROM mobius.unit_family WHERE dataset_version_id = :v"
        ),
        {"v": src_vid},
    ).mappings():
        nid = _uid("unit_family", str(r["id"]))
        uf_map[r["id"]] = nid
        db.execute(
            text(
                "INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit) "
                "VALUES (:id, :v, :code, :ru)"
            ),
            {"id": nid, "v": dst_vid, "code": r["code"], "ru": r["reference_unit"]},
        )

    unit_map: dict[Any, uuid.UUID] = {}
    unit_by_symbol: dict[str, uuid.UUID] = {}
    for r in db.execute(
        text(
            "SELECT id, family_id, symbol, factor_to_reference "
            "FROM mobius.unit WHERE dataset_version_id = :v"
        ),
        {"v": src_vid},
    ).mappings():
        nid = _uid("unit", str(r["id"]))
        unit_map[r["id"]] = nid
        unit_by_symbol[r["symbol"]] = nid
        db.execute(
            text(
                "INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference) "
                "VALUES (:id, :v, :fid, :sym, :fac)"
            ),
            {
                "id": nid,
                "v": dst_vid,
                "fid": uf_map[r["family_id"]],
                "sym": r["symbol"],
                "fac": r["factor_to_reference"],
            },
        )

    # Clone processes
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
        proc_by_code[r["code"]] = nid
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
                    :reference_period, :import_basis, :curated_by, :reviewed_by, :reviewed_at
                )
            """),
            {
                "id": nid,
                "v": dst_vid,
                "code": r["code"],
                "name": r["name"],
                "stage": r["stage"],
                "boundary": r["boundary"],
                "gas_basis": r["gas_basis"],
                "gwp_set": r["gwp_set"],
                "embeds_electricity": r["embeds_electricity"],
                "geography": r["geography"],
                "reference_year": r["reference_year"],
                "source_type": r["source_type"],
                "verification": r["verification"],
                "origin": r["origin"],
                "origin_geography": r["origin_geography"],
                "origin_year": r["origin_year"],
                "transformation": r["transformation"],
                "transformation_note": r["transformation_note"],
                "estimation_basis": r["estimation_basis"],
                "estimation_method": r["estimation_method"],
                "publication_status": r["publication_status"],
                "allocation": r["allocation"],
                "reference_period": r["reference_period"],
                "import_basis": r["import_basis"],
                "curated_by": r["curated_by"],
                "reviewed_by": r["reviewed_by"],
                "reviewed_at": r["reviewed_at"],
            },
        )

    # Clone exchanges (skip the 2 bundled maintenance cutoff placeholders so we unbundle them cleanly)
    bundled_flows = {
        "ev-brake-fluid-and-cabin-filter-cutoff",
        "petrol-filters-plugs-brake-fluid-cutoff",
    }
    ex_map: dict[Any, uuid.UUID] = {}
    for r in db.execute(
        text("""
            SELECT x.* FROM mobius.exchange x
            JOIN mobius.process p ON p.id = x.process_id
            WHERE p.dataset_version_id = :v
            ORDER BY p.code, x.is_reference DESC, x.flow_code
        """),
        {"v": src_vid},
    ).mappings():
        if r["flow_code"] in bundled_flows:
            continue
        nid = _uid("exchange", str(r["id"]))
        ex_map[r["id"]] = nid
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
                "amt": r["amount"],
                "uid": unit_map[r["unit_id"]],
                "prov": proc_map[r["provider_id"]] if r["provider_id"] else None,
                "cut": r["is_cutoff"],
                "creason": r["cutoff_reason"],
                "tag": r["required_boundary_tag"],
                "ckind": r["credit_kind"],
                "cevid": r["credit_evidence"],
            },
        )

    # Clone exchange_source rows for cloned exchanges
    for r in db.execute(
        text("""
            SELECT es.* FROM mobius.exchange_source es
            JOIN mobius.exchange x ON x.id = es.exchange_id
            JOIN mobius.process p ON p.id = x.process_id
            WHERE p.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        if r["exchange_id"] not in ex_map:
            continue
        db.execute(
            text("""
                INSERT INTO mobius.exchange_source (
                    exchange_id, source_id, role, attribution_weight, locator,
                    source_document_id, reported_value, reported_unit, rejection_reason
                ) VALUES (
                    :eid, :sid, :role, :w, :loc, :sdid, :rv, :ru, :rr
                )
            """),
            {
                "eid": ex_map[r["exchange_id"]],
                "sid": r["source_id"],
                "role": r["role"],
                "w": r["attribution_weight"],
                "loc": r["locator"],
                "sdid": r["source_document_id"],
                "rv": r["reported_value"],
                "ru": r["reported_unit"],
                "rr": r["rejection_reason"],
            },
        )

    # Lookup OEM manual sources + docs for unbundled maintenance cutoff flows
    ev_src = db.execute(
        text("""
            SELECT s.id, sd.id FROM mobius.source s
            JOIN mobius.source_document sd ON sd.source_id = s.id
            WHERE s.citation_key = 'tata-nexon-ev-manual-2026'
            ORDER BY sd.preserved_on DESC LIMIT 1
        """)
    ).first()
    ice_src = db.execute(
        text("""
            SELECT s.id, sd.id FROM mobius.source s
            JOIN mobius.source_document sd ON sd.source_id = s.id
            WHERE s.citation_key = 'tata-nexon-ice-manual-2026'
            ORDER BY sd.preserved_on DESC LIMIT 1
        """)
    ).first()
    assert ev_src is not None and ice_src is not None

    u_l = unit_by_symbol["L"]
    u_item = unit_by_symbol["item"]

    unbundled_items = [
        # EV maintenance (pre-EOL 150,000 km events)
        (
            proc_by_code["nexon-ev-maintenance"],
            "ev-brake-fluid-dot4-cutoff",
            2.07 / 150000.0,
            u_l,
            ev_src,
            2.07,
            "L",
            "SAE J 1703 DOT 4 brake fluid: 3 replacements @ 45k/90k/135k km * 0.69 L = 2.07 L (missing open DOT 4 LCI).",
            "PDF p. 316, printed p. 308 BRAKES row 14 (45k/24m) & PDF p. 290 capacity 0.69 L",
        ),
        (
            proc_by_code["nexon-ev-maintenance"],
            "ev-cabin-air-filter-cutoff",
            9.0 / 150000.0,
            u_item,
            ev_src,
            9.0,
            "item",
            "Cabin air filter (single installed slot: pollen OR PM2.5 combi, never both): 9 events @ 15k-135k km (missing Tier-1 filter LCI).",
            "PDF p. 318, printed p. 310 A.C. SYSTEM / filter replacement rows (15k..135k pre-EOL)",
        ),
        # Petrol maintenance (pre-EOL 150,000 km events)
        (
            proc_by_code["nexon-petrol-maintenance"],
            "petrol-engine-air-filter-cutoff",
            3.0 / 150000.0,
            u_item,
            ice_src,
            3.0,
            "item",
            "Engine air filter: 3 replacements @ 45k, 90k, 135k km (missing Tier-1 element LCI).",
            "PDF p. 320, printed p. 311 ENGINE (Petrol) row 1 (45k, 90k, 135k)",
        ),
        (
            proc_by_code["nexon-petrol-maintenance"],
            "petrol-engine-oil-filter-cutoff",
            9.0 / 150000.0,
            u_item,
            ice_src,
            9.0,
            "item",
            "Engine oil filter: 9 replacements @ 15k-135k km aligned with 9x3.5 L oil changes (missing Tier-1 filter LCI).",
            "PDF p. 320, printed p. 311 ENGINE (Petrol) row 2 (15k..135k pre-EOL)",
        ),
        (
            proc_by_code["nexon-petrol-maintenance"],
            "petrol-cabin-air-filter-cutoff",
            9.0 / 150000.0,
            u_item,
            ice_src,
            9.0,
            "item",
            "Cabin air filter (single installed slot: pollen OR PM2.5 combi): 9 events @ 15k-135k km (missing Tier-1 filter LCI).",
            "PDF p. 322, printed p. 313 A.C. SYSTEM filter replacement rows (15k..135k pre-EOL)",
        ),
        (
            proc_by_code["nexon-petrol-maintenance"],
            "petrol-spark-plugs-cutoff",
            12.0 / 150000.0,
            u_item,
            ice_src,
            12.0,
            "item",
            "Spark plugs (4 sets @ 30k/60k/90k/120k * 3 cylinders = 12 plugs; missing alumina-steel plug LCI).",
            "PDF p. 320, printed p. 311 ENGINE (Petrol) row 4 (30k..120k pre-EOL) + 3-cylinder spec",
        ),
        (
            proc_by_code["nexon-petrol-maintenance"],
            "petrol-gasoline-fuel-filter-cutoff",
            1.0 / 150000.0,
            u_item,
            ice_src,
            1.0,
            "item",
            "Gasoline in-line fuel filter: 1 pre-EOL replacement @ 75,000 km (missing Tier-1 filter LCI).",
            "PDF p. 320, printed p. 311 ENGINE (Petrol) row 3 (75k km / 72 mo)",
        ),
        (
            proc_by_code["nexon-petrol-maintenance"],
            "petrol-brake-clutch-fluid-cutoff",
            3.0 / 150000.0,
            u_item,
            ice_src,
            3.0,
            "item",
            "Brake/clutch hydraulic fluid: 3 events @ 45k/90k/135k km; OEM manual states quantity 'As required' (unquantified L & missing DOT 4 LCI).",
            "PDF p. 321, printed p. 312 BRAKES row 2 (45k/24m, quantity 'As required')",
        ),
    ]
    for (
        pid,
        fcode,
        amt,
        uid_row,
        src_pair,
        rep_val,
        rep_u,
        reason,
        loc,
    ) in unbundled_items:
        xid = _uid("exchange", f"{pid}:{fcode}")
        db.execute(
            text("""
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id, provider_id, is_cutoff, cutoff_reason
                ) VALUES (
                    :id, :pid, 'input', :fc, false, false, :amt, :uid, NULL, true, :reason
                )
            """),
            {
                "id": xid,
                "pid": pid,
                "fc": fcode,
                "amt": amt,
                "uid": uid_row,
                "reason": reason,
            },
        )
        db.execute(
            text("""
                INSERT INTO mobius.exchange_source (
                    exchange_id, source_id, role, attribution_weight, locator,
                    source_document_id, reported_value, reported_unit
                ) VALUES (
                    :eid, :sid, 'primary', 1.0, :loc, :sdid, :rv, :ru
                )
            """),
            {
                "eid": xid,
                "sid": src_pair[0],
                "loc": loc,
                "sdid": src_pair[1],
                "rv": rep_val,
                "ru": rep_u,
            },
        )

    # Clone parameters
    for r in db.execute(
        text(
            "SELECT * FROM mobius.parameter WHERE dataset_version_id = :v ORDER BY code"
        ),
        {"v": src_vid},
    ).mappings():
        nid = _uid("parameter", str(r["id"]))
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
                    :ver, :cur, :rev, :revat,
                    :stype, :orig, :trans, :ebas
                )
            """),
            {
                "id": nid,
                "v": dst_vid,
                "code": r["code"],
                "desc": r["description"],
                "unit": r["unit_symbol"],
                "base": r["base_value"],
                "low": r["low_value"],
                "high": r["high_value"],
                "dist": r["distribution"],
                "sid": r["source_id"],
                "loc": r["locator"],
                "anote": r["assumption_note"],
                "pstat": r["publication_status"],
                "rper": r["reference_period"],
                "ver": r["verification"],
                "cur": r["curated_by"],
                "rev": r["reviewed_by"],
                "revat": r["reviewed_at"],
                "stype": r["source_type"],
                "orig": r["origin"],
                "trans": r["transformation"],
                "ebas": r["estimation_basis"],
            },
        )

    # Add 6 Phase A full-chain fuel-boundary parameters
    src_ids = {
        r["citation_key"]: r["id"]
        for r in db.execute(
            text(
                "SELECT id, citation_key FROM mobius.source WHERE citation_key IN ("
                " 'abdul-manan-natcomm-2022', 'cea-co2-v22', 'teri-2026-lca-rating', 'niti-ethanol-roadmap-2021'"
                ")"
            )
        ).mappings()
    }
    new_params = [
        (
            "gasoline_wtt_g_co2e_per_mj",
            "India conventional gasoline WTT intensity (Abdul-Manan et al. 2022)",
            "g CO2e/MJ",
            17.3,
            17.3,
            20.5,
            src_ids["abdul-manan-natcomm-2022"],
            "Methods p. 11: India gasoline WTT 17.3 gCO2eq/MJ (upper bound 20.5 g/MJ ICCT Table A.10)",
            "Fuel-cycle E0/E20 full-chain baseline WTT factor; yields 0.572876525 kg CO2e/L @ 44.3 MJ/kg & 0.7475 kg/L.",
            "2022",
            "peer_reviewed",
            "india",
            "none",
            "estimated",
        ),
        (
            "grid_coal_share",
            "India grid coal/thermal net generation share weighting coal supply-chain WTT",
            "fraction",
            0.6964026,
            0.64,
            0.73,
            src_ids["cea-co2-v22"],
            "User Guide v22.0 Section 5.1 p.11: Net Thermal 1226.56 BU / Total Net 1761.28 BU = 0.6964",
            "Weights Mallapragada 2018 coal mining + transport WTT across FY2025-26 India generation mix.",
            "FY2025-26",
            "government",
            "india",
            "derived",
            "measured",
        ),
        (
            "ethanol_wtt_g_co2e_per_mj",
            "Indian sugarcane molasses ethanol WTT intensity (cradle-to-terminal)",
            "g CO2e/MJ",
            28.0,
            20.6,
            28.909,
            src_ids["teri-2026-lca-rating"],
            "TERI 2026 Section 5.2 PDF p. 45 citing Agarwal et al. 2025 (28 g CO2e/MJ; DESNZ 2025 28.909 g/MJ)",
            "Research scenario only; excludes ILUC which is parameterized separately.",
            "2026",
            "industry",
            "india",
            "none",
            "estimated",
        ),
        (
            "ethanol_lhv_mj_per_l",
            "Anhydrous fuel ethanol lower heating value (volumetric basis)",
            "MJ/L",
            21.1,
            21.1,
            21.28,
            src_ids["teri-2026-lca-rating"],
            "TERI 2026 Section 5.2 PDF p. 45 (LHV 21.1 MJ/L -> 0.5908 kg CO2e/L @ 28 g/MJ)",
            "Distinguishes 20% ethanol volume share from ~13.74% energy share in E20 blend.",
            "2026",
            "industry",
            "india",
            "none",
            "estimated",
        ),
        (
            "ethanol_density_kg_per_l",
            "Anhydrous ethanol density at 20 C for biogenic CO2 accounting",
            "kg/L",
            0.789,
            0.785,
            0.796,
            src_ids["niti-ethanol-roadmap-2021"],
            "Standard anhydrous ethanol density 0.789 kg/L (0.785-0.796 range incl. 14_chapter4 [220])",
            "Used exclusively for separate biogenic tailpipe CO2 stoichiometry disclosure.",
            "2021",
            "government",
            "india",
            "none",
            "measured",
        ),
        (
            "ethanol_iluc_kg_co2e_per_l",
            "Configurable indirect land-use change (ILUC) factor per litre ethanol",
            "kg CO2e/L",
            0.0,
            0.0,
            1.0,
            src_ids["niti-ethanol-roadmap-2021"],
            "NITI Ethanol Roadmap 2021 Ch.1/Ch.4 water/land stress discussion; default 0 non-ILUC baseline",
            "Default 0.0 represents explicit excluded-ILUC stress case; configurable up to 1.0 kg CO2e/L.",
            "2021",
            "team",
            "india",
            "none",
            "estimated",
        ),
    ]
    for (
        pcode,
        pdesc,
        punit,
        pbase,
        plow,
        phigh,
        psid,
        ploc,
        panote,
        prper,
        pstype,
        porig,
        ptrans,
        pebas,
    ) in new_params:
        db.execute(
            text("""
                INSERT INTO mobius.parameter (
                    id, dataset_version_id, code, description, unit_symbol,
                    base_value, low_value, high_value, distribution, source_id,
                    locator, assumption_note, publication_status, reference_period,
                    verification, curated_by, reviewed_by, source_type, origin,
                    transformation, estimation_basis
                ) VALUES (
                    :id, :v, :code, :desc, :unit,
                    :base, :low, :high, 'uniform', :sid,
                    :loc, :anote, 'reviewed', :rper,
                    'verified', 'track3_closure_v3', 'track3_closure_v3',
                    :stype, :orig, :trans, :ebas
                )
            """),
            {
                "id": _uid("parameter", pcode),
                "v": dst_vid,
                "code": pcode,
                "desc": pdesc,
                "unit": punit,
                "base": pbase,
                "low": plow,
                "high": phigh,
                "sid": psid,
                "loc": ploc,
                "anote": panote,
                "rper": prper,
                "stype": pstype,
                "orig": porig,
                "trans": ptrans,
                "ebas": pebas,
            },
        )

    # Clone vehicle_variant, vehicle_specification, vehicle_composition, vehicle_product_system
    var_map: dict[Any, uuid.UUID] = {}
    ps_meta: list[dict[str, Any]] = []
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
            JOIN mobius.vehicle_variant v ON v.id = vs.variant_id
            WHERE v.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_specification (
                    id, variant_id, code, value, unit_symbol, source_id, locator,
                    assumption_note, quality, evidence_class, source_observation_status,
                    derivation_status, evidence_grade, legacy_classification_exempt
                ) VALUES (
                    :id, :vid, :code, :val, :u, :sid, :loc, :an, :q, :ec, :sos, :ds, :eg, :lce
                )
            """),
            {
                "id": _uid("spec", str(r["id"])),
                "vid": var_map[r["variant_id"]],
                "code": r["code"],
                "val": r["value"],
                "u": r["unit_symbol"],
                "sid": r["source_id"],
                "loc": r["locator"],
                "an": r["assumption_note"],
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
            JOIN mobius.vehicle_variant v ON v.id = vc.variant_id
            WHERE v.dataset_version_id = :v
        """),
        {"v": src_vid},
    ).mappings():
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
                "comp": r["component"],
                "m": r["mass_kg"],
                "ml": r["mass_low_kg"],
                "mh": r["mass_high_kg"],
                "b": r["basis"],
                "o": r["origin"],
                "mn": r["method_note"],
                "sid": r["source_id"],
                "loc": r["locator"],
            },
        )

    for r in db.execute(
        text("""
            SELECT vps.* FROM mobius.vehicle_product_system vps
            JOIN mobius.vehicle_variant v ON v.id = vps.variant_id
            WHERE v.dataset_version_id = :v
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
        ps_meta.append({"model_ref": r["model_ref"], "model_content_sha256": chash})

    if inject_failure == "after_product_systems":
        raise RuntimeError(
            "Injected failure after closure-v3 product systems (testing rollback)"
        )

    return {
        "status": "created",
        "dataset_version": DST_LABEL,
        "dataset_version_id": str(dst_vid),
        "shared_links_added": links_added,
        "catalog_kerb_synced": kerb_synced,
        "product_systems": ps_meta,
    }


def build_closure_v3(
    database_url: str,
    confirm_target: str,
    private_dir: Path,
    *,
    apply: bool = False,
    expected_port: int | None = None,
    authorize_remote_target: bool = False,
    inject_failure: str | None = None,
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
    if parsed.database == "mobius" or confirm_target == "mobius":
        raise RuntimeError(
            "Standalone closure builder refuses canonical `mobius` database; "
            "use scripts/orchestrate_canonical_integration.py"
        )

    engine = create_engine(
        database_url,
        future=True,
        connect_args={"connect_timeout": 5},
    )
    with engine.connect() as db:
        trans = db.begin()
        try:
            res = apply_closure_v3_on_conn(
                db,
                private_dir=private_dir,
                expected_port=expected_port,
                allow_protected_canonical=False,
                confirm_target=confirm_target,
                inject_failure=inject_failure,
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--confirm-target", required=True)
    parser.add_argument(
        "--private-dir",
        type=Path,
        default=Path.home() / "mobius-private" / "final-db-closure",
    )
    parser.add_argument("--expected-port", type=int, default=None)
    parser.add_argument("--authorize-remote-target", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--inject-failure", default=None)
    args = parser.parse_args()
    out = build_closure_v3(
        args.database_url,
        args.confirm_target,
        args.private_dir,
        apply=args.apply,
        expected_port=args.expected_port,
        authorize_remote_target=args.authorize_remote_target,
        inject_failure=args.inject_failure,
    )
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
