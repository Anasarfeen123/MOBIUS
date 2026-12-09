#!/usr/bin/env bash
set -euo pipefail

# Reproducible MOBIUS PostgreSQL workflow: backup, restore verification, and audit.
# Uses PostgreSQL environment variables or --container (no credentials hardcoded).

CONTAINER="${MOBIUS_PG_CONTAINER:-mobius-codex-battery-20261206}"
PGUSER_NAME="${MOBIUS_PG_USER:-mobius}"
DB_NAME="${MOBIUS_PG_DB:-mobius}"
BACKUP_DIR="${MOBIUS_BACKUP_DIR:-${MOBIUS_PRIVATE_DIR:-$HOME/mobius-private}/backups}"
TS="$(date +%Y%m%d_%H%M%S)"
DUMP_PATH="${BACKUP_DIR}/${DB_NAME}_${TS}.dump"

PARITY_SQL="
SELECT
  (SELECT count(*) FROM mobius_private.evidence_observation) AS obs_cnt,
  (SELECT count(*) FROM mobius.source_document) AS doc_cnt,
  (SELECT count(*) FROM mobius.source) AS src_cnt,
  (SELECT count(*) FROM mobius.licence) AS lic_cnt,
  (SELECT count(*) FROM mobius.dataset_version) AS dv_cnt,
  (SELECT count(*) FROM mobius.vehicle_specification) AS spec_cnt,
  (SELECT count(*) FROM mobius.vehicle_composition) AS comp_cnt,
  (SELECT count(*) FROM mobius.exchange) AS ex_cnt,
  (SELECT count(*) FROM mobius.process) AS proc_cnt,
  (SELECT count(*) FROM mobius.calc_run) AS run_cnt,
  (SELECT count(*) FROM mobius.result) AS res_cnt,
  (SELECT count(*) FROM mobius.vehicle_product_system) AS ps_cnt,
  (SELECT COALESCE(string_agg(snapshot_hash, ',' ORDER BY id), '') FROM mobius.calc_run) AS run_hashes,
  (SELECT COALESCE(string_agg(COALESCE(model_content_sha256, ''), ',' ORDER BY variant_id), '') FROM mobius.vehicle_product_system) AS ps_pins;
"

usage() {
  cat <<'EOF'
Usage: scripts/mobius_db_workflow.sh <backup|verify-restore|audit> [dump_path]

Commands:
  backup [path]          Dump canonical database (-Fc) covering mobius and mobius_private schemas (chmod 600) and write SHA-256.
  verify-restore <path>  Restore dump into temporary unique DB, verify row & hash parity across both schemas, and drop it.
  audit                  Run read-only db/audit_database.sql against canonical DB.
EOF
}

cmd="${1:-}"
case "${cmd}" in
  backup)
    out="${2:-$DUMP_PATH}"
    mkdir -p "$(dirname "$out")"
    umask 077
    : > "$out"
    chmod 600 "$out"
    docker exec "$CONTAINER" pg_dump -U "$PGUSER_NAME" -d "$DB_NAME" -Fc > "$out"
    chmod 600 "$out"
    pg_restore --list "$out" > /dev/null 2>&1 || docker exec -i "$CONTAINER" pg_restore --list < "$out" > /dev/null
    sha256sum "$out" > "${out}.sha256"
    chmod 600 "${out}.sha256"
    cat "${out}.sha256"
    echo "Backup verified (chmod 600): $out"
    ;;
  verify-restore)
    in_dump="${2:?Specify dump path}"
    if [ ! -f "$in_dump" ]; then
      echo "Dump file not found: $in_dump" >&2
      exit 1
    fi
    check_db="mobius_restore_check_${TS}_$$"
    cleanup_restore_db() {
      docker exec "$CONTAINER" psql -U "$PGUSER_NAME" -d postgres -c "DROP DATABASE IF EXISTS ${check_db};" >/dev/null 2>&1 || true
    }
    trap cleanup_restore_db EXIT
    docker exec "$CONTAINER" psql -U "$PGUSER_NAME" -d postgres -c "CREATE DATABASE ${check_db} OWNER ${PGUSER_NAME};"
    docker exec -i "$CONTAINER" pg_restore -U "$PGUSER_NAME" -d "$check_db" --no-owner --exit-on-error < "$in_dump"
    orig_parity=$(docker exec "$CONTAINER" psql -U "$PGUSER_NAME" -d "$DB_NAME" -tAc "$PARITY_SQL")
    rest_parity=$(docker exec "$CONTAINER" psql -U "$PGUSER_NAME" -d "$check_db" -tAc "$PARITY_SQL")
    if [ "$orig_parity" != "$rest_parity" ]; then
      echo "Restore parity mismatch!" >&2
      echo "  orig=${orig_parity}" >&2
      echo "  rest=${rest_parity}" >&2
      exit 1
    fi
    cleanup_restore_db
    trap - EXIT
    echo "Restore verification passed across mobius & mobius_private parity + calc_run/pin hashes:"
    echo "  $rest_parity"
    ;;
  audit)
    docker exec -i "$CONTAINER" psql -U "$PGUSER_NAME" -d "$DB_NAME" -v ON_ERROR_STOP=1 < db/audit_database.sql
    ;;
  *)
    usage
    exit 1
    ;;
esac
