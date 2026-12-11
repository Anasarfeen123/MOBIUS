# Track 4 frontend verification

Checked the frontend against upstream main `cbea256` on 10 December 2026. The browser runs used the built-in illustrative mode, intercepted API responses, and an isolated localhost static build. No tests connected to production Supabase.

## Checks

From `web/`, `npm run lint`, `npm run typecheck`, `npm run test`, `npm run build` and `npm run e2e` passed. Vitest ran 101 tests. Chromium Playwright ran 28 tests, including reference-only metadata, unauthorized and authorized research paths, empty catalog, pending and failed runs, unavailable engine, historical lookup, API outage, dataset switching and report printing. Playwright rendered an illustrative A4 report to PDF. All six pages were inspected as rendered images, and text extraction confirmed the illustrative label and separate retirement credits.

The live research suite is configurable and remains a deployment gate. To run it, use a loopback API backed by an isolated authorized environment and set `MOBIUS_RESEARCH_BROWSER=1`, `MOBIUS_TEST_API_ORIGIN`, `MOBIUS_TEST_DATASET` and `MOBIUS_TEST_INTERNAL_TOKEN` in the test environment. Optional `MOBIUS_TEST_REFERENCE_DATASET`, `MOBIUS_TEST_PETROL_LABEL` and `MOBIUS_TEST_EV_LABEL` override the reference dataset and variant labels. Keep the token out of command history and shared logs. The configuration rejects remote API origins.

## Security

| Surface | Verification |
| --- | --- |
| API and rendered UI | Mocked unauthorized responses displayed a generic access error. An incorrectly routed 200 response with internal disclosure was excluded. Failed-run diagnostics and an injected restricted sentinel stayed out of the rendered UI. |
| CSV and report | Browser download checks confirmed that explicitly withheld values and locators were absent and spreadsheet formula strings were neutralized. Research result CSV and print actions were unavailable. Print media showed only the permitted report and an empty page for the restricted view. |
| Storage and logout | The browser test checked localStorage and sessionStorage for the synthetic token, research version, sentinel and run IDs. Real assessment state lives in memory. Logout dropped the active catalog, runs and inspector state, then omitted the research cookie on frontend requests even when server logout failed. The browser shows a warning when the server has not confirmed revocation. |
| API caching and switching | Live requests use `cache: "no-store"`. Demo requests omit credentials and work in a separate data scope. Switching drops the preceding run from the active session view. The matching public cached pair replayed in an API outage. |
| Static assets | The production build had no public cache directory and no credential-pattern or restricted test-sentinel matches across 72 files. A separate build with fake server-side research and Supabase service-role credentials omitted both values. The cache preflight allowed only referenced files and rejected an internal result. |

The API and deployment remain responsible for authorizing every restricted response, setting private no-store headers, and revoking server sessions. The browser cannot hide bytes already returned by a misconfigured server from network inspection or prevent manual capture of material an authorized user can see.

## Offline validation

- An auto-mode Chromium run blocked external hosts and disconnected both health routes. A public mock cache loaded with **CACHED** status. Historical charts, the lifecycle table, navigation and the permitted report were available.
- A localhost production build explicitly compiled in illustrative mode loaded from a cold browser context with all off-origin requests blocked. The local 3D vehicle reached ready state, the canvas was removed when leaving the homepage, and the simulation and report completed at 1440 and 390 pixels. One optional car-image provider request was blocked; the bundled fallback handled it.
- Real and Demo switching was tested with separate intercepted endpoints. An API outage never selected synthetic data in auto mode. A localhost server or packaged deployment has to supply the app shell and assets for a cold offline start.
- Track 5's real-data cache artifact and airplane-mode dress rehearsal remain pending. The default package contains no actual historical runs.

## Responsive and accessibility review

- Chromium browser tests exercised 375, 390, 768, 1024, 1440 and 1920 pixel viewports across the homepage and application. The 390-pixel results and report showed zero page overflow. Dense catalog and report tables can scroll within their own containers.
- Light and dark switches, the skip link, keyboard dismissal of the source drawer, and accessible chart-table alternatives were checked. Phone layouts expose the theme, mode, dataset controls and research lock. Animation exit content is excluded from the keyboard and accessibility tree.
- Core regular and muted text on the solid panel measured **18.55:1** and **5.85:1** in light mode, **15.28:1** and **5.54:1** in dark mode. These are sampled token pairs. Direct assistive-technology and cross-browser release testing remain open.
- The fixture journey and the localhost production smoke test recorded no uncaught page exceptions. The production build still reports two large chunk warnings.

## Performance benchmark

Single cold localhost Chromium samples with reduced motion, Node 22, AMD Ryzen 7 7445HS. Network blocking permitted only loopback. The catalog measurement used a 5,000-row browser mock with two Playwright workers, so it measures browser handling of that payload and excludes database/network latency.

| Measurement | Observed |
| --- | --- |
| Home heading visible, desktop / phone | 291 ms / 240 ms |
| Hero model ready, desktop / phone | 525 ms / 424 ms |
| First contentful paint, desktop / phone | 56 ms / 32 ms |
| Home resources transferred by model readiness | 3.98 MB from loopback, including the model and local assets |
| Catalog first page, 5,000 vehicles | 634 ms, 40 data rows mounted |
| Catalog search narrowed to one row | 128 ms |
| Initial application JavaScript / lazy Three.js chunk | 158 kB / 165 kB gzip |
| Vehicle model file | Approximately 2.0 MB |

## Finale follow-up on 11 December

- The catalog API tests used disposable PostgreSQL and checked stable vehicle identity across two versions with different variant IDs. The observation fixture also checked a public primary citation paired with a restricted supporting source. The restrictive terms govern the displayed value.
- Browser contract fixtures exercise catalog pagination, version isolation, source detail and history, withheld values, unresolved mass, E20 full-chain requests, both AR6 edition labels and the 80% secondary cast-aluminium setting. The opt-in research deployment remains a separate check.
- The merged [Render PR #79](https://github.com/Anasarfeen123/MOBIUS/pull/79) uses a repository-root Docker allowlist and a separate Nginx stage. A local rebuild from the merge commit excluded stand-in environment files, database dumps, PDFs and cache data from the final image. Local HTTP checks passed for the health route, direct navigation to the database, a security response header, and missing asset, cache and dotfile requests.
