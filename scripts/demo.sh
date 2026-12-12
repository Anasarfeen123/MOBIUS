#!/usr/bin/env bash
# Strict offline demo start (application only). Owner: Track 5. See docs/runbook-demo.md.
#
# This script NEVER pulls images, builds images or downloads packages. It checks
# the release files, loads the saved images from dist/ if they are missing, then
# starts the stack from images that already exist. If anything required is
# missing or does not match, it stops with a clear message.
#
# It never restores, migrates, seeds or wipes the database. The approved offline
# database is provisioned separately; here it is only read to confirm it exists.
#
# Freeze step (run once, with the final images present):
#   powershell -File scripts\clean-boot.ps1 -SaveImages     (online)
#   powershell -File scripts\freeze-release.ps1             (writes the hash + manifest)
set -euo pipefail
cd "$(dirname "$0")/.."

export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-mobius}"
DIST="${MOBIUS_RELEASE_DIR:-dist}"
ARCHIVE="$DIST/mobius-images.tar"
ARCHIVE_SHA="$DIST/mobius-images.tar.sha256"
MANIFEST="$DIST/image-manifest.txt"
IMAGES=(mobius-api:latest mobius-web:latest postgres:16-alpine)
PGU="${POSTGRES_USER:-mobius}"
PGD="${POSTGRES_DB:-mobius}"
API_URL="http://localhost:${API_PORT:-8000}"
WEB_URL="http://localhost:${WEB_PORT:-5173}"

ok()   { echo "[ ok ] $*"; }
warn() { echo "[warn] $*" >&2; }
die()  {
  echo "[FAIL] $*" >&2
  echo "       Nothing was pulled, built or downloaded, and nothing was stopped or deleted." >&2
  echo "       See docs/runbook-demo.md (troubleshooting)." >&2
  exit 1
}

manifest_get() {
  tr -d '\r' < "$MANIFEST" | awk -F= -v k="$1" '$1 == k { print substr($0, length(k) + 2); exit }'
}

wait_http() {
  local url="$1" tries="${2:-90}"
  for _ in $(seq 1 "$tries"); do
    if curl -fsS -o /dev/null "$url" 2>/dev/null; then return 0; fi
    sleep 1
  done
  return 1
}

echo "== MOBIUS strict offline start (app only) =="

# 1. Tools
for tool in docker curl sha256sum awk; do
  command -v "$tool" >/dev/null 2>&1 || die "Required tool not found: $tool"
done
docker info >/dev/null 2>&1 || die "The Docker daemon is not running. Start Docker Desktop and wait until it says it is running."
docker compose version >/dev/null 2>&1 || die "'docker compose' is not available."
ok "tools and Docker daemon"

# 2. Release files and archive hash
[[ -f "$ARCHIVE" ]]     || die "Missing $ARCHIVE. Copy the release folder from the USB stick."
[[ -f "$ARCHIVE_SHA" ]] || die "Missing $ARCHIVE_SHA. Run scripts/freeze-release.ps1 at freeze time."
[[ -f "$MANIFEST" ]]    || die "Missing $MANIFEST. Run scripts/freeze-release.ps1 at freeze time."
recorded="$(tr -d '\r' < "$ARCHIVE_SHA")"
[[ "$recorded" =~ ^([0-9a-fA-F]{64})[[:space:]][[:space:]]mobius-images\.tar$ ]] \
  || die "Invalid image checksum record: expected one SHA-256 for mobius-images.tar."
expected_hash="${BASH_REMATCH[1],,}"
actual_hash="$(sha256sum -- "$ARCHIVE")"
[[ "${actual_hash%% *}" == "$expected_hash" ]] \
  || die "The image archive does not match its recorded SHA-256. It is damaged or was replaced."
ok "image archive hash"

# 3. Images: load from the archive if missing (offline), then re-check
missing=()
for img in "${IMAGES[@]}"; do
  docker image inspect "$img" >/dev/null 2>&1 || missing+=("$img")
done
if (( ${#missing[@]} > 0 )); then
  echo "       loading from $ARCHIVE: ${missing[*]}"
  docker load -i "$ARCHIVE" >/dev/null || die "docker load failed for $ARCHIVE."
fi
for img in "${IMAGES[@]}"; do
  docker image inspect "$img" >/dev/null 2>&1 || die "Image $img is not available even after loading the archive."
done
ok "images present locally"

# 4. Image identities and frozen commit
for img in "${IMAGES[@]}"; do
  expected="$(manifest_get "$img")"
  [[ -n "$expected" ]] || die "$img is not listed in $MANIFEST."
  actual="$(docker image inspect "$img" --format '{{.Id}}')"
  [[ "$actual" == "$expected" ]] || die "Image $img does not match the frozen release (expected ${expected:0:19}, found ${actual:0:19})."
done
ok "image identities match the manifest"

frozen="$(manifest_get commit)"
[[ -n "$frozen" ]] || die "No commit recorded in $MANIFEST."
if [[ "${MOBIUS_SKIP_COMMIT_CHECK:-0}" == "1" ]]; then
  warn "Commit check skipped (MOBIUS_SKIP_COMMIT_CHECK=1). The code version is NOT verified."
elif command -v git >/dev/null 2>&1 && git rev-parse --git-dir >/dev/null 2>&1; then
  head="$(git rev-parse HEAD)"
  [[ "$head" == "$frozen" ]] || die "This checkout is at ${head:0:12} but the images were frozen at ${frozen:0:12}."
  [[ -z "$(git status --porcelain --untracked-files=no)" ]] || warn "Tracked files differ from the frozen commit."
  ok "checkout matches the frozen commit ${frozen:0:12}"
else
  die "Cannot verify the commit (no git checkout here). Set MOBIUS_SKIP_COMMIT_CHECK=1 only if you accept that."
fi

# 5. Static inputs the stack mounts
for p in docker-compose.yml .env.example data/records data/cache; do
  [[ -e "$p" ]] || die "Required path is missing: $p"
done
[[ -n "$(ls -A data/records 2>/dev/null)" ]] || die "data/records is empty."
if [[ ! -f .env ]]; then
  cp .env.example .env
  warn "Created .env from .env.example (template values only, no credentials)."
fi
ok "static inputs"

# 6. Database service first, read-only check that it is provisioned
docker compose up -d --no-build --pull never postgres \
  || die "Could not start postgres from the local image."
for _ in $(seq 1 60); do
  docker compose exec -T postgres pg_isready -q -U "$PGU" -d "$PGD" && break
  sleep 1
done
docker compose exec -T postgres pg_isready -q -U "$PGU" -d "$PGD" \
  || die "Postgres was not ready after 60 s."

provisioned="$(docker compose exec -T postgres psql -U "$PGU" -d "$PGD" -tAc \
  "select to_regclass('mobius.dataset_version') is not null" 2>/dev/null | tr -d '[:space:]' || true)"
[[ "$provisioned" == "t" ]] \
  || die "The database has no MOBIUS schema. This script never restores or migrates. Ask Udarsh for the approved offline database."
published="$(docker compose exec -T postgres psql -U "$PGU" -d "$PGD" -tAc \
  "select count(*) from mobius.dataset_version where status = 'published'" 2>/dev/null | tr -d '[:space:]' || true)"
if [[ "${published:-0}" =~ ^[0-9]+$ ]] && (( published >= 1 )); then
  ok "database provisioned ($published published dataset version(s))"
else
  warn "The database has no published dataset version."
fi

# 7. Application services
docker compose up -d --no-build --pull never api web \
  || die "Could not start the api and web services from the local images."
if ! wait_http "$API_URL/health" 90; then
  docker compose logs --tail 20 api >&2 || true
  die "The API did not answer $API_URL/health within 90 s."
fi
ok "API answers /health"
if ! wait_http "$WEB_URL/" 90; then
  docker compose logs --tail 20 web >&2 || true
  die "The website did not answer $WEB_URL/ within 90 s."
fi
ok "website answers"

echo
echo "Ready. Open $WEB_URL"
echo "Health: $API_URL/health  (status 'degraded' is expected while production blockers remain)"
