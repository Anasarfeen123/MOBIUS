# Scientific integrity upgrade rehearsal

Migration `0030_enforce_scientific_integrity.sql` is immutable. Its canonical SHA-256 is `22010bcb62c5c392aaeb3bc4e8817ae7fe8405c95f2bf895bbcf725c2d83601e`. The archived-data transition uses an owner-reviewed alternative at the `0030` boundary. Applying a later migration cannot repair a failed `0030` transaction.

## Restore outcomes

The original local and hosted application-schema backups both reproduce the canonical `0030` failure after `0029`. There are 98 cross-version composition records and one row with both a parameter domain and a range violation. The 77 ITF aggregate records are held legacy associations. The Nexon USLCI-v3 draft has 21 existing cross-version records, with separately identified same-version process candidates. The transition preserves the 98 originals, including their process IDs, and retains the archive as a restricted non-executable set. Fresh cross-version links remain prohibited. The earlier successful rehearsal applied the owner-review variant of `0030`.

The synthetic negative control is the original synthetic draft's `eta_chg` default of `0` and interval `[0.7, 0.9]` in fractions. The range reason by itself does not pass the physical domain check. The owner-review alternative preserves the exact record and allows its stored negative-control shape only. Normal calculation validation still rejects zero charging efficiency.

The owner-review sequence passed on the unmodified local application records on PostgreSQL 16 and 17, and on the hosted application schemas on PostgreSQL 17. Hosted restore excludes unrelated Supabase platform schemas. The rehearsal verified original IDs and data fingerprints, including stored runs, results, stages, publication status and private evidence. Both operational environments already expose the archive and integrity preflight objects in read-only inspection. No deployment took place during this work.

## Owner procedure

1. Record the current database identity, intended migration history, object fingerprints, active calculation count and a recoverable backup. If the archive is already installed, compare its identities and guards to the reviewed baseline. A matching registry is evidence to inspect the current deployment, not authorization to reapply it.
2. Restore both MOBIUS schemas to a maintenance clone. Apply applicable pending migrations through `0029`. The backups used here already contain the `0034` evidence ledger. Keep its contents and existing migration history.
3. Verify the private manifest and private candidate SQL against the independently recorded review hashes. Keep both files outside the repository. Review the exact row dispositions and synthetic fixture marker. The rehearsal requires a loopback PostgreSQL database with a name beginning `mobius_rehearsal_`.
4. Run `api/.venv/bin/python scripts/rehearse_scientific_upgrade.py --database mobius_rehearsal_local --port <port> --manifest <private-path> --manifest-sha256 <reviewed-digest> --proposal <private-path> --proposal-sha256 <reviewed-digest>`. The default transaction inspects, executes and rolls back. Repeat with `--apply` only on the disposable restore and retain both receipts.
5. Apply pending `0031` to `0033` on the rehearsal and run the deployment's role setup. Verify that the owner-only ACL remains intact after the role scripts are reapplied. Verify the separately present ledger at `0034`. A repeated reconciliation verifies the installed manifest and guard state without reapplying it. Abort on any unexpected preflight blocker, disappeared row, new public scope or changed historical result.
6. Review the rehearsal receipts and obtain explicit owner approval for any operational execution. For an actual pre-`0030` deployment, record the owner-reviewed alternative hash and approval separately from the canonical migration checksum. Do not rerun either variant on an installed archive. Retain the verified recovery restore and avoid operational resets.

The catalogue and assessment API continue to hold archived models. Historical results remain available through their original scope. A successor carrying a newly scoped scientific graph is a separate reviewed data decision.
