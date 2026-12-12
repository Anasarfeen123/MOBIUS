# Scientific data integrity upgrade

Sprint 2 starts at `07210cd`. GitHub main was `7c88691` and the only open pull request changed the web Source Inspector. The next migration numbers on the Sprint 1 lineage were 0029 and 0030. Existing migrations and the [publication and disclosure rules](publication-security.md) remain in force.

## Integrity contract

- **Version-owned data.** Composite foreign keys bind each unit to its own unit family and each calculation to a variant in the same dataset. Exchange units and providers, composition materials, and hybrid result details follow the same rule through database triggers. In a draft, copy version-owned processes, units, and variants into a successor rather than changing their owner. Restrictive foreign-key actions keep referenced IDs from being replaced as a way around those checks.
- **Shared reference data.** Sources, licences, source documents, and taxonomy remain shared across versions. Correction records may still identify old and new versions. Existing model eligibility and content hash checks still apply. The migration does not recalculate or restamp snapshots, results, or model pins.
- **Lineage.** A dataset may have an existing parent, with no self-link or ancestry cycle. The after-row guard sees all changes made in one statement. A private lock row serializes edge additions and redirects across transactions. PostgreSQL aborts stale concurrent graph updates at stronger isolation levels. Keep lineage changes in short transactions and retry a deadlock or serialization failure from the beginning.
- **Numerical validity.** Typed values must be finite. The known parameter domains come from `Scenario.validate_assumptions`, `use_phase.py`, and the current parameter unit and conversion contracts. This includes fractional efficiency and loss, positive fuel economy and lifetime, and nonnegative emission factors used by the scenario engine. Stored fuel economy can use either fuel-mass or fuel-volume dimensions. The API still chooses the expected unit for the powertrain. Unknown codes retain their source-specific units and values with finite, ordered ranges. Signed exchanges and results retain their existing credit semantics. No new distribution model or bounds were inferred.
- **Synthetic exception.** An authorized curator, owner, or migrator can set a nonblank `synthetic_range_exception` reason on a synthetic draft. It waives only default containment in that row's sensitivity interval. Finite values, physical domains, correct units, lower-to-upper ordering, and Sprint 1's draft-only rule still apply. Existing source operands remain intact. Draft-first synchronization and successor copying carry an approved reason through the destination guard. An older destination cannot accept a marked exception until its schema is upgraded.

## Preflight and deployment

1. Use a protected PostgreSQL 16 restore through `0028` to verify the destination, schema owners and recovery backup. Apply `0029` first. It adds the optional exception note and diagnostic functions.
2. As an authorized schema owner, run the count-only check below. For investigation, select `relation_name`, `row_id` and `dataset_version_id` from the same function in the protected environment. Results identify records and reasons without printing scientific operands.
3. Assign each blocker to the appropriate data owner. Udarsh should reconcile cross-version edges with the intended same-version owner, inspect any malformed lineage or source units, and obtain curator approval for any legitimate synthetic range exception. For a frozen anomaly, retain the original IDs, hashes and calculation evidence. Agree on an explicit migration or archive disposition before changing historical records. A successor can carry corrected evidence, while original anomalies still need a documented upgrade decision.
4. Apply `0030` only after preflight is clear. It takes locks and repeats preflight before validating all constraints. A failed migration rolls back as a unit and leaves `0029` available for diagnosis. Quiesce ingest and synchronization during deployment. After a successful installation, use a forward repair or a tested restore in a separate target for recovery.

```sql
SELECT rule, count(*) AS affected_rows
FROM mobius_private.scientific_integrity_preflight()
GROUP BY rule
ORDER BY rule;
```

## Existing-data exceptions to verify

| Item | Sprint 2 evidence and disposition |
| --- | --- |
| Historical synthetic `eta_chg` default outside sensitivity range | Reproduced with a synthetic sentinel. The old deployed row was unavailable. If preflight finds a real exception, reconcile the source or record the curator's reason on the synthetic draft. Do not change operands to make a gate pass. |
| Historical Nexon EV composition discrepancy | Historical observation only. Sprint 2 checks each mass row and material owner. It does not repair totals or establish the correct trim, BOM, or kerb weight. Track 1 and Udarsh should verify these in the appropriate authorized dataset. |
| Other version, unit, value, or range mismatches | A retained record is identified by preflight without a data edit. The disposable fixture and tracked-record ingestion do not establish the live dataset's state. |

## Local rehearsal

The `0028` upgrade fixture included a historical publication and an intentionally off-nominal synthetic parameter. `0030` first failed with one range issue. After curator annotation, preflight returned zero and `0030` succeeded. Scientific fields and the historical publication fingerprints matched before and after. The tracked-record loader imported 48 processes and 31 parameters into a disposable draft. A two-database rehearsal preserved the explicit exception through both ID-preserving synchronization and successor copying. Shared Supabase was not accessed.

The complete backend suite passed 884 tests and eight subtests on isolated PostgreSQL 16. Two live openLCA checks were skipped, leaving V6 open and 17 of 18 acceptance gates passing. Ruff lint and format checks and mypy passed.
