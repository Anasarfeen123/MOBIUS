# Changelog

All notable changes are recorded here. Dataset versions keep their own change logs in `dataset_version.change_log`.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

Grand Finale release (16–18 Dec 2026). The release tag is cut on `main` at code freeze, 15 Dec 12:00 IST ([runbook](docs/runbook-demo.md)).

### Added
- **Data (Track 1):** curated, single-curator-checked records for energy and grid (CEA, IPCC, T&D), end of life (ELV Rules 2025, BWM Rules 2022), batteries (LFP, NMC532), assembly, distribution, fluids and maintenance, with source and licence registries and a YAML → PostgreSQL loader (#14–#17, #21, #27, #44, #48, #54, #55, #67, #76).
- **Engine (Track 2):** openLCA export and IPC import, NumPy fallback solver, seven-stage hybrid calculation for the Nexon pair, and guards against mixed-GWP exports (#33, #49, #69, #78, #83, #89, #93, #108).
- **API and science (Track 3):** versioned catalogue, research evidence replay, sensitivity, break-even, recycling and end-of-life validation (V17), canonical datasets, ITF non-car models, and guarded database synchronisation; migrations 0015–0033 (#20, #23, #35, #42, #59, #65, #71, #74, #77, #81, #84, #85, #87, #90–#92, #95, #101, #103, #135).
- **Production run path:** fail-closed NumPy runs with pinned product systems and approved-method checks (#51, #53).
- **Website (Track 4):** guided simulation, answer-first results, Source Inspector, Reports, Database explorer (inventory, lineage, all versions, vehicle catalogue with a photo for every named model), drafting-sheet site with a 3D hero, light and dark themes (#18, #26–#32, #34, #36, #40, #46, #47, #56, #57, #68, #82, #88, #99, #102, #104, #106, #112, #114–#130, #134, #136, #141–#148).
- **Source Inspector, extraction and DevOps (Track 5):** extraction benchmark and Gemini extractor with quote checks, clean-boot and strict offline demo start, Render deployment, labelled correction demo, demo runbook (#22, #43, #50, #52, #61, #63, #79, #86, #94, #98, #107, #113, #133).
- **Method:** `IPCC-AR6-GWP100-ERRATA-2025` recorded as the selected CO2e basis for research use (#58, #138, #140).

### Fixed
- Hosted pins verify again: product-system amounts are read at full precision (#153).
- The site waits for a sleeping API instead of falling back to an empty cache (#151).
- Repository tidy: two scripts that used `hashlib` without importing it, formatting, stray files (#154).

### Known limitations
- Production runs stay refused: no characterisation method is approved for production and no vehicle in a published dataset has a valid pinned product system (`GET /health`). Nexon results are mixed-basis research results.
- No public cached snapshot exists, so CACHED mode has no runs; every stored run is restricted research data.

### Added (scaffold, 30 Nov)
- Repository scaffold: docs, ADRs 0001–0003, team charter and 16-day roadmap.
- PostgreSQL baseline schema (`db/migrations/0001_init.sql`) with immutability triggers, append-only results, UUIDv5 IDs and validation views; taxonomy seed.
- FastAPI service with `/health` and taxonomy endpoints, snapshot hashing, reference use-phase and breakeven equations, NumPy fallback solver.
- React + TypeScript dashboard shell with LIVE | CACHED banner and segment × powertrain picker.
- V1–V18 acceptance suite skeleton (V5 implemented).
- Docker Compose stack, Makefile, CI workflow, issue and PR templates.
- UI/UX blueprint and brand assets (`docs/design/`).
- Dashboard: design system; Assess, Results, Compare, Database, Methodology; charts with table views; LIVE / CACHED / ILLUSTRATIVE data modes; example loader; component gallery; API contract examples (`docs/api-examples/`); Vitest and Playwright suites.
