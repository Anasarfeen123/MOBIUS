<h1 align="center"><img src="web/public/brand/mark.svg" alt="" width="72" height="72"><br>MOBIUS</h1>

<h3 align="center">Every kilometre has a footprint. Every number has a source.</h3>

<p align="center">
A provenance-first, India-specific automotive Life Cycle Assessment (LCA) database and assessment platform.<br>
Compare Indian vehicles cradle to grave, see every assumption, and open every input at its source.
</p>

<p align="center">
<a href="https://github.com/Anasarfeen123/MOBIUS/actions/workflows/ci.yml"><img src="https://github.com/Anasarfeen123/MOBIUS/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<img src="https://img.shields.io/badge/code-Apache%202.0-284A7E" alt="Code licence: Apache 2.0">
<img src="https://img.shields.io/badge/method-ISO%2014040%2F14044%20structure-e9a61a" alt="ISO 14040/14044 phase structure">
<img src="https://img.shields.io/badge/indicator-GWP100-1d1a14" alt="GWP100">
</p>

<p align="center">
<a href="#see-it">See it</a> ·
<a href="#how-a-number-is-traced">How a number is traced</a> ·
<a href="#quick-start">Quick start</a> ·
<a href="#architecture">Architecture</a> ·
<a href="#documentation">Docs</a> ·
<a href="#status">Status</a> ·
<a href="#team">Team</a> ·
<a href="#ai-disclosure">AI disclosure</a>
</p>

<p align="center"><b>Live site: <a href="https://mobius-web-726v.onrender.com">mobius-web-726v.onrender.com</a></b><br><sub>Free hosting: the first visit after a quiet spell can take about a minute while the API wakes.</sub></p>

<p align="center"><img src="docs/readme/home.webp" alt="The MOBIUS homepage: a drawing of the Tata Nexon with numbered callouts, the seven lifecycle stages and three example inputs with their sources" width="100%"></p>

<p align="center"><sub>Techfest 2026-27 · EV Infra and Green Mobility AI Challenge · Challenge 2 (Green Auto India) · Team <b>KillCode</b> (TM-E2A8A7A3CD8) · VIT Chennai</sub></p>

---

## Why MOBIUS

Indian vehicle lifecycle studies disagree, and usually for reasons the reader cannot see: different grid factors, efficiency assumptions, battery inventories and system boundaries. A single headline number hides all of that.

MOBIUS shows the choices instead of hiding them:

- **Every input carries its evidence.** Source locator, licence permissions, dataset version and six independent quality fields, shown as eight labels that are never hidden.
- **Missing stays missing.** An input without a source is marked **SOURCE REQUIRED** and blocks an official run. It can be filled only with an explicit, labelled user assumption.
- **Every result is reproducible.** A calculated result links to a SHA-256-hashed run snapshot of exactly the inputs it used.
- **The analyst can vary what is supported:** grid assumptions, fuel boundaries, material proxies. Sensitivity and break-even show what actually moves the answer. Retirement credits are reported separately, never netted into the total.

## See it

> Screenshots from the **ILLUSTRATIVE** build: in-browser fixtures and an illustrative model, labelled *Not MOBIUS results · do not quote* on screen. They show the interface, not findings.

<table>
<tr>
<td width="50%"><img src="docs/readme/stages.webp" alt="Stages page: the lifecycle ribbon for Nexon petrol and Nexon.ev with the Use stage selected"><br><b>Seven stages, one loop.</b> Cradle to grave on the simulation's own ribbon; pick a stage to see what it counts.</td>
<td width="50%"><img src="docs/readme/provenance.webp" alt="Provenance page: one value shown as published, interpreted and calculated"><br><b>One number, traced end to end.</b> What a source published, what the team interpreted and what the engine calculated.</td>
</tr>
<tr>
<td><img src="docs/readme/vehicles.webp" alt="Simulation, vehicle step: Passenger cars, Compact SUV, Tata Nexon petrol and Nexon.ev selected"><br><b>Simulation.</b> Pick a segment, a body type and the vehicles to compare. Coverage shows what is sourced, assumed or still open.</td>
<td><img src="docs/readme/results.webp" alt="Simulation results: the answer first, then lifecycle totals, difference and break-even, all labelled illustrative"><br><b>Answer first.</b> Totals, difference and break-even, each with its snapshot hash; then lifecycle, sensitivity, data and assumptions.</td>
</tr>
<tr>
<td><img src="docs/readme/database.webp" alt="Lifecycle database: parameters by quality label, widest sourced ranges and publishers"><br><b>Lifecycle database.</b> Parameters by quality label, the widest sourced ranges and who supplies the data. Filterable, shareable, exportable to CSV.</td>
<td><img src="docs/readme/fleet.webp" alt="Fleet wall: photographs of named Indian models and line drawings of representative body types"><br><b>Every vehicle on file.</b> Named models show a credited model-family photo; representative entries show a drawing of their body type.</td>
</tr>
</table>

<p align="center"><img src="docs/readme/themes.webp" alt="The homepage in light and dark themes, side by side" width="100%"><br><sub>Light and dark, one drafting-sheet world. A drafting cursor (guides, snap brackets, context labels) can be switched off beside the theme control.</sub></p>

## How a number is traced

Each value in MOBIUS is recorded in three states, so a reader can check every step from the source document to the result.

```mermaid
flowchart LR
    A["<b>Published</b><br>what the source says<br><i>locator · licence · quality fields</i>"] --> B["<b>Interpreted</b><br>what the team took from it<br><i>unit · boundary · transformation</i>"]
    B --> C["<b>Calculated</b><br>what the engine did with it<br><i>run snapshot · SHA-256</i>"]
    C --> D["<b>Result</b><br>stage totals, sensitivity,<br>break-even, report"]
    D -. "Source Inspector opens any input" .-> A
```

- A record becomes **VERIFIED** only after its curator has read it from the primary source.
- Values whose licence does not allow redistribution are withheld everywhere: on screen, in CSV and in reports.
- Published dataset versions are immutable; results are append-only.

## What MOBIUS does

| | |
|---|---|
| **Method** | Seven cradle-to-grave stages (materials, components and battery, assembly, distribution, use, maintenance, end of life) on the ISO 14040/14044 phase structure with a GWP100 indicator. The selected CO2e basis is `IPCC-AR6-GWP100-ERRATA-2025`, for research use ([methodology §3.1](docs/methodology.md)). |
| **Evidence** | Provenance, licence permissions, boundaries, dataset versions and immutable run snapshots in PostgreSQL. A corrections register records known source errors. |
| **Engine** | A hybrid workflow: NumPy calculations, and openLCA IPC where the pinned plan routes inputs to it. The dashboard names the engine, method and evidence limits for every run. |
| **Analysis** | One-at-a-time sensitivity (tornado), break-even distance, stage hotspots, India-specific scenario switches (grid, E20 and full fuel chain). |
| **Interface** | A public story site (Stages, Provenance, Study) and a working app: Simulation, Database, Methodology, Reports, Data review. LIVE, CACHED and ILLUSTRATIVE data modes, each labelled on screen. |
| **Reports** | An assessment report with run IDs, snapshot hashes, sources, scenario and limitations. Restricted research results are excluded from PDF and CSV exports. |

## Scope

- **Framework:** 6 vehicle segments × 9 powertrain categories, valid combinations only ([taxonomy](docs/taxonomy.md)).
- **Tier A (research case):** Tata Nexon petrol vs Tata Nexon.ev 45 kWh (LFP) over 150,000 km.
- **Tier B (stretch):** petrol vs battery-electric scooter, attempted only after Tier A passes its gate.
- **Tier C:** every other valid segment–powertrain pair: framework ready, data pending.

## Quick start

**Prerequisites:** Docker with Compose v2 and GNU Make. Without Docker: Python 3.12+ with [uv](https://docs.astral.sh/uv/), and Node 22+.

```bash
cp .env.example .env
make up          # postgres, api, web (openLCA is behind the "engine" profile)
make migrate     # apply db/migrations
make seed        # load taxonomy reference rows
open http://localhost:5173        # dashboard
open http://localhost:8000/docs   # API docs
```

**Just the interface, no API or database** (illustrative fixtures, labelled on screen):

```bash
cd web && npm install && npm run dev:mock    # http://localhost:5173
```

**Development without Docker:**

```bash
make api-dev     # uvicorn with reload on :8000
make web-dev     # vite on :5173
make test        # backend + frontend tests
make validate    # run the V1–V18 acceptance suite and print its status
```

`make demo` boots the whole stack offline for the finale ([demo runbook](docs/runbook-demo.md)). The [Nexon dataset handoff](docs/integration/nexon-research-local.md) covers the authorised backup and build inputs. To browse the research datasets locally without changing them, run the API and site against a read-only connection: [docs/integration/supabase-local.md](docs/integration/supabase-local.md).

### Checks

| Where | Commands |
|---|---|
| `api/` | `uv sync --extra engine` · `uv run ruff check .` · `uv run ruff format --check .` · `uv run mypy app` · `uv run pytest` |
| `web/` | `npm run lint` · `npm run typecheck` · `npm test` · `npm run build` · `npm run e2e` |

Database tests need `MOBIUS_TEST_DATABASE_URL` pointing at a throwaway PostgreSQL with every `db/migrations/*.sql`, then `db/seeds/*.sql`, applied. The exact order, including the security bootstrap and least-privilege roles, is in [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Architecture

```mermaid
flowchart TB
    R["Curated records<br><sub>data/records · licence + quality fields</sub>"] --> DB[("PostgreSQL<br><sub>versions · provenance · snapshots</sub>")]
    DB --> API["FastAPI<br><sub>resolves inputs, hashes the run snapshot</sub>"]
    API --> PLAN["Pinned execution plan"]
    PLAN --> NP["NumPy solver"]
    PLAN --> OLCA["openLCA IPC<br><sub>where configured</sub>"]
    NP --> RES[("Stored results<br><sub>append-only</sub>")]
    OLCA --> RES
    RES --> WEB["React dashboard<br><sub>simulation · database · Source Inspector · reports</sub>"]
```

Read next: [hybrid queue integration](api/app/engine/hybrid_runtime.py) · [method equivalence requirements](docs/hybrid-equivalence-config.md) · [Nexon dataset handoff](docs/integration/nexon-research-local.md) · [production run path](docs/integration/production-run-path.md).

### Repository layout

| Path | Contents | Track |
|---|---|---|
| [`db/`](db/) | PostgreSQL 15+ migrations, triggers, seeds | 1 · Data Core & Provenance |
| [`api/app/engine/`](api/app/engine/) | Hybrid planner, openLCA IPC client, JSON-LD exporter, NumPy solver | 2 · LCA Engine & Exporter |
| [`api/`](api/) | FastAPI service, snapshots, sensitivity, break-even | 3 · Backend API & Sensitivity |
| [`web/`](web/) | React + TypeScript site and dashboard ([web/README](web/README.md), [DESIGN.md](DESIGN.md)) | 4 · Analytics & Simulation UI |
| [`tools/extraction/`](tools/extraction/), `docker-compose.yml`, `Makefile` | AI-assisted extraction, packaging | 5 · Source Inspector, AI & DevOps |
| [`docs/`](docs/) | Methodology, data model, validation plan, ADRs, roadmap | Everyone |
| [`data/`](data/) | Seed records, preserved sources (git-ignored), exports and validation evidence | Everyone (curation) |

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
| [UI/UX blueprint](docs/design/) · [DESIGN.md](DESIGN.md) | Design direction, flows, design system, brand assets |
| [Architecture decisions](docs/adr/) | ADRs |
| [Corrections register](docs/corrections-register.md) | Known source errors and their resolution |
| [Disclosures](docs/disclosures.md) | AI use, AI-extracted data, software, synthetic data |
| [Demo runbook](docs/runbook-demo.md) · [Judge walkthrough](docs/tracks/track-4/JUDGE_DEMO.md) | Offline finale start, data modes, failure table, three-minute demo |
| [Hosted Nexon status](docs/integration/hosted-nexon-integration-2026-12-13.md) | Hosted research data, blockers, method decisions |
| [GWP review, 13 Dec](docs/integration/gwp-review-2026-12-13/) | AR4 and untagged CO2 records, Track 1 decisions |

## Status

Round 1 submitted. Build window: **30 November – 16 December 2026**. Feature freeze 13 Dec, code freeze **15 Dec 12:00 IST**, Grand Finale 16–18 December 2026.

State on 14 Dec 2026:

- **Method.** CO2e basis `IPCC-AR6-GWP100-ERRATA-2025`, selected 11 Dec and signed off by Track 1 and Track 2 on 13 Dec ([#138](https://github.com/Anasarfeen123/MOBIUS/pull/138)). It is for research use: no method in `api/app/engine/characterisation.toml` is approved for production, so production runs stay refused (`GET /health` lists the blockers).
- **Results.** The team has calculated and stored internal Nexon petrol and Nexon.ev research scenarios. They are **mixed-basis research results**, not harmonised AR6 results: some source records carry other GWP bases, the inventory has unresolved cut-offs, and many inputs are proxies. The site labels them, withholds a definitive ranking and break-even, and refuses to print or export them. [Research accounting notes](docs/NEXON_RESEARCH_SCENARIO_NOTES.md)
- **Corrections.** Track 1's CR-15/16/17 were reviewed against the hosted data and declined for this release, with Track 1's agreement; they go into the next model version ([GWP review](docs/integration/gwp-review-2026-12-13/)).

Published production comparison remains gated on method approval, exact variant evidence, modelling completeness and redistribution rights. No public cached snapshot exists yet: every stored run is restricted research data. The finale demo runs from the offline laptop build ([runbook](docs/runbook-demo.md)); the live site needs the API. [Judge walkthrough](docs/tracks/track-4/JUDGE_DEMO.md) · [Demo runbook](docs/runbook-demo.md)

## Team

Five equal tracks with a review ring (Track 1 → 2 → 3 → 4 → 5 → 1); details in the [team charter](docs/team-charter.md).

| Track | Member | GitHub |
|---|---|---|
| 1 · Data Core & Provenance | Susnata Mandal | [Susnata-Mandal](https://github.com/Susnata-Mandal) |
| 2 · LCA Engine & Exporter | Shaikh Adnan Ahmad | [Hydraa-16](https://github.com/Hydraa-16) |
| 3 · Backend API & Sensitivity | Udarsh Goyal | [udarshcodes](https://github.com/udarshcodes) |
| 4 · Analytics & Simulation UI | Anas Arfeen | [Anasarfeen123](https://github.com/Anasarfeen123) |
| 5 · Source Inspector, AI & DevOps | Siddharth Jain | [Sj-dev90](https://github.com/Sj-dev90) |

## AI disclosure

We used OpenAI Codex and Claude as coding assistants, with additional help on testing, source research and documentation. Team KillCode developed the project concept, lifecycle assessment methodology and calculation logic. The team made the modelling decisions and led source review and validation. The lifecycle engine computes CO₂e using rule-based calculations.

The extraction tool can use Google Gemini to propose values, units, system boundaries and page references from preserved source documents. A Track 1 curator checks each proposed value against its primary source before the record can be marked **VERIFIED**. [Full disclosures](docs/disclosures.md) · [Extraction benchmark](tools/extraction/benchmark/results/README.md)

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. Data records need a licence record and a curator's primary-source review before they can be marked VERIFIED.

## Licence and credits

Code is licensed under the [Apache License 2.0](LICENSE). **Data is not covered by that licence:** each source carries its own licence record in the database, and preserved source documents are never committed. See [docs/data-strategy.md](docs/data-strategy.md#licensing-and-redistribution).

Vehicle catalogue photo sources include CarWale (including the two Tata Nexon models), BikeWale, manufacturers and other automotive catalogues. [CarWale · Nexon](https://www.carwale.com/tata-cars/nexon/) · [CarWale · Nexon.ev](https://www.carwale.com/tata-cars/nexon-ev/) · [BikeWale](https://www.bikewale.com/) · [Per-model photo credits](web/public/vehicles/SOURCES.md)

Lifecycle stage photographs come from Wikimedia Commons under Creative Commons or public-domain terms. [Stage photo credits and licences](web/public/drive/ATTRIBUTION.md)

Built on [openLCA](https://www.openlca.org/), [olca-ipc](https://github.com/GreenDelta/olca-ipc.py), [olca-schema](https://github.com/GreenDelta/olca-schema), PostgreSQL, FastAPI, React and Docker.
