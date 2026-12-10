# V6 live validation — 10 Dec 2026

## Result

The self-contained V6 reference model was built and run through the live openLCA IPC at `http://localhost:8080`, using the operator-attested Desktop version 2.7.1. NumPy and IPC totals and all seven stage results agree well inside the 0.1% acceptance criterion. This is a real IPC calculation, not a mock.

**V6 remains open:** there is no independent calculation receipt produced in the Desktop UI. The current pytest acceptance test therefore reports the IPC/NumPy comparison and skips the Desktop comparison. Do not report V6 as passed until that receipt is captured and validated.

## Pinned evidence

| Artifact | SHA-256 |
|---|---|
| Canonical model | `66314094d1c4a4cf4c66a412d1483f964c8c4e26a188a803c100f400238bbf91` |
| Corrected AR6 fixture method/category | `2f0c85a351c7a6c004aa9e525a2c251653b7ecbd6d0cb9679eaee55420b2f020` |
| JSON-LD archive | `41215e459420fa27aa9b855d57f7ed55db030df1ff0f6bda896e4ede06154aed` |

The package is the deterministic archive `data/exports/validation/v6-reference-20261210.zip`; the live run log is `data/exports/validation/v6-live-ipc-20261210.json`. The model total is 545.9845 kg CO₂e. Total IPC-vs-NumPy relative difference is approximately `2.1e-16`; all seven reported stage differences are zero at the recorded precision. The model uses the corrected 7 October 2025 IPCC factors.

## Desktop receipt still needed

Import the pinned ZIP into openLCA Desktop 2.7.1, calculate one `MOBIUS V6 Reference Vehicle` with `IPCC AR6 GWP100 (MOBIUS V6 Reference)` and its `Climate change - IPCC AR6 GWP100 (V6 core subset)` category, then export or record the Desktop total and aggregate provider contributions into the receipt shape below. The seven canonical stage keys are `materials`, `components`, `assembly`, `distribution`, `use`, `maintenance`, and `end_of_life`.

```json
{
  "desktop_version": "2.7.1",
  "model_sha256": "66314094d1c4a4cf4c66a412d1483f964c8c4e26a188a803c100f400238bbf91",
  "impact_method_sha256": "2f0c85a351c7a6c004aa9e525a2c251653b7ecbd6d0cb9679eaee55420b2f020",
  "total_kg_co2e": 0.0,
  "stages": {
    "materials": 0.0,
    "components": 0.0,
    "assembly": 0.0,
    "distribution": 0.0,
    "use": 0.0,
    "maintenance": 0.0,
    "end_of_life": 0.0
  }
}
```

Replace the numeric placeholders with Desktop results; this example is **not** a receipt. The test validator checks hash identity, version, stage coverage, total closure, and each Desktop-vs-IPC difference against 0.1%.

## Reproduction

From the repository root, install the pinned openLCA client extra and run the live test:

```powershell
uv sync --project api --extra engine
$env:MOBIUS_OPENLCA_INTEGRATION = "1"
$env:MOBIUS_OPENLCA_SERVER_VERSION = "2.7.1"
$env:MOBIUS_OPENLCA_URL = "http://localhost:8080"
$env:MOBIUS_OPENLCA_DESKTOP_RECEIPT_PATH = "C:\path\to\v6-desktop-receipt.json"
uv run --project api --extra engine pytest api/tests/validation/test_acceptance.py::test_v06_desktop_vs_ipc -q -rs
```

The V6 runner seeds its deterministic fixture entities in the selected openLCA database and creates/deletes a temporary product system for contribution extraction. It does not connect to PostgreSQL. The current execution did not change MOBIUS PostgreSQL, Supabase, migrations, seed files, or dataset loaders.
