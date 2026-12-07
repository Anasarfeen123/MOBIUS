# Track 1/3 biogenic recovery — 7 December 2026

The existing EPA 2025 B100 biodiesel and E100 ethanol combustion records now
declare `carbon_origin: biogenic`. The loader writes their direct combustion
CO2 to `co2_biogenic_air`, keeping it separate from fossil CO2 and lifecycle
CO2e. The existing EPA workbook rendition has SHA-256
`43afb91d79b2ae765b3a447549d9e1021a144a407cec5eb804be9fcf69a668a7`.
Its Table 2 and the official EPA PDF p. 2 report 9.45 and 5.75 kg CO2 per US
gallon respectively. The existing source and licence fingerprints were kept.
Both records remain unverified drafts and are not India-specific upstream
fuel factors. No carbon-neutrality or zero-characterisation claim is made.
The existing exporter rejects an elementary flow without an explicit openLCA
mapping, so production export of `co2_biogenic_air` remains closed until Track 2
provides and validates that mapping and characterisation. The Track 3 fossil
queries continue to select `co2_fossil_air` alone.

In disposable PostgreSQL, the pinned promotion was loaded twice:

| Draft | Processes | Parameters | Exchanges | Publication blockers | Boundary violations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior `recovery-delta-20261207` | 232 | 39 | 464 | 256 | 0 |
| `biogenic-recovery-20261207` | 234 | 39 | 468 | 258 | 0 |

Each new code has one reference output and one elementary output with its
expected value, linked to the existing EPA source document. Both are draft
and unverified, and neither has a fossil CO2 exchange. All 464 preexisting
process/exchange rows are unchanged; there are no duplicate process codes.
The full backend suite passed with 229 tests and 8 skips after the final
parameter-only rejection guard. The focused biogenic, exporter and
provenance-loader suite passed 35 tests. Ruff, formatting,
mypy (with the existing upstream `import-untyped` exception), staging,
manifest verification and `git diff --check` passed.
The 59 TERI benchmark rows and tyre reference candidates remain private and
were not loaded. Two tyre candidates, 114 rights holds, 47 USLCI method/provider
holds, 436 private OEM specifications and eight exact placeholders remain
unresolved. Complete Nexon composition and production model evidence are still
absent. No dataset was published or declared calculation-ready.

To reproduce in a migrated disposable PostgreSQL database:

```bash
uv run --project api python scripts/validate_track1_staging.py
uv run --project api python scripts/track1_promotion_manifest.py
MOBIUS_DATABASE_URL='<disposable-postgres-url>' uv run --project api --extra engine python scripts/promote_track1_draft.py --version biogenic-recovery-20261207 --codes-file data/staging/antigravity-expansion/recovery_codes.txt
```

Repeat the promotion command to check stable draft counts. This is draft
integration and synthetic/reference validation, not a production LCA.
