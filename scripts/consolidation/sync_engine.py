"""Two-tier scientific data synchronization engine between canonical local `mobius`
and shared Supabase `postgres`.

Enforces:
- Indian Copyright Act s.52(1)(a)(i) research fair dealing & s.52(1)(q)(i) statutory rules
  plus EBC v. D.B. Modak separation between uncopyrightable isolated facts and protected
  original expression/compilations/raw binary files.
- Strict separation of internal team research visibility (`mobius_team_researcher` +
  `mobius_private_reader`, identical across all 5 teammates) from public/website runtime
  (`mobius_runtime` / `mobius_app` ONLY, blocked from `mobius_private` and all 13
  non-public internal datasets).
- Explicit non-destructive diff, dry-run/plan, push, pull, and verification operations
  with drift guards, conflict refusal, redacted paths, and immutable history preservation.
"""

from __future__ import annotations

import csv
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from scripts.consolidation.db_utils import (
    PROTECTED_SYSTEM_DBS,
    REPO_ROOT,
    CheckpointStore,
    LocalPgConfig,
    RemotePgConfig,
    compute_record_fingerprint,
    compute_schema_fingerprint,
    local_conn,
    remote_conn,
    sha256_file,
    utc_now_iso,
    validate_pg_ident,
)
from scripts.consolidation.phase_d_e_f import (
    _sanitize_storage_path,
    _strip_tx,
    _verify_role_privileges,
)
from scripts.consolidation.team_access import (
    EQUAL_TEAM_GRANTED_ROLES,
    RUNTIME_LOGIN_ROLE,
    TEAM_HUMAN_ROLES,
    provision_team_and_runtime_roles,
    verify_team_access_parity,
)

INTERNAL_RESEARCH_DATASET_LABELS: tuple[str, ...] = (
    "2026-04-india-v0.1",
    "research-reference-253-20261207",
    "seed-library-20261209-v1",
    "nexon-research-scenario-20261208",
    "nexon-research-scenario-20261208-v2",
    "nexon-research-scenario-20261208-v3",
    "nexon-research-scenario-20261208-v4",
    "nexon-research-scenario-20261209-open-v2",
    "nexon-research-scenario-20261209-open-v3",
    "nexon-research-scenario-20261209-open-v4",
    "nexon-research-scenario-20261209-closure-v1",
    "nexon-research-scenario-20261210-closure-v2",
    "nexon-research-scenario-20261210-closure-v3",
    "nexon-research-scenario-20261210-cutoff-v1",
    "nexon-research-scenario-20261210-cutoff-v2",
)

PUBLIC_CATALOG_LABELS: tuple[str, ...] = (
    "seed-v0.1",
    "seed-v0.2",
    "india-2020-literature-vehicle-reference-v1",
    "track13-scientific-20261207",
    "nexon-pair-candidate-20261208",
    "mobius-unified-20261210-v1",
    "synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad",
)


def classify_dataset_tier(label: str) -> str:
    """Fail-closed dataset tier classification: only curated allowlisted labels are public/runtime-safe."""
    if label in PUBLIC_CATALOG_LABELS:
        return "PUBLIC_OR_OPEN_CATALOG"
    return "INTERNAL_TEAM_RESEARCH_RLS"


def _expected_sync_inventory_counts(
    conn: psycopg.Connection[dict[str, Any]],
    *,
    disclosure_conn: psycopg.Connection[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Derive dynamic dataset, calc_run, and private-evidence expectations from live DB."""
    all_labels = sorted(
        str(r["label"])
        for r in conn.execute("SELECT label FROM mobius.dataset_version ORDER BY label")
    )
    public_labels = [lbl for lbl in all_labels if lbl in PUBLIC_CATALOG_LABELS]
    quarantined_labels = [lbl for lbl in all_labels if lbl not in PUBLIC_CATALOG_LABELS]
    runtime_labels = public_labels
    enforced = False
    if disclosure_conn is not None:
        state = disclosure_conn.execute(
            "SELECT to_regprocedure('mobius.public_dataset_allowed(uuid,boolean)') IS NOT NULL AS enforced"
        ).fetchone()
        enforced = bool(state and state["enforced"])
        if enforced:
            runtime_labels = [
                r["label"]
                for r in disclosure_conn.execute(
                    """SELECT label FROM mobius.dataset_version
                       WHERE mobius.public_dataset_allowed(id, true) ORDER BY label"""
                )
            ]
    total_runs = int(
        (conn.execute("SELECT count(*) AS c FROM mobius.calc_run").fetchone() or {})[
            "c"
        ]
    )
    if enforced and disclosure_conn is not None:
        run_row = disclosure_conn.execute(
            """
            SELECT count(*) AS c FROM mobius.calc_run
            WHERE snapshot->>'disclosure_scope' = 'public'
              AND mobius.public_run_allowed(dataset_version_id, variant_id)
            """
        ).fetchone()
    else:
        run_row = conn.execute(
            """
            SELECT count(*) AS c FROM mobius.calc_run c
            JOIN mobius.dataset_version d ON d.id = c.dataset_version_id
            WHERE d.label = ANY(%s)
            """,
            (runtime_labels,),
        ).fetchone()
    runtime_runs = int((run_row or {})["c"])
    priv_obs = int(
        (
            conn.execute(
                "SELECT count(*) AS c FROM mobius_private.evidence_observation"
            ).fetchone()
            or {}
        )["c"]
    )
    return {
        "all_dataset_labels": all_labels,
        "public_dataset_labels": public_labels,
        "runtime_dataset_labels": runtime_labels,
        "quarantined_dataset_labels": quarantined_labels,
        "total_datasets": len(all_labels),
        "total_runs": total_runs,
        "runtime_runs": runtime_runs,
        "private_evidence_obs": priv_obs,
    }


ALL_SYNCED_MOBIUS_TABLES: tuple[str, ...] = (
    "dataset_version",
    "licence",
    "source",
    "source_document",
    "source_document_link",
    "unit_family",
    "unit",
    "process",
    "exchange",
    "exchange_source",
    "parameter",
    "segment",
    "subcategory",
    "powertrain",
    "category_powertrain",
    "category_profile",
    "category_profile_production",
    "vehicle_variant",
    "vehicle_specification",
    "vehicle_composition",
    "vehicle_product_system",
    "calc_run",
    "result",
    "result_stage",
    "hybrid_result_detail",
    "correction",
    "audit_log",
)

ALL_PRIVATE_SYNC_TABLES_ORDER: tuple[str, ...] = (
    "evidence_source",
    "evidence_source_alias",
    "evidence_coverage",
    "evidence_gap",
    "evidence_observation",
    "evidence_observation_alias",
    "reference_parameter_link",
    "source_decision",
    "vehicle_fact",
    "vehicle_text_fact",
    "maintenance_schedule",
    "research_bundle",
    "research_source",
    "research_scenario",
    "research_mass",
    "research_candidate",
    "nexon_estimate_scenario",
    "nexon_estimate_mass",
)

PATH_LEAK_RE = re.compile(
    r"(^~/|^\\\\\\\\|^[A-Za-z]:\\|/home/|/mnt/|/Users/|data/private/|data/sources/|private/recovered-sources/)"
)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    os.chmod(path, 0o600)


def _norm_val(val: Any) -> Any:
    if isinstance(val, float):
        return float(f"{val:.11g}")
    if isinstance(val, dict):
        return {k: _norm_val(v) for k, v in sorted(val.items())}
    if isinstance(val, list):
        return [_norm_val(v) for v in val]
    return val


def classify_licence_rights(lic: dict[str, Any]) -> dict[str, Any]:
    """Evaluate legal & scientific eligibility on 4 independent dimensions."""
    code = str(lic["code"])
    st = bool(lic["may_store_values"])
    tx = bool(lic["may_transform_values"])
    rv = bool(lic["may_redistribute_values"])
    rd = bool(lic["may_redistribute_documents"])

    if not st:
        tier = "EXCLUDED_STORAGE_FORBIDDEN"
        basis = "Licence prohibits database value storage (may_store_values=false)."
        cloud_internal = False
        team_equal = False
    elif rv and code.startswith(
        (
            "CC-BY",
            "UK-OGL",
            "US-EPA",
            "EIGA",
            "GHGPI",
            "MDPI",
            "NATURE",
            "ELSEVIER-CC",
            "EMBER",
            "JSDEWES",
            "ZENODO",
            "HAO-MDPI",
            "WOLFF",
            "USLCI-PUBLIC",
            "SYNTHETIC",
        )
    ):
        tier = "PUBLIC_AND_INTERNAL_OPEN"
        basis = "Open/public-domain licence (CC-BY/CC0/OGL/explicit open terms)."
        cloud_internal = True
        team_equal = True
    elif (
        rv
        and code.startswith("MOBIUS-SCOPED-GAZETTE")
        or rv
        and code.startswith("MOBIUS-SCOPED-MOEFCC")
    ):
        tier = "PUBLIC_ISOLATED_STATUTORY_FACTS"
        basis = "Indian Copyright Act 1957 s.52(1)(q)(i) official statutory factual values; document PDF withheld."
        cloud_internal = True
        team_equal = True
    elif rv:
        tier = "PUBLIC_ISOLATED_FACT_REVIEWED"
        basis = "Isolated factual values cleared by team review (EBC v. Modak uncopyrightable facts / attribution); PDF withheld if rd=false."
        cloud_internal = True
        team_equal = True
    elif code == "RESEARCH-SCENARIO-INTERNAL":
        tier = "INTERNAL_TEAM_RESEARCH_OWNED"
        basis = "Team-authored modeling assumptions & sensitivity scenarios; shared internal research tier only (not public)."
        cloud_internal = True
        team_equal = True
    elif code == "LOCAL-REFERENCE-FACTS-NO-REDISTRIBUTION":
        tier = "INTERNAL_REFERENCE_RETENTION_NO_TRANSFORM"
        basis = (
            "Indian Copyright Act s.52(1)(a)(i) private research retention & EBC v. Modak isolated facts "
            "(may_store_values=true, may_transform_values=false, may_redistribute_values=false)."
        )
        cloud_internal = True
        team_equal = True
    elif code.startswith(("OEM-", "TATA-")):
        tier = "INTERNAL_TEAM_RESEARCH_OEM_FACTS"
        basis = (
            "EBC v. D.B. Modak (non-copyrightability of isolated physical vehicle specs) & Copyright Act "
            "s.52(1)(a)(i) research fair dealing; zero OEM brochure/manual PDFs shared."
        )
        cloud_internal = True
        team_equal = True
    else:
        tier = "INTERNAL_TEAM_RESEARCH_QUARANTINED"
        basis = (
            "Copyright Act s.52(1)(a)(i) closed-team research citation of isolated scalar parameters/metrics "
            f"({code}); withheld from public web/API & blocked from unreviewed public export."
        )
        cloud_internal = True
        team_equal = True

    return {
        "licence_code": code,
        "may_store_cloud_internal": cloud_internal,
        "may_team_research_equal": team_equal,
        "may_transform_calculations": tx,
        "may_redistribute_public_values": rv,
        "may_redistribute_documents": rd,
        "classification_tier": tier,
        "legal_and_rights_basis": basis,
    }


def _topo_sort_datasets(dvs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {d["id"]: d for d in dvs}
    ordered: list[dict[str, Any]] = []
    seen: set[Any] = set()

    def _visit(dv: dict[str, Any]) -> None:
        if dv["id"] in seen:
            return
        pid = dv.get("parent_id")
        if pid is not None and pid in by_id and pid not in seen:
            _visit(by_id[pid])
        seen.add(dv["id"])
        ordered.append(dv)

    for dv in sorted(dvs, key=lambda x: str(x["label"])):
        _visit(dv)
    return ordered


def _table_pk_cols(
    conn: psycopg.Connection[dict[str, Any]], schema: str, table: str
) -> list[str]:
    rows = conn.execute(
        """
        SELECT a.attname
        FROM pg_index i
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
        JOIN pg_class c ON c.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = %s AND c.relname = %s AND i.indisprimary
        ORDER BY array_position(i.indkey, a.attnum)
        """,
        (schema, table),
    ).fetchall()
    return [str(r["attname"]) for r in rows]


def _col_types(
    conn: psycopg.Connection[dict[str, Any]], schema: str, table: str
) -> dict[str, str]:
    rows = conn.execute(
        """
        SELECT column_name, udt_name, data_type
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        ORDER BY ordinal_position
        """,
        (schema, table),
    ).fetchall()
    out: dict[str, str] = {}
    for r in rows:
        dt = str(r["data_type"])
        udt = str(r["udt_name"])
        if dt == "USER-DEFINED":
            out[str(r["column_name"])] = (
                f"{schema}.{udt}" if udt not in ("citext",) else udt
            )
        else:
            out[str(r["column_name"])] = udt
    return out


def _adapt_param(val: Any, col_type: str) -> Any:
    if isinstance(val, (dict, list)) and col_type in ("jsonb", "json"):
        return json.dumps(val)
    return val


def compute_sync_diff(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    work_dir: Path,
    remote_dsn_override: str | None = None,
) -> dict[str, Any]:
    """Compare local canonical `mobius` vs target Supabase across all tables & licences."""
    work_dir.mkdir(parents=True, exist_ok=True)
    remote_ctx = (
        psycopg.connect(remote_dsn_override, row_factory=dict_row)
        if remote_dsn_override
        else remote_conn(remote_cfg, readonly=True)
    )
    with (
        local_conn(local_cfg, "mobius", readonly=True) as lconn,
        remote_ctx as rconn,
    ):
        if remote_dsn_override:
            rconn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")

        # 1. Rights classification report for all 141 licences
        lic_rows = lconn.execute(
            "SELECT * FROM mobius.licence ORDER BY code"
        ).fetchall()
        rights_rows: list[dict[str, Any]] = []
        src_counts = {
            str(r["code"]): int(r["cnt"])
            for r in lconn.execute(
                "SELECT l.code, count(s.id) AS cnt FROM mobius.licence l "
                "LEFT JOIN mobius.source s ON s.licence_id=l.id GROUP BY l.code"
            )
        }
        for lic in lic_rows:
            c = classify_licence_rights(lic)
            c["source_count"] = src_counts.get(c["licence_code"], 0)
            rights_rows.append(c)
        _write_csv(
            work_dir / "INTERNAL_RESEARCH_ELIGIBILITY.csv",
            [
                "licence_code",
                "source_count",
                "may_store_cloud_internal",
                "may_team_research_equal",
                "may_transform_calculations",
                "may_redistribute_public_values",
                "may_redistribute_documents",
                "classification_tier",
                "legal_and_rights_basis",
            ],
            rights_rows,
        )

        # 2. Check maps & table diffs
        l_lic = {str(r["code"]): r for r in lic_rows}
        r_lic = {
            str(r["code"]): r for r in rconn.execute("SELECT * FROM mobius.licence")
        }
        lic_conflicts: list[str] = []
        for code in sorted(set(l_lic) & set(r_lic)):
            for flag in (
                "may_store_values",
                "may_transform_values",
                "may_redistribute_values",
                "may_redistribute_documents",
            ):
                if bool(l_lic[code][flag]) != bool(r_lic[code][flag]):
                    lic_conflicts.append(f"{code}.{flag}")
        if lic_conflicts:
            raise RuntimeError(f"Licence conflict detected across DBs: {lic_conflicts}")

        diff_rows: list[dict[str, Any]] = []
        manifest_rows: list[dict[str, Any]] = []
        exclusion_rows: list[dict[str, Any]] = []
        table_summary: list[dict[str, Any]] = []

        # Compare mobius.*
        for tbl in ALL_SYNCED_MOBIUS_TABLES:
            pk_cols = _table_pk_cols(lconn, "mobius", tbl)
            order = ", ".join(pk_cols)
            l_rows = lconn.execute(
                f"SELECT * FROM mobius.{tbl} ORDER BY {order}"
            ).fetchall()
            r_exists = (
                rconn.execute(
                    "SELECT to_regclass(%s) AS t", (f"mobius.{tbl}",)
                ).fetchone()
                or {}
            )["t"] is not None
            r_rows = (
                rconn.execute(f"SELECT * FROM mobius.{tbl} ORDER BY {order}").fetchall()
                if r_exists
                else []
            )
            l_by_pk = {tuple(str(r[c]) for c in pk_cols): r for r in l_rows}
            r_by_pk = {tuple(str(r[c]) for c in pk_cols): r for r in r_rows}
            shared = len(set(l_by_pk) & set(r_by_pk))
            l_only = len(l_by_pk) - shared
            r_only = len(r_by_pk) - shared
            table_summary.append(
                {
                    "table": f"mobius.{tbl}",
                    "local_count": len(l_rows),
                    "remote_count": len(r_rows),
                    "shared_pk": shared,
                    "local_only_pk": l_only,
                    "remote_only_pk": r_only,
                }
            )
            if l_only > 0 or r_only > 0:
                diff_rows.append(
                    {
                        "schema": "mobius",
                        "table": tbl,
                        "local_rows": len(l_rows),
                        "remote_rows": len(r_rows),
                        "shared_pk": shared,
                        "local_only_pk": l_only,
                        "remote_only_pk": r_only,
                        "disposition": (
                            "EQUIVALENT_REMAPPED_PK"
                            if tbl in ("licence", "source", "source_document")
                            and l_only == r_only
                            else "ELIGIBLE_INCREMENTAL_SYNC"
                        ),
                    }
                )
            else:
                diff_rows.append(
                    {
                        "schema": "mobius",
                        "table": tbl,
                        "local_rows": len(l_rows),
                        "remote_rows": len(r_rows),
                        "shared_pk": shared,
                        "local_only_pk": 0,
                        "remote_only_pk": 0,
                        "disposition": "IDENTICAL_ROW_COUNT",
                    }
                )

        # Compare mobius_private.*
        for tbl in ALL_PRIVATE_SYNC_TABLES_ORDER:
            l_cnt = int(
                (
                    lconn.execute(
                        f"SELECT count(*) AS c FROM mobius_private.{tbl}"
                    ).fetchone()
                    or {}
                )["c"]
            )
            r_exists = (
                rconn.execute(
                    "SELECT to_regclass(%s) AS t", (f"mobius_private.{tbl}",)
                ).fetchone()
                or {}
            )["t"] is not None
            r_cnt = (
                int(
                    (
                        rconn.execute(
                            f"SELECT count(*) AS c FROM mobius_private.{tbl}"
                        ).fetchone()
                        or {}
                    )["c"]
                )
                if r_exists
                else 0
            )
            table_summary.append(
                {
                    "table": f"mobius_private.{tbl}",
                    "local_count": l_cnt,
                    "remote_count": r_cnt,
                    "shared_pk": min(l_cnt, r_cnt) if r_exists else 0,
                    "local_only_pk": max(0, l_cnt - r_cnt),
                    "remote_only_pk": 0,
                }
            )
            diff_rows.append(
                {
                    "schema": "mobius_private",
                    "table": tbl,
                    "local_rows": l_cnt,
                    "remote_rows": r_cnt,
                    "shared_pk": min(l_cnt, r_cnt) if r_exists else 0,
                    "local_only_pk": max(0, l_cnt - r_cnt),
                    "remote_only_pk": 0,
                    "disposition": "ELIGIBLE_INTERNAL_PRIVATE_SYNC"
                    if r_exists
                    else "MISSING_DDL_AND_INTERNAL_SYNC",
                }
            )
            if l_cnt > r_cnt:
                manifest_rows.append(
                    {
                        "target_tier": "INTERNAL_PRIVATE_READONLY",
                        "entity": f"mobius_private.{tbl}",
                        "identifier": "all_rows",
                        "rows_to_sync": l_cnt - r_cnt,
                        "action": "CREATE_IF_MISSING_AND_INSERT",
                    }
                )

        # Dataset sync manifest & scientific update summary
        l_dvs = lconn.execute(
            "SELECT * FROM mobius.dataset_version ORDER BY label"
        ).fetchall()
        r_dv_labels = {
            str(r["label"])
            for r in rconn.execute("SELECT label FROM mobius.dataset_version")
        }
        for dv in l_dvs:
            lbl = str(dv["label"])
            tier = classify_dataset_tier(lbl)
            if lbl not in r_dv_labels:
                manifest_rows.append(
                    {
                        "target_tier": tier,
                        "entity": "mobius.dataset_version",
                        "identifier": lbl,
                        "rows_to_sync": 1,
                        "action": "SYNC_DATASET_AND_GRAPH",
                    }
                )

        # Shared audit/spec upgrades
        manifest_rows.extend(
            [
                {
                    "target_tier": "INTERNAL_TEAM_RESEARCH_RLS",
                    "entity": "mobius.calc_run (v3 recovered)",
                    "identifier": "nexon-research-scenario-20261208-v3",
                    "rows_to_sync": 8,
                    "action": "SYNC_RECOVERED_RUNS_AND_RESULTS",
                },
                {
                    "target_tier": "INTERNAL_TEAM_RESEARCH_RLS",
                    "entity": "mobius.parameter (audit upgrades)",
                    "identifier": "research-reference-253-20261207",
                    "rows_to_sync": 68,
                    "action": "UPGRADE_VERIFICATION_AND_LOCATORS",
                },
                {
                    "target_tier": "INTERNAL_TEAM_RESEARCH_RLS",
                    "entity": "mobius.vehicle_variant (kerb + use_profile)",
                    "identifier": "2026-04-india-v0.1",
                    "rows_to_sync": 18,
                    "action": "UPGRADE_MISSING_KERB_AND_JSON_PROFILE",
                },
                {
                    "target_tier": "INTERNAL_TEAM_RESEARCH_RLS",
                    "entity": "mobius.vehicle_specification",
                    "identifier": "2026-04-india-v0.1",
                    "rows_to_sync": 20,
                    "action": "INSERT_MISSING_LOCAL_REF_SPECS",
                },
                {
                    "target_tier": "SHARED_REFERENCE_METADATA",
                    "entity": "mobius.category_profile",
                    "identifier": "all_subcategories",
                    "rows_to_sync": 97,
                    "action": "INSERT_MISSING_PROFILES",
                },
                {
                    "target_tier": "SHARED_GOVERNANCE",
                    "entity": "mobius.source_document_link",
                    "identifier": "shared_identical_edition",
                    "rows_to_sync": 10,
                    "action": "INSERT_MISSING_LINKS",
                },
                {
                    "target_tier": "SHARED_GOVERNANCE",
                    "entity": "mobius.correction",
                    "identifier": "AUDIT-2026-*",
                    "rows_to_sync": 3,
                    "action": "INSERT_CORRECTIONS",
                },
                {
                    "target_tier": "INTERNAL_TEAM_RESEARCH_RLS",
                    "entity": "mobius.audit_log",
                    "identifier": "audit_trail",
                    "rows_to_sync": 64,
                    "action": "INSERT_AUDIT_TRAIL",
                },
            ]
        )

        # Exact exclusions: raw local file paths & restricted off-DB binary source files
        for sd in lconn.execute(
            """
            SELECT sd.id::text, s.citation_key, l.code AS licence_code,
                   l.may_redistribute_documents, sd.storage_path, sd.sha256
            FROM mobius.source_document sd
            JOIN mobius.source s ON s.id = sd.source_id
            JOIN mobius.licence l ON l.id = s.licence_id
            ORDER BY s.citation_key
            """
        ):
            sp = str(sd["storage_path"] or "")
            if PATH_LEAK_RE.search(sp):
                exclusion_rows.append(
                    {
                        "entity_type": "mobius.source_document.storage_path",
                        "identifier": f"{sd['citation_key']}:{sd['id']}",
                        "licence_code": sd["licence_code"],
                        "reason": "Local workstation/archive path excluded verbatim; normalized to sanitized://<leaf> on Supabase",
                        "local_retained": sp,
                    }
                )
            if not bool(sd["may_redistribute_documents"]):
                exclusion_rows.append(
                    {
                        "entity_type": "off_db_source_document_binary",
                        "identifier": f"{sd['citation_key']}:{sd['sha256']}",
                        "licence_code": sd["licence_code"],
                        "reason": "may_redistribute_documents=false; raw PDF/XLSX binary never uploaded to Supabase cloud",
                        "local_retained": sp,
                    }
                )
        for lic in lic_rows:
            code = str(lic["code"])
            if code in (
                "USLCI-PROCESS-REVIEW-PENDING",
                "CORPORATE-ESG-REPORT",
                "GIZ-FREIGHT-REPORT",
                "TATA-ANNUAL-REPORT",
            ):
                exclusion_rows.append(
                    {
                        "entity_type": "metadata_only_non_redistributable_licence",
                        "identifier": code,
                        "licence_code": code,
                        "reason": f"Unreferenced pending/held licence (0 attached process/result rows; {lic['notes'] or 'review pending'})",
                        "local_retained": "mobius.licence metadata only",
                    }
                )

        _write_csv(
            work_dir / "LOCAL_REMOTE_RECORD_DIFF.csv",
            [
                "schema",
                "table",
                "local_rows",
                "remote_rows",
                "shared_pk",
                "local_only_pk",
                "remote_only_pk",
                "disposition",
            ],
            diff_rows,
        )
        _write_csv(
            work_dir / "SUPABASE_SYNC_MANIFEST.csv",
            ["target_tier", "entity", "identifier", "rows_to_sync", "action"],
            manifest_rows,
        )
        _write_csv(
            work_dir / "REMAINING_SYNC_EXCLUSIONS.csv",
            ["entity_type", "identifier", "licence_code", "reason", "local_retained"],
            exclusion_rows,
        )

    return {
        "compared_at": utc_now_iso(),
        "licences_audited": len(lic_rows),
        "tables_compared": len(table_summary),
        "sync_manifest_entries": len(manifest_rows),
        "exclusion_entries": len(exclusion_rows),
        "table_summary": table_summary,
    }


def _build_remote_id_maps(
    lconn: psycopg.Connection[dict[str, Any]],
    rconn: psycopg.Connection[dict[str, Any]],
) -> tuple[dict[Any, Any], dict[Any, Any], dict[Any, Any]]:
    """Map local licence/source/source_document UUIDs cleanly to existing remote UUIDs or insert missing."""
    lic_map: dict[Any, Any] = {}
    r_lic = {str(r["code"]): r for r in rconn.execute("SELECT * FROM mobius.licence")}
    for lic in lconn.execute("SELECT * FROM mobius.licence ORDER BY code"):
        code = str(lic["code"])
        if code in r_lic:
            for flag in (
                "may_store_values",
                "may_transform_values",
                "may_redistribute_values",
                "may_redistribute_documents",
            ):
                if bool(lic[flag]) != bool(r_lic[code][flag]):
                    raise RuntimeError(
                        f"Refusing silent overwrite on licence {code}.{flag}"
                    )
            lic_map[lic["id"]] = r_lic[code]["id"]
        else:
            rconn.execute(
                """
                INSERT INTO mobius.licence (
                    id, code, original_licence, may_store_values, may_transform_values,
                    may_redistribute_values, may_redistribute_documents, attribution, reviewed_on, notes
                ) VALUES (
                    %(id)s, %(code)s, %(original_licence)s, %(may_store_values)s,
                    %(may_transform_values)s, %(may_redistribute_values)s,
                    %(may_redistribute_documents)s, %(attribution)s, %(reviewed_on)s, %(notes)s
                )
                """,
                lic,
            )
            lic_map[lic["id"]] = lic["id"]

    src_map: dict[Any, Any] = {}
    r_src = {
        str(r["citation_key"]): r for r in rconn.execute("SELECT * FROM mobius.source")
    }
    for src in lconn.execute("SELECT * FROM mobius.source ORDER BY citation_key"):
        ck = str(src["citation_key"])
        mapped_lic = lic_map[src["licence_id"]]
        if ck in r_src:
            src_map[src["id"]] = r_src[ck]["id"]
            if r_src[ck]["licence_id"] != mapped_lic:
                raise RuntimeError(f"Source {ck} licence mismatch: local vs remote")
        else:
            rconn.execute(
                """
                INSERT INTO mobius.source (
                    id, citation_key, title, publisher, source_type, edition,
                    published_on, url, doi, licence_id, accessed_on, created_at
                ) VALUES (
                    %(id)s, %(citation_key)s, %(title)s, %(publisher)s, %(source_type)s::mobius.source_type,
                    %(edition)s, %(published_on)s, %(url)s, %(doi)s, %(licence_id)s,
                    %(accessed_on)s, %(created_at)s
                )
                """,
                {**src, "licence_id": mapped_lic},
            )
            src_map[src["id"]] = src["id"]

    doc_map: dict[Any, Any] = {}
    r_docs = {
        (r["source_id"], str(r["sha256"])): r["id"]
        for r in rconn.execute(
            "SELECT id, source_id, sha256 FROM mobius.source_document"
        )
    }
    for sd in lconn.execute("SELECT * FROM mobius.source_document ORDER BY id"):
        ms = src_map[sd["source_id"]]
        key = (ms, str(sd["sha256"]))
        if key in r_docs:
            doc_map[sd["id"]] = r_docs[key]
        else:
            clean_path = _sanitize_storage_path(sd["storage_path"])
            rconn.execute(
                """
                INSERT INTO mobius.source_document (
                    id, source_id, sha256, storage_path, media_type, preserved_on
                ) VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    sd["id"],
                    ms,
                    sd["sha256"],
                    clean_path,
                    sd["media_type"],
                    sd["preserved_on"],
                ),
            )
            doc_map[sd["id"]] = sd["id"]

    return lic_map, src_map, doc_map


def _exec_batch(
    rconn: psycopg.Connection[dict[str, Any]],
    stmt: str,
    rows: list[Any],
    *,
    chunk_size: int = 500,
) -> int:
    """Execute a parametrized INSERT/UPDATE statement in pipelined chunks."""
    if not rows:
        return 0
    total = 0
    with rconn.cursor() as cur:
        for i in range(0, len(rows), chunk_size):
            batch = rows[i : i + chunk_size]
            cur.executemany(stmt, batch)
            if cur.rowcount >= 0:
                total += cur.rowcount
            else:
                total += len(batch)
    return total


def _sync_dataset_graph_idpreserving(
    lconn: psycopg.Connection[dict[str, Any]],
    rconn: psycopg.Connection[dict[str, Any]],
    dv_row: dict[str, Any],
    src_map: dict[Any, Any],
    doc_map: dict[Any, Any],
    *,
    doc_owners: dict[Any, Any] | None = None,
    src_first_doc: dict[Any, Any] | None = None,
    quarantine_policy_sql: str | None = None,
) -> dict[str, int]:
    """Copy a complete local-only dataset_version (and its child graph) keeping original PKs."""
    dv_id = dv_row["id"]
    original_status = str(dv_row["status"])
    counts: dict[str, int] = {
        "unit_families": 0,
        "units": 0,
        "processes": 0,
        "exchanges": 0,
        "exchange_sources": 0,
        "parameters": 0,
        "variants": 0,
        "specifications": 0,
        "compositions": 0,
        "product_systems": 0,
        "runs": 0,
        "results": 0,
        "result_stages": 0,
    }

    if not rconn.execute(
        "SELECT 1 FROM mobius.dataset_version WHERE id = %s", (dv_id,)
    ).fetchone():
        rconn.execute(
            """
            INSERT INTO mobius.dataset_version (
                id, label, status, parent_id, change_log, created_at, is_synthetic, research_reference_only
            ) VALUES (%s, %s, 'draft', %s, %s, %s, %s, %s)
            """,
            (
                dv_id,
                dv_row["label"],
                dv_row["parent_id"],
                dv_row["change_log"],
                dv_row["created_at"],
                dv_row["is_synthetic"],
                dv_row["research_reference_only"],
            ),
        )

    if doc_owners is None or src_first_doc is None:
        doc_owners = {}
        src_first_doc = {}
        for r in rconn.execute(
            "SELECT id, source_id FROM mobius.source_document ORDER BY id"
        ):
            doc_owners[r["id"]] = r["source_id"]
            src_first_doc.setdefault(r["source_id"], r["id"])

    uf_rows = lconn.execute(
        "SELECT * FROM mobius.unit_family WHERE dataset_version_id = %s ORDER BY code",
        (dv_id,),
    ).fetchall()
    counts["unit_families"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit)
        VALUES (%(id)s, %(dataset_version_id)s, %(code)s, %(reference_unit)s)
        ON CONFLICT (id) DO NOTHING
        """,
        uf_rows,
    )

    u_rows = lconn.execute(
        "SELECT * FROM mobius.unit WHERE dataset_version_id = %s ORDER BY symbol",
        (dv_id,),
    ).fetchall()
    counts["units"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.unit (id, dataset_version_id, family_id, symbol, factor_to_reference)
        VALUES (%(id)s, %(dataset_version_id)s, %(family_id)s, %(symbol)s, %(factor_to_reference)s)
        ON CONFLICT (id) DO NOTHING
        """,
        u_rows,
    )

    pr_rows = [
        {
            **pr,
            "publication_status": (
                "reviewed"
                if pr["publication_status"] == "published"
                else pr["publication_status"]
            ),
            "allocation": json.dumps(pr["allocation"])
            if pr["allocation"] is not None
            else None,
        }
        for pr in lconn.execute(
            "SELECT * FROM mobius.process WHERE dataset_version_id = %s ORDER BY code",
            (dv_id,),
        )
    ]
    counts["processes"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.process (
            id, dataset_version_id, code, name, stage, boundary, gas_basis,
            gwp_set, embeds_electricity, geography, reference_year, source_type,
            verification, origin, origin_geography, origin_year, transformation,
            transformation_note, estimation_basis, estimation_method, publication_status,
            allocation, reference_period, import_basis, curated_by, reviewed_by, reviewed_at
        ) VALUES (
            %(id)s, %(dataset_version_id)s, %(code)s, %(name)s,
            %(stage)s::mobius.lca_stage, %(boundary)s::mobius.boundary_tag,
            %(gas_basis)s::mobius.gas_basis, %(gwp_set)s, %(embeds_electricity)s,
            %(geography)s, %(reference_year)s, %(source_type)s::mobius.source_type,
            %(verification)s::mobius.verification, %(origin)s::mobius.origin,
            %(origin_geography)s, %(origin_year)s, %(transformation)s::mobius.transformation,
            %(transformation_note)s, %(estimation_basis)s::mobius.estimation_basis,
            %(estimation_method)s, %(publication_status)s::mobius.publication_status,
            %(allocation)s::jsonb, %(reference_period)s,
            %(import_basis)s::mobius.import_basis, %(curated_by)s,
            %(reviewed_by)s, %(reviewed_at)s
        ) ON CONFLICT (id) DO NOTHING
        """,
        pr_rows,
    )

    exs = lconn.execute(
        """
        SELECT e.* FROM mobius.exchange e
        JOIN mobius.process p ON p.id = e.process_id
        WHERE p.dataset_version_id = %s
        ORDER BY (e.provider_id IS NOT NULL), e.id
        """,
        (dv_id,),
    ).fetchall()
    counts["exchanges"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.exchange (
            id, process_id, direction, flow_code, is_reference, is_elementary,
            amount, unit_id, provider_id, is_cutoff, cutoff_reason,
            required_boundary_tag, credit_kind, credit_evidence
        ) VALUES (
            %(id)s, %(process_id)s, %(direction)s::mobius.exchange_direction,
            %(flow_code)s, %(is_reference)s, %(is_elementary)s,
            %(amount)s, %(unit_id)s, %(provider_id)s, %(is_cutoff)s, %(cutoff_reason)s,
            %(required_boundary_tag)s::mobius.boundary_tag,
            %(credit_kind)s, %(credit_evidence)s
        ) ON CONFLICT (id) DO NOTHING
        """,
        exs,
    )

    es_rows: list[dict[str, Any]] = []
    for es in lconn.execute(
        """
        SELECT es.* FROM mobius.exchange_source es
        JOIN mobius.exchange e ON e.id = es.exchange_id
        JOIN mobius.process p ON p.id = e.process_id
        WHERE p.dataset_version_id = %s
        ORDER BY es.exchange_id, es.source_id, es.role
        """,
        (dv_id,),
    ):
        mapped_sid = src_map[es["source_id"]]
        mapped_did = (
            doc_map.get(es["source_document_id"]) if es["source_document_id"] else None
        )
        if mapped_did is not None and doc_owners.get(mapped_did) != mapped_sid:
            mapped_did = src_first_doc.get(mapped_sid)
        es_rows.append(
            {**es, "source_id": mapped_sid, "source_document_id": mapped_did}
        )
    counts["exchange_sources"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.exchange_source (
            exchange_id, source_id, role, attribution_weight, locator,
            source_document_id, reported_value, reported_unit, rejection_reason
        ) VALUES (
            %(exchange_id)s, %(source_id)s, %(role)s::mobius.source_role,
            %(attribution_weight)s, %(locator)s, %(source_document_id)s,
            %(reported_value)s, %(reported_unit)s, %(rejection_reason)s
        ) ON CONFLICT (exchange_id, source_id, role) DO NOTHING
        """,
        es_rows,
    )

    pm_rows = [
        {
            **pm,
            "synthetic_range_exception": pm.get("synthetic_range_exception"),
            "source_id": src_map[pm["source_id"]] if pm["source_id"] else None,
            "publication_status": (
                "reviewed"
                if pm["publication_status"] == "published"
                else pm["publication_status"]
            ),
        }
        for pm in lconn.execute(
            "SELECT * FROM mobius.parameter WHERE dataset_version_id = %s ORDER BY code",
            (dv_id,),
        )
    ]
    # Older destinations still support normal rows. A marked exception must be
    # preserved through the receiving database's curator guard, or the copy fails.
    has_exceptions = any(pm["synthetic_range_exception"] is not None for pm in pm_rows)
    exception_column = ", synthetic_range_exception" if has_exceptions else ""
    exception_value = ", %(synthetic_range_exception)s" if has_exceptions else ""
    counts["parameters"] = _exec_batch(
        rconn,
        f"""
        INSERT INTO mobius.parameter (
            id, dataset_version_id, code, description, unit_symbol,
            base_value, low_value, high_value, distribution, source_id,
            locator, assumption_note, publication_status, reference_period,
            verification, curated_by, reviewed_by, reviewed_at,
            source_type, origin, transformation, estimation_basis{exception_column}
        ) VALUES (
            %(id)s, %(dataset_version_id)s, %(code)s, %(description)s,
            %(unit_symbol)s, %(base_value)s, %(low_value)s, %(high_value)s,
            %(distribution)s, %(source_id)s, %(locator)s, %(assumption_note)s,
            %(publication_status)s::mobius.publication_status, %(reference_period)s,
            %(verification)s::mobius.verification, %(curated_by)s,
            %(reviewed_by)s, %(reviewed_at)s, %(source_type)s::mobius.source_type,
            %(origin)s::mobius.origin, %(transformation)s::mobius.transformation,
            %(estimation_basis)s::mobius.estimation_basis{exception_value}
        ) ON CONFLICT (id) DO NOTHING
        """,
        pm_rows,
    )

    vv_rows = [
        {**vv, "source_id": src_map[vv["source_id"]] if vv["source_id"] else None}
        for vv in lconn.execute(
            "SELECT * FROM mobius.vehicle_variant WHERE dataset_version_id = %s ORDER BY id",
            (dv_id,),
        )
    ]
    counts["variants"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.vehicle_variant (
            id, dataset_version_id, subcategory_code, powertrain_code, sub_type,
            model, variant, model_year, kerb_weight_kg, use_profile,
            make, source_id, source_locator, draft_data_status
        ) VALUES (
            %(id)s, %(dataset_version_id)s, %(subcategory_code)s, %(powertrain_code)s,
            %(sub_type)s, %(model)s, %(variant)s, %(model_year)s,
            %(kerb_weight_kg)s, %(use_profile)s, %(make)s, %(source_id)s,
            %(source_locator)s, %(draft_data_status)s
        ) ON CONFLICT (id) DO NOTHING
        """,
        vv_rows,
    )

    sp_rows = [
        {
            **sp,
            "source_id": src_map[sp["source_id"]] if sp["source_id"] else None,
            "quality": json.dumps(sp["quality"]),
        }
        for sp in lconn.execute(
            """
            SELECT vs.* FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
            WHERE vv.dataset_version_id = %s ORDER BY vs.id
            """,
            (dv_id,),
        )
    ]
    counts["specifications"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.vehicle_specification (
            id, variant_id, code, value, unit_symbol, source_id,
            locator, assumption_note, quality, evidence_class,
            source_observation_status, derivation_status,
            evidence_grade, legacy_classification_exempt
        ) VALUES (
            %(id)s, %(variant_id)s, %(code)s, %(value)s, %(unit_symbol)s,
            %(source_id)s, %(locator)s, %(assumption_note)s,
            %(quality)s::jsonb, %(evidence_class)s,
            %(source_observation_status)s, %(derivation_status)s,
            %(evidence_grade)s, %(legacy_classification_exempt)s
        ) ON CONFLICT (id) DO NOTHING
        """,
        sp_rows,
    )

    vc_rows = [
        {**vc, "source_id": src_map[vc["source_id"]] if vc["source_id"] else None}
        for vc in lconn.execute(
            """
            SELECT vc.* FROM mobius.vehicle_composition vc
            JOIN mobius.vehicle_variant vv ON vv.id = vc.variant_id
            WHERE vv.dataset_version_id = %s ORDER BY vc.id
            """,
            (dv_id,),
        )
    ]
    counts["compositions"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.vehicle_composition (
            id, variant_id, material_process_id, component, mass_kg,
            mass_low_kg, mass_high_kg, basis, origin, method_note,
            source_id, locator
        ) VALUES (
            %(id)s, %(variant_id)s, %(material_process_id)s, %(component)s,
            %(mass_kg)s, %(mass_low_kg)s, %(mass_high_kg)s,
            %(basis)s::mobius.estimation_basis, %(origin)s::mobius.origin,
            %(method_note)s, %(source_id)s, %(locator)s
        ) ON CONFLICT (id) DO NOTHING
        """,
        vc_rows,
    )

    ps_rows = lconn.execute(
        """
        SELECT ps.* FROM mobius.vehicle_product_system ps
        JOIN mobius.vehicle_variant vv ON vv.id = ps.variant_id
        WHERE vv.dataset_version_id = %s ORDER BY ps.variant_id
        """,
        (dv_id,),
    ).fetchall()
    counts["product_systems"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.vehicle_product_system (
            variant_id, engine, engine_version, model_ref,
            boundary, characterisation, synthetic, model_content_sha256
        ) VALUES (
            %(variant_id)s, %(engine)s::mobius.engine_kind, %(engine_version)s,
            %(model_ref)s, %(boundary)s, %(characterisation)s,
            %(synthetic)s, %(model_content_sha256)s
        ) ON CONFLICT (variant_id) DO NOTHING
        """,
        ps_rows,
    )

    r_run_ids = {
        r["id"]
        for r in rconn.execute(
            "SELECT id FROM mobius.calc_run WHERE dataset_version_id = %s",
            (dv_id,),
        )
    }
    cr_rows = [
        {
            **cr,
            "snapshot": json.dumps(cr["snapshot"]),
            "error": json.dumps(cr["error"]) if cr["error"] is not None else None,
        }
        for cr in lconn.execute(
            "SELECT * FROM mobius.calc_run WHERE dataset_version_id = %s ORDER BY created_at, id",
            (dv_id,),
        )
        if cr["id"] not in r_run_ids
    ]
    counts["runs"] = _exec_batch(
        rconn,
        """
        INSERT INTO mobius.calc_run (
            id, dataset_version_id, variant_id, snapshot, snapshot_hash,
            engine, status, error, created_at, finished_at,
            worker_token, claimed_at, lease_until, attempt_count
        ) VALUES (
            %(id)s, %(dataset_version_id)s, %(variant_id)s, %(snapshot)s::jsonb,
            %(snapshot_hash)s, %(engine)s::mobius.engine_kind,
            %(status)s::mobius.run_status, %(error)s::jsonb, %(created_at)s, %(finished_at)s,
            %(worker_token)s, %(claimed_at)s, %(lease_until)s, %(attempt_count)s
        ) ON CONFLICT (id) DO NOTHING
        """,
        cr_rows,
    )
    if cr_rows:
        run_ids = [cr["id"] for cr in cr_rows]
        res_rows = [
            {
                **rrow,
                "quality_shares": json.dumps(rrow["quality_shares"]),
                "payload": json.dumps(rrow["payload"])
                if rrow["payload"] is not None
                else None,
                "process_contributions": (
                    json.dumps(rrow["process_contributions"])
                    if rrow["process_contributions"] is not None
                    else None
                ),
            }
            for rrow in lconn.execute(
                "SELECT * FROM mobius.result WHERE run_id = ANY(%s) ORDER BY created_at, id",
                (run_ids,),
            )
        ]
        counts["results"] = _exec_batch(
            rconn,
            """
            INSERT INTO mobius.result (
                id, run_id, total_kg_co2e, eol_credit_kg_co2e,
                quality_shares, created_at, payload, process_contributions
            ) VALUES (
                %(id)s, %(run_id)s, %(total_kg_co2e)s, %(eol_credit_kg_co2e)s,
                %(quality_shares)s::jsonb, %(created_at)s,
                %(payload)s::jsonb, %(process_contributions)s::jsonb
            ) ON CONFLICT (id) DO NOTHING
            """,
            res_rows,
        )
        if res_rows:
            res_ids = [r["id"] for r in res_rows]
            st_rows = lconn.execute(
                "SELECT * FROM mobius.result_stage WHERE result_id = ANY(%s) ORDER BY result_id, stage",
                (res_ids,),
            ).fetchall()
            counts["result_stages"] = _exec_batch(
                rconn,
                """
                INSERT INTO mobius.result_stage (result_id, stage, kg_co2e)
                VALUES (%(result_id)s, %(stage)s::mobius.lca_stage, %(kg_co2e)s)
                ON CONFLICT (result_id, stage) DO NOTHING
                """,
                st_rows,
            )

    if original_status in {"published", "retired"}:
        if (
            quarantine_policy_sql
            and rconn.execute(
                "SELECT to_regprocedure('mobius_private.trg_publication_stamp_guard()') IS NOT NULL AS enforced"
            ).fetchone()["enforced"]
        ):
            rconn.execute(_strip_tx(quarantine_policy_sql))
        rconn.execute(
            "UPDATE mobius.dataset_version SET status = 'published', published_at = %s, published_by = %s WHERE id = %s",
            (dv_row["published_at"], dv_row["published_by"], dv_id),
        )
        if original_status == "retired":
            rconn.execute(
                "UPDATE mobius.dataset_version SET status = 'retired' WHERE id = %s",
                (dv_id,),
            )
    return counts


def execute_sync_push(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    work_dir: Path,
    checkpoint: CheckpointStore,
    authorize_sync: bool,
    dry_run: bool = False,
    confirm_remote_schema_sha: str | None = None,
    confirm_remote_record_sha: str | None = None,
    remote_dsn_override: str | None = None,
    approval_manifest: Path | None = None,
    authorized_plan_sha256: str | None = None,
) -> dict[str, Any]:
    """Preview changes; refuse writes until every outgoing row has scope approval.

    The legacy copier selects entire private tables and dataset graphs.  A remote
    fingerprint or ``--authorize-sync`` cannot establish redistribution rights.
    Keep this entrypoint closed until a row-level, dependency-complete approval
    manifest and matching selective copier are implemented and reviewed.
    """
    if not authorize_sync and not dry_run:
        raise RuntimeError(
            "Refusing sync push without --authorize-sync (use --dry-run to preview)."
        )

    if approval_manifest is not None:
        if remote_dsn_override and not dry_run:
            raise RuntimeError(
                "Selective production writes require configured destination, not DSN override"
            )
        from scripts.consolidation.selective_sync import transfer

        manifest = json.loads(approval_manifest.read_text(encoding="utf-8"))
        if not manifest.get("rows"):
            return {"selected": 0, "inserted": 0, "dry_run": dry_run}
        remote_ctx = (
            psycopg.connect(remote_dsn_override, row_factory=dict_row)
            if remote_dsn_override
            else remote_conn(remote_cfg, readonly=dry_run)
        )
        with (
            local_conn(local_cfg, "mobius", readonly=True) as lconn,
            remote_ctx as rconn,
        ):
            return transfer(
                lconn,
                rconn,
                manifest,
                destination=remote_cfg.project_ref() or remote_cfg.host,
                execute=not dry_run,
                authorized_digest=authorized_plan_sha256,
            )

    if not dry_run:
        raise RuntimeError(
            "Refusing unscoped sync push: outgoing private rows and dependency "
            "graphs lack a reviewed cloud-scope manifest and selective copier. "
            "--authorize-sync and remote fingerprints do not grant cloud rights."
        )

    diff_summary = compute_sync_diff(
        local_cfg=local_cfg,
        remote_cfg=remote_cfg,
        work_dir=work_dir,
        remote_dsn_override=remote_dsn_override,
    )

    if dry_run:
        return {"dry_run": True, "diff_summary": diff_summary}

    remote_ctx = (
        psycopg.connect(remote_dsn_override, row_factory=dict_row)
        if remote_dsn_override
        else remote_conn(remote_cfg, readonly=False)
    )
    mig_0025 = (
        REPO_ROOT / "db/migrations/0025_shared_private_research_tables.sql"
    ).read_text(encoding="utf-8")
    roles_sql = (REPO_ROOT / "db/security/least_privilege_roles.sql").read_text(
        encoding="utf-8"
    )
    quar_sql = (REPO_ROOT / "db/security/supabase_quarantine_rls.sql").read_text(
        encoding="utf-8"
    )

    applied: dict[str, Any] = {
        "synced_at": utc_now_iso(),
        "dry_run": False,
        "datasets_copied": {},
    }
    with (
        local_conn(local_cfg, "mobius", readonly=True) as lconn,
        remote_ctx as rconn,
    ):
        with rconn.cursor() as rcur:
            live_sch = compute_schema_fingerprint(rcur)["schema_fingerprint_sha256"]
            live_rec = compute_record_fingerprint(rcur)["record_fingerprint_sha256"]
        if confirm_remote_schema_sha and live_sch != confirm_remote_schema_sha:
            raise RuntimeError(
                f"Remote schema drift detected: expected {confirm_remote_schema_sha}, got {live_sch}"
            )
        if confirm_remote_record_sha and live_rec != confirm_remote_record_sha:
            raise RuntimeError(
                f"Remote record drift detected: expected {confirm_remote_record_sha}, got {live_rec}"
            )

        # 1. Apply 0025 DDL cleanly to ensure all 18 mobius_private tables exist
        rconn.execute(_strip_tx(mig_0025))
        rconn.commit()

        # 2. Sync licences, sources, source_documents, links, category_profile, correction
        _, src_map, doc_map = _build_remote_id_maps(lconn, rconn)

        sdl_added = 0
        r_sdl_nat = {
            (r["source_id"], r["source_document_id"], str(r["association_kind"]))
            for r in rconn.execute(
                "SELECT source_id, source_document_id, association_kind FROM mobius.source_document_link"
            )
        }
        for sdl in lconn.execute(
            "SELECT * FROM mobius.source_document_link ORDER BY created_at, id"
        ):
            ms = src_map[sdl["source_id"]]
            md = doc_map[sdl["source_document_id"]]
            nk = (ms, md, str(sdl["association_kind"]))
            if nk not in r_sdl_nat:
                rconn.execute(
                    """
                    INSERT INTO mobius.source_document_link (
                        id, source_id, source_document_id, association_kind, note, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        sdl["id"],
                        ms,
                        md,
                        sdl["association_kind"],
                        sdl["note"],
                        sdl["created_at"],
                    ),
                )
                r_sdl_nat.add(nk)
                sdl_added += 1

        cp_added = 0
        for cp in lconn.execute(
            "SELECT * FROM mobius.category_profile ORDER BY subcategory_code, powertrain_code"
        ):
            res = rconn.execute(
                """
                INSERT INTO mobius.category_profile (
                    subcategory_code, powertrain_code, required_parameters,
                    composition_template, concerns, required_specifications
                ) VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                ON CONFLICT (subcategory_code, powertrain_code) DO NOTHING
                """,
                (
                    cp["subcategory_code"],
                    cp["powertrain_code"],
                    cp["required_parameters"],
                    json.dumps(cp["composition_template"])
                    if cp["composition_template"] is not None
                    else None,
                    cp["concerns"],
                    cp["required_specifications"],
                ),
            )
            cp_added += res.rowcount or 0

        corr_added = 0
        for corr in lconn.execute("SELECT * FROM mobius.correction ORDER BY code"):
            res = rconn.execute(
                """
                INSERT INTO mobius.correction (
                    id, code, found_on, old_dataset_version_id, new_dataset_version_id,
                    item, problem, evidence, resolution, affected_run_ids
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (code) DO NOTHING
                """,
                (
                    corr["id"],
                    corr["code"],
                    corr["found_on"],
                    corr["old_dataset_version_id"],
                    corr["new_dataset_version_id"],
                    corr["item"],
                    corr["problem"],
                    corr["evidence"],
                    corr["resolution"],
                    corr["affected_run_ids"],
                ),
            )
            corr_added += res.rowcount or 0

        # 3. Apply verified scientific upgrades on shared internal draft datasets
        # 3a. 2026-04-india-v0.1 kerb_weight_kg (5 missing), use_profile (13 formatting), +20 specs
        vv_upgraded = 0
        r_vv_map = {
            str(r["id"]): r
            for r in rconn.execute(
                """
                SELECT v.id, v.kerb_weight_kg, v.use_profile, d.status::text AS dv_status
                FROM mobius.vehicle_variant v
                JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
                """
            )
        }
        for vv in lconn.execute("SELECT * FROM mobius.vehicle_variant ORDER BY id"):
            vid = str(vv["id"])
            rv = r_vv_map.get(vid)
            if rv is None or rv["dv_status"] == "published":
                continue
            needs_kerb = (
                rv["kerb_weight_kg"] is None and vv["kerb_weight_kg"] is not None
            )
            needs_prof = rv["use_profile"] != vv["use_profile"]
            if needs_kerb or needs_prof:
                rconn.execute(
                    """
                    UPDATE mobius.vehicle_variant
                    SET kerb_weight_kg = COALESCE(kerb_weight_kg, %s),
                        use_profile = %s
                    WHERE id = %s
                    """,
                    (
                        vv["kerb_weight_kg"],
                        vv["use_profile"],
                        vv["id"],
                    ),
                )
                vv_upgraded += 1

        spec_added = 0
        for sp in lconn.execute(
            """
            SELECT vs.* FROM mobius.vehicle_specification vs
            JOIN mobius.vehicle_variant vv ON vv.id = vs.variant_id
            JOIN mobius.dataset_version d ON d.id = vv.dataset_version_id
            WHERE d.label = '2026-04-india-v0.1'
            ORDER BY vs.id
            """
        ):
            res = rconn.execute(
                """
                INSERT INTO mobius.vehicle_specification (
                    id, variant_id, code, value, unit_symbol, source_id,
                    locator, assumption_note, quality, evidence_class,
                    source_observation_status, derivation_status,
                    evidence_grade, legacy_classification_exempt
                ) VALUES (
                    %(id)s, %(variant_id)s, %(code)s, %(value)s, %(unit_symbol)s,
                    %(source_id)s, %(locator)s, %(assumption_note)s,
                    %(quality)s::jsonb, %(evidence_class)s,
                    %(source_observation_status)s, %(derivation_status)s,
                    %(evidence_grade)s, %(legacy_classification_exempt)s
                ) ON CONFLICT (id) DO NOTHING
                """,
                {
                    **sp,
                    "source_id": src_map[sp["source_id"]] if sp["source_id"] else None,
                    "quality": json.dumps(sp["quality"]),
                },
            )
            spec_added += res.rowcount or 0

        # 3b. research-reference-253-20261207 verification & locator upgrades (68 + 12)
        pm_upgraded = 0
        r_pms = {
            str(r["id"]): r
            for r in rconn.execute(
                """
                SELECT p.id, p.verification::text AS verification, p.locator,
                       p.assumption_note, p.reviewed_by
                FROM mobius.parameter p
                JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
                WHERE d.label = 'research-reference-253-20261207'
                """
            )
        }
        for pm in lconn.execute(
            """
            SELECT p.* FROM mobius.parameter p
            JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
            WHERE d.label = 'research-reference-253-20261207'
            ORDER BY p.id
            """
        ):
            rp = r_pms.get(str(pm["id"]))
            if rp and (
                rp["verification"] != str(pm["verification"])
                or rp["locator"] != pm["locator"]
                or rp["assumption_note"] != pm["assumption_note"]
                or rp["reviewed_by"] != pm["reviewed_by"]
            ):
                rconn.execute(
                    """
                    UPDATE mobius.parameter
                    SET verification = %s::mobius.verification,
                        assumption_note = %s,
                        locator = %s,
                        reviewed_by = %s,
                        reviewed_at = %s
                    WHERE id = %s
                    """,
                    (
                        pm["verification"],
                        pm["assumption_note"],
                        pm["locator"],
                        pm["reviewed_by"],
                        pm["reviewed_at"],
                        pm["id"],
                    ),
                )
                pm_upgraded += 1

        # 4. Topologically copy all missing dataset_versions + missing runs on v3
        doc_owners: dict[Any, Any] = {}
        src_first_doc: dict[Any, Any] = {}
        for r in rconn.execute(
            "SELECT id, source_id FROM mobius.source_document ORDER BY id"
        ):
            doc_owners[r["id"]] = r["source_id"]
            src_first_doc.setdefault(r["source_id"], r["id"])

        all_local_dvs = _topo_sort_datasets(
            lconn.execute("SELECT * FROM mobius.dataset_version").fetchall()
        )
        r_dv_ids = {
            r["id"] for r in rconn.execute("SELECT id FROM mobius.dataset_version")
        }
        for dv in all_local_dvs:
            lbl = str(dv["label"])
            if dv["id"] not in r_dv_ids or lbl == "nexon-research-scenario-20261208-v3":
                c = _sync_dataset_graph_idpreserving(
                    lconn,
                    rconn,
                    dv,
                    src_map,
                    doc_map,
                    doc_owners=doc_owners,
                    src_first_doc=src_first_doc,
                    quarantine_policy_sql=quar_sql,
                )
                if any(c.values()) or dv["id"] not in r_dv_ids:
                    applied["datasets_copied"][lbl] = c

        # 5. Copy missing mobius.audit_log entries idempotently
        r_audit = {
            (
                str(r["at"]),
                str(r["actor"]),
                str(r["operation"]),
                str(r["table_name"]),
                str(r["row_id"]),
            )
            for r in rconn.execute(
                "SELECT at, actor, operation, table_name, row_id FROM mobius.audit_log"
            )
        }
        audit_batch: list[tuple[Any, ...]] = []
        for al in lconn.execute("SELECT * FROM mobius.audit_log ORDER BY id"):
            ak = (
                str(al["at"]),
                str(al["actor"]),
                str(al["operation"]),
                str(al["table_name"]),
                str(al["row_id"]),
            )
            if ak not in r_audit:
                r_audit.add(ak)
                audit_batch.append(
                    (
                        al["at"],
                        al["actor"],
                        al["operation"],
                        al["table_name"],
                        al["row_id"],
                        al["outcome"],
                        json.dumps(al["detail"]) if al["detail"] is not None else None,
                    )
                )
        audit_added = _exec_batch(
            rconn,
            """
            INSERT INTO mobius.audit_log (at, actor, operation, table_name, row_id, outcome, detail)
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
            """,
            audit_batch,
        )

        # 6. Copy all 18 mobius_private research tables in exact FK order
        priv_counts: dict[str, int] = {}
        for tbl in ALL_PRIVATE_SYNC_TABLES_ORDER:
            cols = _col_types(lconn, "mobius_private", tbl)
            pk_cols = _table_pk_cols(lconn, "mobius_private", tbl)
            col_list = list(cols.keys())
            order = ", ".join(pk_cols) if pk_cols else col_list[0]
            rows = lconn.execute(
                f"SELECT * FROM mobius_private.{tbl} ORDER BY {order}"
            ).fetchall()
            inserted = 0
            if rows:
                placeholders = ", ".join(
                    f"%({c})s::{cols[c]}"
                    if cols[c] in ("jsonb", "json")
                    else f"%({c})s"
                    for c in col_list
                )
                cols_sql = ", ".join(col_list)
                conflict_sql = (
                    f"ON CONFLICT ({', '.join(pk_cols)}) DO NOTHING" if pk_cols else ""
                )
                stmt = f"INSERT INTO mobius_private.{tbl} ({cols_sql}) VALUES ({placeholders}) {conflict_sql}"
                adapted_rows: list[dict[str, Any]] = []
                for row in rows:
                    adapted = {c: _adapt_param(row[c], cols[c]) for c in col_list}
                    if "source_id" in adapted and tbl in (
                        "source_decision",
                        "vehicle_fact",
                        "vehicle_text_fact",
                        "maintenance_schedule",
                    ):
                        adapted["source_id"] = src_map.get(
                            adapted["source_id"], adapted["source_id"]
                        )
                    if (
                        "public_source_id" in adapted
                        and adapted["public_source_id"] is not None
                    ):
                        adapted["public_source_id"] = src_map.get(
                            adapted["public_source_id"], adapted["public_source_id"]
                        )
                    # Ensure zero workstation paths ever enter remote JSON text payloads
                    for col_name in col_list:
                        val = adapted[col_name]
                        if isinstance(val, str) and ("/home/" in val or "/mnt/" in val):
                            raise RuntimeError(
                                f"Aborted sync: workstation path found in mobius_private.{tbl}.{col_name}"
                            )
                    adapted_rows.append(adapted)
                inserted = _exec_batch(rconn, stmt, adapted_rows)
            priv_counts[tbl] = inserted

        # 7. Re-apply security policies (two-tier RLS + team_researcher equal grants)
        rconn.execute(_strip_tx(roles_sql))
        rconn.execute(_strip_tx(quar_sql))

        team_parity: dict[str, Any]
        if remote_dsn_override is None:
            cred_dir = remote_cfg.pgpass_file.parent / "team_pg_credentials"
            team_parity = provision_team_and_runtime_roles(
                rconn,
                cred_dir=cred_dir,
                host=remote_cfg.host,
                port=remote_cfg.port,
                dbname=remote_cfg.dbname,
                project_ref=remote_cfg.project_ref(),
            )
        else:
            team_parity = provision_team_and_runtime_roles(rconn, cred_dir=None)

        rconn.commit()

    applied.update(
        {
            "source_document_links_added": sdl_added,
            "category_profiles_added": cp_added,
            "corrections_added": corr_added,
            "vehicle_variants_upgraded": vv_upgraded,
            "vehicle_specs_added": spec_added,
            "parameters_upgraded": pm_upgraded,
            "audit_logs_added": audit_added,
            "mobius_private_rows_added": priv_counts,
            "team_parity": team_parity,
        }
    )
    checkpoint.mark_stage("sync-push", "completed", applied)
    return applied


def execute_sync_pull(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    target_db: str,
    authorize_pull: bool,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Pull shared scientific updates safely from Supabase into an isolated or authorized local DB."""
    target_db = validate_pg_ident(target_db)
    if target_db in PROTECTED_SYSTEM_DBS or target_db == "mobius_test":
        raise RuntimeError(f"Refusing sync pull into protected/test DB: {target_db}")
    if target_db == "mobius" and not authorize_pull and not dry_run:
        raise RuntimeError(
            "Pulling into canonical 'mobius' requires explicit --authorize-pull."
        )

    with (
        remote_conn(remote_cfg, readonly=True) as rconn,
        local_conn(local_cfg, target_db, readonly=True) as lconn,
    ):
        r_dvs = {
            str(r["label"]): r
            for r in rconn.execute("SELECT * FROM mobius.dataset_version")
        }
        l_dvs = {
            str(r["label"]): r
            for r in lconn.execute("SELECT * FROM mobius.dataset_version")
        }
        new_dvs = sorted(set(r_dvs) - set(l_dvs))
        r_runs = {
            str(r["id"]): r
            for r in rconn.execute("SELECT id, dataset_version_id FROM mobius.calc_run")
        }
        l_runs = {
            str(r["id"]): r
            for r in lconn.execute("SELECT id, dataset_version_id FROM mobius.calc_run")
        }
        new_runs = sorted(set(r_runs) - set(l_runs))

    if dry_run or not new_dvs and not new_runs:
        return {
            "dry_run": dry_run,
            "target_db": target_db,
            "remote_only_datasets": new_dvs,
            "remote_only_calc_runs": len(new_runs),
            "pulled": False,
        }

    with (
        remote_conn(remote_cfg, readonly=True) as rconn,
        psycopg.connect(local_cfg.dsn(target_db), row_factory=dict_row) as lconn,
    ):
        _, src_map, doc_map = _build_remote_id_maps(rconn, lconn)
        copied: dict[str, Any] = {}
        for dv in _topo_sort_datasets(
            rconn.execute("SELECT * FROM mobius.dataset_version").fetchall()
        ):
            lbl = str(dv["label"])
            if lbl in new_dvs or any(
                r_runs[rid]["dataset_version_id"] == dv["id"] for rid in new_runs
            ):
                copied[lbl] = _sync_dataset_graph_idpreserving(
                    rconn, lconn, dv, src_map, doc_map
                )
        lconn.commit()
    return {"dry_run": False, "target_db": target_db, "pulled": True, "copied": copied}


def verify_sync_parity_and_security(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    work_dir: Path,
    remote_dsn_override: str | None = None,
) -> dict[str, Any]:
    """Verify exact local/remote parity, redacted paths, and two-tier runtime vs team isolation."""
    remote_ctx = (
        psycopg.connect(remote_dsn_override, row_factory=dict_row)
        if remote_dsn_override
        else remote_conn(remote_cfg, readonly=True)
    )
    with (
        local_conn(local_cfg, "mobius", readonly=True) as lconn,
        remote_ctx as rconn,
    ):
        table_parity: list[dict[str, Any]] = []
        for sch, tbls in (
            ("mobius", ALL_SYNCED_MOBIUS_TABLES),
            ("mobius_private", ALL_PRIVATE_SYNC_TABLES_ORDER),
        ):
            for tbl in tbls:
                lc = int(
                    (
                        lconn.execute(
                            f"SELECT count(*) AS c FROM {sch}.{tbl}"
                        ).fetchone()
                        or {}
                    )["c"]
                )
                rc = int(
                    (
                        rconn.execute(
                            f"SELECT count(*) AS c FROM {sch}.{tbl}"
                        ).fetchone()
                        or {}
                    )["c"]
                )
                table_parity.append(
                    {
                        "table": f"{sch}.{tbl}",
                        "local": lc,
                        "remote": rc,
                        "match": lc == rc,
                    }
                )

        path_leaks = int(
            (
                rconn.execute(
                    r"""
                    SELECT count(*) AS c FROM mobius.source_document
                    WHERE storage_path ~ '^(/home/|/mnt/|/Users/|~/|[A-Za-z]:\\)'
                    """
                ).fetchone()
                or {}
            )["c"]
        )
        r_privs = _verify_role_privileges(rconn, is_supa=(remote_dsn_override is None))
        team_parity = verify_team_access_parity(rconn)
        sch_fp = compute_schema_fingerprint(rconn.cursor())
        rec_fp = compute_record_fingerprint(rconn.cursor())
        l_sch_fp = compute_schema_fingerprint(lconn.cursor())
        l_rec_fp = compute_record_fingerprint(lconn.cursor())

        expected_inv = _expected_sync_inventory_counts(lconn, disclosure_conn=rconn)
        remote_allowlist = sorted(
            str(r["label"])
            for r in rconn.execute(
                "SELECT label FROM mobius_private.public_runtime_dataset_allowlist"
            )
        )
        remote_quarantined = sorted(
            str(r["label"])
            for r in rconn.execute(
                "SELECT label FROM mobius_private.quarantined_dataset"
            )
        )
        views_bad = rconn.execute(
            """
            SELECT c.relname FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'mobius' AND c.relkind IN ('v', 'm')
              AND NOT ('security_invoker=true' = ANY(coalesce(c.reloptions, '{}'::text[])))
            """
        ).fetchall()

    # Live per-account check (all 5 teammates + runtime) when remote Supabase is tested directly
    accounts_report: dict[str, Any] = {}
    if remote_dsn_override is None:
        team_pgpass = (
            remote_cfg.pgpass_file.parent
            / "team_pg_credentials/team_and_runtime.pgpass"
        )
        ref = remote_cfg.project_ref()
        for idx, role in enumerate(
            [RUNTIME_LOGIN_ROLE] + [m["role"] for m in TEAM_HUMAN_ROLES]
        ):
            if idx > 0:
                time.sleep(1.0)
            u = f"{role}.{ref}" if ref else role
            ucfg = RemotePgConfig(
                host=remote_cfg.host,
                port=remote_cfg.port,
                dbname=remote_cfg.dbname,
                user=u,
                sslmode=remote_cfg.sslmode,
                pgpass_file=team_pgpass,
            )
            with remote_conn(ucfg, readonly=False) as uconn:
                dvs = sorted(
                    str(r["label"])
                    for r in uconn.execute("SELECT label FROM mobius.dataset_version")
                )
                runs_cnt = int(
                    (
                        uconn.execute(
                            "SELECT count(*) AS c FROM mobius.calc_run"
                        ).fetchone()
                        or {}
                    )["c"]
                )
                specs_cnt = int(
                    (
                        uconn.execute(
                            "SELECT count(*) AS c FROM mobius.vehicle_specification"
                        ).fetchone()
                        or {}
                    )["c"]
                )
                bal_cnt = int(
                    (
                        uconn.execute(
                            "SELECT count(*) AS c FROM mobius.v_composition_balance"
                        ).fetchone()
                        or {}
                    )["c"]
                )
                priv_obs = -1
                priv_denied = False
                try:
                    uconn.execute("SAVEPOINT sp_priv")
                    priv_obs = int(
                        (
                            uconn.execute(
                                "SELECT count(*) AS c FROM mobius_private.evidence_observation"
                            ).fetchone()
                            or {}
                        )["c"]
                    )
                except psycopg.errors.InsufficientPrivilege:
                    uconn.execute("ROLLBACK TO SAVEPOINT sp_priv")
                    priv_denied = True
                pub_mut_denied = False
                try:
                    uconn.execute("SAVEPOINT sp_pub")
                    uconn.execute(
                        "UPDATE mobius.dataset_version SET change_log='x' WHERE label='seed-v0.1'"
                    )
                except psycopg.errors.DatabaseError:
                    uconn.execute("ROLLBACK TO SAVEPOINT sp_pub")
                    pub_mut_denied = True
                uconn.rollback()
            accounts_report[role] = {
                "dataset_count": len(dvs),
                "dataset_labels": dvs,
                "calc_run_count": runs_cnt,
                "vehicle_specification_count": specs_cnt,
                "v_composition_balance_rows": bal_cnt,
                "mobius_private_evidence_obs_rows": priv_obs,
                "private_schema_denied": priv_denied,
                "published_mutate_denied": pub_mut_denied,
            }
        human_reports = [accounts_report[m["role"]] for m in TEAM_HUMAN_ROLES]
        all_humans_equal = all(r == human_reports[0] for r in human_reports)
        runtime_rep = accounts_report[RUNTIME_LOGIN_ROLE]
        allowlist_exact = (
            remote_allowlist == expected_inv["public_dataset_labels"]
            and remote_quarantined == expected_inv["quarantined_dataset_labels"]
            and not (set(remote_allowlist) & set(remote_quarantined))
        )
        two_tier_verified = (
            all_humans_equal
            and allowlist_exact
            and human_reports[0]["dataset_labels"] == expected_inv["all_dataset_labels"]
            and human_reports[0]["calc_run_count"] == expected_inv["total_runs"]
            and human_reports[0]["mobius_private_evidence_obs_rows"]
            == expected_inv["private_evidence_obs"]
            and runtime_rep["dataset_labels"] == expected_inv["runtime_dataset_labels"]
            and runtime_rep["calc_run_count"] == expected_inv["runtime_runs"]
            and runtime_rep["private_schema_denied"] is True
        )
    else:
        all_humans_equal = True
        two_tier_verified = (
            remote_allowlist == expected_inv["public_dataset_labels"]
            and remote_quarantined == expected_inv["quarantined_dataset_labels"]
        )

    post_fp = {
        "verified_at": utc_now_iso(),
        "local_canonical_schema_sha256": l_sch_fp["schema_fingerprint_sha256"],
        "local_canonical_record_sha256": l_rec_fp["record_fingerprint_sha256"],
        "remote_schema_sha256": sch_fp["schema_fingerprint_sha256"],
        "remote_record_sha256": rec_fp["record_fingerprint_sha256"],
        "workstation_path_leaks": path_leaks,
        "views_missing_security_invoker": [r["relname"] for r in views_bad],
        "table_parity": table_parity,
        "all_synced_tables_match": all(x["match"] for x in table_parity),
        "role_privileges": r_privs,
        "team_parity": team_parity,
    }
    team_ver = {
        "verified_at": utc_now_iso(),
        "all_5_humans_equal_internal_access": all_humans_equal,
        "two_tier_public_vs_internal_verified": two_tier_verified,
        "expected_human_roles": list(EQUAL_TEAM_GRANTED_ROLES),
        "accounts": accounts_report,
    }
    if remote_dsn_override is None:
        (work_dir / "POST_SYNC_FINGERPRINT_VERIFICATION.json").write_text(
            json.dumps(post_fp, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        (work_dir / "TEAM_INTERNAL_ACCESS_VERIFICATION.json").write_text(
            json.dumps(team_ver, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return {"post_sync_fingerprints": post_fp, "team_internal_access": team_ver}


def rehearse_sync_pg17(
    *,
    local_cfg: LocalPgConfig,
    supa_backup_dump: Path,
    work_dir: Path,
) -> dict[str, Any]:
    """Rehearse full maximum sync & two-tier RLS against an isolated PG17 clone before production."""
    import time

    from scripts.consolidation.db_utils import run_cmd
    from scripts.consolidation.phase_a import _wait_pg_ready

    ts = int(time.time())
    pg17_name = f"mobius_sync_pg17_{ts}"
    pg17_port = 55453
    supa_dsn = f"host=127.0.0.1 port={pg17_port} dbname=postgres user=postgres password=supa_sync_pw"

    try:
        run_cmd(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                pg17_name,
                "-e",
                "POSTGRES_USER=postgres",
                "-e",
                "POSTGRES_PASSWORD=supa_sync_pw",
                "-e",
                "POSTGRES_DB=postgres",
                "-p",
                f"127.0.0.1:{pg17_port}:5432",
                "postgres:17",
            ]
        )
        _wait_pg_ready(pg17_name, "postgres")
        stub_sql = """
        CREATE SCHEMA IF NOT EXISTS extensions;
        CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;
        CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA extensions;
        DO $$
        DECLARE r text;
        BEGIN
            FOREACH r IN ARRAY ARRAY[
                'anon', 'authenticated', 'authenticator', 'service_role', 'supabase_admin',
                'mobius_app', 'mobius_curator', 'mobius_auditor', 'mobius_exporter',
                'mobius_migrator', 'mobius_private_reader', 'mobius_team_researcher',
                'mobius_runtime', 'udarsh_mobius', 'susnata_mobius', 'adnan_mobius',
                'anas_mobius', 'siddharth_mobius'
            ] LOOP
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                    EXECUTE format('CREATE ROLE %I NOLOGIN', r);
                END IF;
            END LOOP;
        END $$;
        """
        run_cmd(
            [
                "docker",
                "exec",
                "-i",
                pg17_name,
                "psql",
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
            ],
            input_bytes=stub_sql.encode("utf-8"),
        )
        with supa_backup_dump.open("rb") as fh:
            run_cmd(
                [
                    "docker",
                    "exec",
                    "-i",
                    pg17_name,
                    "pg_restore",
                    "--username=postgres",
                    "--dbname=postgres",
                    "--no-owner",
                    "--exit-on-error",
                ],
                input_bytes=fh.read(),
            )

        dry = execute_sync_push(
            local_cfg=local_cfg,
            remote_cfg=RemotePgConfig(),
            work_dir=work_dir,
            checkpoint=CheckpointStore(work_dir / "rehearse_sync_ckpt.json"),
            authorize_sync=False,
            dry_run=True,
            remote_dsn_override=supa_dsn,
        )
        applied = execute_sync_push(
            local_cfg=local_cfg,
            remote_cfg=RemotePgConfig(),
            work_dir=work_dir,
            checkpoint=CheckpointStore(work_dir / "rehearse_sync_ckpt.json"),
            authorize_sync=True,
            dry_run=False,
            remote_dsn_override=supa_dsn,
        )
        ver = verify_sync_parity_and_security(
            local_cfg=local_cfg,
            remote_cfg=RemotePgConfig(),
            work_dir=work_dir,
            remote_dsn_override=supa_dsn,
        )
        # Verify two-tier isolation inside PG17 explicitly via SET LOCAL ROLE
        with psycopg.connect(supa_dsn, row_factory=dict_row) as sconn:
            sconn.execute("SET LOCAL ROLE mobius_runtime")
            rt_dvs = [
                r["label"]
                for r in sconn.execute("SELECT label FROM mobius.dataset_version")
            ]
            rt_runs = int(
                (
                    sconn.execute(
                        "SELECT count(*) AS c FROM mobius.calc_run"
                    ).fetchone()
                    or {}
                )["c"]
            )
            rt_bal = int(
                (
                    sconn.execute(
                        "SELECT count(*) AS c FROM mobius.v_composition_balance"
                    ).fetchone()
                    or {}
                )["c"]
            )
            rt_priv = False
            try:
                sconn.execute("SAVEPOINT sp1")
                sconn.execute(
                    "SELECT count(*) FROM mobius_private.vehicle_fact"
                ).fetchone()
            except psycopg.errors.InsufficientPrivilege:
                sconn.execute("ROLLBACK TO SAVEPOINT sp1")
                rt_priv = True
            sconn.execute("RESET ROLE; SET LOCAL ROLE susnata_mobius")
            hm_dvs = [
                r["label"]
                for r in sconn.execute("SELECT label FROM mobius.dataset_version")
            ]
            hm_runs = int(
                (
                    sconn.execute(
                        "SELECT count(*) AS c FROM mobius.calc_run"
                    ).fetchone()
                    or {}
                )["c"]
            )
            hm_obs = int(
                (
                    sconn.execute(
                        "SELECT count(*) AS c FROM mobius_private.evidence_observation"
                    ).fetchone()
                    or {}
                )["c"]
            )
            sconn.execute("RESET ROLE")

        rehearse_ckpt = work_dir / "rehearse_sync_ckpt.json"
        if rehearse_ckpt.exists():
            rehearse_ckpt.unlink()

        with local_conn(local_cfg, "mobius", readonly=True) as lconn:
            expected_inv = _expected_sync_inventory_counts(lconn)

        return {
            "pg17_rehearsal_ok": bool(
                ver["post_sync_fingerprints"]["all_synced_tables_match"]
                and ver["team_internal_access"]["two_tier_public_vs_internal_verified"]
                and ver["post_sync_fingerprints"]["workstation_path_leaks"] == 0
                and not ver["post_sync_fingerprints"]["views_missing_security_invoker"]
                and sorted(rt_dvs) == expected_inv["public_dataset_labels"]
                and rt_runs == expected_inv["runtime_runs"]
                and rt_priv
                and sorted(hm_dvs) == expected_inv["all_dataset_labels"]
                and hm_runs == expected_inv["total_runs"]
                and hm_obs == expected_inv["private_evidence_obs"]
            ),
            "dry_run_tables": len(dry["diff_summary"]["table_summary"]),
            "applied_datasets": len(applied["datasets_copied"]),
            "pg17_all_tables_match": ver["post_sync_fingerprints"][
                "all_synced_tables_match"
            ],
            "pg17_runtime_datasets": len(rt_dvs),
            "pg17_runtime_runs": rt_runs,
            "pg17_runtime_balance_rows": rt_bal,
            "pg17_runtime_private_denied": rt_priv,
            "pg17_human_datasets": len(hm_dvs),
            "pg17_human_runs": hm_runs,
            "pg17_human_private_obs": hm_obs,
            "pg17_expected_total_datasets": expected_inv["total_datasets"],
            "pg17_expected_runtime_datasets": len(
                expected_inv["public_dataset_labels"]
            ),
            "pg17_expected_quarantined_datasets": len(
                expected_inv["quarantined_dataset_labels"]
            ),
        }
    finally:
        run_cmd(["docker", "rm", "-f", pg17_name], check=False)


def backup_pair_before_sync(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    backup_root: Path,
) -> dict[str, Any]:
    """Take fresh verified custom-format backups of local `mobius` and Supabase before sync."""
    import time

    from scripts.consolidation.db_utils import remote_env, run_cmd

    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    bdir = backup_root / f"pre_max_sync_{stamp}"
    bdir.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(bdir, 0o700)

    loc_dump = bdir / "local_mobius_pre_sync.dump"
    lres = run_cmd(
        [
            "docker",
            "exec",
            local_cfg.container,
            "pg_dump",
            "-U",
            local_cfg.user,
            "-d",
            "mobius",
            "-Fc",
        ]
    )
    loc_dump.write_bytes(lres.stdout)
    os.chmod(loc_dump, 0o600)
    run_cmd(["pg_restore", "--list", str(loc_dump)])

    supa_dump = bdir / "supabase_pre_sync.dump"
    run_cmd(
        [
            "pg_dump",
            "-w",
            "--dbname",
            remote_cfg.conninfo(),
            "-Fc",
            "--schema=mobius",
            "--schema=mobius_private",
            "--file",
            str(supa_dump),
        ],
        env=remote_env(remote_cfg),
    )
    os.chmod(supa_dump, 0o600)
    run_cmd(["pg_restore", "--list", str(supa_dump)])

    sha_file = bdir / "SHA256SUMS.txt"
    sha_file.write_text(
        f"{sha256_file(loc_dump)}  {loc_dump.name}\n{sha256_file(supa_dump)}  {supa_dump.name}\n",
        encoding="utf-8",
    )
    os.chmod(sha_file, 0o600)
    return {
        "backup_dir": str(bdir),
        "local_dump": {
            "path": str(loc_dump),
            "sha256": sha256_file(loc_dump),
            "size_bytes": loc_dump.stat().st_size,
        },
        "supabase_dump": {
            "path": str(supa_dump),
            "sha256": sha256_file(supa_dump),
            "size_bytes": supa_dump.stat().st_size,
        },
    }
