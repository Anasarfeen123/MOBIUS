# Reproduce Track 2 openLCA checks

## Desktop and IPC

1. Install/open openLCA Desktop **2.7.1** and select the intended database. Start the IPC server on port `8080` from Desktop’s developer tools.
2. From the repository root, install the pinned engine extra:

   ```powershell
   uv sync --project api --extra engine
   ```

3. Run the V6 external acceptance test with the V6 receipt exported from the Desktop calculation:

   ```powershell
   $env:MOBIUS_OPENLCA_INTEGRATION = "1"
   $env:MOBIUS_OPENLCA_SERVER_VERSION = "2.7.1"
   $env:MOBIUS_OPENLCA_URL = "http://localhost:8080"
   $env:MOBIUS_OPENLCA_DESKTOP_RECEIPT_PATH = "C:\path\to\v6-desktop-receipt.json"
   uv run --project api --extra engine pytest api/tests/validation/test_acceptance.py::test_v06_desktop_vs_ipc -q -rs
   ```

   The V6 fixture is generated deterministically. The runner writes its fixture entities to the selected openLCA database and deletes its temporary product system. Use a disposable/openLCA test database if these fixture entities are not wanted in the working database. A missing Desktop receipt leaves V6 open even when live IPC-vs-NumPy parity succeeds. The committed receipt now passes for the standalone fixture; it does not prove parity for a complete Nexon model or production readiness.

## Read-only Nexon hybrid research run

With the same Desktop IPC running and the selected database set to `FLCAC_COMMONS_MERGED`:

```powershell
uv run --project api --extra engine python scripts/calculate_nexon_hybrid.py `
  --database mobius_recovery_20261208 `
  --dataset-version nexon-research-scenario-20261208-v3 `
  --openlca-url http://localhost:8080 `
  --openlca-database FLCAC_COMMONS_MERGED `
  --openlca-version 2.7.1 `
  --repeat 3 `
  --output data/private/hybrid/nexon-hybrid-local.json
```

The script prompts for the PostgreSQL password rather than placing it in a shell command or file. The PostgreSQL resolver transaction is read-only. The script imports foreground processes into openLCA and removes the temporary product system after calculation; these are openLCA database writes. It reports research-only NumPy/openLCA partitions and repeated-run timing/stability. It does **not** calculate vehicle use, restore excluded aggregate CO₂e, or certify a combined total.

Do not publish detailed outputs whose source record has `may_redistribute_values = false`. Keep those full local outputs untracked and share only a reviewed, redacted manifest.

## Engine checks run for this branch

```powershell
uv run --project api --extra engine pytest api/tests/test_openlca_ipc.py api/tests/test_openlca_runner.py api/tests/test_hybrid_numpy.py api/tests/test_numpy_solver.py -q
uv run --project api --extra engine pytest api/tests/test_calculate_nexon_hybrid.py api/tests/test_hybrid_export_repository.py api/tests/test_hybrid_orchestrator.py api/tests/test_hybrid_queue_integration.py -q
uv run --project api ruff check api/app/calc/lfp_open_inventory.py api/app/engine/exporter.py api/app/engine/hybrid_export_repository.py api/app/engine/hybrid_orchestrator.py api/app/engine/hybrid_queue.py api/app/engine/hybrid_numpy.py api/app/engine/v6_reference_jsonld.py api/tests/test_hybrid_export_repository.py api/tests/test_hybrid_queue_integration.py api/tests/test_calculate_nexon_hybrid.py api/tests/validation/test_acceptance.py scripts/calculate_nexon_hybrid.py
```
