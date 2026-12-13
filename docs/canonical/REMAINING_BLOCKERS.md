# Remaining Blockers

1. **Candidate Graph Hashes Not Yet Applied on Live Supabase (`db/canonical/06_update_candidate_hashes.sql`):**
   - All 100 candidate hashes are independently verified and ready in `db/canonical/06_update_candidate_hashes.sql`, awaiting authorized live execution by ChatGPT.
2. **35 Unresolved Material Holds (`mobius.canonical_consolidation_conflict`):**
   - `approve_canonical_release('canon-2026-v1', ...)` intentionally fails closed until the 35 material consolidation conflicts are reviewed and marked resolved.
3. **Staging Quarantine (`mobius_private.quarantined_dataset`):**
   - `mobius-canonical-candidate-v1` remains intentionally quarantined and inactive (`is_active = false`, `status = 'draft'`).
4. **Hydrogen (`FCEV`) Well-to-Tank Pathway & Mirai Economy:**
   - Neither Toyota Mirai nor Tata Starbus H2 has a verified full hydrogen WTT emission factor (`h2_wtt_kg_co2e_per_kg`), and Toyota Mirai lacks a cohort economy parameter in the current canonical registry. Both fail closed unless explicit conditional `user_assumptions` are provided for Starbus.
5. **External openLCA IPC (`V6`):**
   - `V6` (`tests/validation/test_acceptance.py:116` and `tests/test_openlca_integration.py:11`) requires an operator-running openLCA 2.7.1 IPC server (`MOBIUS_OPENLCA_INTEGRATION=1`). NumPy reference calculation (`545.9845 kg CO2e`) passes; `17/18` acceptance checks pass without live IPC.
