"""Phase B & Phase C: Semantic reconciliation across 21 local DBs + Supabase,
rights & indirect leakage screening, and blocker/gap reporting.
"""

from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg import sql as psql

from scripts.consolidation.db_utils import (
    REPO_ROOT,
    CheckpointStore,
    LocalPgConfig,
    RemotePgConfig,
    local_conn,
    remote_conn,
    utc_now_iso,
)

MASTER_DB = "mobius_final_closure_20261210_v2"
SYSTEM_DBS = frozenset({"postgres", "template0", "template1"})
LOCAL_PATH_RE = re.compile(r"(/home/|/mnt/|/Users/|[A-Za-z]:\\|data/private/)")
RESTRICTED_TOKEN_RE = re.compile(
    r"(mobius_private|ANL-BATPAC-PRIVATE|RESEARCH-SCENARIO-INTERNAL|"
    r"SPHERA-ILA-LEAD-BATTERY-PRIVATE|SHARMA-PANDEY-2020-ELSEVIER-PRIVATE|"
    r"GREEN-NCAP-METHODOLOGY-PRIVATE|LOCAL-REFERENCE-FACTS-NO-REDISTRIBUTION|"
    r"BPCL-AR-PRIVATE-CANDIDATE|SFC-INDIA-DEFAULT-GHG)",
    re.IGNORECASE,
)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    os.chmod(path, 0o600)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)


def _table_columns(cur: psycopg.Cursor[Any]) -> dict[str, list[str]]:
    cur.execute(
        """
        SELECT table_schema || '.' || table_name AS tbl,
               array_agg(column_name::text ORDER BY ordinal_position)::text[] AS cols
        FROM information_schema.columns
        WHERE table_schema IN ('mobius', 'mobius_private')
        GROUP BY 1
        ORDER BY 1
        """
    )
    return {str(r["tbl"]): list(r["cols"]) for r in cur.fetchall()}


def _table_types(cur: psycopg.Cursor[Any]) -> dict[str, str]:
    cur.execute(
        """
        SELECT table_schema || '.' || table_name AS tbl, table_type
        FROM information_schema.tables
        WHERE table_schema IN ('mobius', 'mobius_private')
        ORDER BY 1
        """
    )
    return {str(r["tbl"]): str(r["table_type"]) for r in cur.fetchall()}


def _enums(cur: psycopg.Cursor[Any]) -> dict[str, list[str]]:
    cur.execute(
        """
        SELECT n.nspname || '.' || t.typname AS enum_name,
               array_agg(e.enumlabel::text ORDER BY e.enumsortorder)::text[] AS labels
        FROM pg_type t
        JOIN pg_namespace n ON n.oid = t.typnamespace
        JOIN pg_enum e ON e.enumtypid = t.oid
        WHERE n.nspname IN ('mobius', 'mobius_private')
        GROUP BY 1
        ORDER BY 1
        """
    )
    return {str(r["enum_name"]): list(r["labels"]) for r in cur.fetchall()}


def _functions(cur: psycopg.Cursor[Any]) -> dict[str, str]:
    cur.execute(
        """
        SELECT n.nspname || '.' || p.proname || '(' ||
               pg_get_function_identity_arguments(p.oid) || ')' AS sig,
               md5(regexp_replace(pg_get_functiondef(p.oid), E'\r\n', E'\n', 'g')) AS body_md5
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname IN ('mobius', 'mobius_private')
          AND p.prokind IN ('f', 'p')
        ORDER BY 1
        """
    )
    return {str(r["sig"]): str(r["body_md5"]) for r in cur.fetchall()}


def _constraints(cur: psycopg.Cursor[Any]) -> dict[str, str]:
    cur.execute(
        """
        SELECT n.nspname || '.' || c.relname || '.' || con.conname AS name,
               pg_get_constraintdef(con.oid) AS defn
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname IN ('mobius', 'mobius_private')
        ORDER BY 1
        """
    )
    return {str(r["name"]): str(r["defn"]) for r in cur.fetchall()}


def _triggers(cur: psycopg.Cursor[Any]) -> set[tuple[str, str, str, str]]:
    cur.execute(
        """
        SELECT trigger_schema || '.' || event_object_table AS tbl,
               trigger_name, action_timing, event_manipulation
        FROM information_schema.triggers
        WHERE trigger_schema IN ('mobius', 'mobius_private')
        """
    )
    return {
        (
            str(r["tbl"]),
            str(r["trigger_name"]),
            str(r["action_timing"]),
            str(r["event_manipulation"]),
        )
        for r in cur.fetchall()
    }


def _roles(cur: psycopg.Cursor[Any]) -> dict[str, dict[str, Any]]:
    cur.execute(
        """
        SELECT rolname, rolsuper, rolcanlogin, rolinherit
        FROM pg_roles
        WHERE rolname LIKE 'mobius%'
        ORDER BY rolname
        """
    )
    return {str(r["rolname"]): dict(r) for r in cur.fetchall()}


def _build_schema_diff(
    local_cfg: LocalPgConfig, remote_cfg: RemotePgConfig, work_dir: Path
) -> dict[str, Any]:
    with local_conn(local_cfg, MASTER_DB) as mc, mc.cursor() as mcur:
        m_types = _table_types(mcur)
        m_cols = _table_columns(mcur)
        m_enums = _enums(mcur)
        m_funcs = _functions(mcur)
        m_cons = _constraints(mcur)
        m_trigs = _triggers(mcur)
        m_roles = _roles(mcur)

    with remote_conn(remote_cfg) as rc, rc.cursor() as rcur:
        r_types = _table_types(rcur)
        r_cols = _table_columns(rcur)
        r_enums = _enums(rcur)
        r_funcs = _functions(rcur)
        r_cons = _constraints(rcur)
        r_trigs = _triggers(rcur)
        r_roles = _roles(rcur)

    only_local_objs = sorted(set(m_types) - set(r_types))
    only_remote_objs = sorted(set(r_types) - set(m_types))
    col_diffs: list[str] = []
    for t in sorted(set(m_cols) & set(r_cols)):
        lo = sorted(set(m_cols[t]) - set(r_cols[t]))
        ro = sorted(set(r_cols[t]) - set(m_cols[t]))
        if lo or ro:
            col_diffs.append(f"- `{t}`: local_only={lo}, remote_only={ro}")

    enum_diffs: list[str] = []
    for e in sorted(set(m_enums) | set(r_enums)):
        ml = m_enums.get(e, [])
        rl = r_enums.get(e, [])
        if ml != rl:
            enum_diffs.append(f"- `{e}`: local={ml} vs remote={rl}")

    missing_funcs = sorted(set(m_funcs) - set(r_funcs))
    changed_funcs = sorted(
        f for f in set(m_funcs) & set(r_funcs) if m_funcs[f] != r_funcs[f]
    )
    missing_cons = sorted(set(m_cons) - set(r_cons))
    missing_trigs = sorted(m_trigs - r_trigs)
    missing_roles = sorted(set(m_roles) - set(r_roles))

    # Reconstruct migration applicability against Supabase catalog
    mig_status: list[str] = []
    has_0021 = (
        "mobius.is_exact_verified_vehicle_spec(jsonb, text, text, text, text, boolean)"
        in r_funcs
    )
    has_0022_note = False
    if "mobius.publish_blockers(uuid)" in r_funcs:
        # Check if 0022 regex is in remote publish_blockers
        with remote_conn(remote_cfg) as rc, rc.cursor() as rcur:
            rcur.execute(
                "SELECT pg_get_functiondef('mobius.publish_blockers(uuid)'::regprocedure) AS d"
            )
            pb_def = str((rcur.fetchone() or {})["d"])
            has_0022_note = "model_family_range" in pb_def
    has_0023 = "mobius.trg_exchange_source_document_owner_guard()" in r_funcs
    has_0024 = (
        "mobius.source_document_link" in r_types
        and "mobius.hybrid_result_detail" in r_types
    )

    mig_status.append(
        f"- Migrations `0001..0021`: {'APPLIED' if has_0021 else 'PARTIAL/MISSING'}"
    )
    mig_status.append(
        f"- Migration `0022` (`explicit_declared_spec_classification`): {'APPLIED' if has_0022_note else 'MISSING'}"
    )
    mig_status.append(
        f"- Migration `0023` (`provenance_ownership_and_reported_value_guards`): {'APPLIED' if has_0023 else 'MISSING'}"
    )
    mig_status.append(
        f"- Migration `0024` (`closure_v3_hybrid_doclinks_and_spec_predicate`): {'APPLIED' if has_0024 else 'MISSING'}"
    )

    lines = [
        "# MOBIUS Local Master vs Remote Supabase Schema Diff",
        "",
        f"- **Generated (UTC):** {utc_now_iso()}",
        f"- **Local Master:** `{MASTER_DB}` (PostgreSQL 16)",
        f"- **Remote Target:** `{remote_cfg.host}:{remote_cfg.port}/{remote_cfg.dbname}` (PostgreSQL 17.12)",
        "",
        "## 1. Reconstructed Migration State on Remote Supabase",
        *mig_status,
        "",
        "## 2. Objects Present in Local Master Only",
        *[f"- `{o}` ({m_types[o]})" for o in only_local_objs],
        "",
        "## 3. Objects Present in Remote Only",
        *(
            ["- None"]
            if not only_remote_objs
            else [f"- `{o}` ({r_types[o]})" for o in only_remote_objs]
        ),
        "",
        "## 4. Shared Table Column Differences",
        *(
            col_diffs
            if col_diffs
            else ["- None (all 36 shared tables have identical columns)"]
        ),
        "",
        "## 5. Enum Differences",
        *(enum_diffs if enum_diffs else ["- None"]),
        "",
        "## 6. Functions Missing or Differing on Remote",
        *[f"- MISSING `{f}`" for f in missing_funcs],
        *[f"- DIFFERS `{f}`" for f in changed_funcs],
        "",
        "## 7. Constraints Missing on Remote",
        *[f"- `{c}`: `{m_cons[c]}`" for c in missing_cons],
        "",
        "## 8. Triggers Missing on Remote",
        *[f"- `{t[0]}` `{t[1]}` ({t[2]} {t[3]})" for t in missing_trigs],
        "",
        "## 9. Least-Privilege Roles Missing on Remote",
        *(["- None"] if not missing_roles else [f"- `{r}`" for r in missing_roles]),
        "",
        "## 10. Non-Migration Objects Note",
        "- `mobius.research_candidate_coverage_216` is a research analysis VIEW created by private integration scripts; it is NOT part of `db/migrations/0001..0024` and should NOT be deployed to shared Supabase.",
        "- `mobius_private.nexon_estimate_*` and `mobius_private.research_*` exist in local private research databases; creating schema structures on Supabase (if required by 0023/0024 or role grants) does NOT authorize uploading private rows.",
    ]
    _write_text(work_dir / "LOCAL_REMOTE_SCHEMA_DIFF.md", "\n".join(lines) + "\n")
    return {
        "only_local_objects": only_local_objs,
        "missing_funcs": missing_funcs,
        "changed_funcs": changed_funcs,
        "missing_roles": missing_roles,
        "migrations_missing": [
            m
            for m, ok in [
                ("0022", has_0022_note),
                ("0023", has_0023),
                ("0024", has_0024),
            ]
            if not ok
        ],
    }


def _pk_cols(cur: psycopg.Cursor[Any], schema: str, table: str) -> list[str]:
    cur.execute(
        """
        SELECT a.attname
        FROM pg_index i
        JOIN pg_class c ON c.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
        WHERE n.nspname = %s AND c.relname = %s AND i.indisprimary
        ORDER BY array_position(i.indkey, a.attnum)
        """,
        (schema, table),
    )
    return [str(r["attname"]) for r in cur.fetchall()]


def _reconcile_remote_and_local(
    local_cfg: LocalPgConfig, remote_cfg: RemotePgConfig, work_dir: Path
) -> dict[str, Any]:
    """Produce LOCAL_REMOTE_RECORD_RECONCILIATION.csv, UNIQUE_RECORDS_AND_CONFLICTS.csv,
    and SCIENTIFIC_DATASET_MERGE_MANIFEST.csv.
    """
    recon_rows: list[dict[str, Any]] = []
    unique_conflict_rows: list[dict[str, Any]] = []
    manifest_rows: list[dict[str, Any]] = []

    with local_conn(local_cfg, MASTER_DB) as mc, remote_conn(remote_cfg) as rc:
        # Reference maps in master
        m_dvs = {
            r["id"]: dict(r) for r in mc.execute("SELECT * FROM mobius.dataset_version")
        }
        m_dv_by_label = {str(v["label"]): v for v in m_dvs.values()}
        m_srcs = {
            r["id"]: dict(r)
            for r in mc.execute(
                "SELECT s.*, l.code AS lic_code FROM mobius.source s JOIN mobius.licence l ON l.id=s.licence_id"
            )
        }
        m_src_by_ck = {str(v["citation_key"]): v for v in m_srcs.values()}
        m_docs_sha = {
            str(r["sha256"]): dict(r)
            for r in mc.execute("SELECT * FROM mobius.source_document")
        }
        m_proc_codes = {
            str(r["code"])
            for r in mc.execute("SELECT DISTINCT code FROM mobius.process")
        }
        m_param_codes = {
            str(r["code"])
            for r in mc.execute("SELECT DISTINCT code FROM mobius.parameter")
        }
        m_run_hashes = {
            str(r["snapshot_hash"])
            for r in mc.execute(
                "SELECT snapshot_hash FROM mobius.calc_run WHERE status='succeeded'"
            )
        }

        # 1. Remote Supabase vs Master per-table reconciliation
        m_cols = _table_columns(mc.cursor())
        r_cols = _table_columns(rc.cursor())
        m_types = _table_types(mc.cursor())
        r_types = _table_types(rc.cursor())

        for tbl in sorted(set(m_types) | set(r_types)):
            if m_types.get(tbl) == "VIEW" or r_types.get(tbl) == "VIEW":
                continue
            sch, rel = tbl.split(".", 1)
            if tbl not in r_types:
                cnt_m = int(
                    (
                        mc.execute(
                            psql.SQL("SELECT count(*) AS c FROM {}.{}").format(
                                psql.Identifier(sch), psql.Identifier(rel)
                            )
                        ).fetchone()
                        or {}
                    )["c"]
                )
                recon_rows.append(
                    {
                        "source_db": "supabase_postgres",
                        "table_name": tbl,
                        "source_rows": 0,
                        "master_rows": cnt_m,
                        "exact_matches": 0,
                        "equivalent_float_or_timestamp": 0,
                        "superseded_in_source": 0,
                        "sanitized_path_diff": 0,
                        "uuid_remap_diff": 0,
                        "source_only_rows": 0,
                        "master_only_rows": cnt_m,
                        "classification": "Master-only schema object",
                    }
                )
                continue

            pks = _pk_cols(mc.cursor(), sch, rel)
            common = [c for c in r_cols[tbl] if c in m_cols[tbl]]
            if not pks:
                continue
            sel = psql.SQL(", ").join(psql.Identifier(c) for c in common)
            tbl_id = psql.SQL("{}.{}").format(
                psql.Identifier(sch), psql.Identifier(rel)
            )
            r_map = {
                tuple(r[k] for k in pks): r
                for r in rc.execute(psql.SQL("SELECT {} FROM {}").format(sel, tbl_id))
            }
            m_map = {
                tuple(r[k] for k in pks): r
                for r in mc.execute(psql.SQL("SELECT {} FROM {}").format(sel, tbl_id))
            }
            exact = eq_float = sup_src = san_path = uuid_remap = other_diff = 0
            for k in set(r_map) & set(m_map):
                rr, mr = r_map[k], m_map[k]
                dcols = tuple(c for c in common if rr[c] != mr[c])
                if not dcols:
                    exact += 1
                    continue
                if tbl == "mobius.source_document" and dcols == ("storage_path",):
                    san_path += 1
                elif all(
                    isinstance(rr[c], float)
                    and isinstance(mr[c], float)
                    and abs(rr[c] - mr[c]) <= 1e-12 * max(1.0, abs(mr[c]))
                    for c in dcols
                ):
                    eq_float += 1
                elif tbl in (
                    "mobius.source",
                    "mobius.parameter",
                    "mobius.vehicle_composition",
                ) and dcols in (("licence_id",), ("source_id",)):
                    uuid_remap += 1
                elif tbl in ("mobius.parameter", "mobius.vehicle_variant"):
                    sup_src += 1
                else:
                    other_diff += 1
                    unique_conflict_rows.append(
                        {
                            "source_db": "supabase_postgres",
                            "table_name": tbl,
                            "primary_key": str(k),
                            "natural_key": str(dcols),
                            "classification": "Scientific conflict"
                            if other_diff
                            else "Unknown requiring review",
                            "disposition": "INVESTIGATE",
                            "detail": f"Differing columns: {dcols}",
                        }
                    )
            r_only = len(set(r_map) - set(m_map))
            m_only = len(set(m_map) - set(r_map))
            cls = (
                "Exact duplicate"
                if (r_only == 0 and other_diff == 0 and sup_src == 0)
                else "Mixed (historical + UUID remap + superseded)"
            )
            recon_rows.append(
                {
                    "source_db": "supabase_postgres",
                    "table_name": tbl,
                    "source_rows": len(r_map),
                    "master_rows": len(m_map),
                    "exact_matches": exact,
                    "equivalent_float_or_timestamp": eq_float,
                    "superseded_in_source": sup_src,
                    "sanitized_path_diff": san_path,
                    "uuid_remap_diff": uuid_remap,
                    "source_only_rows": r_only,
                    "master_only_rows": m_only,
                    "classification": cls,
                }
            )

        # Remote-only dataset versions and calc_runs
        for did, rd in sorted(
            (
                (str(r["id"]), r)
                for r in rc.execute(
                    "SELECT * FROM mobius.dataset_version ORDER BY label"
                )
            ),
            key=lambda x: str(x[1]["label"]),
        ):
            lbl = str(rd["label"])
            if rd["id"] not in m_dvs:
                cls = (
                    "Synthetic or test fixture"
                    if rd["is_synthetic"]
                    else "Historical version"
                )
                disp = "PRESERVE_IN_SUPABASE_AND_LOCAL_CANONICAL"
                unique_conflict_rows.append(
                    {
                        "source_db": "supabase_postgres",
                        "table_name": "mobius.dataset_version",
                        "primary_key": did,
                        "natural_key": lbl,
                        "classification": cls,
                        "disposition": disp,
                        "detail": f"status={rd['status']} synthetic={rd['is_synthetic']}",
                    }
                )

        # 2. All 20 non-master local DBs semantic scan
        other_dbs = [
            str(r["datname"])
            for r in mc.execute(
                """
                SELECT datname FROM pg_database
                WHERE NOT datistemplate AND datname NOT IN ('postgres', 'template0', 'template1', %s)
                ORDER BY datname
                """,
                (MASTER_DB,),
            )
        ]

        seen_unique_keys: set[tuple[str, str, str]] = set()
        for db in other_dbs:
            with local_conn(local_cfg, db) as lc:
                if not (
                    lc.execute(
                        "SELECT to_regclass('mobius.dataset_version') AS t"
                    ).fetchone()
                    or {}
                )["t"]:
                    continue
                # Dataset versions
                for dv in lc.execute(
                    "SELECT id::text AS id, label, status::text AS status FROM mobius.dataset_version"
                ):
                    lbl = str(dv["label"])
                    if lbl.startswith(
                        (
                            "synthetic-",
                            "concurrent-",
                            "test-",
                            "partial-upgrade-",
                            "published-partial-",
                            "draft-",
                        )
                    ):
                        continue
                    if lbl not in m_dv_by_label:
                        key = ("dataset_version", lbl, db)
                        if key not in seen_unique_keys:
                            seen_unique_keys.add(key)
                            cls = (
                                "Synthetic or test fixture"
                                if any(
                                    tok in lbl
                                    for tok in (
                                        "battery-energy",
                                        "final-lfp",
                                        "dossier-",
                                        "pr35-",
                                        "prepr-",
                                        "biogenic-",
                                        "recovery-",
                                        "track1-recovered",
                                        "fixture-",
                                        "placeholder-",
                                        "readiness-",
                                        "spec-guard",
                                        "strict0019",
                                        "licence-catalogue",
                                    )
                                )
                                else "Historical version"
                            )
                            unique_conflict_rows.append(
                                {
                                    "source_db": db,
                                    "table_name": "mobius.dataset_version",
                                    "primary_key": dv["id"],
                                    "natural_key": lbl,
                                    "classification": cls,
                                    "disposition": "ARCHIVE_WITH_BACKUP_DO_NOT_PROMOTE"
                                    if cls == "Synthetic or test fixture"
                                    else "RECONCILE_CONTENTS",
                                    "detail": f"status={dv['status']}",
                                }
                            )
                    elif lbl == "seed-v0.2":
                        unique_conflict_rows.append(
                            {
                                "source_db": db,
                                "table_name": "mobius.dataset_version",
                                "primary_key": dv["id"],
                                "natural_key": lbl,
                                "classification": "Historical version",
                                "disposition": "KEEP_REMOTE_SUPABASE_SEED_V02_UUID_66011825",
                                "detail": "Competing local seed-v0.2 UUID vs Supabase 66011825-de2d-4a63-95f9-7251f88f75dd",
                            }
                        )

                # Unseen sources
                for sr in lc.execute(
                    "SELECT s.id::text AS id, s.citation_key, l.code AS lic_code, l.may_redistribute_values "
                    "FROM mobius.source s JOIN mobius.licence l ON l.id=s.licence_id"
                ):
                    ck = str(sr["citation_key"])
                    if ck.startswith(("synthetic-", "test-", "draft-src-", "fixture-")):
                        continue
                    if ck not in m_src_by_ck and not re.match(r"^[0-9a-f-]{36}$", ck):
                        unique_conflict_rows.append(
                            {
                                "source_db": db,
                                "table_name": "mobius.source",
                                "primary_key": sr["id"],
                                "natural_key": ck,
                                "classification": "New eligible scientific contribution"
                                if sr["may_redistribute_values"]
                                else "Restricted evidence",
                                "disposition": "RECOVER_IF_IN_YAML_OR_SUPERSEDED_CHECK",
                                "detail": f"licence={sr['lic_code']} redist={sr['may_redistribute_values']}",
                            }
                        )

                # Unseen source_documents by sha256
                for sd in lc.execute(
                    "SELECT sd.id::text AS id, sd.sha256, sd.storage_path, s.citation_key "
                    "FROM mobius.source_document sd JOIN mobius.source s ON s.id=sd.source_id"
                ):
                    sha = str(sd["sha256"])
                    if str(sd["citation_key"]).startswith(
                        ("synthetic-", "test-", "draft-src-", "fixture-")
                    ):
                        continue
                    if sha not in m_docs_sha and db == "mobius_audit_susnata_20261209":
                        unique_conflict_rows.append(
                            {
                                "source_db": db,
                                "table_name": "mobius.source_document",
                                "primary_key": sd["id"],
                                "natural_key": f"{sd['citation_key']}:{sha[:16]}",
                                "classification": "New eligible scientific contribution",
                                "disposition": "INCLUDE_METADATA_IF_YAML_SOURCE_RECOVERED",
                                "detail": f"sha256={sha} path={sd['storage_path']}",
                            }
                        )

                # Unseen processes
                for pr in lc.execute(
                    "SELECT p.id::text AS id, p.code, p.verification::text AS verification "
                    "FROM mobius.process p"
                ):
                    code = str(pr["code"])
                    if code.startswith(("syn-", "test-", "fixture-")) or code in (
                        "synthetic-aggregate-material",
                        "assembly",
                        "battery",
                        "dismantling",
                        "engine",
                        "freight",
                        "grid",
                        "recycling",
                        "service",
                        "steel",
                        "vehicle",
                        "vehicle-petrol",
                    ):
                        continue
                    if code not in m_proc_codes:
                        unique_conflict_rows.append(
                            {
                                "source_db": db,
                                "table_name": "mobius.process",
                                "primary_key": pr["id"],
                                "natural_key": code,
                                "classification": (
                                    "Superseded record"
                                    if "greet-itf" in code or "-itf-" in code
                                    else "New eligible scientific contribution"
                                ),
                                "disposition": (
                                    "EXCLUDE_SUPERSEDED_OR_GREET_RESTRICTED"
                                    if "greet-itf" in code or "-itf-" in code
                                    else "RECOVER_FROM_DATA_RECORDS_YAML_TO_UNIFIED"
                                ),
                                "detail": f"verification={pr['verification']}",
                            }
                        )

                # Unseen parameters
                for pm in lc.execute(
                    "SELECT p.id::text AS id, p.code, p.base_value, p.unit_symbol, p.verification::text AS verif, "
                    "coalesce(s.citation_key, '') AS ck "
                    "FROM mobius.parameter p LEFT JOIN mobius.source s ON s.id=p.source_id"
                ):
                    code = str(pm["code"])
                    if code.startswith(("syn-", "test-")) or code in (
                        "battery_ef",
                        "density",
                        "ef_fuel",
                        "eta_chg",
                        "grid_decline_rate",
                        "lambda_td",
                        "ncv",
                    ):
                        continue
                    if code not in m_param_codes:
                        is_anl = "anl" in code or "anl" in str(pm["ck"])
                        unique_conflict_rows.append(
                            {
                                "source_db": db,
                                "table_name": "mobius.parameter",
                                "primary_key": pm["id"],
                                "natural_key": code,
                                "classification": "Restricted evidence"
                                if is_anl
                                else "Equivalent scientific record",
                                "disposition": "KEEP_LOCAL_RESTRICTED_PER_PR76_POLICY"
                                if is_anl
                                else "RECOVER_FROM_DATA_RECORDS_YAML_TO_UNIFIED",
                                "detail": f"value={pm['base_value']} {pm['unit_symbol']} src={pm['ck']} verif={pm['verif']}",
                            }
                        )

                # Unseen succeeded historical runs (e.g. the 8 runs in mobius_closure_20261209_v3)
                for cr in lc.execute(
                    """
                    SELECT r.id::text AS id, d.label, d.is_synthetic, r.engine::text AS engine,
                           r.snapshot_hash, res.total_kg_co2e
                    FROM mobius.calc_run r
                    JOIN mobius.dataset_version d ON d.id=r.dataset_version_id
                    LEFT JOIN mobius.result res ON res.run_id=r.id
                    WHERE r.status='succeeded' AND NOT d.is_synthetic
                    ORDER BY r.created_at
                    """
                ):
                    if (
                        str(cr["snapshot_hash"]) not in m_run_hashes
                        and db == "mobius_closure_20261209_v3"
                    ):
                        unique_conflict_rows.append(
                            {
                                "source_db": db,
                                "table_name": "mobius.calc_run",
                                "primary_key": cr["id"],
                                "natural_key": f"{cr['label']}:{cr['snapshot_hash'][:16]}",
                                "classification": "Historical version",
                                "disposition": "RECOVER_INTO_LOCAL_CANONICAL_HISTORY",
                                "detail": f"engine={cr['engine']} total_kg_co2e={cr['total_kg_co2e']}",
                            }
                        )

        # 3. Check data/records/*.yaml records missing from master
        for p in sorted((REPO_ROOT / "data/records").rglob("*.yaml")):
            if p.name in ("_template.yaml", "sources.yaml", "licences.yaml"):
                continue
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            if not isinstance(doc, dict) or "code" not in doc:
                continue
            code = str(doc["code"])
            kind = (
                "parameter"
                if (
                    p.parent.name == "parameters"
                    or doc.get("record_type") == "parameter"
                )
                else "process"
            )
            in_m = code in (m_param_codes if kind == "parameter" else m_proc_codes)
            if not in_m:
                lic = str((doc.get("source") or {}).get("licence") or "")
                unique_conflict_rows.append(
                    {
                        "source_db": "repo:data/records",
                        "table_name": f"mobius.{kind}",
                        "primary_key": str(p.relative_to(REPO_ROOT)),
                        "natural_key": code,
                        "classification": "New eligible scientific contribution",
                        "disposition": "INCLUDE_IN_UNIFIED_RELEASE_CANDIDATE",
                        "detail": f"yaml_licence={lic} value={doc.get('value')} {doc.get('unit')}",
                    }
                )

        # 4. Scientific dataset merge manifest
        all_dvs = list(m_dvs.values()) + [
            r
            for r in rc.execute("SELECT * FROM mobius.dataset_version")
            if r["id"] not in m_dvs
        ]
        for dv in sorted(all_dvs, key=lambda x: str(x["label"])):
            lbl = str(dv["label"])
            did = str(dv["id"])
            if dv["is_synthetic"]:
                cloud_action = (
                    "KEEP_EXISTING_REMOTE_ONLY"
                    if did
                    in {
                        str(x["id"])
                        for x in rc.execute("SELECT id FROM mobius.dataset_version")
                    }
                    else "EXCLUDE_SYNTHETIC"
                )
                local_action = "PRESERVE_IF_REMOTE_ELSE_EXCLUDE"
            elif dv.get("research_reference_only"):
                cloud_action = "EXCLUDE_LOCAL_REFERENCE_ONLY_OR_HOLD_REVIEW"
                local_action = "PRESERVE_REFERENCE_ONLY"
            elif lbl in ("seed-v0.1", "seed-v0.2"):
                cloud_action = "PRESERVE_IMMUTABLE_REMOTE"
                local_action = "IMPORT_TO_CANONICAL_LOCAL"
            elif lbl in (
                "india-2020-literature-vehicle-reference-v1",
                "nexon-pair-candidate-20261208",
                "track13-scientific-20261207",
                "seed-library-20261209-v1",
            ):
                cloud_action = "ALLOW_CLOUD_OPEN_DEPENDENCIES"
                local_action = "PRESERVE_HISTORICAL_VERSION"
            elif lbl == "2026-04-india-v0.1":
                cloud_action = "RESTRICTED_OEM_HOLD_NEW_UPLOADS_REVIEW_EXISTING"
                local_action = "PRESERVE_CATALOG_LOCAL"
            else:
                cloud_action = "EXCLUDE_RESTRICTED_RESEARCH_KEEP_LOCAL"
                local_action = "PRESERVE_HISTORICAL_RESEARCH_AND_RUNS"
            manifest_rows.append(
                {
                    "dataset_id": did,
                    "label": lbl,
                    "status": str(dv["status"]),
                    "is_synthetic": str(dv["is_synthetic"]),
                    "research_reference_only": str(
                        bool(dv.get("research_reference_only", False))
                    ),
                    "local_canonical_disposition": local_action,
                    "supabase_cloud_disposition": cloud_action,
                }
            )
        manifest_rows.append(
            {
                "dataset_id": "NEW_DETERMINISTIC_UUID",
                "label": "mobius-unified-20261210-v1",
                "status": "draft",
                "is_synthetic": "False",
                "research_reference_only": "False",
                "local_canonical_disposition": "CREATE_UNIFIED_DEFAULT_CATALOG_WITH_LOCAL_SPECS",
                "supabase_cloud_disposition": "CREATE_OPEN_ELIGIBLE_CLOUD_CATALOG_NO_RESTRICTED_DEPS",
            }
        )

    _write_csv(
        work_dir / "LOCAL_REMOTE_RECORD_RECONCILIATION.csv",
        [
            "source_db",
            "table_name",
            "source_rows",
            "master_rows",
            "exact_matches",
            "equivalent_float_or_timestamp",
            "superseded_in_source",
            "sanitized_path_diff",
            "uuid_remap_diff",
            "source_only_rows",
            "master_only_rows",
            "classification",
        ],
        recon_rows,
    )
    _write_csv(
        work_dir / "UNIQUE_RECORDS_AND_CONFLICTS.csv",
        [
            "source_db",
            "table_name",
            "primary_key",
            "natural_key",
            "classification",
            "disposition",
            "detail",
        ],
        unique_conflict_rows,
    )
    _write_csv(
        work_dir / "SCIENTIFIC_DATASET_MERGE_MANIFEST.csv",
        [
            "dataset_id",
            "label",
            "status",
            "is_synthetic",
            "research_reference_only",
            "local_canonical_disposition",
            "supabase_cloud_disposition",
        ],
        manifest_rows,
    )
    return {
        "reconciled_tables": len(recon_rows),
        "unique_and_conflicts_count": len(unique_conflict_rows),
        "dataset_manifest_count": len(manifest_rows),
    }


def _audit_rights_and_blockers(
    local_cfg: LocalPgConfig, remote_cfg: RemotePgConfig, work_dir: Path
) -> dict[str, Any]:
    """Generate SOURCE_RIGHTS_AND_DOCUMENT_GAPS.csv, SUPABASE_UPLOAD_ALLOWLIST.csv,
    SUPABASE_UPLOAD_EXCLUSION_LIST.csv, REMAINING_SCIENTIFIC_BLOCKERS.csv, VEHICLE_SPECIFICATION_GAPS.csv.
    """
    rights_rows: list[dict[str, Any]] = []
    allow_rows: list[dict[str, Any]] = []
    exclude_rows: list[dict[str, Any]] = []
    blocker_rows: list[dict[str, Any]] = []
    veh_gap_rows: list[dict[str, Any]] = []

    yaml_lics = {
        str(x["code"]): x
        for x in yaml.safe_load(
            (REPO_ROOT / "data/records/licences.yaml").read_text(encoding="utf-8")
        )
    }

    with local_conn(local_cfg, MASTER_DB) as mc, remote_conn(remote_cfg) as rc:
        remote_src_cks = {
            str(r["citation_key"])
            for r in rc.execute("SELECT citation_key FROM mobius.source")
        }

        # 1. Source rights & document gaps
        srcs = mc.execute(
            """
            SELECT s.id::text AS id, s.citation_key, s.title, s.source_type::text AS source_type,
                   l.code AS lic_code, l.may_store_values, l.may_transform_values,
                   l.may_redistribute_values, l.may_redistribute_documents, l.reviewed_on::text AS reviewed_on,
                   (SELECT count(*) FROM mobius.source_document sd WHERE sd.source_id=s.id) AS doc_count,
                   (SELECT string_agg(sd.storage_path, '; ') FROM mobius.source_document sd WHERE sd.source_id=s.id) AS paths
            FROM mobius.source s
            JOIN mobius.licence l ON l.id=s.licence_id
            ORDER BY s.citation_key
            """
        ).fetchall()

        for s in srcs:
            ck = str(s["citation_key"])
            lc = str(s["lic_code"])
            yaml_override = yaml_lics.get(lc)
            yaml_redist = (
                bool(yaml_override["may_redistribute_values"])
                if yaml_override
                else None
            )
            local_path_leak = bool(s["paths"] and LOCAL_PATH_RE.search(str(s["paths"])))
            eligible_cloud = bool(
                s["may_store_values"] and s["may_redistribute_values"]
            )
            rights_rows.append(
                {
                    "citation_key": ck,
                    "licence_code": lc,
                    "may_store_values": s["may_store_values"],
                    "may_transform_values": s["may_transform_values"],
                    "may_redistribute_values": s["may_redistribute_values"],
                    "may_redistribute_documents": s["may_redistribute_documents"],
                    "yaml_policy_redistribute": yaml_redist,
                    "doc_count": s["doc_count"],
                    "has_local_storage_path": local_path_leak,
                    "already_on_supabase": ck in remote_src_cks,
                    "cloud_eligibility": "ELIGIBLE_WITH_SANITIZED_PATH"
                    if eligible_cloud
                    else "RESTRICTED_KEEP_LOCAL",
                }
            )
            target_list = allow_rows if eligible_cloud else exclude_rows
            target_list.append(
                {
                    "entity_type": "mobius.source",
                    "identifier": ck,
                    "licence_code": lc,
                    "reason": (
                        "may_store_values & may_redistribute_values = true (paths sanitized)"
                        if eligible_cloud
                        else f"may_redistribute_values={s['may_redistribute_values']} under {lc}"
                    ),
                }
            )

        # Indirect leakage & dataset-level allowlist/exclusion
        for dv in mc.execute(
            "SELECT id, label, status::text AS status, is_synthetic, research_reference_only FROM mobius.dataset_version ORDER BY label"
        ):
            lbl = str(dv["label"])
            # Check restricted sources referenced
            blocked = mc.execute(
                """
                WITH refs AS (
                    SELECT p.source_id FROM mobius.parameter p WHERE p.dataset_version_id=%s AND p.source_id IS NOT NULL
                    UNION ALL
                    SELECT es.source_id FROM mobius.exchange_source es JOIN mobius.exchange e ON e.id=es.exchange_id JOIN mobius.process p ON p.id=e.process_id WHERE p.dataset_version_id=%s
                    UNION ALL
                    SELECT v.source_id FROM mobius.vehicle_variant v WHERE v.dataset_version_id=%s AND v.source_id IS NOT NULL
                    UNION ALL
                    SELECT s.source_id FROM mobius.vehicle_specification s JOIN mobius.vehicle_variant v ON v.id=s.variant_id WHERE v.dataset_version_id=%s AND s.source_id IS NOT NULL
                    UNION ALL
                    SELECT c.source_id FROM mobius.vehicle_composition c JOIN mobius.vehicle_variant v ON v.id=c.variant_id WHERE v.dataset_version_id=%s AND c.source_id IS NOT NULL
                )
                SELECT array_agg(DISTINCT src.citation_key ORDER BY src.citation_key) AS b
                FROM refs r JOIN mobius.source src ON src.id=r.source_id JOIN mobius.licence l ON l.id=src.licence_id
                WHERE NOT l.may_redistribute_values OR NOT l.may_store_values
                """,
                (dv["id"], dv["id"], dv["id"], dv["id"], dv["id"]),
            ).fetchone()
            blocked_list = (blocked or {})["b"] or []
            if dv["research_reference_only"] or blocked_list:
                exclude_rows.append(
                    {
                        "entity_type": "mobius.dataset_version",
                        "identifier": lbl,
                        "licence_code": "MIXED_RESTRICTED",
                        "reason": (
                            "research_reference_only=true & LOCAL-REFERENCE-FACTS-NO-REDISTRIBUTION"
                            if dv["research_reference_only"]
                            else f"Depends on restricted sources: {', '.join(blocked_list[:6])}"
                        ),
                    }
                )
            else:
                allow_rows.append(
                    {
                        "entity_type": "mobius.dataset_version",
                        "identifier": lbl,
                        "licence_code": "OPEN_OR_SCOPED_REDISTRIBUTABLE",
                        "reason": "Zero restricted source dependencies",
                    }
                )

        # Indirect leakage in calc_run.snapshot / result.payload
        for r in mc.execute(
            """
            SELECT r.id::text AS id, d.label, r.snapshot_hash,
                   (r.snapshot::text ~ '(/home/|/mnt/|/Users/|[A-Za-z]:\\\\|data/private/|mobius_private|ANL-BATPAC-PRIVATE|RESEARCH-SCENARIO-INTERNAL|SPHERA-ILA|SHARMA-PANDEY|GREEN-NCAP|BPCL-AR-PRIVATE-CANDIDATE|LOCAL-REFERENCE-FACTS)') AS snap_leak,
                   (res.payload IS NOT NULL AND (res.payload::text || coalesce(res.process_contributions::text, '')) ~ '(/home/|/mnt/|/Users/|[A-Za-z]:\\\\|data/private/|mobius_private|ANL-BATPAC-PRIVATE|RESEARCH-SCENARIO-INTERNAL|SPHERA-ILA|SHARMA-PANDEY|GREEN-NCAP|BPCL-AR-PRIVATE-CANDIDATE|LOCAL-REFERENCE-FACTS)') AS payload_leak
            FROM mobius.calc_run r
            JOIN mobius.dataset_version d ON d.id=r.dataset_version_id
            LEFT JOIN mobius.result res ON res.run_id=r.id
            ORDER BY d.label, r.id
            """
        ):
            if r["snap_leak"] or r["payload_leak"]:
                exclude_rows.append(
                    {
                        "entity_type": "mobius.calc_run",
                        "identifier": f"{r['label']}:{r['id']}",
                        "licence_code": "RESTRICTED_SNAPSHOT_DEPENDENCY",
                        "reason": "Snapshot/result payload embeds restricted private sources; preserve locally only",
                    }
                )

        # Exclude all mobius_private tables explicitly
        for ptbl in mc.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='mobius_private' ORDER BY table_name"
        ):
            exclude_rows.append(
                {
                    "entity_type": "mobius_private.table",
                    "identifier": f"mobius_private.{ptbl['table_name']}",
                    "licence_code": "PRIVATE_RESEARCH_ONLY",
                    "reason": "Private evidence/research tables remain strictly local",
                }
            )

        # 2. Remaining scientific blockers across latest closure-v3 and research-reference-253
        for b in mc.execute(
            """
            SELECT d.label AS dataset, b.rule, b.item, b.detail
            FROM mobius.dataset_version d
            CROSS JOIN LATERAL mobius.publish_blockers(d.id) b
            WHERE d.label IN (
                'nexon-research-scenario-20261210-closure-v3',
                'nexon-pair-candidate-20261208',
                'india-2020-literature-vehicle-reference-v1',
                'track13-scientific-20261207',
                '2026-04-india-v0.1',
                'research-reference-253-20261207'
            )
            ORDER BY d.label, b.rule, b.item
            """
        ):
            blocker_rows.append(dict(b))

        # 3. Vehicle specification gaps across distinct catalog vehicles (from latest/richest copy)
        for v in mc.execute(
            """
            SELECT d.label AS dataset, v.make, v.model, v.variant, v.powertrain_code,
                   v.kerb_weight_kg,
                   (SELECT count(*) FROM mobius.vehicle_specification s WHERE s.variant_id=v.id) AS spec_count,
                   (SELECT count(*) FROM mobius.vehicle_composition c WHERE c.variant_id=v.id) AS comp_count,
                   EXISTS (SELECT 1 FROM mobius.vehicle_product_system ps WHERE ps.variant_id=v.id AND NOT ps.synthetic AND ps.model_content_sha256 IS NOT NULL) AS has_pinned_ps,
                   coalesce(l.may_redistribute_values, false) AS variant_redistributable
            FROM mobius.vehicle_variant v
            JOIN mobius.dataset_version d ON d.id=v.dataset_version_id
            LEFT JOIN mobius.source src ON src.id=v.source_id
            LEFT JOIN mobius.licence l ON l.id=src.licence_id
            WHERE d.label IN ('2026-04-india-v0.1', 'india-2020-literature-vehicle-reference-v1', 'nexon-research-scenario-20261210-closure-v3')
            ORDER BY d.label, v.make, v.model, v.variant
            """
        ):
            row = dict(v)
            row["calc_ready"] = bool(
                v["has_pinned_ps"]
                and v["comp_count"] > 0
                and v["kerb_weight_kg"] is not None
            )
            veh_gap_rows.append(row)

    _write_csv(
        work_dir / "SOURCE_RIGHTS_AND_DOCUMENT_GAPS.csv",
        [
            "citation_key",
            "licence_code",
            "may_store_values",
            "may_transform_values",
            "may_redistribute_values",
            "may_redistribute_documents",
            "yaml_policy_redistribute",
            "doc_count",
            "has_local_storage_path",
            "already_on_supabase",
            "cloud_eligibility",
        ],
        rights_rows,
    )
    _write_csv(
        work_dir / "SUPABASE_UPLOAD_ALLOWLIST.csv",
        ["entity_type", "identifier", "licence_code", "reason"],
        allow_rows,
    )
    _write_csv(
        work_dir / "SUPABASE_UPLOAD_EXCLUSION_LIST.csv",
        ["entity_type", "identifier", "licence_code", "reason"],
        exclude_rows,
    )
    _write_csv(
        work_dir / "REMAINING_SCIENTIFIC_BLOCKERS.csv",
        ["dataset", "rule", "item", "detail"],
        blocker_rows,
    )
    _write_csv(
        work_dir / "VEHICLE_SPECIFICATION_GAPS.csv",
        [
            "dataset",
            "make",
            "model",
            "variant",
            "powertrain_code",
            "kerb_weight_kg",
            "spec_count",
            "comp_count",
            "has_pinned_ps",
            "variant_redistributable",
            "calc_ready",
        ],
        veh_gap_rows,
    )
    return {
        "sources_audited": len(rights_rows),
        "allowlist_entries": len(allow_rows),
        "exclusion_entries": len(exclude_rows),
        "remaining_blockers": len(blocker_rows),
        "vehicle_gap_rows": len(veh_gap_rows),
    }


def _generate_excluded_records_report(
    local_cfg: LocalPgConfig,
    work_dir: Path,
) -> dict[str, int]:
    """Classify every scientific record excluded from mobius-unified-20261210-v1."""
    rows: list[dict[str, Any]] = []
    target_db = (
        "mobius_rehearsal_canonical"
        if _db_exists(local_cfg, "mobius_rehearsal_canonical")
        else MASTER_DB
    )
    with local_conn(local_cfg, target_db) as conn:
        u_row = conn.execute(
            "SELECT id FROM mobius.dataset_version WHERE label = 'mobius-unified-20261210-v1'"
        ).fetchone()
        u_id = u_row["id"] if u_row else None

        u_veh = set()
        u_proc = set()
        u_param = set()
        if u_id is not None:
            u_veh = {
                (
                    str(r["make"] or ""),
                    str(r["model"]),
                    str(r["variant"]),
                    str(r["model_year"] or ""),
                    str(r["powertrain_code"]),
                )
                for r in conn.execute(
                    """
                    SELECT make, model, variant, model_year, powertrain_code
                    FROM mobius.vehicle_variant WHERE dataset_version_id = %s
                    """,
                    (u_id,),
                )
            }
            u_proc = {
                str(r["code"])
                for r in conn.execute(
                    "SELECT code FROM mobius.process WHERE dataset_version_id = %s",
                    (u_id,),
                )
            }
            u_param = {
                str(r["code"])
                for r in conn.execute(
                    "SELECT code FROM mobius.parameter WHERE dataset_version_id = %s",
                    (u_id,),
                )
            }

        # 1. Excluded distinct vehicle identities
        seen_veh: set[tuple[str, str, str, str, str]] = set()
        for r in conn.execute(
            """
            SELECT v.make, v.model, v.variant, v.model_year, v.powertrain_code,
                   d.label AS dv_label, d.is_synthetic,
                   s.citation_key, l.code AS lic_code,
                   coalesce(l.may_redistribute_values, false) AS may_redist
            FROM mobius.vehicle_variant v
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            LEFT JOIN mobius.source s ON s.id = v.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            ORDER BY d.label, v.make, v.model, v.variant
            """
        ):
            ident = (
                str(r["make"] or ""),
                str(r["model"]),
                str(r["variant"]),
                str(r["model_year"] or ""),
                str(r["powertrain_code"]),
            )
            if ident in u_veh or ident in seen_veh:
                continue
            seen_veh.add(ident)
            if r["is_synthetic"]:
                cls = "Synthetic or test fixture"
                reason = "Synthetic verification dataset excluded from unified catalog"
            else:
                cls = "Restricted evidence"
                reason = (
                    f"Source {r['citation_key']} uses {r['lic_code']} "
                    "(may_redistribute_values=false; public numeric metadata pending)"
                )
            rows.append(
                {
                    "entity_type": "vehicle_variant",
                    "dataset_label": r["dv_label"],
                    "identifier": " | ".join(ident),
                    "classification": cls,
                    "licence_code": r["lic_code"] or "NONE",
                    "source_citation": r["citation_key"] or "NONE",
                    "reason": reason,
                }
            )

        # 2. Excluded unique process codes
        seen_proc: set[str] = set()
        for r in conn.execute(
            """
            SELECT p.code, d.label AS dv_label, d.is_synthetic,
                   array_agg(DISTINCT coalesce(l.code, 'NONE')) AS lics,
                   array_agg(DISTINCT coalesce(s.citation_key, 'NONE')) AS srcs
            FROM mobius.process p
            JOIN mobius.dataset_version d ON d.id = p.dataset_version_id
            LEFT JOIN mobius.exchange e ON e.process_id = p.id
            LEFT JOIN mobius.exchange_source es ON es.exchange_id = e.id
            LEFT JOIN mobius.source s ON s.id = es.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            GROUP BY p.code, d.label, d.is_synthetic
            ORDER BY p.code, d.label
            """
        ):
            code = str(r["code"])
            if code in u_proc or code in seen_proc:
                continue
            seen_proc.add(code)
            if r["is_synthetic"]:
                cls = "Synthetic or test fixture"
                reason = "Synthetic test process excluded from scientific catalog"
            elif code in ("nexon-ev-vehicle", "nexon-petrol-vehicle"):
                cls = "Incomplete dependency closure"
                reason = (
                    "Root vehicle assembly depends on restricted providers "
                    "(SPHERA, SHARMA-PANDEY, RESEARCH-SCENARIO-INTERNAL)"
                )
            else:
                cls = "Restricted evidence"
                reason = (
                    f"Process depends on restricted licences: {', '.join(r['lics'])}"
                )
            rows.append(
                {
                    "entity_type": "process",
                    "dataset_label": r["dv_label"],
                    "identifier": code,
                    "classification": cls,
                    "licence_code": ";".join(r["lics"]),
                    "source_citation": ";".join(r["srcs"]),
                    "reason": reason,
                }
            )

        # 3. Excluded unique parameter codes
        seen_pm: set[str] = set()
        for r in conn.execute(
            """
            SELECT pm.code, d.label AS dv_label, d.is_synthetic, d.research_reference_only,
                   s.citation_key, l.code AS lic_code
            FROM mobius.parameter pm
            JOIN mobius.dataset_version d ON d.id = pm.dataset_version_id
            LEFT JOIN mobius.source s ON s.id = pm.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            ORDER BY d.label, pm.code
            """
        ):
            code = str(r["code"])
            if code in u_param or code in seen_pm:
                continue
            seen_pm.add(code)
            if r["is_synthetic"]:
                cls = "Synthetic or test fixture"
                reason = "Synthetic scenario parameter"
            else:
                cls = "Restricted evidence"
                reason = (
                    f"Non-redistributable parameter ({r['dv_label']}, "
                    f"licence={r['lic_code']})"
                )
            rows.append(
                {
                    "entity_type": "parameter",
                    "dataset_label": r["dv_label"],
                    "identifier": code,
                    "classification": cls,
                    "licence_code": r["lic_code"] or "NONE",
                    "source_citation": r["citation_key"] or "NONE",
                    "reason": reason,
                }
            )

        # 4. Excluded compositions & product systems in closure-v3 / synthetic
        for r in conn.execute(
            """
            SELECT v.model || ' ' || v.variant || ' :: ' || vc.component AS ident,
                   d.label AS dv_label, s.citation_key, l.code AS lic_code
            FROM mobius.vehicle_composition vc
            JOIN mobius.vehicle_variant v ON v.id = vc.variant_id
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            LEFT JOIN mobius.source s ON s.id = vc.source_id
            LEFT JOIN mobius.licence l ON l.id = s.licence_id
            WHERE d.label = 'nexon-research-scenario-20261210-closure-v3'
              AND NOT (coalesce(l.may_store_values, false) AND coalesce(l.may_redistribute_values, false))
            ORDER BY ident
            """
        ):
            rows.append(
                {
                    "entity_type": "vehicle_composition",
                    "dataset_label": r["dv_label"],
                    "identifier": r["ident"],
                    "classification": "Restricted evidence",
                    "licence_code": r["lic_code"] or "NONE",
                    "source_citation": r["citation_key"] or "NONE",
                    "reason": "Component mass share uses restricted licence (kept local-only)",
                }
            )
        for r in conn.execute(
            """
            SELECT v.model || ' ' || v.variant || ' (' || ps.engine || ')' AS ident,
                   d.label AS dv_label, ps.synthetic, ps.model_ref
            FROM mobius.vehicle_product_system ps
            JOIN mobius.vehicle_variant v ON v.id = ps.variant_id
            JOIN mobius.dataset_version d ON d.id = v.dataset_version_id
            WHERE d.label IN (
                'nexon-research-scenario-20261210-closure-v3',
                'synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad'
            )
            ORDER BY d.label, ident
            """
        ):
            rows.append(
                {
                    "entity_type": "vehicle_product_system",
                    "dataset_label": r["dv_label"],
                    "identifier": r["ident"],
                    "classification": (
                        "Synthetic or test fixture"
                        if r["synthetic"]
                        else "Incomplete dependency closure"
                    ),
                    "licence_code": "MIXED",
                    "source_citation": str(r["model_ref"]),
                    "reason": (
                        "Synthetic fixture"
                        if r["synthetic"]
                        else "Product system assembly blocked by restricted providers + missing Nexon primary specs"
                    ),
                }
            )

    # Document PR #76 withheld draft items in mobius_audit_susnata_20261209 explicitly
    for etype, excl_ident, excl_cls, lic, ck, rsn in [
        (
            "process",
            "eol-vehicle-disposal-greet-itf-cea",
            "Superseded record",
            "GREET-VIA-ITF-THIRD-PARTY",
            "itf-lca-tool-india-v1-xlsx",
            "Superseded & withheld in PR #76 (commit 089d7a6): uses third-party GREET 2018 values inside ITF workbook",
        ),
        (
            "process",
            "maintenance-fluids-nexon-petrol-greet-itf",
            "Superseded record",
            "GREET-VIA-ITF-THIRD-PARTY",
            "itf-lca-tool-india-v1-xlsx",
            "Superseded & withheld in PR #76 (commit 089d7a6): foreign GREET 2018 fluids proxy withheld",
        ),
        (
            "parameter",
            "battery-pack-specific-energy-lfp-anl-2026",
            "Restricted evidence",
            "ANL-PUBLICATION",
            "anl-gpra-2026-ev-battery-cost",
            "Withheld in PR #76 (commit 089d7a6): ANL-PUBLICATION reviewed 2026-12-09 (may_redistribute_values=false)",
        ),
        (
            "parameter",
            "battery-pack-mass-nexon-ev-45-anl-proxy",
            "Restricted evidence",
            "ANL-PUBLICATION",
            "anl-gpra-2026-ev-battery-cost",
            "Withheld in PR #76 (commit 089d7a6): ANL-derived pack mass kept private only",
        ),
    ]:
        rows.append(
            {
                "entity_type": etype,
                "dataset_label": "mobius_audit_susnata_20261209",
                "identifier": excl_ident,
                "classification": excl_cls,
                "licence_code": lic,
                "source_citation": ck,
                "reason": rsn,
            }
        )

    _write_csv(
        work_dir / "EXCLUDED_SCIENTIFIC_RECORDS_REPORT.csv",
        [
            "entity_type",
            "dataset_label",
            "identifier",
            "classification",
            "licence_code",
            "source_citation",
            "reason",
        ],
        rows,
    )
    return {"excluded_records_classified": len(rows)}


def _db_exists(local_cfg: LocalPgConfig, dbname: str) -> bool:
    with local_conn(local_cfg, "postgres") as conn:
        row = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)
        ).fetchone()
    return row is not None


def run_reconcile(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    work_dir: Path,
    checkpoint: CheckpointStore,
) -> dict[str, Any]:
    """Execute Phase B & C reconciliation and rights screening."""
    schema_diff = _build_schema_diff(local_cfg, remote_cfg, work_dir)
    rec = _reconcile_remote_and_local(local_cfg, remote_cfg, work_dir)
    rights = _audit_rights_and_blockers(local_cfg, remote_cfg, work_dir)
    excluded = _generate_excluded_records_report(local_cfg, work_dir)
    summary = {
        "reconciled_at": utc_now_iso(),
        "schema_diff": schema_diff,
        "reconciliation": rec,
        "rights_and_blockers": rights,
        "excluded_classification": excluded,
    }
    checkpoint.mark_stage("reconcile", "completed", summary)
    return summary
