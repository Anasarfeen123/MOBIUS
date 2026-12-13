# Remaining Blockers

1. **33 Unresolved Material Holds (`mobius.canonical_consolidation_conflict`):**
   - `2` (`ENGINE_INTEGRATION_REQUIRED`, `PARAMETER_CONFLICT`) are resolved in code on `udarsh-track3` and eligible for closure after API deployment.
   - `23` (`14 SOURCE_RIGHTS_BLOCK`, `9 EVIDENCE_REVIEW_REQUIRED`) have verified `CEEW-2025` cohort alternatives in `HACKATHON` mode, while primary OEM/source holds remain open.
   - `5` hydrogen holds (`2 HYDROGEN_EVIDENCE_REQUIRED`, `2 MISSING_PARAMETER`, `1 UNVERIFIED_PARAMETER`) remain open because only partial US WTG/delivery factors exist (`research-canonical-h2-us-*`) and full India `h2_wtt_kg_co2e_per_kg` is absent.
   - `3` `VERIFICATION_REQUIRED` governance holds await owner/scientific sign-off.
2. **51 / 100 Live Vehicles Fail Closed in Fresh `HACKATHON` Execution:**
   - `49 / 100` vehicles fail closed on genuine missing OEM evidence (`battery_capacity_kwh`, `arai_fuel_efficiency_kmpl`), missing source citations/locators, or licence restrictions (`may_transform_values=false` / `may_redistribute_values=false`).
   - `2 / 2` FCEVs fail closed on fresh runs due to missing full hydrogen WTT pathway (both succeed conditionally with explicit `h2_wtt_kg_co2e_per_kg` user assumption).
3. **Staging Quarantine (`mobius_private.quarantined_dataset`):**
   - `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`) remains intentionally quarantined and inactive (`is_active = false`, `status = 'draft'`).
4. **External openLCA IPC (`V6`):**
   - `V6` (`tests/validation/test_acceptance.py:116` and `tests/test_openlca_integration.py:11`) requires an operator-running openLCA 2.7.1 IPC server (`MOBIUS_OPENLCA_INTEGRATION=1`). NumPy reference calculation (`545.9845 kg CO2e`) passes; `17/18` acceptance checks pass without live IPC.
