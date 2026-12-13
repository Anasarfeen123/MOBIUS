# mobius-web

React + TypeScript simulation dashboard. Light by default (a light/dark switch sits at the foot of the sidebar; collapsed, every sidebar control becomes a 48 px icon with a tooltip); neutral surfaces with one hue per meaning: amber fuel and petrol, teal electricity and EV, violet battery, blue lifetime, green sourced. Owners: **Track 4** (design system, app shell, Assess flow, Results, Compare, charts, LIVE | CACHED) and **Track 5** (Source Inspector contents, Curator Review).

**How to change things: [GUIDE.md](GUIDE.md).** Visual system: [DESIGN.md](../DESIGN.md). Design intent: [`docs/design/`](../docs/design/) (start with [13_Decisions.md](../docs/design/13_Decisions.md)).

```bash
npm install
npm run dev         # auto mode: LIVE if /health is ok, else CACHED
npm run dev:mock    # ILLUSTRATIVE mode: in-browser fixtures, no API needed (/app/dev = component gallery)
npm test            # unit + component tests (Vitest)
npm run e2e         # end-to-end flow (Playwright, ILLUSTRATIVE mode)
npm run lint && npm run typecheck
```

`npm run e2e` needs a browser: `npx playwright install chromium`, or point at a system Chromium with `CHROMIUM_PATH=/usr/bin/chromium-browser`. Set `SHOTS_DIR=/some/dir` to save full-page screenshots of each step.

## Data modes

| Mode | When | Banner |
|---|---|---|
| LIVE | `/health` reports `ok` | `LIVE` |
| CACHED | API unreachable or degraded; replays `data/cache/` (served at `/cache/`) | `CACHED` |
| ILLUSTRATIVE | `VITE_DATA_MODE=mock`, or `?data=illustrative` in dev builds | `ILLUSTRATIVE` + chart watermark |

All three implement one interface, `DataSource` in `src/data/source.ts`. ILLUSTRATIVE uses `src/data/model.ts`. Its use stage follows methodology equations (2)–(3) with the documented Round 1 inputs; every other stage uses unsourced placeholders. **Never quote its numbers, and never ship it in the finale build.**

### Real and demo datasets

The API serves synthetic or real data, never both. To show a labelled demo dataset beside the real one, run a second API whose engine is synthetic only and point the dev server at it with `VITE_DEMO_API_PROXY` (for example `http://api-demo:8000`; the browser reaches it at `/demo-api`, or set `VITE_DEMO_API_BASE`). The sidebar then shows **Dataset: Real | Demo**, the top bar reads `DEMO` while the demo is shown, and each dataset keeps its own comparison. Without a demo API the switch doesn't appear.

## Car images

Vehicle pictures come from three sources, tried in order (`src/lib/carImages.ts`, `src/components/CarImage.tsx`):

1. **carimage.dev**, first: studio cut-outs with no watermark. Put `CARIMAGE_DEV_KEY` in `web/.env.local`; the dev server forwards `/carimage-dev` to the API with the key attached, so it never reaches the browser. In production, add the same forwarding to the web server and set `VITE_CARIMAGE_DEV_PROXY` to its path. The first request for a new vehicle answers 409 while carimage.dev prepares it (about 12 minutes); the card falls through to the next source until then.
2. **CarImages API** (carimagesapi.com), second. Set `VITE_CARIMAGES_API_KEY`. The key is sent in the image URL, so use a domain-locked key; the free tier stamps a watermark across the car. It has no separate Nexon EV, so the EV skips it.
3. Bundled model-family photos work offline without keys. Sources include CarWale, BikeWale, manufacturers and other automotive catalogues. [Per-model photo credits](public/vehicles/SOURCES.md)

Catalogue years per provider live in `CATALOG` in `src/lib/carImages.ts` (carimage.dev requires a year: Nexon 2025–2026, Nexon EV 2026). The credit line under the cards names whichever source actually rendered.

- **Make names.** Datasets name the company ("Tata Motors"); the catalogue and providers use the brand ("Tata"). `providerMake` strips company suffixes before matching.
- **One body, several powertrains.** A catalogued model's combustion variants share its petrol photo (the Nexon diesel uses the Nexon petrol photo); the EV keeps its own.
- **Model-family photos.** Every named model, the Nexon pair included, uses a checked front three-quarter picture of its model family (108 pictures; `src/data/modelPhotos.generated.ts`, built by `scripts/vehicle-photos/build.py` from `manifest.json`, sources in `public/vehicles/SOURCES.md`). Studio shots are cut out and stood on one ground line so the set reads as one; the few with a real scene are cropped to 16:9. The caption says it is the model family, not the exact trim or year.
- **No photo.** Representative and sector-average entries, and named models with no checked photo, show a line drawing of their body type (`src/components/VehicleSketch.tsx`), never a picture of a different car.
- **Research sessions** use the bundled photos only: with research access unlocked, or in CACHED mode, no image request leaves the machine.

The public story pages use the bundled Nexon and Nexon.ev photos from CarWale. The lifecycle stage photographs have their own [Wikimedia Commons credits and licences](public/drive/ATTRIBUTION.md).

## Structure

| Path | Purpose |
|---|---|
| `src/api/types.ts` | `/api/v1` contract types (incl. the Track 4 proposal in docs/api-contract.md) |
| `src/data/` | `source.ts` (LIVE, CACHED), `mockSource.ts` + `model.ts` + `fixtures.ts` (ILLUSTRATIVE), `examples.ts` |
| `src/context/` | Data mode, catalogue, assessment state (persisted), Source Inspector trigger, stage lens |
| `src/lib/` | Formatting, names and powertrain hues, quality-label derivation, canonical JSON + SHA-256, equation twins, glossary, CSV export |
| `src/components/` | `ui.tsx` (glass components), `Icon.tsx`, `Tip.tsx` (glossary tooltips), `CarImage.tsx`, `AppShell.tsx` (sidebar + top bar), `SourceInspector.tsx` (T5) |
| `src/components/charts/` | `LifecycleRibbon` (signature), `StageBars`, `Tornado`, `Breakeven`; all draw at measured width with a table twin |
| `src/pages/cockpit/` | The simulation: `Cockpit` (steps and top bar), `useSimulation`, `VehicleStep`, `tabs` (scenario, missing data, parameters), `ResultsCanvas` + `ResultsOverview` (answer first, then tabs) |
| `src/pages/` | `Home`, `Database` (faceted, shareable URL, CSV; `database/SeedRecords`), `Methodology` (typeset equations, symbols linked to the Database), `Reports`, `CuratorReview`, `NotFound`, `DevGallery` |
| `src/styles/` | `tokens.css`, `glass.css` (material + components), `shell.css`, `cockpit.css`, `charts.css`, `pages.css`, `app.css` (workspace layer, loaded last) |
| `e2e/` | Playwright flows |

## Rules the UI enforces

- Nothing computed is shown without its dataset version, run ID, snapshot hash and quality shares.
- A run is blocked while any input is SOURCE REQUIRED. Exploratory runs may fill a gap with an explicit, labelled user assumption.
- EoL credits are drawn below zero and never netted into the total.
- A difference or percentage appears only when both runs share a functional unit, lifetime, boundary and dataset version.
- Colour is never the only carrier of meaning: every badge carries its word, every chart has a legend and a table twin.
- Every exported table (Database, run inputs, run parameters) carries its sources, quality fields and dataset version.
- `prefers-reduced-motion` stops the hero drift and panel motion.
- The drafting cursor (`src/components/DraftingCursor.tsx`) is decorative and aria-hidden, keeps the system cursor, steps aside over text fields and keyboard focus, and can be switched off beside the theme control.
