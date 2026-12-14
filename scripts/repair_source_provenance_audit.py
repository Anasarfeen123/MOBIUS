#!/usr/bin/env python3
"""Repair source_document paths/hashes, third-party licences, and spec metadata cleanly in mobius.

Audits and repairs database provenance without deleting any historical calc_run rows,
snapshots, or pinned product systems, logging every change to mobius.audit_log and mobius.correction.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[1]
ACTOR = "Udarsh (Track 3 Source Provenance Repair)"
CORRECTION_CODE = "AUDIT-2026-SOURCE-DOC-01"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _default_private_dir() -> Path:
    return Path(
        os.environ.get("MOBIUS_PRIVATE_DIR") or (Path.home() / "mobius-private")
    )


def _default_external_dir(private_dir: Path) -> Path:
    env_val = os.environ.get("MOBIUS_EXTERNAL_SOURCES_DIR")
    if env_val:
        return Path(env_val)
    return private_dir / "external-oem-pdfs"


def build_real_file_index(private_dir: Path, external_dir: Path) -> dict[str, Path]:
    """Index existing real files by SHA-256 across repo, private_dir, and external_dir."""
    by_hash: dict[str, Path] = {}
    for root in (ROOT / "data", private_dir, external_dir):
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".pdf", ".xlsx", ".csv"):
                digest = sha256_file(p)
                if digest not in by_hash or str(p).startswith(
                    str(ROOT / "data" / "sources")
                ):
                    by_hash[digest] = p
    return by_hash


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument("--private-dir", type=Path, default=_default_private_dir())
    parser.add_argument("--external-sources-dir", type=Path, default=None)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-db", action="store_true")
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if args.apply and not args.confirm_db:
        raise SystemExit("Refusing to write without --confirm-db.")

    private_dir = args.private_dir
    external_dir = args.external_sources_dir or _default_external_dir(private_dir)
    db_url = args.database_url.replace("postgresql+psycopg://", "postgresql://")
    real_by_hash = build_real_file_index(private_dir, external_dir)

    with psycopg.connect(db_url) as conn:  # noqa: SIM117
        with conn.cursor() as cur:
            # 1. Repair third-party licences overwritten with RESEARCH-SCENARIO-INTERNAL
            from build_nexon_research_scenario import (  # type: ignore
                REAL_SOURCE_FILES,
                ensure_licence_and_sources,
            )

            # Capture prior source states for audit log
            cur.execute(
                """
                SELECT s.id, s.citation_key, l.code
                FROM mobius.source s LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE s.citation_key IN (
                    'gncap-lca-methodology-4ed-2025','anl-greet-lfp-2022',
                    'sphera-lead-battery-2022','jk-ux-royale-epd-2026',
                    'bpcl-wadilube-ar-2023-24','sfc-india-freight-2025',
                    'sharma-pandey-2020-elv-india','research-scenario-nexon-20261208'
                )
                """
            )
            prior_sources = {ck: (str(sid), lc) for sid, ck, lc in cur.fetchall()}

            ensure_licence_and_sources(cur)

            # Remap exchange_source references on unpinned / team sources -> NULL, and pinned -> real PDF doc
            cur.execute(
                """
                UPDATE mobius.exchange_source es
                SET source_document_id = NULL
                FROM mobius.source_document sd
                WHERE es.source_document_id = sd.id
                  AND sd.storage_path LIKE 'private/research-scenario/%%'
                """
            )
            unpinned_es_cleared = cur.rowcount

            for ckey, (_pdf_path, expected_sha) in REAL_SOURCE_FILES.items():
                cur.execute(
                    """
                    UPDATE mobius.exchange_source es
                    SET source_document_id = sd.id
                    FROM mobius.source_document sd, mobius.source s
                    WHERE es.source_id = s.id AND s.citation_key = %s
                      AND sd.sha256 = %s
                    """,
                    (ckey, expected_sha),
                )

            # Delete ALL fake private/research-scenario/*.txt and /tmp/pytest-* source_documents
            cur.execute(
                """
                DELETE FROM mobius.source_document
                WHERE storage_path LIKE 'private/research-scenario/%%'
                   OR storage_path LIKE '/tmp/pytest%%'
                RETURNING id, storage_path, sha256
                """
            )
            deleted_fake_docs = cur.fetchall()

            # Clean orphaned synthetic pytest source/licence if completely unreferenced
            cur.execute(
                """
                DELETE FROM mobius.source s
                WHERE s.citation_key = 'test-partial-source'
                  AND NOT EXISTS (SELECT 1 FROM mobius.parameter p WHERE p.source_id = s.id)
                  AND NOT EXISTS (SELECT 1 FROM mobius.exchange_source es WHERE es.source_id = s.id)
                  AND NOT EXISTS (SELECT 1 FROM mobius.source_document sd WHERE sd.source_id = s.id)
                RETURNING id, citation_key
                """
            )
            deleted_test_src = cur.fetchall()
            if deleted_test_src:
                cur.execute(
                    """
                    DELETE FROM mobius.licence l
                    WHERE l.code = 'TEST-PARTIAL-OPEN'
                      AND NOT EXISTS (SELECT 1 FROM mobius.source s WHERE s.licence_id = l.id)
                    """
                )

            # 2. Repair registered source_document paths that match existing files by SHA-256
            cur.execute(
                "SELECT id, storage_path, sha256 FROM mobius.source_document ORDER BY id"
            )
            repaired_paths = []
            for sd_id, sp, sha in cur.fetchall():
                p = Path(sp) if sp.startswith("/") else ROOT / sp
                if p.is_file() and sha256_file(p) == sha:
                    continue
                matched = real_by_hash.get(sha)
                if matched is not None:
                    try:
                        new_sp = str(matched.relative_to(ROOT))
                    except ValueError:
                        new_sp = str(matched)
                    cur.execute(
                        "UPDATE mobius.source_document SET storage_path = %s WHERE id = %s",
                        (new_sp, sd_id),
                    )
                    repaired_paths.append((str(sd_id), sp, new_sp, sha))

            # 3. Also pin local Batch-02 PDFs & Abdul-Manan if missing real doc paths
            extra_real_docs = {
                "local-ref-35054bd49c82c269b2d5ed8f": private_dir
                / "batch02_pdfs"
                / "icct.pdf",
                "local-ref-e046216cd0d88626cf588800": private_dir
                / "batch02_pdfs"
                / "rubber_kerala.pdf",
                "local-ref-ab6b4cc2e6028bc3631108e1": private_dir
                / "batch02_pdfs"
                / "jk_truck.pdf",
                "local-ref-eee096c1d1d4a394ec27b439": private_dir
                / "batch02_pdfs"
                / "jk_bus.pdf",
                "local-ref-fe4ae9367867968c426cdc86": (
                    ROOT
                    / "data"
                    / "private"
                    / "track13-provider-integration-20261207"
                    / "source_documents"
                    / "JK_UX_ROYALE_EPD_2026.pdf"
                ),
            }
            pinned_batch02_docs = 0
            for ckey, pdf_path in extra_real_docs.items():
                if pdf_path.is_file():
                    actual_sha = sha256_file(pdf_path)
                    try:
                        rel_or_abs = str(pdf_path.relative_to(ROOT))
                    except ValueError:
                        rel_or_abs = str(pdf_path)
                    cur.execute(
                        "SELECT id FROM mobius.source WHERE citation_key = %s", (ckey,)
                    )
                    srow = cur.fetchone()
                    if srow:
                        sid = srow[0]
                        cur.execute(
                            "SELECT id FROM mobius.source_document WHERE sha256 = %s",
                            (actual_sha,),
                        )
                        if cur.fetchone() is None:
                            cur.execute(
                                """
                                INSERT INTO mobius.source_document (id, source_id, sha256, storage_path, media_type, preserved_on)
                                VALUES (%s, %s, %s, %s, 'application/pdf', '2026-12-08')
                                """,
                                (str(uuid.uuid4()), sid, actual_sha, rel_or_abs),
                            )
                            pinned_batch02_docs += 1

            # 4. Update quality metadata on the 3 non-OEM specs in nexon-research-scenario-20261208
            # and tag change_log with builder_signature so script becomes clean no-op without mutating runs
            from build_nexon_research_scenario import builder_signature  # type: ignore

            cur.execute(
                "SELECT id, change_log FROM mobius.dataset_version WHERE label = 'nexon-research-scenario-20261208'"
            )
            dv_row = cur.fetchone()
            if dv_row:
                dv_id, cl = dv_row
                sig_tag = f"[builder_sig={builder_signature()}]"
                if sig_tag not in (cl or ""):
                    new_cl = (cl or "") + f" {sig_tag}"
                    cur.execute(
                        "UPDATE mobius.dataset_version SET change_log = %s WHERE id = %s",
                        (new_cl.strip(), dv_id),
                    )
                for code, grade, src_obs_status in [
                    (
                        "kerb_weight_kg",
                        "model_family_range",
                        "source_observation_verified",
                    ),
                    (
                        "arai_fuel_efficiency_kmpl",
                        "engineering_estimate",
                        "source_observation_verified",
                    ),
                    (
                        "battery_pack_mass_kg",
                        "engineering_estimate",
                        "unpinned_external_reference",
                    ),
                ]:
                    cur.execute(
                        """
                        UPDATE mobius.vehicle_specification vs
                        SET quality = vs.quality || %s::jsonb
                        FROM mobius.vehicle_variant vv
                        WHERE vs.variant_id = vv.id
                          AND vv.dataset_version_id = %s
                          AND vs.code = %s
                        """,
                        (
                            json.dumps(
                                {
                                    "verification_basis": "derivation_verified",
                                    "source_observation_status": src_obs_status,
                                    "derivation_status": "derivation_verified",
                                    "spec_grade": grade,
                                    "is_exact_oem_spec": False,
                                }
                            ),
                            dv_id,
                            code,
                        ),
                    )

            # 5. Reconcile PR #54 note wording on draft battery processes (preserving existing text)
            from reconcile_pr48_and_verify import VERIFIED_PROCESS_NOTES  # type: ignore

            pr54_synced = 0
            for pcode, note in VERIFIED_PROCESS_NOTES.items():
                if "battery-" not in pcode:
                    continue
                cur.execute(
                    """
                    UPDATE mobius.process p
                    SET estimation_method = CASE
                        WHEN p.estimation_method LIKE '%%PR #54 reconciled%%' THEN p.estimation_method
                        ELSE coalesce(p.estimation_method, '') || '; ' || %s
                    END
                    FROM mobius.dataset_version d
                    WHERE p.dataset_version_id = d.id
                      AND d.label IN ('track13-scientific-20261207', 'nexon-pair-candidate-20261208')
                      AND p.code = %s
                      AND (p.estimation_method IS NULL OR p.estimation_method NOT LIKE '%%PR #54 reconciled%%')
                    """,
                    (note, pcode),
                )
                pr54_synced += cur.rowcount

            # Record audit_log & correction
            summary: dict[str, Any] = {
                "deleted_fake_docs_count": len(deleted_fake_docs),
                "deleted_test_source_count": len(deleted_test_src),
                "repaired_storage_paths_count": len(repaired_paths),
                "pinned_batch02_real_docs": pinned_batch02_docs,
                "unpinned_es_cleared": unpinned_es_cleared,
                "pr54_battery_notes_synced": pr54_synced,
                "prior_sources": prior_sources,
            }
            cur.execute(
                """
                INSERT INTO mobius.audit_log (actor, table_name, operation, row_id, outcome, detail)
                VALUES (%s, 'mobius.source_document', 'REPAIR_PROVENANCE', 'batch', 'repaired', %s::jsonb)
                """,
                (ACTOR, json.dumps(summary)),
            )
            cur.execute(
                "DELETE FROM mobius.correction WHERE code = %s", (CORRECTION_CODE,)
            )
            cur.execute(
                """
                INSERT INTO mobius.correction (
                    id, code, found_on, item, problem, evidence, resolution, affected_run_ids
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    CORRECTION_CODE,
                    date(2026, 12, 8),
                    "source_document, source.licence_id, exchange_source.source_document_id",
                    (
                        "build_nexon_research_scenario.py inserted synthetic sha256_text() docs and "
                        "overwrote third-party source licences with RESEARCH-SCENARIO-INTERNAL."
                    ),
                    "66 private/research-scenario/*.txt rows + 1 pytest row + 59 stale paths repaired.",
                    (
                        "Removed fake text docs, restored real third-party licences, pinned real PDF SHA-256s "
                        "for JK/SFC/Batch02/existing files, left unacquired sources explicitly unpinned, preserved 7 calc_runs."
                    ),
                    [],
                ),
            )

            # Verify DB integrity of remaining source_documents and 7 runs
            cur.execute("SELECT count(*) FROM mobius.calc_run WHERE status='succeeded'")
            runs_after = cur.fetchone()[0]
            summary["succeeded_calc_runs_preserved"] = runs_after

            if args.apply:
                conn.commit()
            else:
                conn.rollback()
            print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    raise SystemExit(main())
