# Hybrid Method-Equivalence Attestation Configuration

When `MOBIUS_ENGINE=hybrid`, MOBIUS refuses to enable hybrid production execution unless
an operator explicitly supplies a verified method-equivalence JSON document via:

```bash
MOBIUS_HYBRID_METHOD_EQUIVALENCE_PATH=/path/to/private/hybrid_method_equivalence.json
```

If `MOBIUS_HYBRID_METHOD_EQUIVALENCE_PATH` is unset or empty, `/health` reports
`production_executable: false` with the blocker
`"No Track 1/Track 2 method-equivalence evidence has been attested"`.
If `MOBIUS_HYBRID_METHOD_EQUIVALENCE_PATH` is set to a missing, malformed, or mismatched
file, application startup fails closed cleanly.

## JSON Schema (`schema_version = 1`)

Every field below is required, and unknown fields are rejected:

```json
{
  "schema_version": 1,
  "openlca_database": "<exact openLCA Desktop database name>",
  "desktop_version": "2.7.1",
  "numpy_method": "IPCC-AR6-GWP100",
  "numpy_method_version": "AR6 WG1 (2021), Chapter 7, Table 7.15",
  "openlca_method_id": "<UUID of pinned IPCC AR6 method in openLCA>",
  "openlca_category_id": "<UUID of Climate Change GWP100 category in openLCA>",
  "numpy_factor_set_sha256": "<64-char lowercase hex canonical_hash of NumPy factors>",
  "openlca_factor_set_sha256": "<64-char lowercase hex openlca_factor_set_sha256 of live ImpactCategory>",
  "verified_by": "<Track 1 & Track 2 reviewers>",
  "verified_on": "<YYYY-MM-DD>",
  "evidence": "<Track 1/Track 2 review reference or desktop verification log>"
}
```

At runtime, both `/health` readiness and `LiveOpenLcaHybridBackend.calculate()` query the
live openLCA IPC `ImpactCategory` metadata (`olca-ipc` `data/get`) and verify that the live
canonical characterization factor-set SHA-256 still matches `openlca_factor_set_sha256`.
Arbitrary per-request equivalence overrides from HTTP callers are never accepted.

The supported pinned NumPy method/version pairs are `IPCC-AR6-GWP100` (the historical 2021
identifier), `IPCC-AR6-GWP100-2021` (explicit original published edition), and
`IPCC-AR6-GWP100-ERRATA-2025` (the 7 October 2025 errata). An attestation must use the exact
identifier and version for its factor set; the two editions cannot be mixed. All remain
proposed until the method owners approve production use and the live openLCA factors are shown to
be equivalent. The team selected `IPCC-AR6-GWP100-ERRATA-2025` on 2026-12-11; this choice does not
approve production equivalence. A pinned research candidate package is documented in
`data/exports/validation/ar6-errata-2025-method-manifest.json`. The live `AR6-100` category still
has 17 mismatches against the errata factors, so the attestation and publication gates remain
closed.

## Hybrid output and reconciliation contract

Hybrid engine-view manifests expose `hybrid_accounting_contract` with two
separate outputs:

- `strict_subtotal_exchange_ids` identifies exchanges included in the
  characterized openLCA and/or physical-gas NumPy subtotal.
- `reconciliation_ledger` retains each exchange's amount, unit, flow,
  classification, source records, `gas_basis`, and original `gwp_set`.

An aggregate `ghg_co2e_air` exchange whose GWP basis is unconfirmed remains in
the ledger as `UNHARMONIZED`, with its reported amount and basis visible. It is
excluded from `strict_subtotal_exchange_ids`; ledger visibility does not mean
that the exchange contributes to the strict subtotal. Ledger contents and
subtotal membership are included in the hashed export manifest.

This strict hybrid rule is distinct from the generic method configuration's
factor-one passthrough. That passthrough accepts an aggregate only when its
declared basis exactly matches the method label. It does not characterize a
physical gas or convert an aggregate from another or unknown basis. The hybrid
partitioner keeps already-characterized aggregates out of the physical-gas
NumPy partition and out of the strict hybrid subtotal, including aggregates
whose label matches the selected method.
