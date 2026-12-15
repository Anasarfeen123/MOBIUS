# Python Graph Hash Verification Report

Executed read-only against live Supabase (`Mobius-demo` / `jldfgzzhcathebqtpnwu`) using the repository's exact `app.production_model.load_product_system()` and `app.production_model.model_content_hash()`.

## 1. Summary Counts

| Dataset | Label | Total | Structural Valid | Boundary Valid | Stored Hash Matched | Errors |
|---|---|---:|---:|---:|---:|---:|
| Original | `2026-04-india-v0.1` (`5edb0431-bc5e-504f-a463-87e48811dee4`) | 100 | 100 | 100 | 0 | 0 |
| Candidate | `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`) | 100 | 100 | 100 | 0 *(all NULL)* | 0 |

## 2. Root Cause of Hash Differences

1. **ID Remapping Changes Exchange Ordering:** `load_product_system()` queries exchanges ordered by `exchange.id`, and `model_content_hash()` hashes `process["inputs"]` and `process["elementary"]` in that list order without sorting. When consolidation remaps `exchange.id` to deterministic UUIDs, the list order of `inputs` changes (e.g., `maintenance` before `materials` in original vs `materials` before `maintenance` in candidate), producing a different `model_content_hash()` even when all 7 lifecycle stages and flows are semantically equivalent.
2. **Original Dataset Baseline:** All 100 stored hashes in `2026-04-india-v0.1` also differ from current `model_content_hash()` (0 errors, 100/100 structurally valid and boundary valid). Per non-negotiable rules, `2026-04-india-v0.1` was **not** modified.
3. **Candidate Pinning:** All 100 candidate vehicles (`100/100` structurally valid, `100/100` boundary valid, `0` errors) have exact recomputed `model_content_hash()` digests exported into the transactional, content-guarded SQL script `db/canonical/06_update_candidate_hashes.sql`.
