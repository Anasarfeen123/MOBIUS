# V6 live validation — 10 Dec 2026

## Result

The self-contained V6 reference model was built and run through the live openLCA IPC at `http://localhost:8080`, using the operator-attested Desktop version 2.7.1. NumPy and IPC totals and all seven stage results agree well inside the 0.1% acceptance criterion. This is a real IPC calculation, not a mock.

**Numerical validation passes:** the operator-supplied Desktop receipt matches the pinned model and impact-method hashes, and its total plus all seven stage contributions match the previously recorded live IPC and NumPy run within the existing 0.1% tolerance. Desktop-versus-IPC total relative difference is approximately `2.1e-16`; every stage difference is zero at receipt precision. A later read-only ping confirmed that `http://localhost:8080` was reachable from 2026-12-10 17:45:43–17:45:45 UTC. That ping did not execute a calculation; the comparison remains against the committed live IPC log.

## Pinned evidence

| Artifact | SHA-256 |
|---|---|
| Canonical model | `66314094d1c4a4cf4c66a412d1483f964c8c4e26a188a803c100f400238bbf91` |
| Corrected AR6 fixture method/category | `2f0c85a351c7a6c004aa9e525a2c251653b7ecbd6d0cb9679eaee55420b2f020` |
| JSON-LD archive | `41215e459420fa27aa9b855d57f7ed55db030df1ff0f6bda896e4ede06154aed` |

The package is the deterministic archive `data/exports/validation/v6-reference-20261210.zip`; the live run log is `data/exports/validation/v6-live-ipc-20261210.json`. The model total is 545.9845 kg CO₂e. Total IPC-vs-NumPy relative difference is approximately `2.1e-16`; all seven reported stage differences are zero at the recorded precision. The model uses the corrected 7 October 2025 IPCC factors.

## Desktop receipt and run details

The committed structured Desktop receipt is `data/exports/validation/v6-desktop-receipt-20261210.json`; its validation and Desktop/IPC/NumPy comparisons are in `data/exports/validation/v6-live-ipc-20261210.json`. The Desktop screenshots show openLCA 2.7.1 and active database `FLCAC_COMMONS_MERGED`. The product system is `V6 Independent AR6 Elementary Reference System` (UUID `3ba5469d-0010-5d89-a097-32d7424fe9b7`); the saved result has UUID `1d14b4ce-568d-47db-9a11-26ec91c344ed`. The XLSX result export's Calculation setup sheet records `2026-12-10 23:32:19.313` local time; the result screenshot shows Last change `2026-12-10 23:30:34`. The exact calculation start time is not separately shown. The screenshots show the functional unit `1 Item(s), MOBIUS V6 Reference Vehicle`, allocation `As defined in processes`, and Lazy/On-demand calculation. The method is `IPCC AR6 GWP100 (MOBIUS V6 Reference)` v`01.00.001`; the category is `Climate change - IPCC AR6 GWP100 (V6 core subset)` v`01.00.001`. These versions also match the pinned package hashes.

Desktop reported total: **545.98450 kg CO2e**. Contributions: materials 104.11700; components 88.02100 (battery 51.92500 + manufacturing 36.09600); assembly 20.46510; distribution 10.30770; use 307.71400; maintenance 0.00000; end of life 15.35970 kg CO2e. The seven stage totals close exactly to the receipt total.

The evidence bundle is `data/exports/validation/v6-desktop-evidence/`, with ten original screenshots and the openLCA XLSX result export. File sizes and SHA-256 digests are listed in `data/exports/validation/v6-desktop-evidence-manifest-20261210.json`. The XLSX is the native result export (not CSV). The provided evidence now includes the saved result UUID and timestamps; only the exact calculation start time and independently legible method/category version fields remain unavailable from the Desktop screenshots. The pinned JSON-LD package and method hashes provide the versioned model/method evidence.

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

The V6 runner seeds its deterministic fixture entities in the selected openLCA database and creates/deletes a temporary product system for contribution extraction. It does not connect to PostgreSQL. No MOBIUS PostgreSQL, Supabase, migration, seed, or dataset-loader changes are included.
