# Validation plan: acceptance checks V1–V18

A comparison counts as **calculated** once all seven stages have run on pinned inputs, and as **validated** once it passes V1–V18. Each check is an automated pytest test in [`api/tests/validation/`](../api/tests/validation/), marked with `@pytest.mark.check("Vnn")`. Run `make validate` for a status table.

Until a check is implemented its test is skipped with the reason `not implemented`, so the suite always shows what is still open.

| ID | Check | Pass criterion | Owner (track) |
|---|---|---|---|
| V1 | Unit conversions, every unit family | Within 1e-9 relative | Adnan (2) |
| V2 | Boundary tag compatibility | Zero violations | Susnata (1) |
| V3 | Provider completeness | Run refused if violated | Adnan (2) |
| V4 | Stage sums equal total | Within 1e-6 relative | Adnan (2) |
| V5 | Edits to published rows | Rejected and logged | Susnata (1) |
| V6 | openLCA Desktop vs IPC | Within 0.1% | Adnan (2) |
| V7 | Perturbation direction | Matches hand calculation | Udarsh (3) |
| V8 | Engine down, timeout, bad input | Correct error; no stuck jobs | Adnan (2) |
| V9 | Rerun from snapshot | Same hash and values | Udarsh (3) |
| V10 | Hand check of use stage | Within 0.1% | Udarsh (3) |
| V11 | Quality shares, per field | Each field sums to 100%; overlapping PROXY / ESTIMATED shares reported separately | Udarsh (3) |
| V12 | Licence audit | No source unlicensed | Susnata (1) |
| V13 | Taxonomy integrity, functional-unit match | Cross-unit comparison refused | Susnata (1) |
| V14 | Independent hand calculation, all seven stages | Total within 0.5%; each stage within 1% (0.1 kg CO2e floor for stages under 10 kg); total and stages reported separately | Udarsh (3) |
| V15 | Composition mass balance | Within 3% of kerb weight | Susnata (1) |
| V16 | Missing or duplicated flows | None found | Adnan (2) |
| V17 | Recycled content vs end-of-life credit | No double credit | Siddharth (5) |
| V18 | Regression on a pinned reference product system | Same result and hash | Udarsh (3) |

## Current V6 evidence (11 Dec 2026)

V6 passes for the pinned, self-contained reference fixture: the Desktop receipt,
recorded openLCA IPC calculation, and NumPy calculation match on the total and
all seven stages within 0.1%. The receipt and hashes are recorded in
[`V6-live-validation-2026-12-10.md`](tracks/track-2/V6-live-validation-2026-12-10.md).
This acceptance result is scoped to that fixture. It does not establish
Desktop/IPC parity for a complete Nexon vehicle model, resolve method approval,
or make the research engine production-ready. CI without the local
openLCA/receipt environment may still report the integration test as skipped.

## Further checks outside V1–V18

| Check | Owner |
|---|---|
| Frontend unit and state rendering tests; LIVE \| CACHED fallback | Anas (4) |
| AI extraction benchmark: exact value, unit, boundary class, locator, false-acceptance rate (tables, prose and scanned pages reported separately) | Siddharth (5) |
| Docker offline clean boot (`make demo` with networking disabled) | Siddharth (5) |

## Fallback engine

The NumPy fallback must pass **the same** V1–V18 before any of its results are shown. Every result records the engine that produced it (`openlca-ipc` or `numpy-fallback`), so the fallback never silently replaces openLCA.
