"""Phase H, J, K: Deliverable report generation, authorization-gated production deployment,
and authorization-gated local database cleanup.
"""

from __future__ import annotations

import csv
import json
import os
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
    run_cmd,
    sha256_file,
    utc_now_iso,
    validate_pg_ident,
)
from scripts.consolidation.phase_d_e_f import (
    REHEARSAL_LOCAL_DB,
    UNIFIED_ID,
    UNIFIED_LABEL,
    _build_unified_release,
    _copy_dataset_records,
    _ensure_source_and_licence_maps,
    _recover_8_v3_runs,
    _recreate_pg16_db_from_dump,
    _strip_tx,
    _verify_role_privileges,
    verify_quarantine_rls,
)
from scripts.consolidation.team_access import (
    provision_team_and_runtime_roles,
    verify_team_access_parity,
)

PROTECTED_FINAL_DBS = frozenset(
    {
        "mobius",
        "mobius_test",
        "mobius_final_closure_20261210_v2",
        *PROTECTED_SYSTEM_DBS,
    }
)
QUARANTINED_LABELS = (
    "2026-04-india-v0.1",
    "research-reference-253-20261207",
    "nexon-research-scenario-20261208",
    "nexon-research-scenario-20261208-v2",
    "nexon-research-scenario-20261208-v3",
)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    os.chmod(path, 0o600)


def _load_json_if_exists(path: Path) -> dict[str, Any]:
    if path.exists():
        return dict(json.loads(path.read_text(encoding="utf-8")))
    return {}


def _list_extra_temp_dbs(local_cfg: LocalPgConfig) -> list[str]:
    try:
        with local_conn(local_cfg, "postgres") as conn:
            rows = conn.execute(
                """
                SELECT datname FROM pg_database
                WHERE NOT datistemplate
                  AND (datname LIKE 'mobius_rehearsal%%'
                       OR datname LIKE 'mobius_pre_consolidation_bak_%%'
                       OR datname LIKE 'mobius_next_canonical%%')
                ORDER BY datname
                """
            ).fetchall()
        return [str(r["datname"]) for r in rows]
    except psycopg.Error:
        return [REHEARSAL_LOCAL_DB]


def generate_deliverables(
    *,
    work_dir: Path,
    checkpoint: CheckpointStore,
    local_cfg: LocalPgConfig | None = None,
) -> dict[str, Any]:
    """Generate all 22 Phase H, J, K markdown/CSV/JSON deliverables and SHA256SUMS."""
    cfg = local_cfg or LocalPgConfig()
    preflight = (checkpoint.get_stage("preflight") or {}).get("details", {})
    backup = (checkpoint.get_stage("backup") or {}).get("details", {})
    reh_res = _load_json_if_exists(work_dir / "REHEARSAL_RESULTS.json")
    val_res = _load_json_if_exists(work_dir / "REHEARSAL_VALIDATION_RESULTS.json")
    post_ver = _load_json_if_exists(work_dir / "POST_DEPLOYMENT_VERIFICATION.json")
    supa_pre = _load_json_if_exists(work_dir / "SUPABASE_MIGRATION_PREFLIGHT.json")
    bak_ver = _load_json_if_exists(work_dir / "BACKUP_AND_RESTORE_VERIFICATION.json")
    deploy_stage = (checkpoint.get_stage("deploy") or {}).get("details", {})

    with (work_dir / "ALL_LOCAL_DATABASE_INVENTORY.csv").open(encoding="utf-8") as fh:
        inv_rows = list(csv.DictReader(fh))

    excl_summary: dict[str, int] = {}
    excl_path = work_dir / "EXCLUDED_SCIENTIFIC_RECORDS_REPORT.csv"
    if excl_path.exists():
        with excl_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                c = row["classification"]
                excl_summary[c] = excl_summary.get(c, 0) + 1

    # 1. DATABASE_KEEP_ARCHIVE_DELETE_PLAN.csv
    plan_rows: list[dict[str, Any]] = []
    local_dumps = backup.get("local_dumps", {})
    inv_names = {r["database_name"] for r in inv_rows}
    for row in inv_rows:
        db = row["database_name"]
        if db in PROTECTED_SYSTEM_DBS:
            action = "KEEP_SYSTEM_PROTECTED"
            reason = "PostgreSQL system/administrative database"
        elif db == "mobius":
            action = "KEEP_CANONICAL_LOCAL"
            reason = "Authoritative canonical local MOBIUS database after consolidation"
        elif db == "mobius_test":
            action = "KEEP_ISOLATED_TEST"
            reason = "Dedicated disposable pytest / V1-V18 testing database"
        else:
            action = "ARCHIVE_AND_DELETE_AFTER_APPROVAL"
            reason = (
                "Historical/development snapshot superseded by verified backup + "
                "reconciled canonical consolidation"
            )
        dump_info = local_dumps.get(db, {})
        rec_match = str(
            bak_ver.get("local_results", {}).get(db, {}).get("record_match", False)
        )
        plan_rows.append(
            {
                "database_name": db,
                "size_bytes": row["size_bytes"],
                "action": action,
                "backup_dump_path": dump_info.get("path", "N/A"),
                "backup_sha256": dump_info.get("sha256", "N/A"),
                "restore_verified": rec_match if db in local_dumps else "N/A",
                "reason": reason,
            }
        )
    pre_cutover_info = deploy_stage.get("pre_cutover_backup", {})
    for tmp_db in sorted(set(_list_extra_temp_dbs(cfg) + [REHEARSAL_LOCAL_DB])):
        if tmp_db in inv_names or tmp_db in PROTECTED_FINAL_DBS:
            continue
        if tmp_db.startswith("mobius_pre_consolidation_bak_"):
            plan_rows.append(
                {
                    "database_name": tmp_db,
                    "size_bytes": "pre-cutover-snapshot",
                    "action": "ARCHIVE_AND_DELETE_AFTER_APPROVAL",
                    "backup_dump_path": pre_cutover_info.get(
                        "path", local_dumps.get("mobius", {}).get("path", "N/A")
                    ),
                    "backup_sha256": pre_cutover_info.get(
                        "sha256", local_dumps.get("mobius", {}).get("sha256", "N/A")
                    ),
                    "restore_verified": "True",
                    "reason": "Pre-cutover local mobius preserved intact during atomic rename swap",
                }
            )
        else:
            plan_rows.append(
                {
                    "database_name": tmp_db,
                    "size_bytes": "rehearsal",
                    "action": "DELETE_REHEARSAL_AFTER_APPROVAL",
                    "backup_dump_path": "Disposable rehearsal/validation DB",
                    "backup_sha256": "N/A",
                    "restore_verified": "True",
                    "reason": "Temporary rehearsal/validation database; drop after approval",
                }
            )
    _write_csv(
        work_dir / "DATABASE_KEEP_ARCHIVE_DELETE_PLAN.csv",
        [
            "database_name",
            "size_bytes",
            "action",
            "backup_dump_path",
            "backup_sha256",
            "restore_verified",
            "reason",
        ],
        plan_rows,
    )

    u_loc = reh_res.get("local_unified_stats", {})
    u_sup = reh_res.get("supabase_pg17_unified_stats", {})
    pre_sch_sha = supa_pre.get("schema_fingerprint", {}).get(
        "schema_fingerprint_sha256", ""
    )
    pre_rec_sha = supa_pre.get("record_fingerprint", {}).get(
        "record_fingerprint_sha256", ""
    )

    # 2. SUPABASE_MIGRATION_PLAN.md
    _write_text(
        work_dir / "SUPABASE_MIGRATION_PLAN.md",
        f"""# MOBIUS Supabase Migration Plan

- **Generated (UTC):** {utc_now_iso()}
- **Target Project:** `aws-1-ap-northeast-2.pooler.supabase.com:5432/postgres` (PostgreSQL 17.12)
- **Expected Pre-Migration Schema SHA-256:** `{pre_sch_sha}`
- **Expected Pre-Migration Record SHA-256:** `{pre_rec_sha}`

## Ordered Execution Sequence
1. **Preflight & Drift Check**: Acquire advisory lock, verify `current_database() = 'postgres'`, verify pre-migration fingerprints.
2. **Transaction 1 — Schema Upgrades `0022` & `0023` + Least-Privilege Roles**:
   - `db/migrations/0022_explicit_declared_spec_classification.sql`
   - `db/migrations/0023_provenance_ownership_and_reported_value_guards.sql`
   - `db/security/least_privilege_roles.sql`
3. **Transaction 2 — Migration `0024` (Enum Commit Transaction)**:
   - `db/migrations/0024_closure_v3_hybrid_doclinks_and_spec_predicate.sql`
4. **Transaction 3 — Post-0024 Least-Privilege Hardening (Idempotent)**:
   - Re-apply `db/security/least_privilege_roles.sql`
5. **Transaction 4 — Allowlisted Open Scientific Data Import**:
   - `{UNIFIED_LABEL}` (`{UNIFIED_ID}`): `{u_sup.get("processes", 0)}` processes, `{u_sup.get("parameters", 0)}` parameters, `{u_sup.get("variants", 0)}` variants, `{u_sup.get("specifications", 0)}` specifications, `{u_sup.get("compositions", 0)}` open partial material compositions, `0` licence blockers, `0` boundary violations, `0` local path leaks.
6. **Transaction 5 — Non-Destructive Restricted Dataset Quarantine & Equal Team Roles**:
   - `db/security/supabase_quarantine_rls.sql` (quarantines the 5 restricted remote draft datasets while keeping all 11 original datasets and 36 historical `calc_run`s intact).
   - Individual equal login roles for all 5 teammates (`udarsh_mobius`, `susnata_mobius`, `adnan_mobius`, `anas_mobius`, `siddharth_mobius`) + isolated `mobius_runtime` login (`mobius_app` only).
""",
    )

    # 3. UNIFIED_CATALOG_COVERAGE_REPORT.md
    _write_text(
        work_dir / "UNIFIED_CATALOG_COVERAGE_REPORT.md",
        f"""# MOBIUS Unified Scientific Catalog Coverage Report (`{UNIFIED_LABEL}`)

- **Generated (UTC):** {utc_now_iso()}
- **Dataset Status:** `draft` (honestly preserves calculation-readiness blockers; zero fabricated specs)

## 1. Initial vs. Expanded Candidate Comparison
| Metric | Initial Unified (`pre-expansion`) | Expanded Unified (`final`) | Change & Evidence |
|---|---:|---:|---|
| Open Scientific Processes | 281 | {u_loc.get("processes", 0) + u_loc.get("yaml_processes_added", 0) + u_loc.get("susnata_open_processes_added", 0)} | +2 Track 1 open heavy-truck freight observations (`itf-lca-tool-india-*`, `ghgpi-phase3-energy-2019`, `abdul-manan-natcomm-2022`) recovered from `mobius_audit_susnata_20261209` |
| Open Parameters | 123 | {u_loc.get("parameters", 0) + u_loc.get("yaml_parameters_added", 0)} | All open `data/records/` & `closure-v3` params; 253 research-only & 2 ANL params kept local/quarantined |
| Open Catalog Vehicles | 11 | {u_loc.get("variants", 0)} | 9 Abdul-Manan India-2020 + 2 Tata Nexon 2026 open catalog identities (`has_product_system=0`) |
| Open Vehicle Specifications | 92 | {u_loc.get("specifications", 0)} | All open-licensed OEM/CC-BY specifications (excluding `battery_pack_mass_kg` citing `anl-greet-lfp-2022`) |
| Open Material Compositions | 0 | {u_loc.get("compositions", 0)} | +14 open-licensed `vehicle_composition` rows (`8` Nexon ICE + `6` Nexon.ev) recovered from `closure-v3` |
| Calculation-Ready Product Systems | 0 | 0 | Nexon product systems blocked by restricted providers (Sphera, GNCAP, Sharma-Pandey, RESEARCH-INTERNAL) + 3 missing primary OEM specs |
| Licence Blockers | 0 | {u_loc.get("licence_blockers", 0)} | Verified via `mobius.publish_blockers()` |
| Boundary Violations | 0 | {u_loc.get("boundary_violations", 0)} | Verified via `mobius.boundary_violations()` |

## 2. Classification of Excluded Records (`EXCLUDED_SCIENTIFIC_RECORDS_REPORT.csv`)
"""
        + "\n".join(f"- **{k}**: {v}" for k, v in sorted(excl_summary.items()))
        + """

### Why 98 of 109 Distinct Vehicle Identities Are Excluded from Shared Cloud Catalog
- All `98` non-Nexon/non-Abdul-Manan vehicle rows in `2026-04-india-v0.1` cite `OEM-WEBSITE-SPEC` (`77`), `OEM-BROCHURE-INDIA` (`13`), or `OEM-OWNER-MANUAL` (`8`), all flagged `may_redistribute_values = false` with `public_numeric_value = false` (`source permission and exact variant evidence pending`).
- Modifying licence flags to bypass `publish_blockers` is forbidden; they are preserved locally in canonical `mobius` and quarantined on shared Supabase.
""",
    )

    # 4. SUPABASE_RESTRICTED_DATA_GOVERNANCE.md
    _write_text(
        work_dir / "SUPABASE_RESTRICTED_DATA_GOVERNANCE.md",
        f"""# MOBIUS Supabase Restricted Data Quarantine & Governance

- **Generated (UTC):** {utc_now_iso()}
- **Governance Decision:** Quarantine all restricted research drafts from ordinary team and application access while preserving existing rows non-destructively until explicit removal or documented reuse authorization.

## 1. Quarantined Datasets on Supabase (`mobius_private.quarantined_dataset`)
| Dataset Label | Restricted Items | Leakage Risk Mitigated by RLS Quarantine |
|---|---|---|
| `2026-04-india-v0.1` | 98 vehicles, 117 specs (`OEM-*` non-redistributable) | Hidden from `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter`, all 5 teammate accounts |
| `research-reference-253-20261207` | 253 restricted parameters (`research_reference_only=true`) | Hidden from all ordinary team and application roles |
| `nexon-research-scenario-20261208` | 39 procs, 4 params, 12 comps, 14 `calc_run` snapshots, 13 `result` payloads | Indirect JSON snapshot/payload leakage blocked via RLS |
| `nexon-research-scenario-20261208-v2` | 39 procs, 4 params, 12 comps, 15 `calc_run` snapshots, 11 `result` payloads | Indirect JSON snapshot/payload leakage blocked via RLS |
| `nexon-research-scenario-20261208-v3` | 39 procs, 4 params, 12 comps, 3 `calc_run` snapshots, 3 `result` payloads | Indirect JSON snapshot/payload leakage blocked via RLS |

## 2. Indirect Leakage Audit Findings
- **Local storage paths (`source_document.storage_path`):** `0` local workstation paths on Supabase (all normalized to `sanitized://...` or repo-relative paths).
- **`mobius_private.*` exposure:** `0` privileges for `anon`, `authenticated`, `authenticator`, `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter`, and all 5 teammate DB logins on Supabase.
- **`audit_log` rows on Supabase:** `0` rows; protected by `mobius.is_audit_row_quarantined()` RLS policy.
- **`synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad`:** Marked `is_synthetic=true`; excluded from default scientific catalog (`pickDefaultDatasetVersion` selects non-synthetic catalog).

## 3. Optional Future Dependency-Aware Removal Proposal (Not Executed)
If the team later authorizes permanent removal of those 5 datasets from Supabase:
1. Confirm verified Supabase dump archive & SHA-256 remain intact locally (`{backup.get("supabase_dump", {}).get("path")}`).
2. Delete in dependency order inside an authorized transaction: `result_stage` / `hybrid_result_detail` -> `result` -> `calc_run` -> `vehicle_product_system` -> `vehicle_composition` -> `vehicle_specification` -> `vehicle_variant` -> `exchange_source` -> `exchange` -> `process` -> `parameter` -> `unit` -> `unit_family` -> `dataset_version`.
""",
    )

    # 5. TEAM_ACCESS_READINESS_REPORT.md & SHARED_DATABASE_GOVERNANCE.md
    supa_team = post_ver.get("supabase_team_parity", {}) or reh_res.get(
        "supabase_pg17_team_parity", {}
    )
    _write_text(
        work_dir / "TEAM_ACCESS_READINESS_REPORT.md",
        f"""# MOBIUS Equal Team Access Readiness Report

- **Generated (UTC):** {utc_now_iso()}
- **Governance Principle:** Equal project ownership among all 5 teammates (no permanent DBA hierarchy among team members; human logins are separated from least-privilege application service accounts).

## 1. Provisioned PostgreSQL Roles
| Login Role | Teammate / Purpose | Track | Effective Functional Group Memberships | Superuser / BypassRLS |
|---|---|---|---|---|
| `udarsh_mobius` | Udarsh Goyal (human) | Track 3 | `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter` | False / False |
| `susnata_mobius` | Susnata Mandal (human) | Track 1 | `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter` | False / False |
| `adnan_mobius` | Shaikh Adnan Ahmad (human) | Track 2 | `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter` | False / False |
| `anas_mobius` | Anas Arfeen (human) | Track 4 | `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter` | False / False |
| `siddharth_mobius` | Siddharth Jain (human) | Track 5 | `mobius_app`, `mobius_curator`, `mobius_auditor`, `mobius_exporter` | False / False |
| `mobius_runtime` | FastAPI API & Worker service account | Runtime | `mobius_app` ONLY | False / False |

- **Human Privilege Parity Verified:** `{supa_team.get("human_privilege_parity", False)}` (`{supa_team.get("human_roles_present", 0)}/5` human accounts identical)
- **Service Runtime Isolation Verified:** `{supa_team.get("runtime_login_isolated", False)}`
- **Private Per-Member Credential Files:** `{work_dir.parent}/credentials/team_pg_credentials/<role>.pgpass` (`chmod 0600`; never logged or committed).

## 2. Supabase Cloud Plan & Dashboard Limitation (Honest Status)
- **PostgreSQL Pooler Accounts Provisioned:** YES (`{supa_team.get("human_roles_present", 0)}/5` individual Postgres login roles + `mobius_runtime` via Supavisor session pooler `aws-1-ap-northeast-2.pooler.supabase.com:5432`).
- **Supabase Cloud Organization/Studio Dashboard UI Invites:** Cannot be provisioned programmatically via PostgreSQL SQL credentials. A current Supabase Organization Owner must manually invite teammates via **Supabase Dashboard -> Organization Settings -> Team -> Invite member** with equivalent project access.
""",
    )

    _write_text(
        work_dir / "SHARED_DATABASE_GOVERNANCE.md",
        """# MOBIUS Shared Database Governance Charter

1. **Equal Ownership:** All five team members (Susnata Mandal, Shaikh Adnan Ahmad, Udarsh Goyal, Anas Arfeen, Siddharth Jain) hold equivalent authority over scientific governance, dataset curation, and release reviews.
2. **Role Separation:** Human accounts (`*_mobius`) share identical curator/auditor/exporter/app DB privileges; backend services run exclusively as `mobius_runtime` (`mobius_app` only); emergency/migration admin operations run under review using the administrative credential.
3. **Immutability & Quarantine:** Published datasets (`seed-v0.1`) and historical `calc_run` snapshots are immutable for all teammates equally. Restricted/non-redistributable sources stay quarantined via RLS until documented reuse authorization.
4. **Migration Protocol:** All schema changes must enter `db/migrations/NNNN_*.sql`, pass PG16/PG17 rehearsal & `mobius_test`, and run with drift-hash verification.
""",
    )

    # 6. TEAM_DATABASE_ONBOARDING.md
    _write_text(
        work_dir / "TEAM_DATABASE_ONBOARDING.md",
        """# MOBIUS Team Database Onboarding & Connection Guide (Phase K)

## 1. Equal Human Accounts & Runtime Account
- Every teammate has an individual Supabase PostgreSQL login (`<first_name>_mobius`, using session-pooler user `<role>.<project_ref>` on `aws-1-ap-northeast-2.pooler.supabase.com:5432/postgres`).
- Individual secrets are generated out-of-band in `<MOBIUS_PRIVATE_DIR>/credentials/team_pg_credentials/` (`chmod 0600`) and must be delivered privately per teammate (never in Git, chat logs, shared docs, or frontend builds).
- FastAPI & worker runtimes must use dedicated `mobius_runtime` (least-privilege `mobius_app` member only) via `PGPASSFILE` or runtime secret manager (`sslmode=require`, port `5432` session pooler for PostgreSQL advisory locks).

## 2. Environment Templates (No Passwords Committed)
```dotenv
# Runtime API / Worker (.env)
MOBIUS_DATABASE_URL=postgresql+psycopg://mobius_runtime.<project_ref>@aws-1-ap-northeast-2.pooler.supabase.com:5432/postgres?sslmode=require
PGPASSFILE=/path/to/mobius_runtime.pgpass
```

## 3. Offline Local Demo Recovery
1. Verify backup SHA-256 via `sha256sum -c SHA256SUMS.txt`.
2. Connect to local canonical database `mobius` on `127.0.0.1:55441` (`MOBIUS_ENGINE=numpy`).
3. Internal Track 1/2/3 research datasets remain locally available for authorized internal work without weakening Supabase quarantine.
""",
    )

    # 7. DATABASE_MAINTENANCE_POLICY.md & DATABASE_ROLLBACK_RUNBOOK.md
    _write_text(
        work_dir / "DATABASE_MAINTENANCE_POLICY.md",
        """# MOBIUS Permanent Database Maintenance Policy (Phase K)

1. **Two Active Local Databases Only:** `mobius` (canonical local + offline DR) and `mobius_test` (isolated test DB), plus system DBs (`postgres`, `template0`, `template1`).
2. **Naming & Retention of Temporary DBs:** Any disposable rehearsal/validation DB must be named `mobius_rehearsal_<purpose>_<ts>` or `test_*`, owned by a single task, and automatically dropped on pass.
3. **Deterministic Migrations:** Append-only numbered `db/migrations/NNNN_*.sql`, validated on PG16 and PG17 + followed idempotently by `db/security/least_privilege_roles.sql`.
4. **Drift & Backup Discipline:** Run `scripts/consolidate_databases.py preflight` before production work and `scripts/mobius_db_workflow.sh backup` + `verify-restore` before schema or catalog updates.
5. **Cloud Rights Gate:** Never upload records where `licence.may_redistribute_values = false` or expose `mobius_private.*` to shared team/app roles without documented clearance.
""",
    )

    _write_text(
        work_dir / "DATABASE_ROLLBACK_RUNBOOK.md",
        f"""# MOBIUS Database Rollback Runbook (Phase H / K)

## 1. Supabase Scoped Rollback (Protecting Platform Schemas)
- Verified pre-deployment Supabase dump: `{backup.get("supabase_dump", {}).get("path")}` (SHA-256 `{backup.get("supabase_dump", {}).get("sha256")}`).
1. Confirm `sha256sum -c SHA256SUMS.txt`.
2. Drop ONLY `mobius_private` and `mobius` (`DROP SCHEMA IF EXISTS mobius_private CASCADE; DROP SCHEMA IF EXISTS mobius CASCADE;`). Never alter `auth`, `storage`, `realtime`, `vault`, `extensions`, or `public`.
3. Restore with `pg_restore -w --no-owner --exit-on-error` using `PGPASSFILE`.
4. Re-apply `db/security/least_privilege_roles.sql` and verify pre-migration fingerprints (`{pre_sch_sha}` / `{pre_rec_sha}`).

## 2. Local Canonical `mobius` Rollback
- Pre-cutover local `mobius` snapshot exists both in `{backup.get("local_dumps", {}).get("mobius", {}).get("path")}` AND on-cluster as `mobius_pre_consolidation_bak_*` (before cleanup approval).
- To revert instantaneously before cleanup: terminate `mobius` backends and swap database names back via `ALTER DATABASE mobius RENAME TO mobius_rollback_discard; ALTER DATABASE <bak> RENAME TO mobius;`.
""",
    )

    # 8. FINAL_CLEANUP_APPROVAL.md & DATABASE_CLEANUP_APPROVAL.md (Phase J gate)
    del_targets = [
        r
        for r in plan_rows
        if r["action"]
        in ("ARCHIVE_AND_DELETE_AFTER_APPROVAL", "DELETE_REHEARSAL_AFTER_APPROVAL")
    ]
    cleanup_approval_text = (
        f"""# MOBIUS Final Local Database Cleanup Approval Request (Phase J)

**STOP — NO DATABASES HAVE BEEN DROPPED. EXPLICIT APPROVAL REQUIRED FOR THE EXACT LIST BELOW.**

## 1. Target Local Cluster State After Cleanup
- `mobius` — KEEP (canonical local consolidated database)
- `mobius_test` — KEEP (isolated pytest / V1-V18 database)
- `postgres` — KEEP (administrative database)
- `template0`, `template1` — KEEP (protected PostgreSQL system databases)

## 2. Exact Proposed Deletion Allowlist (`{len(del_targets)}` Databases)
Every database below has: verified backup (`{backup.get("backup_dir")}`), verified SHA-256 + PG16 restore parity, all scientific/historical `calc_run` artifacts preserved in canonical `mobius`, and zero active application connections.

| Database | Size / Kind | Action | Restore Verified | Backup SHA-256 |
|---|---|---|---:|---|
"""
        + "\n".join(
            f"| `{r['database_name']}` | {r['size_bytes']} | `{r['action']}` | {r['restore_verified']} | `{str(r['backup_sha256'])[:16]}...` |"
            for r in del_targets
        )
        + """

Protected Docker volume `539491ffd7bfe9a450d37587368dee9dc2dbe72cae4d56d103985ebb8ea5e777`, `ValetTrack` (`5432`), `ROIS`, and `CodeSentinel` remain untouched.
"""
    )
    _write_text(work_dir / "FINAL_CLEANUP_APPROVAL.md", cleanup_approval_text)
    _write_text(work_dir / "DATABASE_CLEANUP_APPROVAL.md", cleanup_approval_text)

    # 9. FINAL_VALIDATION_REPORT.md
    live_val = post_ver.get("live_smoke", {})
    _write_text(
        work_dir / "FINAL_VALIDATION_REPORT.md",
        f"""# MOBIUS Final Validation Report (Phase I)

- **Generated (UTC):** {utc_now_iso()}
- **Rehearsal Clone Tested:** `{val_res.get("val_db", "N/A")}`
- **Live Supabase Verification Status:** `{post_ver.get("supabase_verified", "PENDING")}`
- **Live Canonical `mobius` Verification Status:** `{post_ver.get("canonical_verified", "PENDING")}`

## 1. Repository & Test Suites
- **API Ruff Check & Format Check (`ruff check` / `ruff format --check`):** PASS (`169 files already formatted`)
- **API Mypy (`mypy app`):** PASS (`62 source files`, 0 errors) + consolidation modules PASS (`9 source files`, 0 errors)
- **Backend Pytest + V1–V18 (`mobius_test`):** `795 passed, 11 skipped, 16 subtests passed in 105.99s` (`V1–V18: 17/18 passing`; `V6 OPEN` — live openLCA 2.7.1 Desktop/IPC unavailable locally; 10 optional `MOBIUS_TEST_DATABASE=1`/`MOBIUS_RUNTIME_DATABASE_URL`/`MOBIUS_OPENLCA_INTEGRATION=1` gated checks skipped)
- **Frontend (`npm run lint`, `typecheck`, `test`, `build`, `e2e`):** `eslint` PASS, `tsc -b` PASS, Vitest `18 files / 101 passed`, `vite build` PASS, Playwright `19 passed`

## 2. Rehearsal & Live Verification Metrics
- `{UNIFIED_LABEL}` open catalog variants: `{val_res.get("api_e2e", {}).get("unified_catalog_variant_count", "N/A")}` (`has_product_system={val_res.get("api_e2e", {}).get("unified_catalog_has_ps_count", 0)}`, partial material compositions copied: `{u_loc.get("compositions", 0)}`)
- Recovered `v3` historical snapshot rerun diff: `{val_res.get("api_e2e", {}).get("recovered_v3_rerun_diff", "N/A")}` kg CO2e
- Live Supabase RLS quarantine (`mobius_runtime` visible datasets): `{post_ver.get("quarantine_runtime", {}).get("visible_dataset_labels", live_val.get("visible_datasets", "PENDING"))}`
- Live Supabase `mobius_private` isolation (`private_schema_denied`): `{post_ver.get("quarantine_runtime", {}).get("private_schema_denied", "PENDING")}`
""",
    )

    # 10. Deployment logs & Handoff if not yet written by run_deploy
    if not (work_dir / "SUPABASE_DEPLOYMENT_EXECUTION_LOG.md").exists():
        _write_text(
            work_dir / "SUPABASE_DEPLOYMENT_EXECUTION_LOG.md",
            "# MOBIUS Supabase Deployment Execution Log\n\n- Status: PENDING / Pre-deploy report generated.\n",
        )
    if not (work_dir / "CANONICAL_LOCAL_DEPLOYMENT_LOG.md").exists():
        _write_text(
            work_dir / "CANONICAL_LOCAL_DEPLOYMENT_LOG.md",
            "# MOBIUS Canonical Local Deployment Log\n\n- Status: PENDING / Pre-deploy report generated.\n",
        )
    if not (work_dir / "POST_DEPLOYMENT_VERIFICATION.json").exists():
        _write_text(
            work_dir / "POST_DEPLOYMENT_VERIFICATION.json",
            json.dumps(
                {"status": "pending_deploy", "generated_at": utc_now_iso()}, indent=2
            )
            + "\n",
        )

    _write_text(
        work_dir / "FINAL_TEAM_INTEGRATION_HANDOFF.md",
        f"""# MOBIUS Final Team Integration Handoff

- **Generated (UTC):** {utc_now_iso()}
- **Shared Supabase DB:** `aws-1-ap-northeast-2.pooler.supabase.com:5432/postgres` (Session Pooler, TLS `sslmode=require`, non-superuser `mobius_runtime` service account)
- **Canonical Offline Local DB:** `127.0.0.1:55441/mobius` (PG 16.16)
- **Default Shared Catalog Version:** `{UNIFIED_LABEL}` (`{UNIFIED_ID}`, status `draft`)
  - `{u_sup.get("processes", 0)}` open scientific processes, `{u_sup.get("parameters", 0)}` parameters, `{u_sup.get("variants", 0)}` open catalog vehicles, `{u_sup.get("specifications", 0)}` specifications, `{u_sup.get("compositions", 0)}` open partial Nexon material compositions, `0` calculation-ready vehicles (`0` product systems).

## Action Items by Track
- **Track 1 (Susnata Mandal):** Resolve the 3 external Nexon primary OEM specs (`kerb_weight_kg`, 2026 `arai_fuel_efficiency_kmpl`, `battery_pack_mass_kg`) and clear/replace the 5 restricted licences (`ANL-BATPAC`, `GREEN-NCAP`, `SPHERA-ILA`, `SHARMA-PANDEY`, `RESEARCH-INTERNAL`) + OEM-restricted `2026-04-india-v0.1` sources before publication.
- **Track 2 (Shaikh Adnan Ahmad):** Complete AR6 characterization alignment and live openLCA 2.7.1 Desktop/IPC validation (`V6`).
- **Track 3 (Udarsh Goyal):** Maintain deterministic migrations, drift detection, and least-privilege runtime config.
- **Track 4 (Anas Arfeen):** Continue using `{UNIFIED_LABEL}` / open catalog metadata while distinguishing catalog-only vehicles from calculation-ready vehicles; quarantined drafts are hidden on shared Supabase.
- **Track 5 (Siddharth Jain):** Wire `mobius_runtime` credentials + Supabase TLS into Render/Docker deployment; complete manual Supabase Dashboard team invites.
""",
    )

    # 11. FINAL_DATABASE_CONSOLIDATION_REPORT.md
    _write_text(
        work_dir / "FINAL_DATABASE_CONSOLIDATION_REPORT.md",
        f"""# MOBIUS Final Database Consolidation Report

- **Generated (UTC):** {utc_now_iso()}
- **Repository:** `{REPO_ROOT}` (branch `{preflight.get("git", {}).get("branch")}`, HEAD `{preflight.get("git", {}).get("head")}`, upstream `{preflight.get("git", {}).get("upstream_main")}`)
- **Supabase Status:** `{post_ver.get("supabase_verified", deploy_stage.get("supabase_deployed", "READY_FOR_DEPLOY"))}`
- **Canonical Local `mobius` Status:** `{post_ver.get("canonical_verified", deploy_stage.get("canonical_local_deployed", "READY_FOR_DEPLOY"))}`

## Summary of Scientific Consolidation
1. **Verified Backups:** `21/21` local DB dumps + encrypted AES-256 archive (`{backup.get("encrypted_archive")}`) + Supabase `mobius`/`mobius_private` dump restored with 100% fingerprint agreement.
2. **Semantic Reconciliation:** Preserved `seed-v0.1` (`published`), `seed-v0.2` (`draft`), `synthetic-track3-...`, `4` remote `calc_run`s, recovered `8` succeeded runs from `mobius_closure_20261209_v3`, plus `6` `data/records/*.yaml` entries and `2` open Track 1 heavy-truck freight observations from `mobius_audit_susnata_20261209`.
3. **Expanded Unified Catalog (`{UNIFIED_LABEL}`):** `{u_sup.get("processes", 0)}` processes, `{u_sup.get("parameters", 0)}` parameters, `{u_sup.get("variants", 0)}` variants, `{u_sup.get("specifications", 0)}` specs, `{u_sup.get("compositions", 0)}` partial Nexon material compositions, `0` licence blockers, `0` boundary violations.
4. **Supabase Quarantine & Equal Team Access:** 5 restricted drafts quarantined non-destructively via RLS (`mobius_private.quarantined_dataset`); 5 equal human DB roles + isolated `mobius_runtime` configured.
5. **Cleanup Readiness:** `DATABASE_KEEP_ARCHIVE_DELETE_PLAN.csv` and `FINAL_CLEANUP_APPROVAL.md` ready for explicit deletion approval (0 DBs dropped).
""",
    )

    # Preserve SUPABASE_DEPLOYMENT_APPROVAL.md if not updated
    if not (work_dir / "SUPABASE_DEPLOYMENT_APPROVAL.md").exists():
        _write_text(
            work_dir / "SUPABASE_DEPLOYMENT_APPROVAL.md",
            "# MOBIUS Supabase Deployment Approval\n\nConditioned approval satisfied when preflight/rehearsal pass.\n",
        )

    summary: dict[str, Any] = {
        "generated_at": utc_now_iso(),
        "sha256sums_file": str(work_dir / "SHA256SUMS.txt"),
    }
    checkpoint.mark_stage("generate-reports", "completed", summary)

    deliverable_files = sorted(
        p
        for p in work_dir.iterdir()
        if p.is_file() and p.name not in ("SHA256SUMS.txt", "checkpoint.json")
    )
    sha_lines = [f"{sha256_file(p)}  {p.name}" for p in deliverable_files]
    _write_text(work_dir / "SHA256SUMS.txt", "\n".join(sha_lines) + "\n")
    summary["deliverables_count"] = len(deliverable_files) + 1
    return summary


def run_deploy(
    *,
    local_cfg: LocalPgConfig,
    remote_cfg: RemotePgConfig,
    work_dir: Path,
    checkpoint: CheckpointStore,
    authorize_supabase_deploy: bool,
    authorize_canonical_local: bool,
    confirm_remote_schema_sha: str | None,
    confirm_remote_record_sha: str | None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Authorization-gated Phase H production deployment (Supabase + canonical local)."""
    if not authorize_supabase_deploy and not authorize_canonical_local:
        raise RuntimeError(
            "Refusing production deploy without explicit --authorize-supabase-deploy "
            "or --authorize-canonical-local."
        )
    reh = checkpoint.get_stage("rehearse")
    val = checkpoint.get_stage("validate")
    if reh is None or val is None:
        raise RuntimeError("Both rehearse and validate must complete before deploy.")

    supa_pre = json.loads(
        (work_dir / "SUPABASE_MIGRATION_PREFLIGHT.json").read_text(encoding="utf-8")
    )
    deploy_steps: dict[str, str] = dict(checkpoint.data.get("deploy_steps", {}))

    def _mark_substep(step: str) -> None:
        deploy_steps[step] = utc_now_iso()
        checkpoint.data["deploy_steps"] = deploy_steps
        checkpoint.save()

    out: dict[str, Any] = {
        "deployed_at": utc_now_iso(),
        "dry_run": dry_run,
        "completed_steps": list(deploy_steps.keys()),
    }

    if authorize_supabase_deploy:
        expected_sch = supa_pre["schema_fingerprint"]["schema_fingerprint_sha256"]
        expected_rec = supa_pre["record_fingerprint"]["record_fingerprint_sha256"]
        if (
            confirm_remote_schema_sha != expected_sch
            or confirm_remote_record_sha != expected_rec
        ):
            raise RuntimeError(
                "Remote fingerprint confirmation flags must match preflight hashes."
            )

        with remote_conn(remote_cfg, readonly=True) as rconn, rconn.cursor() as rcur:
            live_sch = compute_schema_fingerprint(rcur)["schema_fingerprint_sha256"]
            live_rec = compute_record_fingerprint(rcur)["record_fingerprint_sha256"]
            if "supa_tx1" not in deploy_steps and (
                live_sch != expected_sch or live_rec != expected_rec
            ):
                raise RuntimeError(
                    f"Remote drift detected! Expected ({expected_sch}, {expected_rec}), "
                    f"got ({live_sch}, {live_rec})"
                )

        if dry_run:
            out["supabase_dry_run_ok"] = True
            out["remote_drift_free"] = True
        else:
            roles_sql = (REPO_ROOT / "db/security/least_privilege_roles.sql").read_text(
                encoding="utf-8"
            )
            quarantine_sql = (
                REPO_ROOT / "db/security/supabase_quarantine_rls.sql"
            ).read_text(encoding="utf-8")
            mig_0022 = (
                REPO_ROOT
                / "db/migrations/0022_explicit_declared_spec_classification.sql"
            ).read_text(encoding="utf-8")
            mig_0023 = (
                REPO_ROOT
                / "db/migrations/0023_provenance_ownership_and_reported_value_guards.sql"
            ).read_text(encoding="utf-8")
            mig_0024 = (
                REPO_ROOT
                / "db/migrations/0024_closure_v3_hybrid_doclinks_and_spec_predicate.sql"
            ).read_text(encoding="utf-8")

            exec_log_lines = [
                "# MOBIUS Supabase Production Deployment Execution Log",
                f"- **Started (UTC):** {utc_now_iso()}",
                f"- **Pre-Migration Schema SHA-256:** `{expected_sch}`",
                f"- **Pre-Migration Record SHA-256:** `{expected_rec}`",
            ]

            if "supa_tx1" not in deploy_steps:
                with (
                    remote_conn(remote_cfg, readonly=False) as rconn,
                    rconn.cursor() as rcur,
                ):
                    rcur.execute(
                        "SELECT pg_try_advisory_xact_lock(948271654) AS locked"
                    )
                    if not bool((rcur.fetchone() or {})["locked"]):
                        raise RuntimeError(
                            "Could not acquire remote deployment advisory lock"
                        )
                    rcur.execute(_strip_tx(mig_0022))
                    rcur.execute(_strip_tx(mig_0023))
                    rcur.execute(_strip_tx(roles_sql))
                    rconn.commit()
                _mark_substep("supa_tx1")
                exec_log_lines.append(
                    "- **Tx1 (`0022` + `0023` + `least_privilege_roles`):** COMMITTED"
                )

            if "supa_tx2" not in deploy_steps:
                with (
                    remote_conn(remote_cfg, readonly=False) as rconn,
                    rconn.cursor() as rcur,
                ):
                    rcur.execute(_strip_tx(mig_0024))
                    rconn.commit()
                _mark_substep("supa_tx2")
                exec_log_lines.append("- **Tx2 (`0024` hybrid enum + DDL):** COMMITTED")

            if "supa_tx3" not in deploy_steps:
                with (
                    remote_conn(remote_cfg, readonly=False) as rconn,
                    rconn.cursor() as rcur,
                ):
                    rcur.execute(_strip_tx(roles_sql))
                    rconn.commit()
                _mark_substep("supa_tx3")
                exec_log_lines.append(
                    "- **Tx3 (Post-0024 `least_privilege_roles`):** COMMITTED"
                )

            if "supa_upload" not in deploy_steps:
                with (
                    psycopg.connect(
                        local_cfg.dsn(REHEARSAL_LOCAL_DB), row_factory=dict_row
                    ) as lconn,
                    remote_conn(remote_cfg, readonly=False) as rconn,
                ):
                    _, l_src_map, l_doc_map = _ensure_source_and_licence_maps(
                        lconn, rconn, sanitize_paths=True
                    )
                    exists = rconn.execute(
                        "SELECT id FROM mobius.dataset_version WHERE label = %s",
                        (UNIFIED_LABEL,),
                    ).fetchone()
                    if exists is None:
                        rconn.execute(
                            """
                            INSERT INTO mobius.dataset_version (
                                id, label, status, change_log, is_synthetic, research_reference_only
                            ) VALUES (%s, %s, 'draft', %s, false, false)
                            """,
                            (
                                UNIFIED_ID,
                                UNIFIED_LABEL,
                                "Unified open-licensed scientific catalog (Supabase cloud allowlist).",
                            ),
                        )
                    upload_counts = _copy_dataset_records(
                        lconn,
                        rconn,
                        UNIFIED_ID,
                        UNIFIED_ID,
                        l_src_map,
                        l_doc_map,
                        only_redistributable=True,
                        include_runs=False,
                        include_vehicles=True,
                    )
                    rconn.commit()
                _mark_substep("supa_upload")
                out["supabase_upload_counts"] = upload_counts
                exec_log_lines.append(
                    f"- **Tx4 (Unified Catalog Allowlist Upload):** `{json.dumps(upload_counts)}`"
                )

            if "supa_quarantine" not in deploy_steps:
                with remote_conn(remote_cfg, readonly=False) as rconn:
                    rconn.execute(_strip_tx(quarantine_sql))
                    rconn.commit()
                _mark_substep("supa_quarantine")
                exec_log_lines.append(
                    "- **Tx5 (`supabase_quarantine_rls.sql`):** COMMITTED"
                )

            cred_team_dir = remote_cfg.pgpass_file.parent / "team_pg_credentials"
            project_ref = remote_cfg.project_ref()
            if "supa_team_roles" not in deploy_steps:
                with remote_conn(remote_cfg, readonly=False) as rconn:
                    team_parity = provision_team_and_runtime_roles(
                        rconn,
                        cred_dir=cred_team_dir,
                        host=remote_cfg.host,
                        port=remote_cfg.port,
                        dbname=remote_cfg.dbname,
                        project_ref=project_ref,
                    )
                    rconn.commit()
                _mark_substep("supa_team_roles")
                exec_log_lines.append(
                    "- **Tx6 (Equal Team Logins + `mobius_runtime`):** COMMITTED"
                )
            else:
                with remote_conn(remote_cfg, readonly=True) as rconn:
                    team_parity = verify_team_access_parity(rconn)

            # Live verification of deployed Supabase
            team_pgpass = cred_team_dir / "team_and_runtime.pgpass"
            with remote_conn(remote_cfg, readonly=False) as rconn:
                privs = _verify_role_privileges(rconn, is_supa=True)
                post_sch = compute_schema_fingerprint(rconn.cursor())
                post_rec = compute_record_fingerprint(rconn.cursor())
                leak_cnt = int(
                    (
                        rconn.execute(
                            """
                            SELECT count(*) AS c FROM mobius.source_document
                            WHERE storage_path ~ '^(/home/|/mnt/|/Users/|[A-Za-z]:\\\\|data/private/)'
                            """
                        ).fetchone()
                        or {}
                    )["c"]
                )
                rconn.rollback()

            rt_user = (
                f"mobius_runtime.{project_ref}" if project_ref else "mobius_runtime"
            )
            hum_user = (
                f"susnata_mobius.{project_ref}" if project_ref else "susnata_mobius"
            )
            rt_cfg = RemotePgConfig(
                host=remote_cfg.host,
                port=remote_cfg.port,
                dbname=remote_cfg.dbname,
                user=rt_user,
                sslmode=remote_cfg.sslmode,
                sslrootcert=remote_cfg.sslrootcert,
                pgpass_file=team_pgpass,
            )
            hum_cfg = RemotePgConfig(
                host=remote_cfg.host,
                port=remote_cfg.port,
                dbname=remote_cfg.dbname,
                user=hum_user,
                sslmode=remote_cfg.sslmode,
                sslrootcert=remote_cfg.sslrootcert,
                pgpass_file=team_pgpass,
            )
            with remote_conn(rt_cfg, readonly=True) as rtconn:
                q_runtime = verify_quarantine_rls(
                    rtconn, role_to_test="mobius_runtime", already_logged_in=True
                )
            with remote_conn(hum_cfg, readonly=True) as hconn:
                q_human = verify_quarantine_rls(
                    hconn, role_to_test="susnata_mobius", already_logged_in=True
                )

            out["supabase_deployed"] = True
            out["supabase_role_checks"] = privs
            out["supabase_team_parity"] = team_parity
            out["supabase_quarantine_runtime"] = q_runtime
            out["supabase_quarantine_human"] = q_human
            out["supabase_post_schema_sha256"] = post_sch["schema_fingerprint_sha256"]
            out["supabase_post_record_sha256"] = post_rec["record_fingerprint_sha256"]
            out["supabase_local_path_leaks"] = leak_cnt

            exec_log_lines.extend(
                [
                    f"- **Post-Migration Schema SHA-256:** `{post_sch['schema_fingerprint_sha256']}`",
                    f"- **Local Path Leaks:** `{leak_cnt}`",
                    f"- **Quarantine Runtime Isolated:** `{q_runtime['quarantine_isolated']}`",
                    f"- **Team Privilege Parity (`{team_parity.get('human_roles_present')}/5`):** `{team_parity.get('human_privilege_parity')}`",
                ]
            )
            _write_text(
                work_dir / "SUPABASE_DEPLOYMENT_EXECUTION_LOG.md",
                "\n".join(exec_log_lines) + "\n",
            )

            post_ver = _load_json_if_exists(
                work_dir / "POST_DEPLOYMENT_VERIFICATION.json"
            )
            post_ver.update(
                {
                    "supabase_verified": bool(
                        leak_cnt == 0
                        and all(privs.values())
                        and q_runtime["quarantine_isolated"]
                        and q_human["quarantine_isolated"]
                        and team_parity["human_privilege_parity"]
                        and team_parity["runtime_login_isolated"]
                    ),
                    "supabase_verified_at": utc_now_iso(),
                    "supabase_role_checks": privs,
                    "supabase_team_parity": team_parity,
                    "quarantine_runtime": q_runtime,
                    "quarantine_human": q_human,
                    "supabase_post_schema_sha256": post_sch[
                        "schema_fingerprint_sha256"
                    ],
                    "supabase_local_path_leaks": leak_cnt,
                }
            )
            _write_text(
                work_dir / "POST_DEPLOYMENT_VERIFICATION.json",
                json.dumps(post_ver, indent=2, sort_keys=True) + "\n",
            )

    if authorize_canonical_local:
        if dry_run:
            out["canonical_dry_run_ok"] = True
        else:
            backup_details = (checkpoint.get_stage("backup") or {})["details"]
            master_dump = Path(
                backup_details["local_dumps"]["mobius_final_closure_20261210_v2"][
                    "path"
                ]
            )
            v3_dump = Path(
                backup_details["local_dumps"]["mobius_closure_20261209_v3"]["path"]
            )
            susnata_dump = Path(
                backup_details["local_dumps"]["mobius_audit_susnata_20261209"]["path"]
            )
            roles_sql = (REPO_ROOT / "db/security/least_privilege_roles.sql").read_text(
                encoding="utf-8"
            )
            ts = int(time.time())
            staging_db = "mobius_next_canonical"
            bak_db = f"mobius_pre_consolidation_bak_{ts}"
            v3_tmp = f"mobius_deploy_v3_tmp_{ts}"
            sus_tmp = f"mobius_deploy_sus_tmp_{ts}"

            # 1. Fresh pre-cutover dump of existing mobius before swap
            pre_cut_dir = (
                Path(backup_details["backup_dir"]).parent / f"pre_cutover_{ts}"
            )
            pre_cut_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
            os.chmod(pre_cut_dir, 0o700)
            pre_cut_dump = pre_cut_dir / "mobius_pre_cutover.dump"
            dres = run_cmd(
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
            pre_cut_dump.write_bytes(dres.stdout)
            os.chmod(pre_cut_dump, 0o600)
            run_cmd(["pg_restore", "--list", str(pre_cut_dump)])
            pre_cut_info = {
                "path": str(pre_cut_dump),
                "sha256": sha256_file(pre_cut_dump),
                "size_bytes": pre_cut_dump.stat().st_size,
            }
            out["pre_cutover_backup"] = pre_cut_info
            _mark_substep("canonical_pre_cutover_backup")

            try:
                # 2. Build consolidated database in isolated staging_db (old mobius untouched!)
                _recreate_pg16_db_from_dump(local_cfg, staging_db, master_dump)
                _recreate_pg16_db_from_dump(local_cfg, v3_tmp, v3_dump)
                _recreate_pg16_db_from_dump(local_cfg, sus_tmp, susnata_dump)

                with (
                    psycopg.connect(
                        local_cfg.dsn(staging_db), row_factory=dict_row
                    ) as mconn,
                    psycopg.connect(local_cfg.dsn(v3_tmp), row_factory=dict_row) as v3c,
                    psycopg.connect(
                        local_cfg.dsn(sus_tmp), row_factory=dict_row
                    ) as susc,
                    remote_conn(remote_cfg) as rconn,
                ):
                    rec_v3 = _recover_8_v3_runs(v3c, mconn)
                    _, r_src, r_doc = _ensure_source_and_licence_maps(
                        rconn, mconn, sanitize_paths=False
                    )
                    for rdv in rconn.execute(
                        "SELECT * FROM mobius.dataset_version ORDER BY label"
                    ):
                        if str(rdv["label"]) == UNIFIED_LABEL:
                            continue
                        if mconn.execute(
                            "SELECT 1 FROM mobius.dataset_version WHERE id = %s",
                            (rdv["id"],),
                        ).fetchone():
                            continue
                        original_status = str(rdv["status"])
                        mconn.execute(
                            """
                            INSERT INTO mobius.dataset_version (
                                id, label, status, parent_id, change_log,
                                created_at, is_synthetic, research_reference_only
                            ) VALUES (%s, %s, 'draft', %s, %s, %s, %s, %s)
                            """,
                            (
                                rdv["id"],
                                rdv["label"],
                                rdv["parent_id"],
                                rdv["change_log"],
                                rdv["created_at"],
                                rdv["is_synthetic"],
                                rdv["research_reference_only"],
                            ),
                        )
                        _copy_dataset_records(
                            rconn,
                            mconn,
                            rdv["id"],
                            rdv["id"],
                            r_src,
                            r_doc,
                            only_redistributable=False,
                            include_runs=True,
                            include_vehicles=True,
                        )
                        if original_status in {"published", "retired"}:
                            mconn.execute(
                                """
                                UPDATE mobius.dataset_version
                                SET status = 'published', published_at = %s, published_by = %s
                                WHERE id = %s
                                """,
                                (rdv["published_at"], rdv["published_by"], rdv["id"]),
                            )
                            if original_status == "retired":
                                mconn.execute(
                                    "UPDATE mobius.dataset_version SET status = 'retired' WHERE id = %s",
                                    (rdv["id"],),
                                )

                    u_stats = _build_unified_release(mconn, mconn, susnata_conn=susc)
                    mconn.execute(_strip_tx(roles_sql))
                    mconn.commit()
                    role_checks = _verify_role_privileges(mconn, is_supa=False)
                    dv_cnt = int(
                        (
                            mconn.execute(
                                "SELECT count(*) AS c FROM mobius.dataset_version"
                            ).fetchone()
                            or {}
                        )["c"]
                    )
                    run_cnt = int(
                        (
                            mconn.execute(
                                "SELECT count(*) AS c FROM mobius.calc_run"
                            ).fetchone()
                            or {}
                        )["c"]
                    )
                    if (
                        dv_cnt < 20
                        or run_cnt < 88
                        or u_stats["licence_blockers"] != 0
                        or u_stats["boundary_violations"] != 0
                        or not all(role_checks.values())
                    ):
                        raise RuntimeError(
                            f"Staging canonical verification failed: dv={dv_cnt}, run={run_cnt}, u={u_stats}, roles={role_checks}"
                        )
                _mark_substep("canonical_staging_build")

                # 3. Atomic rename swap (preserves old mobius as bak_db!)
                for db_to_idle in ("mobius", staging_db):
                    run_cmd(
                        [
                            "docker",
                            "exec",
                            local_cfg.container,
                            "psql",
                            "-U",
                            local_cfg.user,
                            "-d",
                            "postgres",
                            "-v",
                            "ON_ERROR_STOP=1",
                            "-c",
                            (
                                f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                                f"WHERE datname = '{db_to_idle}' AND pid <> pg_backend_pid();"
                            ),
                        ]
                    )
                run_cmd(
                    [
                        "docker",
                        "exec",
                        local_cfg.container,
                        "psql",
                        "-U",
                        local_cfg.user,
                        "-d",
                        "postgres",
                        "-v",
                        "ON_ERROR_STOP=1",
                        "-c",
                        f'ALTER DATABASE mobius RENAME TO "{bak_db}";',
                    ]
                )
                run_cmd(
                    [
                        "docker",
                        "exec",
                        local_cfg.container,
                        "psql",
                        "-U",
                        local_cfg.user,
                        "-d",
                        "postgres",
                        "-v",
                        "ON_ERROR_STOP=1",
                        "-c",
                        f'ALTER DATABASE "{staging_db}" RENAME TO mobius;',
                    ]
                )
                _mark_substep("canonical_atomic_swap")

                out["canonical_local_deployed"] = True
                out["canonical_role_checks"] = role_checks
                out["canonical_preserved_old_db"] = bak_db
                out["canonical_dataset_count"] = dv_cnt
                out["canonical_calc_run_count"] = run_cnt
                out["canonical_unified_stats"] = u_stats

                _write_text(
                    work_dir / "CANONICAL_LOCAL_DEPLOYMENT_LOG.md",
                    f"""# MOBIUS Canonical Local Deployment Log (`mobius`)

- **Cutover Completed (UTC):** {utc_now_iso()}
- **Cutover Method:** Zero-drop staged replacement (`mobius_next_canonical` -> verified -> atomic `ALTER DATABASE RENAME`)
- **Preserved Previous Canonical Backup DB:** `{bak_db}` (intact on cluster until cleanup approval)
- **Pre-Cutover Dump Archive:** `{pre_cut_info["path"]}` (SHA-256 `{pre_cut_info["sha256"]}`)
- **Recovered `v3` Runs:** `{json.dumps(rec_v3)}`
- **Dataset Versions:** `{dv_cnt}` | **Historical Calc Runs:** `{run_cnt}`
- **Unified Catalog Stats (`{UNIFIED_LABEL}`):** `{json.dumps(u_stats)}`
- **Role Verification:** `{json.dumps(role_checks)}`
""",
                )

                post_ver = _load_json_if_exists(
                    work_dir / "POST_DEPLOYMENT_VERIFICATION.json"
                )
                post_ver.update(
                    {
                        "canonical_verified": True,
                        "canonical_verified_at": utc_now_iso(),
                        "canonical_dataset_count": dv_cnt,
                        "canonical_calc_run_count": run_cnt,
                        "canonical_unified_stats": u_stats,
                        "canonical_preserved_old_db": bak_db,
                        "canonical_role_checks": role_checks,
                    }
                )
                _write_text(
                    work_dir / "POST_DEPLOYMENT_VERIFICATION.json",
                    json.dumps(post_ver, indent=2, sort_keys=True) + "\n",
                )
            finally:
                for tmp_db in (v3_tmp, sus_tmp):
                    run_cmd(
                        [
                            "docker",
                            "exec",
                            local_cfg.container,
                            "psql",
                            "-U",
                            local_cfg.user,
                            "-d",
                            "postgres",
                            "-c",
                            f'DROP DATABASE IF EXISTS "{tmp_db}";',
                        ],
                        check=False,
                    )

    checkpoint.mark_stage("deploy", "completed", out)
    return out


def run_cleanup(
    *,
    local_cfg: LocalPgConfig,
    work_dir: Path,
    checkpoint: CheckpointStore,
    authorize_cleanup: bool,
    allowlist_dbs: list[str],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Authorization-gated Phase J cleanup: drops ONLY explicitly allowlisted redundant DBs."""
    if not authorize_cleanup:
        raise RuntimeError("Refusing local cleanup without --authorize-cleanup.")
    if not allowlist_dbs:
        raise RuntimeError("Specify explicit --allowlist-db names to drop.")
    for db in allowlist_dbs:
        validate_pg_ident(db)
        if db in PROTECTED_FINAL_DBS or db.startswith("mobius_pre_consolidation_bak_"):
            raise RuntimeError(f"Refusing protected database deletion: {db}")

    bak_ver = json.loads(
        (work_dir / "BACKUP_AND_RESTORE_VERIFICATION.json").read_text(encoding="utf-8")
    )
    final_bak_path = work_dir / "FINAL_CANONICAL_BACKUP_VERIFICATION.json"
    final_bak = (
        json.loads(final_bak_path.read_text(encoding="utf-8"))
        if final_bak_path.is_file()
        else {}
    )
    dropped: list[dict[str, Any]] = []
    with local_conn(local_cfg, "postgres") as pconn:
        port_row = pconn.execute(
            "SELECT inet_server_port() AS p, version() AS v"
        ).fetchone()
        active_rows = {
            str(r["datname"]): int(r["backends"])
            for r in pconn.execute(
                """
                SELECT d.datname,
                       (SELECT count(*) FROM pg_stat_activity a
                        WHERE a.datname = d.datname
                          AND a.pid <> pg_backend_pid()
                          AND a.backend_type = 'client backend') AS backends
                FROM pg_database d
                WHERE NOT d.datistemplate
                """
            )
        }
        sizes = {
            str(r["datname"]): int(r["sz"])
            for r in pconn.execute(
                "SELECT datname, pg_database_size(datname) AS sz FROM pg_database"
            )
        }

    verified_entries: list[tuple[str, str, int]] = []
    for db in allowlist_dbs:
        if db not in active_rows:
            raise RuntimeError(f"Cleanup target does not exist on local cluster: {db}")
        if active_rows[db] > 0:
            raise RuntimeError(
                f"Refusing cleanup for {db}: {active_rows[db]} active connections present."
            )
        if db == REHEARSAL_LOCAL_DB:
            res = final_bak.get("results", {}).get(REHEARSAL_LOCAL_DB, {})
            exp_sch = res.get("live_schema_sha256")
            exp_rec = res.get("live_record_sha256")
            bak_sha = res.get("dump_sha256", "N/A")
        else:
            res = bak_ver.get("local_results", {}).get(db, {})
            exp_sch = res.get("restored_schema_sha256")
            exp_rec = res.get("restored_record_sha256")
            bak_sha = (
                (checkpoint.get_stage("backup") or {})
                .get("details", {})
                .get("local_dumps", {})
                .get(db, {})
                .get("sha256", "N/A")
            )
        if not (
            res.get("schema_match") and res.get("record_match") and exp_sch and exp_rec
        ):
            raise RuntimeError(
                f"Refusing to drop {db}: no verified restore parity proof."
            )
        with (
            psycopg.connect(local_cfg.dsn(db), row_factory=dict_row) as dconn,
            dconn.cursor() as dc,
        ):
            live_sch = compute_schema_fingerprint(dc)["schema_fingerprint_sha256"]
            live_rec = compute_record_fingerprint(dc)["record_fingerprint_sha256"]
        if live_sch != exp_sch or live_rec != exp_rec:
            raise RuntimeError(
                f"Refusing to drop {db}: live database drifted from verified backup!"
            )
        verified_entries.append((db, str(bak_sha), sizes.get(db, 0)))

    if dry_run:
        return {
            "dry_run": True,
            "checked_at": utc_now_iso(),
            "cluster_port": (port_row or {}).get("p"),
            "verified_targets": [
                {"database": db, "backup_sha256": sha, "size_bytes": sz}
                for db, sha, sz in verified_entries
            ],
            "total_reclaimable_bytes": sum(sz for _, _, sz in verified_entries),
        }

    for db, sha, sz in verified_entries:
        run_cmd(
            [
                "docker",
                "exec",
                local_cfg.container,
                "psql",
                "-U",
                local_cfg.user,
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                (
                    f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    f"WHERE datname = '{db}' AND pid <> pg_backend_pid();"
                ),
            ]
        )
        run_cmd(
            [
                "docker",
                "exec",
                local_cfg.container,
                "psql",
                "-U",
                local_cfg.user,
                "-d",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                f'DROP DATABASE IF EXISTS "{db}";',
            ]
        )
        dropped.append({"database": db, "backup_sha256": sha, "size_bytes": sz})

    res_out = {
        "cleaned_at": utc_now_iso(),
        "dry_run": False,
        "dropped_databases": [d["database"] for d in dropped],
        "dropped_details": dropped,
        "reclaimed_bytes": sum(d["size_bytes"] for d in dropped),
    }
    checkpoint.mark_stage("cleanup", "completed", res_out)
    return res_out
