# Recover private Nexon data into the combined scientific candidate

The local recovery audit found 57 numerical facts (27 ICE and 30 EV), of
which 12 already exist as candidate specifications, and 18 private
maintenance schedules. These are local curator evidence, not public
redistribution approvals.

From the repository root, against the existing disposable PostgreSQL
instance (not the test database):

    uv run --project api python scripts/recover_nexon_private.py \
      --confirm-disposable-db

The preview is read-only. If the source counts, exact variant identities,
registered source decisions, source pins and overlapping quantities match,
execute the same command with --apply --internal-only. It writes missing
facts as *unverified draft* specifications and copies the original schedules
into the private schema for the candidate, without modifying the original
private rows. Repeat execution is idempotent. No raw numeric payload is
committed to Git.

All four source licences remain unchanged. Original PDF bytes were not
re-inspected by the importer. A registered hash is not a substitute for
source review. The ordinary public partial vehicle importer remains strict;
this is explicitly limited to the exact two existing unpublished candidate
variants and existing curator-approved internal storage. Existing
publication and API guards still apply.

The manufacturer's petrol kerb mass range is not a precise trim weight.
The EV kerb mass fact can be stored in the specification table but must not
populate the variant's authoritative kerb mass until original PDF scope
has been independently reviewed. Certified petrol fuel economy and actual
45 kWh battery pack mass remain unresolved. Scheduled maintenance is not
the same as replacement mass or emissions; rotation is not tyre replacement.
This script cannot make either vehicle calculation-ready.
