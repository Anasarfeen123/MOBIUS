# Historical Dataset Dependency & Retirement Plan

> **Architecture Goal:** Present **one** operational canonical dataset (`mobius-canonical-candidate-v1`, once approved/activated) in the normal user workflow while retaining all historical, research, and synthetic datasets separately for immutable run replay, lineage, and scientific provenance.
> **Phase 2 Status:** Read-only audit completed against restored `mobius-phase2-canonical`. Zero historical records deleted and zero live `public_runtime_dataset_allowlist` entries modified.

## 1. Inventory & Classification (41 Total Dataset Versions)

### A. Target Operational Canonical Dataset (1)
- `mobius-canonical-candidate-v1` (`f6b47ad0-6039-23c3-9e78-f69b3821c3c0`, `status=draft`, `100` variants, `405` processes, `147` parameters, `quarantined=true`, `in_public_allowlist=false`): Retain as the sole operational catalogue once authorized for activation.

### B. Provenance-Bearing Historical Snapshots & Lineage Sources (Retain Read-Only / Archive)
These datasets have `calc_run`, `canonical_lineage`, or `correction` references and **must not be deleted** (FK `ON DELETE RESTRICT` / replay integrity):
- `2026-04-india-v0.1` (`100` variants, `405` processes, `519` lineage refs, `2` correction refs)
- `mobius-99-coverage-research-20261211-v1` (`52` variants, `416` calc_runs, `125` lineage refs, `52` correction refs)
- `mobius-99-coverage-massfuel-20261211-v1` (`27` variants, `161` calc_runs, `125` lineage refs, `28` correction refs)
- `mobius-segment-expansion-20261211-v3-boundary-v1` (`8` variants, `3` lineage refs, `1` correction ref)
- `mobius-segment-expansion-20261211-v3` (`8` variants, `35` calc_runs, `2` correction refs)
- `mobius-segment-expansion-20261211-v2-boundary-v1` (`4` variants, `1` correction ref)
- `mobius-segment-expansion-20261211-v2` (`4` variants, `4` calc_runs, `2` correction refs)
- `itf-india-non-car-aggregate-research-v2-expanded` (`10` variants, `11` calc_runs)
- `itf-india-non-car-aggregate-research-v1` (`10` variants, `13` calc_runs)
- `nexon-research-scenario-20261211-uslci-v3` (`2` variants, `3` calc_runs, `1` correction ref)
- `nexon-research-scenario-20261211-evidence-v2` (`2` variants, `1` calc_run, `3` lineage refs, `4` correction refs)
- Superseded Nexon closure/open drafts with historical runs (`8`–`15` runs each): `closure-v3` (`8`), `closure-v2` (`5`), `closure-v1` (`8`), `20261208-v4` (`8`), `open-v2` (`4`), `open-v3` (`4`), `open-v4` (`7`), `20261208-v3` (`12`), `20261208-v2` (`15`), `20261208` (`14`).

### C. Research Reference-Only (1)
- `research-reference-253-20261207` (`research_reference_only=true`, `253` parameters, `1` correction ref): Keep under **Research References** (excluded from operational calculation dropdowns).

### D. Zero-Run Scientific Drafts & Superseded Staging Versions (14)
- `nexon-research-scenario-20261211-uslci-v3-boundary-ev-v1` (`1` variant, `0` runs)
- `mobius-v9-evidence-closure-20261212-v1`, `v8`, `v6`, `v5`, `v2` (`0` runs)
- `nexon-research-scenario-20261211-evidence-v1`, `cutoff-v2`, `cutoff-v1` (`0` runs)
- `mobius-unified-20261210-v1` (`11` variants, `0` runs, currently in `public_runtime_dataset_allowlist`)
- `nexon-pair-candidate-20261208` (`2` variants, `0` runs, currently in `public_runtime_dataset_allowlist`)
- `india-2020-literature-two-wheeler-reference-v1` (`16` variants, `0` runs, currently in `public_runtime_dataset_allowlist`)
- `india-2020-literature-vehicle-reference-v1` (`9` variants, `0` runs, currently in `public_runtime_dataset_allowlist`)

### E. Bootstrap Seeds (4) & Synthetic Fixtures (1)
- Bootstrap seeds: `seed-v0.1` (`status=published`, `0` variants, `17` processes, `14` params, in `public_runtime_dataset_allowlist`), `seed-v0.2` (`0` variants, in allowlist), `seed-library-20261209-v1` (`2` params), `track13-scientific-20261207` (`234` processes, `103` params, in allowlist).
- Synthetic fixture: `synthetic-track3-c7600b5f-6cb0-4dec-bb6c-9d8bc46a77ad` (`is_synthetic=true`, `4` calc_runs, in allowlist).

## 2. Frontend Navigation & Retirement Procedure

1. **Operational Mode (Default):** When `canonical_release_enabled=true`, `CatalogContext` selects `active_release.dataset_version` automatically and ignores stale `sessionStorage` (`seed-v0.1`).
2. **Segmented Database Tabs (Phase 3 UI Refinement):** Partition `/app/database` dataset selector into four explicit scopes:
   - *Operational Canonical Catalogue* (`active_release.dataset_version`)
   - *Authorized Historical Archive* (`status='retired'` or superseded snapshots with `calc_runs > 0` for replay)
   - *Research References* (`research_reference_only=true`)
   - *Development Fixtures* (`is_synthetic=true` and `seed-*`)
3. **Future Retirement Execution (After Live Activation Only):**
   - Rehearse `UPDATE mobius.dataset_version SET status = 'retired'` for the 39 non-synthetic, non-canonical versions on `mobius-phase2-canonical` first, verifying `calc_run` replay (`/api/v1/runs/{id}/results`) still passes.
   - Clean obsolete entries from `mobius_private.public_runtime_dataset_allowlist` only after `mobius-canonical-candidate-v1` is approved and activated.
