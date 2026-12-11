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

- Models climate impact across seven cradle-to-grave stages using the ISO 14040/14044 phase structure and a GWP100 indicator.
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

## Status

Round 1 submitted. Build window: **30 November – 16 December 2026**. Grand Finale: 16–18 December 2026.
The team has calculated and preserved internal Nexon petrol and Nexon.ev research scenarios. The E0 operational benchmark is reproducible from its pinned inputs. E0 and E20 full-chain cases and cast-aluminium recycled-share changes are research sensitivities where supported by the selected draft. Mixed GWP bases, incomplete inventory and unresolved composition cut-offs limit interpretation. [Research accounting notes](docs/NEXON_RESEARCH_SCENARIO_NOTES.md)

Published production comparison remains gated on method approval, exact variant evidence, modelling completeness and redistribution rights. Public demonstrations use labelled illustrative data or an approved public snapshot. [Judge walkthrough](docs/tracks/track-4/JUDGE_DEMO.md)

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. Data records need a licence record and a curator’s primary-source review before they can be marked VERIFIED.

## Licence

Code is licensed under the [Apache License 2.0](LICENSE). **Data is not covered by that licence:** each source carries its own licence record in the database, and preserved source documents are never committed. See [docs/data-strategy.md](docs/data-strategy.md#licensing-and-redistribution).

Built on [openLCA](https://www.openlca.org/), [olca-ipc](https://github.com/GreenDelta/olca-ipc.py), [olca-schema](https://github.com/GreenDelta/olca-schema), PostgreSQL, FastAPI, React and Docker.
