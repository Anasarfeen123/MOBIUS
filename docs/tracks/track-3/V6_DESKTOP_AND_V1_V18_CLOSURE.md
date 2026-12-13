# V6 OpenLCA Desktop & Consolidated V1–V18 Acceptance Closure

- **Status:** `PASS` (`V1–V18`: **18/18 passing**)
- **Environment:** Ubuntu WSL with `WebKitGTK 4.1` and `JavaScriptCoreGTK 4.1`
- **openLCA Version:** `2.7.1` (IPC on `http://localhost:8081`)

## Verified V6 Parity

| Check | Value |
| --- | --- |
| Desktop total (`V6_Independent_AR6_Elementary_Reference_System.xlsx`) | `545.9845 kg CO2e` |
| IPC total (`http://localhost:8081`, openLCA `2.7.1`) | `545.9845 kg CO2e` |
| NumPy total (`NumpyEngine`) | `545.9845 kg CO2e` |
| Model SHA-256 | `66314094d1c4a4cf4c66a412d1483f964c8c4e26a188a803c100f400238bbf91` |
| Impact method SHA-256 | `2f0c85a351c7a6c004aa9e525a2c251653b7ecbd6d0cb9679eaee55420b2f020` |
| Desktop workbook SHA-256 | `67eda4fad1ec04d3352f32305c3931b9f7e61483792fd1bfc7eaeafcce8443fd` |

All seven canonical lifecycle stages matched:

- `materials`: `104.117`
- `components`: `88.021`
- `assembly`: `20.4651`
- `distribution`: `10.3077`
- `use`: `307.714`
- `maintenance`: `0.0`
- `end_of_life`: `15.3597`

## Consolidated Acceptance Run

Executed against disposable PostgreSQL 17 (`mobius_test`), live openLCA `2.7.1` IPC (`http://localhost:8081`), and the attested Desktop receipt:

- `pytest tests/validation/test_acceptance.py::test_v06_desktop_vs_ipc -v`: **1 passed** (`V6 PASS`).
- `pytest -m check -v`: **36 passed, 892 deselected** in `28.68s` (**V1–V18: 18/18 passing**).
