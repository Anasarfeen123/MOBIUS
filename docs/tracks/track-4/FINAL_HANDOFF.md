# MOBIUS Track 4 final handoff

## What is ready

- **Reports** opens the current assessment, a public historical run by ID, or a snapshot from an approved offline package. Use **Print or save PDF** for the A4 report. It includes vehicle and scenario evidence, the seven lifecycle stages, separate retirement credits, comparison and sensitivity, quality, citations, limits, dataset version, engine, run IDs and hashes. The report reads the pinned public snapshot when the API supplies it. Missing specifications, citations and analyses remain explicitly unavailable.
- **Simulation** displays the stored NumPy and openLCA contributions, combined total, stage coverage, methods, versions, hashes and suitability. Restricted comparisons omit definitive ranking and crossover claims. The signed stage view keeps negative exchanges visible alongside separately reported retirement credits.
- **Database** separates the selected live catalog from bundled seed records. It provides a version selector, a searchable and paginated vehicle catalog, baseline coverage lookup, parameter quality filters, and source and licence information. **Data review** is a read-only view of disclosed verification status.
- **Security** uses no-store API requests, session-only authorized state, a local logout lock, scoped data when switching Real and Demo, and a fail-closed report print layout. CSV is disabled in authorized research sessions. Public cache packages require an explicit redistribution manifest and validated reference files.
- **Historical replay** opens lifecycle, break-even, sensitivity and source views from a permitted historical report. Replay and reporting read stored values, comparisons and ranges.

## Verification and demonstrations

- [Frontend verification](docs/tracks/track-4/VERIFICATION.md) records security, accessibility, offline and performance checks.
- [Judge walkthrough](docs/tracks/track-4/JUDGE_DEMO.md) is reproducible with labelled illustrative data.
- [API handoff](docs/tracks/track-4/API_REQUIREMENTS.md) identifies which fields work today and which require ownership follow-up.

## Live release gates

- **Udarsh** provides a loopback endpoint backed by an isolated authorized test deployment and its final dataset label. The live browser suite requires explicit opt-in and refuses a non-loopback origin. Production Supabase stays outside the automated test path.
- **Adnan** confirms the hybrid method, component contribution and stage coverage contract against the release candidate. The frontend consumes the fields emitted by the merged hybrid implementation.
- **SJ** confirms source metadata access and licences, then publishes the approved offline manifest and performs a packaged rehearsal with Wi-Fi disabled. No real snapshot bundle was available in upstream main.
- Public historical results from retired versions, a live process and observation index, source document history, and a live curator queue depend on the API contract items below. The current application provides explicit states for unavailable fields and endpoints.

All implementation changes are in the frontend and its documentation. The branch starts from upstream main at `cbea256`.
