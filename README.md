<p align="center"><img src="docs/design/assets/mobius_logo_wordmark_dark.webp" alt="MOBIUS" width="220"></p>

# MOBIUS

**A provenance-first, India-specific automotive Life Cycle Assessment (LCA) database and assessment platform.**

Techfest 2026-27 · EV Infra and Green Mobility AI Challenge · Challenge 2 (Green Auto India)
Team **KillCode** (TM-E2A8A7A3CD8) · VIT Chennai

[![CI](https://github.com/Anasarfeen123/MOBIUS/actions/workflows/ci.yml/badge.svg)](https://github.com/Anasarfeen123/MOBIUS/actions/workflows/ci.yml)

---

MOBIUS records source locators, licence permissions, dataset versions and quality fields for sourced inputs. Calculated results link to a hashed run snapshot. Missing or restricted evidence is identified in the catalog.

Indian vehicle lifecycle studies use different grid factors, efficiency assumptions, battery inventories and system boundaries. MOBIUS exposes those choices alongside their evidence and lets analysts vary the supported inputs.

## What MOBIUS does

- Models climate impact across seven cradle-to-grave stages using the ISO 14040/14044 phase structure and a GWP100 indicator. The selected basis is `IPCC-AR6-GWP100-ERRATA-2025` (Track 1 and Track 2 sign-off, 13 Dec 2026; research use, see [methodology §3.1](docs/methodology.md)).
- Stores provenance, licence permissions, boundaries, dataset versions and immutable run snapshots in PostgreSQL.
- Supports a hybrid workflow with NumPy calculations and openLCA IPC where the pinned plan routes inputs to it. The dashboard identifies the engine, method and evidence limits for each run.
- Exposes the effect of grid assumptions, fuel boundaries and material proxies. Retirement credits are reported separately.

## Scope

- **Framework:** 6 vehicle segments × 9 powertrain categories, valid combinations only ([taxonomy](docs/taxonomy.md)).
- **Tier A (research case):** Tata Nexon petrol vs Tata Nexon.ev 45 kWh (LFP) over 150,000 km.
- **Tier B (stretch):** petrol vs battery-electric scooter, attempted only after Tier A passes its gate.
- **Tier C:** every other valid segment–powertrain pair: framework ready, data pending.

## Architecture at a glance

```
 Curated records → PostgreSQL → FastAPI resolves and hashes the run snapshot
                                     │
                                     ▼
              Pinned execution plan → NumPy + openLCA IPC where configured
                                     │
                                     ▼
              Stored results → stage totals, sensitivity, breakeven and evidence
                                     │
                                     ▼
              React dashboard → simulation, catalog, Source Inspector and reports
```

See the [hybrid queue integration](api/app/engine/hybrid_runtime.py), [method equivalence requirements](docs/hybrid-equivalence-config.md), and [Nexon dataset handoff](docs/integration/nexon-research-local.md).

## Repository layout

| Path | Contents | Track owner |
|---|---|---|
| [`db/`](db/) | PostgreSQL 15+ migrations, triggers, seeds | Track 1 · Data Core & Provenance |
| [`api/app/engine/`](api/app/engine/) | Hybrid planner, openLCA IPC client, JSON-LD exporter, NumPy solver | Track 2 · LCA Engine & Exporter |
| [`api/`](api/) | FastAPI service, snapshots, sensitivity, breakeven | Track 3 · Backend API & Sensitivity |
| [`web/`](web/) | React + TypeScript dashboard | Track 4 · Analytics & Simulation UI |
| [`tools/extraction/`](tools/extraction/), `docker-compose.yml`, `Makefile` | AI-assisted extraction, packaging | Track 5 · Source Inspector, AI & DevOps |
| [`docs/`](docs/) | Methodology, data model, validation plan, ADRs, roadmap | Everyone |
| [`data/`](data/) | Seed records, preserved sources (git-ignored), cached demo runs | Everyone (curation) |

## Quick start

Prerequisites: Docker with Compose v2, GNU Make. For local development without Docker you also need Python 3.12+ with [uv](https://docs.astral.sh/uv/) and Node 22+.

```bash
cp .env.example .env
make up          # postgres, api, web (openLCA is behind the "engine" profile)
make migrate     # apply db/migrations
make seed        # load taxonomy reference rows
open http://localhost:5173        # dashboard
open http://localhost:8000/docs   # API docs
```

Development without Docker:

```bash
make api-dev     # uvicorn with reload on :8000
make web-dev     # vite on :5173
make test        # backend + frontend tests
make validate    # run the V1–V18 acceptance suite and print its status
```

`make demo` boots the whole stack offline for the finale (see [docs/runbook-demo.md](docs/runbook-demo.md)).

See the [Nexon dataset handoff](docs/integration/nexon-research-local.md) for the authorized backup and build inputs.

To browse the research datasets locally without changing them, run the API and site against a read-only database connection: [docs/integration/supabase-local.md](docs/integration/supabase-local.md).

## Documentation

| Doc | What it covers |
|---|---|
| [Methodology](docs/methodology.md) | Goal & scope, equations (1)–(4), method choices, double-counting safeguards |
| [Data model](docs/data-model.md) | Tables and the constraints that carry the method |
| [Data quality & provenance](docs/data-quality.md) | Six independent fields, eight user-facing labels |
| [Data strategy & licensing](docs/data-strategy.md) | Source priority, conflict resolution, licence fields, versioning |
| [Vehicle taxonomy](docs/taxonomy.md) | Segments, powertrains, category profiles, tiers |
| [Validation plan](docs/validation.md) | V1–V18 acceptance checks, criteria and owners |
| [Team charter](docs/team-charter.md) | Five equal tracks, review ring, coordination rules |
| [Roadmap](docs/roadmap.md) | 16-day sprint (30 Nov – 16 Dec 2026) and exit gates |
| [API contract](docs/api-contract.md) | `/api/v1` resources, frozen on Day 1 |
| [UI/UX blueprint](docs/design/) | Design direction, flows, design system, brand assets |
| [Architecture decisions](docs/adr/) | ADRs |
| [Corrections register](docs/corrections-register.md) | Known source errors and their resolution |
| [Disclosures](docs/disclosures.md) | AI use, AI-extracted data, software, synthetic data |
| [Demo runbook](docs/runbook-demo.md) | Offline finale start, data modes, failure table |
| [Hosted Nexon status](docs/integration/hosted-nexon-integration-2026-12-13.md) | Hosted research data, blockers, method decisions |
| [GWP review, 13 Dec](docs/integration/gwp-review-2026-12-13/) | AR4 and untagged CO2 records, Track 1 decisions |

## Status

Round 1 submitted. Build window: **30 November – 16 December 2026**. Feature freeze 13 Dec, code freeze **15 Dec 12:00 IST**, Grand Finale 16–18 December 2026.

State on 13 Dec 2026:

- **Method.** CO2e basis `IPCC-AR6-GWP100-ERRATA-2025`, selected 11 Dec and signed off by Track 1 and Track 2 on 13 Dec ([#138](https://github.com/Anasarfeen123/MOBIUS/pull/138)). It is for research use: no method in `api/app/engine/characterisation.toml` is approved for production, so production runs stay refused (`GET /health` lists the blockers).
- **Results.** The team has calculated and stored internal Nexon petrol and Nexon.ev research scenarios. They are **mixed-basis research results**, not harmonised AR6 results: some source records carry other GWP bases, the inventory has unresolved cut-offs, and many inputs are proxies. The site labels them, withholds a definitive ranking and break-even, and refuses to print or export them. [Research accounting notes](docs/NEXON_RESEARCH_SCENARIO_NOTES.md)
- **Corrections.** Track 1's CR-15/16/17 were reviewed against the hosted data and declined for this release, with Track 1's agreement; they go into the next model version ([GWP review](docs/integration/gwp-review-2026-12-13/)).

Published production comparison remains gated on method approval, exact variant evidence, modelling completeness and redistribution rights. Public demonstrations use labelled illustrative data or an approved public snapshot. [Judge walkthrough](docs/tracks/track-4/JUDGE_DEMO.md) · [Demo runbook](docs/runbook-demo.md)

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. Data records need a licence record and a curator’s primary-source review before they can be marked VERIFIED.

## Licence

Code is licensed under the [Apache License 2.0](LICENSE). **Data is not covered by that licence:** each source carries its own licence record in the database, and preserved source documents are never committed. See [docs/data-strategy.md](docs/data-strategy.md#licensing-and-redistribution).

Built on [openLCA](https://www.openlca.org/), [olca-ipc](https://github.com/GreenDelta/olca-ipc.py), [olca-schema](https://github.com/GreenDelta/olca-schema), PostgreSQL, FastAPI, React and Docker.
