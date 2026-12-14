<h1 align="center"><img src="web/public/brand/mark.svg" alt="" width="72" height="72"><br>MOBIUS</h1>

<p align="center"><strong>Compare the lifecycle emissions of Indian vehicles and trace the inputs behind the result.</strong></p>

<p align="center">
<a href="https://mobius-web-726v.onrender.com/">Project site</a> ·
<a href="https://mobius-web-726v.onrender.com/app/database?view=processes">Public catalogue</a> ·
<a href="#run-the-nexon-example">Run the Nexon example</a> ·
<a href="#release-status">Release status</a> ·
<a href="#documentation">Documentation</a>
</p>

<p align="center"><sub>Team KillCode (TM-E2A8A7A3CD8) · VIT Chennai · Techfest 2026–27 Grand Finale, 16–18 December 2026 · EV Infra and Green Mobility AI Challenge · Challenge 2 (Green Auto India)</sub></p>

<p align="center"><img src="docs/readme/home.webp" alt="MOBIUS homepage showing a Tata Nexon drawing, lifecycle stages, and example source records" width="100%"></p>

MOBIUS is a lifecycle assessment (LCA) platform and source catalogue for Indian vehicles. Its demonstration case compares a **Tata Nexon petrol** and a **Tata Nexon.ev 45 kWh (LFP)** over **150,000 km**. The workflow shows how vehicle materials, fuel and electricity assumptions affect the comparison, and gives reviewers a way to check the evidence.

## Try MOBIUS

| What you want to do | Where to start |
|---|---|
| **Inspect a real record** | Open the [hosted catalogue](https://mobius-web-726v.onrender.com/app/database?view=processes). In **Processes & observations**, search for **CEA**, open **View observations**, then **Inspect** on a cited observation. The process table shows the boundary. The drawer shows the citation locator, verification and available licence information. |
| **Run the Nexon comparison workflow** | Use the [local illustrative example](#run-the-nexon-example) to select the vehicles, run a scenario and explore the results. |
| **Present without Wi-Fi** | Use the [offline demo runbook](docs/runbook-demo.md) and the [judge walkthrough](docs/tracks/track-4/JUDGE_DEMO.md) with screenshots. |

The hosted catalogue may take about a minute to load after the API has been idle. The public site serves evidence records. **Production comparisons are currently blocked.** [API health and blockers](https://mobius-web-726v.onrender.com/health)

### Run the Nexon example

With **Node.js 22** and npm installed, run the following from the repository root.

```bash
cd web
npm ci
npm run dev:mock
```

Open [Simulation at localhost:5173](http://localhost:5173/app). Select **Load example**, review **Scenario** and **Missing data**, then click **Run scenario**. Use **Lifecycle** to inspect stage totals, **Sensitivity** to see which assumptions move the comparison, and **Data & sources** to inspect inputs. The browser runs this example with bundled fixtures, so it needs no API or database. Keep the **Illustrative · do not quote** label visible when presenting the example.

## See it

These screenshots show the **illustrative workflow** and its example values.

<table>
<tr>
<td width="50%"><img src="docs/readme/vehicles.webp" alt="Vehicle selection with Tata Nexon petrol and Tata Nexon.ev selected"><br><b>Simulation.</b> Choose two vehicles and review the evidence and assumptions used in the scenario.</td>
<td width="50%"><img src="docs/readme/results.webp" alt="Illustrative Nexon assessment results with lifecycle totals and a break-even view"><br><b>Results.</b> Read the comparison, then examine lifecycle stages, sensitivity and sources.</td>
</tr>
<tr>
<td><img src="docs/tracks/track-4/judge/04-inspector.webp" alt="Source Inspector alongside an illustrative comparison"><br><b>Source Inspector.</b> Open an input to see the supporting evidence and how it was interpreted.</td>
<td><img src="docs/readme/database.webp" alt="Lifecycle database showing parameter quality, ranges, and publishers"><br><b>Lifecycle database.</b> Browse dataset coverage, processes and evidence quality. Export eligible values to CSV.</td>
</tr>
<tr>
<td><img src="docs/readme/stages.webp" alt="Seven lifecycle stages with the use stage selected"><br><b>Lifecycle stages.</b> See which activities belong to each stage, from materials through end of life.</td>
<td><img src="docs/readme/fleet.webp" alt="Fleet wall with model-family photos and drawings of representative body types"><br><b>Vehicle catalogue.</b> Browse named models with credited photos and representative profiles with body-type drawings.</td>
</tr>
</table>

[Provenance walkthrough screenshot](docs/readme/provenance.webp) · [Light and dark themes](docs/readme/themes.webp) · [Judge walkthrough and screenshots](docs/tracks/track-4/JUDGE_DEMO.md)

## Method and evidence

The assessment covers materials, components and battery, assembly, distribution, use, maintenance, and end of life. It follows the ISO 14040/14044 phase structure and uses the 100-year global warming potential indicator (GWP100) to express impacts in CO₂e. The framework covers valid combinations across six vehicle segments and nine powertrain categories. The Nexon pair is the lead research case, with an electric-versus-petrol scooter comparison as a stretch case. [Methodology](docs/methodology.md) · [Vehicle taxonomy](docs/taxonomy.md)

### How a number is traced

```mermaid
flowchart LR
    A["Published observation<br/>Source, locator and licence"] --> B["Interpreted input<br/>Unit, boundary and quality"]
    B --> C["Calculation snapshot<br/>Dataset version, inputs and SHA-256"]
    C --> D["Assessment<br/>Lifecycle, sensitivity and report"]
    D -. "Inspect evidence" .-> A
```

- A curator checks an observation against the primary source before it is marked **VERIFIED**. Missing evidence stays visible. Supported scenarios can record explicit, labelled assumptions.
- Source licences govern which values can be redistributed. Restricted values are withheld from public views and exports. Published dataset versions are immutable. Corrections are recorded in later versions.
- Assessments can show one-at-a-time sensitivity, break-even when supported, and lifecycle contributions. Retirement credits appear separately from the lifecycle total. Shareable reports include run IDs, snapshot hashes, the scenario, sources and limitations. [Evidence rules](docs/data-quality.md) · [Licensing](docs/data-strategy.md#licensing-and-redistribution)

## Release status

| Mode | Available for the finale |
|---|---|
| **LIVE** | The web app reads an API and database, either hosted or on the offline demo laptop. Signed-out users can browse the published catalogue. |
| **ILLUSTRATIVE** | Bundled example data supports the complete comparison workflow and is labelled for demonstration use. |
| **CACHED** | The app can replay eligible snapshots when packaged. There are no approved public snapshots in this release. |

**Research results.** The team has stored restricted Nexon scenarios with mixed GWP bases, proxy inputs and unresolved inventory cut-offs. Their results can be replayed by authorised team members in **Reports**. New research runs depend on the API configuration and dataset readiness. The app withholds a definitive ranking and break-even for the restricted mixed-basis results and blocks their PDF and CSV export. [Research accounting notes](docs/NEXON_RESEARCH_SCENARIO_NOTES.md)

**Production readiness.** Track 1 and Track 2 selected `IPCC-AR6-GWP100-ERRATA-2025` for research use. A public production comparison still requires an approved characterisation method and valid pinned product systems in a published dataset. Exact-variant evidence, inventory completeness and source permissions also affect eligibility. [Methodology](docs/methodology.md) · [GWP review and deferred corrections](docs/integration/gwp-review-2026-12-13/) · [API health](https://mobius-web-726v.onrender.com/health)

**Verification on 14 December 2026.** The code merged in #160 passed 994 API tests with disposable PostgreSQL, 242 web unit tests, and 69 browser tests locally. Seventeen of eighteen acceptance checks passed. V6 still requires a live openLCA IPC check. GitHub Actions could not start for that PR because of the account’s billing limit. [Local verification results](https://github.com/Anasarfeen123/MOBIUS/pull/160#issuecomment-7706921515) · [CI workflow](.github/workflows/ci.yml)

## Development

### Fresh Docker stack

With Docker Compose v2 and GNU Make installed, run the following from the repository root on a fresh database.

```bash
test -f .env || cp .env.example .env
make up
make migrate
make seed
```

Open the [local web app](http://localhost:5173) or the [FastAPI docs](http://localhost:8000/docs). The seeds initialise taxonomy and production profiles. Use `make load-records` to load bundled records into a draft. For an existing database, confirm its last applied migration before using the `migrate-after` target. [Makefile](Makefile)

For manual development with a provisioned PostgreSQL instance, use Python 3.12 with [uv](https://docs.astral.sh/uv/) and Node.js 22. Run `uv sync --extra engine` in `api/` and `npm ci` in `web/`, then use `make api-dev` and `make web-dev` from the repository root in separate terminals. [API setup](api/README.md) · [Web setup](web/README.md)

For the frozen offline demo, `make demo` starts the saved images against an already provisioned database. Prepare the release bundle online before rehearsing. [Offline runbook](docs/runbook-demo.md) · [Nexon dataset handoff](docs/integration/nexon-research-local.md) · [Read-only hosted research setup](docs/integration/supabase-local.md)

### Checks

| Where | Commands |
|---|---|
| `api/` | `uv run ruff check .` · `uv run ruff format --check .` · `uv run mypy app` · `uv run pytest` |
| `web/` | `npm run lint` · `npm run typecheck` · `npm test` · `npm run build` |
| Browser | From `web/`, run `npx playwright install chromium` and `npm run e2e`. |
| Acceptance | From the repository root, run `make validate` with a dedicated test database. |

Database integration tests use a disposable PostgreSQL database through `MOBIUS_TEST_DATABASE_URL`. Follow the CI workflow for the migration order, fixtures, and least-privilege runtime role. [.github/workflows/ci.yml](.github/workflows/ci.yml)

## Architecture

```mermaid
flowchart LR
    R["Curated records<br/>data/records"] --> DB[("PostgreSQL<br/>Evidence, versions and snapshots")]
    DB --> API["FastAPI<br/>Input resolution and readiness checks"]
    API --> PLAN["Pinned execution plan"]
    PLAN --> NP["NumPy"]
    PLAN --> OL["openLCA IPC<br/>Where configured"]
    NP --> RES["Stored assessments"]
    OL --> RES
    API --> WEB["React and Vite<br/>Catalogue and Source Inspector"]
    RES --> WEB
```

| Path | Contains |
|---|---|
| [`db/`](db/) | PostgreSQL migrations, seeds, policy and provenance constraints |
| [`api/`](api/) · [`api/app/engine/`](api/app/engine/) | FastAPI resources, snapshots, NumPy solver, hybrid planner and openLCA integration |
| [`web/`](web/) | Public site, Simulation, Database, Source Inspector and Reports |
| [`data/records/`](data/records/) | Curated records, source references and licence metadata |
| [`tools/extraction/`](tools/extraction/) · [`infra/`](infra/) | Source extraction, benchmarks and engine deployment assets |

[Production run path](docs/integration/production-run-path.md) · [Hybrid runtime](api/app/engine/hybrid_runtime.py) · [Method equivalence](docs/hybrid-equivalence-config.md)

## Documentation

| Topic | Documents |
|---|---|
| Demo | [Offline runbook](docs/runbook-demo.md) · [Judge walkthrough](docs/tracks/track-4/JUDGE_DEMO.md) · [Release notes](CHANGELOG.md) |
| Science | [Methodology](docs/methodology.md) · [Vehicle taxonomy](docs/taxonomy.md) · [Validation plan](docs/validation.md) |
| Evidence | [Data model](docs/data-model.md) · [Quality and provenance](docs/data-quality.md) · [Data strategy and licensing](docs/data-strategy.md) · [Corrections register](docs/corrections-register.md) |
| Engineering | [API contract](docs/api-contract.md) · [Architecture decisions](docs/adr/) · [UI blueprint](docs/design/) · [Design system](DESIGN.md) |
| Project | [Team charter](docs/team-charter.md) · [Roadmap](docs/roadmap.md) · [Disclosures](docs/disclosures.md) |

## Team

| Track | Team member | GitHub |
|---|---|---|
| 1 · Data Core & Provenance | Susnata Mandal | [Susnata-Mandal](https://github.com/Susnata-Mandal) |
| 2 · LCA Engine & Exporter | Shaikh Adnan Ahmad | [Hydraa-16](https://github.com/Hydraa-16) |
| 3 · Backend API & Sensitivity | Udarsh Goyal | [udarshcodes](https://github.com/udarshcodes) |
| 4 · Analytics & Simulation UI | Anas Arfeen | [Anasarfeen123](https://github.com/Anasarfeen123) |
| 5 · Source Inspector, AI & DevOps | Siddharth Jain | [Sj-dev90](https://github.com/Sj-dev90) |

## AI disclosure

Team KillCode developed the project concept, methodology and calculation logic, and led source review and validation. OpenAI Codex and Claude assisted with development, testing, source research and documentation. The lifecycle engine uses explicit calculation rules.

The extraction tool can use Google Gemini to propose values, units, boundaries and page locators. A Track 1 curator checks each proposed value against the primary source before it can be marked **VERIFIED**. [Full disclosures](docs/disclosures.md) · [Extraction benchmark](tools/extraction/benchmark/results/README.md)

## Contributing

Read the [contribution guide](CONTRIBUTING.md) before opening a pull request. Data records need source and licence metadata and primary-source review. Keep preserved source documents outside Git.

## Licence and credits

The code is licensed under [Apache License 2.0](LICENSE). Data redistribution is governed by each source’s licence. [Licensing policy](docs/data-strategy.md#licensing-and-redistribution) · [Software notices](NOTICE)

Vehicle photographs are credited per model, including the Nexon and Nexon.ev images from CarWale. Lifecycle-stage photographs come from Wikimedia Commons under Creative Commons or public-domain terms. [Vehicle photo credits](web/public/vehicles/SOURCES.md) · [Lifecycle photo credits](web/public/drive/ATTRIBUTION.md)
