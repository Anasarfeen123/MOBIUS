# Hybrid calculation adapter contract

`api/app/engine/hybrid_adapter.py` defines the backend boundary for the hybrid
NumPy and openLCA calculation. It accepts a `HybridCalculationRequest` with a
resolved Nexon product system, its validated `HybridExecutionPlan`, verified
flow mappings, one demand, and the selected impact method/category. It returns
the individual NumPy and openLCA runs, their engine versions, and the validated
`HybridImpactResult`.

The interface deliberately starts after snapshot resolution. A FastAPI worker
integration should:

1. Build the request from the claimed run snapshot and database-resolved
   product-system data.
2. Call `HybridEngineAdapter.calculate` inside the existing isolated worker
   boundary.
3. Translate failures to the existing `CalculationError` codes and persist
   both the combined result and its engine-specific provenance.

The current queue contract returns one `Calculated` value and restricts engine
identity to `openlca-ipc` or `numpy-fallback`. Before enqueueing hybrid work,
the queue/result contract and database engine enum need a `hybrid` identity and
a persisted representation for both component results. This interface keeps
that migration explicit while the existing single-engine queue remains
unchanged.
