# Track 3 handoff, 8 December 2026

Upstream PR #48 handles core CEA and team-policy seed updates; #49 handles
Track 2 exporter, NumPy and IPC. Do not merge or duplicate those in this
private research branch. The existing ProductionAdapter remains fail-closed.
#49 returns whole-method impacts, not the stage attribution, annual use,
fixed/variable split and parameter rebinding required by Track 3.

## Recovered modeled inventories

Use the exact previously delivered MOBIUS_TRACK13_INDEPENDENT.zip.
It contains eight reconstructed mass alternatives (three petrol, five EV),
13 materials each. Source rows, original/revised arithmetic and provider
hypotheses are preserved in a new private table. It is not the original
parent ledger or an exact OEM BOM. The importer checks the archive pin,
all 104 rows, disjoint material names, mass closure and exact draft identities.
It never writes to vehicle_composition or approves a provider. Zero mass
means scenario value, not evidence of OEM absence.

Preview from repo root:
    uv run --project api python scripts/recover_nexon_estimates.py --confirm-disposable-db
Apply only to the existing disposable research database:
    uv run --project api python scripts/recover_nexon_estimates.py --confirm-disposable-db --apply

The remaining reference and OEM review queues are exported read-only:
    uv run --project api python scripts/audit_track3_handoff.py
No numeric source payload is emitted to stdout or Git.

## Track 2 integration contract

Require same published dataset ID, model content hash and engine versions;
verified actual root demand and explicit provider graph; approved AR6
characterization flow IDs and units; per-stage contributions that reconcile
to total; separate gross and avoided EOL credits; annual use and maintenance
consistent with lifetime/scenario; all varied parameters rebound to actual
engine exchanges; no silent synthetic fallback. Adnan's PR #49 must land
and supply these before ProductionAdapter can be enabled. Do not fabricate
a stage split from total LCIA or use a fixed export for tornado sensitivity.

## Next PR

Base: Anasarfeen123/MOBIUS main; head: udarshcodes/MOBIUS track3.
Title: Track 3: reproducible private research integration and Nexon evidence handoff.
Include migrations 0015–0016, private ledger import/replay, reference-only
guards, exact Nexon candidate/recovery/qualification and scoped rights
reconciliation, test-database isolation, and private engineering-estimate
import/audit. No private PDFs, CSVs, local DB dumps or numeric payloads.
Local execution previously confirmed 329 observations, 253 restricted
numeric references, 57 verified vehicle specs, 18 maintenance schedules,
40 publication blockers and three missing mandatory specifications.
New estimate import and handoff audit require local database execution;
production calculation and full seven-stage result remain unvalidated.
