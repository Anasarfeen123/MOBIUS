# Remaining Blockers

1. **27 Unresolved Material Holds (`mobius.canonical_consolidation_conflict`):**
   - `23` (`14 SOURCE_RIGHTS_BLOCK`, `9 EVIDENCE_REVIEW_REQUIRED`) have verified `CEEW-2025` cohort alternatives in `HACKATHON` mode, while primary OEM/source holds remain open (`PUBLICATION` restricted).
   - `5` hydrogen holds (`2 HYDROGEN_EVIDENCE_REQUIRED`, `2 MISSING_PARAMETER`, `1 UNVERIFIED_PARAMETER`) remain open for actual pilot fuel measurements; explicit `hydrogen_pathway` scenarios (`research-canonical-h2-india-icct2021-passenger-*` and `research-canonical-h2-india-icct2024-hdv-*`) are supported as **modeled scenarios only**.
   - `3` `VERIFICATION_REQUIRED` governance holds await owner/scientific sign-off.
2. **2 / 100 Live Vehicles Fail Closed in Fresh Default `HACKATHON` Execution:**
   - All `9` original kerb-weight failures are resolved (`98 / 98` non-hydrogen vehicles succeed).
   - `2 / 2` FCEVs (`Tata Motors Starbus H2 FCEV 12m` and `Toyota Mirai`) intentionally fail closed on default runs without an explicit `hydrogen_pathway` or `user_assumptions`, and succeed conditionally across all 5 ICCT India pathways (`2 / 2`).
3. **Staging Quarantine (`mobius_private.quarantined_dataset`):**
   - `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`, fingerprint `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56`) remains intentionally quarantined and inactive (`is_active = false`, `status = 'draft'`, `MOBIUS_CANONICAL_RELEASE_ENABLED=false`).
4. **External openLCA IPC (`V6`):**
   - `V6` (`tests/validation/test_acceptance.py:116` and `tests/test_openlca_integration.py:11`) requires an operator-running openLCA 2.7.1 IPC server (`MOBIUS_OPENLCA_INTEGRATION=1`). NumPy reference calculation (`545.9845 kg CO2e`) passes; `17/18` acceptance checks pass without live IPC.
