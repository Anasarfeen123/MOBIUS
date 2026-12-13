# Nexon pair: assessment readiness, 13 Dec 2026

These are the API's own checks on `main` (`evaluate_pinned_variants`, numpy engine, research characterisation enabled). They were run against a local copy of `nexon-research-scenario-20261208-v2` (restored from a research database, not changed). No data was edited.

## Vehicles with product systems

| Dataset | Vehicles | Pinned product systems |
|---|---|---|
| `nexon-research-scenario-20261208` | Nexon.ev, Nexon petrol | 2 (numpy-2.5.5, `RESEARCH-SCENARIO-MIXED-GWP100`) |
| `nexon-research-scenario-20261208-v2` | Nexon.ev, Nexon petrol | 2 (same) |
| `2026-04-india-v0.1` | 100 | 0 |
| `india-2020-literature-vehicle-reference-v1` | 9 | 0 |

Hosted Supabase, as the read-only audit login sees it: only `seed-v0.1` is published, with 0 vehicles.

## What passes

Pin hashes match. Provenance has no placeholder, unverified or unsourced flows. Source permissions allow storage and transformation. The research method is enabled.

## What blocks a new run (both datasets)

| Vehicle | Blocker | Owner |
|---|---|---|
| Nexon.ev | `wheelbase_mm` (2498 mm) has no exact-OEM evidence grade. It was recorded before the evidence fields existed. | Track 1 (reclassify with its source) |
| Nexon petrol | `kerb_weight_kg` (1229 kg) is a model-family midpoint (1180–1278 kg), not the variant's OEM kerb mass. | Track 1 (exact variant value) |

Track 3's v3 dump (`mobius_20261208_185652.dump`, see `nexon-research-local.md`) may already resolve these. It isn't on this machine.

Public or production runs also need an approved characterisation method, a published dataset and redistribution rights.

## Stored results (research only)

The v2 dataset holds 15 succeeded runs, from 8 and 12 Dec 2026, all `internal_educational`. The latest pair, E0 and 150,000 km:

| Run | Vehicle | Total | Before first km | Per km |
|---|---|---|---|---|
| `445c90c1` | Nexon petrol | 28.61 t CO2e | 5.12 t | 156.6 g |
| `29b6f141` | Nexon.ev | 27.94 t CO2e | 10.08 t | 119.0 g |

Status: `RESEARCH_ONLY`, partial inventory (3 cut-offs), comparison not suitable. Limitations:
- mixed GWP bases;
- the petrol use phase is tailpipe only, while EV electricity is generation plus grid losses;
- the kerb mass and fuel-efficiency proxies;
- the estimated battery pack mass;
- 13 foreign or generic providers.

Not for publication or ranking.

To view them: in an internal research session, go to Reports → Historical run IDs → Load snapshot → View snapshot charts.
