# MOBIUS Phase 2 — Local Canonical Runbook

> **Purpose:** Reproducible local launch of the real 100-vehicle canonical database, non-superuser writable API (`8797`), and React frontend (`5177`) with zero live Supabase mutations.

## 1. Local Database Identity & Backup Verification

- **Private backup:** `/home/udarsh/mobius-private/backups/mobius_phase2_canonical_20261214.dump` (mode `0600`, `.sha256` sidecar)
- **Container:** `mobius-phase2-canonical` (`postgres:17-alpine`) bound to `127.0.0.1:55496`
- **Pre-repair fingerprint (`SET extra_float_digits = 0`):** `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56` (exact match to live Supabase)
- **Post-repair fingerprint (`SET extra_float_digits = 0`):** `d88bc18690cb92183bf30e8982992a524c43236e5d5da22fd5b9a01ab1d86df3`
- **Post-repair fingerprint (`SET extra_float_digits = 1`):** `04020a8669963c78606ca03d67f3cc6bfaff6d8fd0394c0675394ecf7ebbe6e5`

## 2. Verify Canonical Hashes (Read-Only)

```bash
cd ~/MOBIUS/api
uv run python ../scripts/verify_canonical_hashes.py \
  --release-key canon-2026-v1 \
  --dsn postgresql://mobius@127.0.0.1:55496/mobius
```

Expected: `total_variants: 100`, `matched: 100`, `mismatched: []`, `all_valid: true`.

## 3. Start Local API (Port 8797) & Frontend (Port 5177)

Private credentials and tokens live outside Git in `/home/udarsh/mobius-private/phase2/api.env` (mode `0600`, non-superuser role `mobius_phase2_runtime` inheriting `mobius_app` + `mobius_team_researcher` with `has_schema_privilege('mobius_private', 'USAGE') = false`).

```bash
# Terminal 1 — API + in-process worker
/home/udarsh/mobius-private/phase2/start_api.sh

# Terminal 2 — React Vite frontend in LIVE mode proxying 8797
/home/udarsh/mobius-private/phase2/start_web.sh
```

Open `http://127.0.0.1:5177/app?data=live`, click **Open sign-in**, and enter the `MOBIUS_INTERNAL_ACCESS_TOKEN` value from `/home/udarsh/mobius-private/phase2/api.env`.
The UI automatically selects `mobius-canonical-candidate-v1` (ignoring any stale `seed-v0.1` `sessionStorage`), displays `LIVE`, and exposes all 6 categories (`100` vehicles) and `147` canonical parameters.

## 4. Run Acceptance & Regression Checks

```bash
# Backend unit/precision checks
cd ~/MOBIUS/api
uv run pytest -q tests/test_canonical_precision_repair.py

# Frontend canonical selection unit tests
cd ~/MOBIUS/web
npx vitest run src/context/CatalogContext.test.tsx --maxWorkers=2

# Real React browser acceptance against 8797/5177
export MOBIUS_CANONICAL_BROWSER=1
export MOBIUS_TEST_API_ORIGIN=http://127.0.0.1:8797
export MOBIUS_TEST_INTERNAL_TOKEN="$(grep '^MOBIUS_INTERNAL_ACCESS_TOKEN=' /home/udarsh/mobius-private/phase2/api.env | cut -d= -f2-)"
export MOBIUS_E2E_PORT=5177
./node_modules/.bin/playwright test
```

## 5. Safe Shutdown

Stop `start_web.sh` and `start_api.sh` with `Ctrl+C`, and optionally stop the local container without deleting its volume:

```bash
docker stop mobius-phase2-canonical
```
