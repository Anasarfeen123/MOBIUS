# Track 1/3 reproducible private research replay

The committed runner is code only. The eight reviewed ZIPs remain outside Git;
the SHA-256 registry pins the exact delivered versions, not a publisher licence
or proof of scientific validity. Original documents and private results must
not be added to the repository.

Prerequisites: existing disposable PostgreSQL, migrations through 0016,
taxonomy, a pre-existing non-synthetic scientific draft and the current
vehicle metadata draft. For a fresh disposable database, migrate and seed it,
then load the pinned recovery manifest using scripts/promote_track1_draft.py
with the intended scientific label and load the metadata-only vehicles using
app.vehicle_partial_ingest. Do not reload an enriched draft or reset the DB.

From repository root, with MOBIUS_DATABASE_URL explicitly set to the intended
disposable instance:

    uv run --project api python scripts/replay_research.py \
      --archive-dir /absolute/private/packages \
      --output-dir /absolute/private/results \
      --phase all

This checks archive identity only. For actual writes, repeat with
--apply --confirm-disposable-db --noncommercial-only --accept-source-checks
after curator acceptance of the source checks and NC-only deployment. The
runner calls the original guarded import and qualification scripts; it
does not execute prepare_repo.py or change migration/engine/publication guards.
Use --phase integration for the 329/253 integration chain, --phase qualification
for the 225-blocker and final-38 repair scripts, or --phase final for the latest
remaining-blocker repairs only. Specify --source-root for existing original
documents outside the repository. It does not automatically approve ICCT
ShareAlike or any restricted record. Each script commits its own transaction:
if a step fails, stop and inspect its report; earlier successful transactions
are preserved. Rerun the applicable phase, not a destructive clean rebuild.

The integration phase expects the original source register and exact historical
329-observation identity set; a different input collection must be reviewed,
not substituted. Additional qualification, complete vehicle inventories, and
validated production product systems remain independent requirements.

Use make db-audit to inspect actual counts. Never treat successful replay or
zero blockers for a factor-only version as a complete vehicle LCA.


## Additional exact ICCT reference transcription

The July 2021 ICCT original from the final-38 archive has now been inspected
at PDF page 76 (printed page 71), Table A.9. Four existing reference-only
parameters can be source-checked by parsing the India gasoline row locally
using pdftotext and the pinned original hash. No numerical payload is
committed. This is an opt-in reference qualification, not a public licence
repair or a current-year fuel default.

After the 253 integration is complete, use the final phase with
--check-icct-references --accept-source-checks (plus the normal write flags).
The original 253 importer intentionally expects its original unverified
state for these four; do not replay that original integration over this
later qualification. Use the qualification/final phase instead. This will
make the four reference flags verified if all original identity, value,
unit, source and version checks pass. The immutable private original evidence
stays untouched. It does not make any reference production-eligible.

The integration runner supplies the three archived prior source registers.
If the actual original import used additional registers or a different
register ordering, supply the exact previously used source registers as
--source-register arguments; preserve existing source identities. Never force
a different URL or rekey an existing observation merely to get a matching count.
