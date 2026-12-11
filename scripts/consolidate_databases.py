#!/usr/bin/env python3
"""Resumable CLI utility for MOBIUS final database consolidation and deployment."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.consolidation.db_utils import (
    CheckpointStore,
    LocalPgConfig,
    RemotePgConfig,
)
from scripts.consolidation.phase_a import (
    run_backup,
    run_preflight,
    run_verify_backups,
)
from scripts.consolidation.phase_b_c import run_reconcile
from scripts.consolidation.phase_d_e_f import run_rehearse
from scripts.consolidation.phase_h_j import (
    generate_deliverables,
    run_cleanup,
    run_deploy,
)
from scripts.consolidation.phase_i_validate import run_validate
from scripts.consolidation.sync_engine import (
    backup_pair_before_sync,
    compute_sync_diff,
    execute_sync_pull,
    execute_sync_push,
    rehearse_sync_pg17,
    verify_sync_parity_and_security,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MOBIUS database consolidation CLI")
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=Path.home() / "mobius-private/database-consolidation-final",
        help="Private directory for audit reports, reconciliation artifacts, and checkpoints",
    )
    parser.add_argument(
        "--backup-root",
        type=Path,
        default=Path.home() / "mobius-private/backups",
        help="Protected root directory for database backups",
    )
    parser.add_argument(
        "--pgpass-file",
        type=Path,
        default=Path.home() / "mobius-private/credentials/supabase.pgpass",
        help="Path to PostgreSQL pgpass file for Supabase",
    )
    parser.add_argument(
        "--local-container",
        default=os.environ.get("MOBIUS_PG_CONTAINER", "mobius-codex-battery-20261206"),
    )
    parser.add_argument(
        "--local-port", type=int, default=int(os.environ.get("MOBIUS_PG_PORT", "55441"))
    )
    parser.add_argument("--local-user", default="mobius")
    parser.add_argument(
        "--remote-host",
        default=os.environ.get(
            "MOBIUS_SUPABASE_HOST", "aws-1-ap-northeast-2.pooler.supabase.com"
        ),
    )
    parser.add_argument("--remote-port", type=int, default=5432)
    parser.add_argument(
        "--remote-user",
        default=os.environ.get("MOBIUS_SUPABASE_USER", "postgres.<project-ref>"),
    )
    parser.add_argument("--remote-db", default="postgres")
    parser.add_argument("--remote-sslmode", default="require")
    parser.add_argument("--remote-sslrootcert", default=None)

    sub = parser.add_subparsers(dest="stage", required=True)
    sub.add_parser(
        "preflight",
        help="Phase A: read-only git, local cluster, and Supabase preflight",
    )
    p_bak = sub.add_parser(
        "backup",
        help="Phase A: back up all 21 local DBs, globals, and Supabase schemas",
    )
    p_bak.add_argument(
        "--tag", default=None, help="Optional unique backup directory timestamp tag"
    )
    sub.add_parser(
        "verify-backups",
        help="Phase A: restore backups into isolated PG16/PG17 containers and verify parity",
    )
    sub.add_parser(
        "reconcile",
        help="Phase B/C: schema diff, semantic reconciliation, and rights/leakage screening",
    )
    sub.add_parser(
        "rehearse",
        help="Phase D/E/F: isolated PG16 canonical + PG17 Supabase rehearsal & unified build",
    )
    sub.add_parser(
        "validate",
        help="Phase I: run comprehensive validation against isolated rehearsal clone",
    )
    sub.add_parser(
        "generate-reports",
        help="Phase H/J/K: generate all 22 consolidation deliverables & SHA256SUMS",
    )
    p_dep = sub.add_parser(
        "deploy",
        help="Phase H: authorization-gated production deployment (Supabase & canonical local)",
    )
    p_dep.add_argument("--authorize-supabase-deploy", action="store_true")
    p_dep.add_argument("--authorize-canonical-local", action="store_true")
    p_dep.add_argument("--dry-run", action="store_true")
    p_dep.add_argument("--confirm-remote-schema-sha", default=None)
    p_dep.add_argument("--confirm-remote-record-sha", default=None)
    p_cln = sub.add_parser(
        "cleanup",
        help="Phase J: authorization-gated redundant local database cleanup",
    )
    p_cln.add_argument("--authorize-cleanup", action="store_true")
    p_cln.add_argument("--dry-run", action="store_true")
    p_cln.add_argument("--allowlist-db", action="append", default=[])
    sub.add_parser(
        "sync-diff",
        help="Sync: compare local canonical `mobius` vs Supabase across all tables and licences",
    )
    sub.add_parser(
        "sync-plan",
        help="Sync: preview eligible incremental sync diff (read-only dry run)",
    )
    p_spush = sub.add_parser(
        "sync-push",
        help="Sync: authorization-gated incremental push from local canonical `mobius` to Supabase",
    )
    p_spush.add_argument("--authorize-sync", action="store_true")
    p_spush.add_argument("--dry-run", action="store_true")
    p_spush.add_argument("--confirm-remote-schema-sha", default=None)
    p_spush.add_argument("--confirm-remote-record-sha", default=None)
    p_spush.add_argument("--approval-manifest", type=Path, default=None)
    p_spush.add_argument("--authorized-plan-sha256", default=None)
    p_spull = sub.add_parser(
        "sync-pull",
        help="Sync: pull shared scientific updates from Supabase to an authorized local database",
    )
    p_spull.add_argument("--target-db", required=True)
    p_spull.add_argument("--authorize-pull", action="store_true")
    p_spull.add_argument("--dry-run", action="store_true")
    sub.add_parser(
        "sync-verify",
        help="Sync: verify exact local/Supabase parity and two-tier runtime vs team isolation",
    )
    p_sreh = sub.add_parser(
        "sync-rehearse",
        help="Sync: backup local & Supabase, restore into isolated PG17 clone, and rehearse sync",
    )
    p_sreh.add_argument(
        "--supa-dump",
        type=Path,
        default=None,
        help="Optional existing Supabase custom-format backup dump (takes fresh backups if omitted)",
    )
    sub.add_parser("status", help="Show checkpoint status")
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()

    local_cfg = LocalPgConfig(
        container=args.local_container,
        port=args.local_port,
        user=args.local_user,
    )
    remote_cfg = RemotePgConfig(
        host=args.remote_host,
        port=args.remote_port,
        dbname=args.remote_db,
        user=args.remote_user,
        sslmode=args.remote_sslmode,
        sslrootcert=args.remote_sslrootcert,
        pgpass_file=args.pgpass_file,
    )
    checkpoint = CheckpointStore(args.work_dir / "checkpoint.json")

    if args.stage == "status":
        print(json.dumps(checkpoint.data, indent=2, sort_keys=True))
        return 0
    if args.stage == "preflight":
        out = run_preflight(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "backup":
        out = run_backup(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            backup_root=args.backup_root,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
            tag=args.tag,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "verify-backups":
        out = run_verify_backups(work_dir=args.work_dir, checkpoint=checkpoint)
        print(
            json.dumps(
                {
                    "verified_at": out["verified_at"],
                    "backup_dir": out["backup_dir"],
                    "sha256sums_verified": out["sha256sums_verified"],
                    "local_verified_count": out["local_verified_count"],
                    "supabase_verified": out["supabase_verified"],
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.stage == "reconcile":
        out = run_reconcile(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "rehearse":
        out = run_rehearse(
            local_cfg=local_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "validate":
        out = run_validate(
            local_cfg=local_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "generate-reports":
        out = generate_deliverables(work_dir=args.work_dir, checkpoint=checkpoint)
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "deploy":
        out = run_deploy(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
            authorize_supabase_deploy=args.authorize_supabase_deploy,
            authorize_canonical_local=args.authorize_canonical_local,
            dry_run=args.dry_run,
            confirm_remote_schema_sha=args.confirm_remote_schema_sha,
            confirm_remote_record_sha=args.confirm_remote_record_sha,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "cleanup":
        out = run_cleanup(
            local_cfg=local_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
            authorize_cleanup=args.authorize_cleanup,
            allowlist_dbs=args.allowlist_db,
            dry_run=args.dry_run,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "sync-diff":
        out = compute_sync_diff(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            work_dir=args.work_dir,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "sync-plan":
        out = execute_sync_push(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
            authorize_sync=False,
            dry_run=True,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "sync-push":
        out = execute_sync_push(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            work_dir=args.work_dir,
            checkpoint=checkpoint,
            authorize_sync=args.authorize_sync,
            dry_run=args.dry_run,
            confirm_remote_schema_sha=args.confirm_remote_schema_sha,
            confirm_remote_record_sha=args.confirm_remote_record_sha,
            approval_manifest=args.approval_manifest,
            authorized_plan_sha256=args.authorized_plan_sha256,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "sync-pull":
        out = execute_sync_pull(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            target_db=args.target_db,
            authorize_pull=args.authorize_pull,
            dry_run=args.dry_run,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "sync-verify":
        out = verify_sync_parity_and_security(
            local_cfg=local_cfg,
            remote_cfg=remote_cfg,
            work_dir=args.work_dir,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.stage == "sync-rehearse":
        binfo = None
        supa_dump = args.supa_dump
        if supa_dump is None:
            binfo = backup_pair_before_sync(
                local_cfg=local_cfg,
                remote_cfg=remote_cfg,
                backup_root=args.backup_root,
            )
            supa_dump = Path(binfo["supabase_dump"]["path"])
        out = rehearse_sync_pg17(
            local_cfg=local_cfg,
            supa_backup_dump=supa_dump,
            work_dir=args.work_dir,
        )
        if binfo is not None:
            out["backups"] = binfo
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    parser.error(f"Unknown stage: {args.stage}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
