# Nexon research data in hosted Supabase: status, 13 Dec 2026

## Is an import needed?

Probably not. Hosted Supabase (`jldfgzzhcathebqtpnwu`) already holds the research data. The read-only audit login can't see it.

- The hosted audit of 11 Dec found 22 dataset versions (1 published, 21 draft) and 88 runs. They include `mobius-unified-20261210-v1` with the Nexon EV. See `docs/audits/mobius-phase-0/historical-supabase.md`.
- Planner row estimates on 13 Dec: about 315 vehicle variants, 6,394 processes and 733 runs. Only `seed-v0.1` (17 processes, 0 vehicles) is visible to `mobius_audit_ro`, by design.
- The local copy (`nexon-research-scenario-20261208-v2`, restored from a research database) is older than the hosted unified dataset. Importing it would add a stale duplicate lineage.

No import was run, and nothing was written to the hosted database.

## The approved write path, if a gap is found

Use `scripts/consolidation/strict_graph_sync.py`. It's Track 3's strict-identity sync, with FK closure, source-rights checks and fingerprints. It requires:
- a reviewed manifest and an authorized review digest;
- backup and rehearsal receipts;
- the owner login (`--supabase-user postgres.<ref>`).

Without `--execute` it is a dry run. The audit login can't be used for any of this (it has no write grants), and the sync shouldn't be run without Track 3.

## Runs

| Runs | Origin | Use |
|---|---|---|
| 34 succeeded on 8 Dec (e.g. BEV `d07305b5-42a3-4925-b848-67f1e9001f25`, petrol `cdb511e3-e2af-4e2b-8ade-2d26152fd195`) | Track 3's research baseline | Cite these. They are likely in hosted Supabase too. |
| 5 succeeded on 12 Dec (e.g. BEV `29b6f141…`, petrol `445c90c1…`) | Created in a local validation database, not Track 3's | Same totals as 8 Dec (27.94 t, 28.61 t). Local only; don't migrate them as history. |

## Needed from Track 3 (Udarsh)

1. A read login with `mobius_team_researcher` for the hosted project, plus the internal research token for the API deployment, kept server-side.
2. Which hosted dataset version is current for the Nexon pair (`mobius-unified-20261210-v1`, v3 or v4), and its run IDs.
3. Whether v3/v4 resolves the two blockers (below). The v3 dump `mobius_20261208_185652.dump` isn't on this machine.

## The two blockers (v2)

| Vehicle | Field | Value now | Needed |
|---|---|---|---|
| Nexon.ev | `wheelbase_mm` | 2498 mm, manufacturer declared, but no `evidence_grade` | Track 1 reclassifies from the cited brochure page |
| Nexon petrol | `kerb_weight_kg` | 1229 kg, midpoint of the 1180–1278 kg family range | The variant's exact OEM kerb mass. Track 3 notes the ICE brochure doesn't state one. |

Migration 0021 lets source-verified exact OEM declarations through the internal gate. It doesn't cover a range midpoint, and none should be upgraded without a source.

## Characterisation method: what approval needs

`api/app/engine/characterisation.toml` has `IPCC-AR6-GWP100` as **proposed** and no approved method. Process GWP tags in `nexon-research-scenario-20261208-v2`:

| Basis | Processes |
|---|---:|
| IPCC-AR6-GWP100 / EF 3.1 (AR6) | 44 + 10 |
| IPCC-AR4-GWP100 | 51 |
| IPCC-AR5-GWP100 / EF 3.0 (AR5) | 3 + 1 |
| Study-reported or unconfirmed | 16 |
| NITI as reported | 2 |
| Research mixed | 2 |
| Not tagged | 122 |

Of the 247 processes with a CO2 or CO2e flow, 119 have no GWP tag.

Either single basis excludes most aggregate-CO2e records until they're re-sourced or re-characterised. The methodology rule is never to mix AR5 and AR6. Decisions needed:

- **Which basis.** AR6 is proposed in the repo. Susnata proposed AR5. Track 2 and Track 1 sign off together.
- **CO2-only records.** Whether records like the CEA grid factor count as kg CO2e at factor 1.
- **AR4 records.** How to treat the 51: re-source, or exclude.
- **Untagged records.** Who tags the 119 CO2/CO2e processes.

Until then, runs stay `RESEARCH-SCENARIO-MIXED-GWP100` (internal, not comparable, not publishable).
