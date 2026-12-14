# Local-only read-only screening fallback

This is a separate fallback viewer, not a replacement for the main MOBIUS web application or its persistent API. It uses the existing NumPy adapter, scoped snapshot resolver and result builder against the canonical candidate. It intentionally does not run the database worker, persist results, activate the candidate, export data, or implement comparison/tornado UI. Use the already-tested disposable PG17 environment for the full persistent workflow.

On the authorized demo laptop, from the latest branch:

```bash
cd ~/MOBIUS/api
set -a
. ~/.config/mobius/supabase-research.env
set +a
export PGOPTIONS="-c default_transaction_read_only=on"
export MOBIUS_CANONICAL_RELEASE_ENABLED=false
export MOBIUS_ENGINE=numpy
uv run python -m app.internal_demo
```

Use only an authorized research login. The script checks current/session user, role membership, non-superuser/non-BYPASSRLS and both read-only settings. The transaction is explicitly READ ONLY, and the local default is set for the transaction because the session pooler may strip startup PGOPTIONS. It refuses to run unless the 100 vehicle identities and graph pins exactly match the manifest captured by an owner read-only SQL query at the accepted release fingerprint. The manifest is checked on every catalogue and calculation request. Open http://127.0.0.1:8793 on that machine, using the local login and random temporary password printed in the terminal. Do not share the password, expose the port, tunnel the viewer, or publish the displayed restricted results. Close the viewer with Ctrl+C after the demonstration. No result file or database backup is created.

Acceptance on the operator laptop is required: verify wrong login rejection; reject a different Origin or Host; catalogue count 100; calculate a repaired scooter, Maxima C and Ace EV; calculate both FCEVs with green/grey and Mirai blue; ensure missing pathway and Starbus blue fail closed; verify seven stages and current fingerprint against the owner SQL audit. Check the same fixed E0, constant grid, 150000 km, 15-year scenario before comparing numbers with the accepted harness. Run Ruff, Mypy and pytest including any new tests before relying on the viewer. It does not independently recompute the release-wide fingerprint (owner-only function); the printed hash is the earlier acceptance reference, not a live attestation. Graph pins do not cover all parameter, rights or evidence changes. Verify the full fingerprint with the owner audit before the event.

The public runtime on port 8000 remains unchanged, and the original frontend on port 5174 remains available for its permitted workflows. This fallback is not an openLCA IPC or publication acceptance receipt.

## Full HTTP acceptance test

With the same authorized research environment and read-only settings loaded (no need to launch a server):

```bash
MOBIUS_INTERNAL_DEMO_LIVE=1 uv run pytest -vv tests/test_internal_demo.py tests/test_internal_demo_live.py
```

This opt-in test calls the actual fallback routes for all 100 vehicle identities and 103 supported calculation scenarios, checks seven-stage reconciliation and rejects missing or incompatible hydrogen pathways. It checks zero candidate run rows before and after. It does not compare totals to the historical CSV unless scenario settings are independently matched; the test uses E0, 150000 km, 15 years. Browser acceptance remains separate. Do not enable this test with owner credentials or on the normal public runtime.

### Network interruption recovery

The 103 scenarios are now partitioned into six independently reported pytest cases,
one per powertrain. Each case checks the complete 100-vehicle catalogue/pin
manifest, the expected cohort count, every applicable pathway, stage
reconciliation and unchanged zero candidate run rows. No failed or unexecuted
case is treated as a pass.

If connectivity fails, re-run the failed powertrain group after restoring
connectivity, e.g.:

```bash
MOBIUS_INTERNAL_DEMO_LIVE=1 PGCONNECT_TIMEOUT=15 uv run pytest -vv tests/test_internal_demo_live.py -k FCEV
```

For a complete receipt, all six groups must pass against the same accepted
fingerprint, code revision and scenario contract. Use the current owner audit
to verify the fingerprint before and after; graph pins alone cannot detect
all parameter/evidence changes. Do not merge receipts across changed datasets.
A network timeout is not a passed test; do not retry indefinitely or mark it
as skipped to obtain a green acceptance result.

### Verified six-group HTTP receipt (`aae2db8a7eba1175b8f32be47c1fd045b590cbf7`)

Executed against `mobius-canonical-candidate-v1` (accepted fingerprint `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`) with `MOBIUS_INTERNAL_DEMO_LIVE=1 PGCONNECT_TIMEOUT=15`:

- `tests/test_internal_demo.py`: `3 passed` (`0.39s`)
- `test_live_internal_demo_all_vehicles[FCEV-2-5]`: `PASSED` (`231.62s`)
- `test_live_internal_demo_all_vehicles[HEV-6-6]`: `PASSED` (`83.36s`)
- `test_live_internal_demo_all_vehicles[CNG-8-8]`: `PASSED` (`60.32s`)
- `test_live_internal_demo_all_vehicles[ICE_DIESEL-12-12]`: `PASSED` (`87.61s`)
- `test_live_internal_demo_all_vehicles[ICE_PETROL-33-33]`: `PASSED` (`241.23s`)
- `test_live_internal_demo_all_vehicles[BEV-39-39]`: `PASSED` (`388.31s`)

All six groups passed (100 distinct vehicles, 103 supported scenarios, 7-stage reconciliation verified, 0 candidate `calc_run` rows persisted).
