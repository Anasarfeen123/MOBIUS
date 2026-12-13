# Vehicle completeness audit intake: Track 2

**Source:** user-provided text conversion of the internal 12 December 2026
Supabase data-completeness audit. This note records the Track 2 assignment and
reconciles it with a separate read-only check of the hosted Supabase database
`postgres`, schema `mobius`. The audit is a dated snapshot, not a substitute for
the current database or source documents. No database records were changed.

Follow-up source screening and the Track 2 / Track 3 dependency split are in
[Track 2 remaining-work research](TRACK2_REMAINING_WORK_RESEARCH_2026-12-12.md).

## Track 2 evidence targets

The audit assigns four representative vehicle evidence packs, nine exact
specification fields, five lifecycle themes, seven OEM text-fact mappings, and
review of 18 model handoffs to Track 2. The exact-specification target is:

| Candidate | Exact fields requested | Current read-only evidence state |
|---|---|---|
| Hatchback BEV (Tiago.ev LR candidate) | Kerb mass, battery capacity, full pack mass | Capacity is recorded; source rows give a kerb-weight interval rather than a single exact trim value; full pack mass is absent. |
| SUV BEV (Sierra.ev 63 RWD candidate) | Kerb mass, battery capacity, full pack mass | Capacity is recorded; source rows give a kerb-weight interval; full pack mass is absent. |
| SUV strong hybrid (Urban Cruiser Hyryder V candidate) | Kerb mass, certified fuel economy | Certified fuel economy is recorded; kerb weight is recorded as a range, not a single exact grade value. |
| Light electric cargo vehicle (Ace EV candidate) | Full battery pack mass | The exact kerb-weight and battery-capacity fields are already recorded; full pack mass is absent. |

The audit does not specify the counterpart variant for each comparison pair.
The candidate labels above are taken from the staged vehicle-source records and
must not be treated as final matched-pair approvals. OEM source reuse flags and
the absence of pack-mass data remain constraints. Pack mass must not be
estimated from capacity and then called an exact OEM field.

## Seven OEM text-fact mappings

The audit identifies these source-to-variant assignments:

| Audit fact | Intended variant | Fact |
|---|---|---|
| 006 | Tata Ace EV | Battery chemistry |
| 010 | Tata Ace EV | Tyre |
| 021 | Tata Ace Gold diesel | Tyre |
| 054 and 064 | Mahindra Treo SFT and HRT | Battery chemistry |
| 080 | Mahindra Treo Plus | Battery chemistry |
| 083 | Mahindra Treo Plus | Tyre |

The current hosted database read contains no corresponding Ace/Treo text-fact
rows. It contains an Ace EV identity and a Treo HRT identity, but no Ace Gold
diesel, Treo SFT, or Treo Plus identity in the inspected variants. Therefore
the source assignments are identified, but the seven fact records cannot be
matched and completed against the present database snapshot. No database
insert or update was attempted; Track 3 remains the database owner.

## Model handoffs and lifecycle scope

The audit reports 81 of 99 nonsynthetic category/powertrain combinations with
both a composition and product system, leaving 18 pair-level structural gaps.
It assigns Track 2 model artefacts for all 18 and Track 5 independent review.
It does not enumerate the 18 handoff IDs or supply their source bundles, so the
current work can verify the assignment and gap total but cannot certify all 18
models. The five Track 2 lifecycle themes remain maintenance fluids and tyres,
refrigerant, India-specific end of life, disjoint Nexon mass/BOM, and lifecycle
cutoffs including recovered outputs, hazardous residues, and residual mass.

## Reconciliation with the hosted database

The audit snapshot reports 280 vehicle variants. The read-only hosted database
check now returns 294. Although the audit and live read both report 15 text
facts, the current text-fact rows are attached to Nexon variants rather than
the Ace/Treo variants named by the audit. Candidate Tiago.ev, Sierra.ev,
Hyryder and Ace EV records are present, but they do not collectively close the
nine exact fields: the recorded kerb values for Tiago.ev, Sierra.ev and
Hyryder are ranges, while the three required pack-mass observations are absent.
The audit therefore resolves what the nine fields are, while the hosted data
must be treated as the current state for completion.

The audit's global figures (including 81/99 composition-plus-system coverage,
405 unverified observations, and the 18 model gaps) remain audit-snapshot
figures until independently reconciled against the live database. Counts are
not combined across versions. Rights-held metadata, modelled compositions,
mass-balance closure, and a successful NumPy run do not establish an OEM bill
of materials or publication readiness.

## Next Track 2 actions

1. Prepare source packs for the four candidate variants and explicitly record
   which OEM fields are exact, bounded, estimated, or unavailable.
2. Keep the four pack-mass fields open unless the OEM or an admissible
   source provides pack mass directly.
3. Deliver the seven text-fact-to-variant mapping table to Track 3 for
   controlled reconciliation; do not populate the hosted database from this
   report.
4. Obtain the 18 handoff identifiers and source/model bundles, then complete
   Track 2 checks and send the bundles to Track 5 for independent review.
5. Keep publication and ranking gates closed while source rights, cutoffs,
   provider closure, and scientific review remain incomplete.
