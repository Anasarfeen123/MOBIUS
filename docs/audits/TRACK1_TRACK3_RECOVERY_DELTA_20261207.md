# Track 1/3 recovery delta — 7 December 2026

The four existing Abdul-Manan candidate codes were corrected as dimensionless,
modeled use-phase parameters. They are reference-scenario assumptions, not
measurements of either Nexon variant. The publisher PDF for *Nature
Communications* 13:2095 (2022), DOI 10.1038/s41467-022-29620-x, was inspected
locally: PDF p. 11 reports real-world energy-consumption increments of 20% for
ICEV/HEV and 40% for BEV, followed by India-average ambient-temperature
increments of 4% for ICEV and 6% for BEV. PDF p. 13 states CC BY 4.0. The
verified publisher rendition has SHA-256
`83d7f69a72e0354c03a71822fc47d14db009197981bc6a091f6c941a38672aa4`.
The recovery package pinned a different rendition (`4ff920d5…`), which was
not locally available; none of its fingerprints was copied into the public
records. The existing source key already refers to the verified publisher
rendition, so it was reused and its confirmed 13-page count was recorded.
The existing source fingerprint was preserved.

All four records retain `unverified`, `estimated` and `draft`, with null
process boundary. The eligible list now contains 200 codes; the remaining
four physical candidates are two biogenic and two tyre holds. All 114 source
rights holds, 47 USLCI provider/method holds, 436 private OEM specifications
and eight unresolved exact placeholders remain unchanged. No private donor
composition, FutuRaM extract or numerical vehicle specification was loaded.
For a compatible study scenario, multiply type-approved consumption by
`(1 + p_rw) * (1 + p_temp)`; divide km-per-unit efficiency by the same product.
Do not apply these adjustments to measured real-world consumption.

The isolated PostgreSQL draft `recovery-delta-20261207` was promoted twice.
SQL after the second load returned:

| Draft | Processes | Parameters | Exchanges | Publication blockers | Boundary violations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior `dossier-recovered` | 232 | 35 | 464 | 252 | 0 |
| Recovery delta | 232 | 39 | 464 | 256 | 0 |

The four parameter codes each occur once, have unit `fraction`, are linked to
the existing source-document hash, and remain unverified drafts. The second
load kept the same dataset-version ID. No publication was attempted.
Staging and pinned-manifest validation passed. The full backend suite against
the disposable database passed with 221 tests and 8 skips; formal V1–V18
remained 11/18 passing. Ruff, formatting, mypy with the existing upstream
`import-untyped` exception, and `git diff --check` passed.

Reproduce with a migrated **disposable** PostgreSQL database:

```bash
uv run --project api python scripts/validate_track1_staging.py
uv run --project api python scripts/track1_promotion_manifest.py
MOBIUS_DATABASE_URL='<disposable-postgres-url>' uv run --project api --extra engine python scripts/promote_track1_draft.py --version recovery-delta-20261207 --codes-file data/staging/antigravity-expansion/recovery_codes.txt
```

Repeat the promotion command to check idempotent counts. Human scientific
review, source-specific scenario applicability, complete Nexon inventories,
production product systems and the remaining held candidates still block a
production comparison. This is draft integration, not production validation.
