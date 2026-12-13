# Editorial vehicle catalogue handoff

The initial milestone is the Vehicles & coverage view at `/app/database?view=vehicles`, on local branch `t4/editorial-catalogue`. The [Phase 1 proposal](editorial-catalogue-proposal.md) contains the architecture and journey audit, six-reference design library, visual system, seven experience directions, and sequencing.

## What changed

- The vehicle register introduces graphite and warm-paper surfaces, a restrained editorial masthead, and a two-plate photo index. Its bundled Nexon photographs appear only when the matching petrol and electric model families exist in the dataset. The captions name the original photos, licences and representative status.
- Search accepts human-readable powertrain names alongside model, trim, identity, year and backend codes. Explicit powertrain and coverage filters work alongside sorting and the existing 40-row pagination. On narrower layouts, each row becomes a group of labelled fields.
- A keyboard-accessible record holds the selected vehicle's variant, dataset, model year, functional unit, specification availability and inventory status. Coverage and composition open in the same record. A baseline coverage result describes the checked baseline. Close and Escape return focus to the invoking control.
- The catalogue uses existing data providers and source permissions. The project scope remains 99 vehicles and 18 comparison pairs. The count shown on screen describes the selected dataset and filters. Simulation remains the entry point for selecting a pair and retains its eligibility gates.
- Shared shell settings stay under the existing theme toggle during this isolated milestone. The new surface tokens define graphite as their base and warm paper for the light theme. There are no new dependencies, API routes, database changes or scientific calculations.

## Changed files

| File | Purpose |
| --- | --- |
| [editorial-catalogue-proposal.md](editorial-catalogue-proposal.md) | Research, audit, art direction and implementation proposal |
| [editorial-catalogue-handoff.md](editorial-catalogue-handoff.md) | Implementation, validation and next phase |
| [editorial.css](../../web/src/styles/editorial.css) | Opt-in theme tokens, surface colours and typography scale |
| [VehicleCatalog.tsx](../../web/src/pages/database/VehicleCatalog.tsx) | Catalogue, search and filters, attributed photographs, record and existing coverage/composition entry points |
| [vehicle-catalog.css](../../web/src/pages/database/vehicle-catalog.css) | Masthead, controls, plates, register and responsive record layout |
| [catalog.editorial.spec.ts](../../web/e2e/catalog.editorial.spec.ts) | Browser regressions for focus, missing fields, compound filters and widths from 320px to 1440px |
| [playwright.config.ts](../../web/playwright.config.ts) | Registers the catalogue browser tests in the default suite |

## Screenshots

- Desktop [before](../../../MOBIUS-editorial-artifacts/before-desktop.jpg) and [after](../../../MOBIUS-editorial-artifacts/after-desktop.jpg), same illustrative dataset and dark theme.
- Mobile [before](../../../MOBIUS-editorial-artifacts/before-mobile.jpg), [after](../../../MOBIUS-editorial-artifacts/after-mobile.jpg) and [register close-up](../../../MOBIUS-editorial-artifacts/after-mobile-register.jpg). Also [tablet](../../../MOBIUS-editorial-artifacts/after-tablet.jpg) and [light theme](../../../MOBIUS-editorial-artifacts/after-light.jpg).
- [Open vehicle record](../../../MOBIUS-editorial-artifacts/after-record.jpg), [live synthetic composition](../../../MOBIUS-editorial-artifacts/after-live-record.jpg), and [public research session](../../../MOBIUS-editorial-artifacts/after-research-public.jpg).
- Reference captures are in the adjacent [reference folder](../../../MOBIUS-editorial-artifacts/references/). Sources and interpretation are in the proposal.

## Verification

- ESLint and TypeScript passed. Vitest passed all 161 tests across 25 files. Vite built the production bundle and its preview loaded the live synthetic catalogue with the theme tokens applied. Vite reported two chunks above 500 kB, the application entry and the lazy public-site 3D hero.
- The default Playwright suite has 54 tests, including three new catalogue cases. A complete run passed 54/54. Repeated runs exposed intermittent timeouts in existing Simulation contract journeys involving a vehicle selection or Run control detaching during a click. Catalogue coverage included the 5,000-row contract, version scope, composition navigation, empty and unavailable data, search reset and keyboard focus.
- Compared the live browser catalogue with the local FastAPI synthetic dataset returned over HTTP. Observed coverage loading, aborted the read, retried successfully, then verified a composition response and rendered mass balance. Records retained the synthetic label. A separate public session against the local research API reached the explicit no-readable-dataset state. A non-synthetic assessment was unavailable to that session.
- Checked the dark and light layouts, keyboard focus entry and return, reduced motion, and overflow at 320, 390, 768 and 1440px. The measured primary catalogue muted text and petrol/electric labels exceeded 4.5:1 on the raised surface in both themes. Full assistive-technology and cross-browser validation remain follow-up work.

## Next phase

Coordinate with Track 4 on Simulation Vehicles and the shared shell, then extend the record structure into vehicle selection and the Assessment Studio. Keep run eligibility and evidence visibility as separate concepts. After the shell and Studio are integrated, apply the editorial hierarchy to the Results and Lifecycle views, followed by Source Inspector and Historical Reports.

The profile currently has catalogue identity and evidence availability. Per-specification verification and citation need structured provenance from a readable variant endpoint. Quantitative flows and richer uncertainty displays depend on compatible disclosed results. Both require scientific API support before those interactions can be implemented.
