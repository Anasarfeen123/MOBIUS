# Frontend accessibility audit

Baseline `9205fa080549858f1925e46aae4819492eb0775f` from PR #106. The review used Chromium and axe-core 4.11.1 with WCAG 2.0 and 2.1 A/AA rules and selected best-practice checks. The scan covered the four public story pages and the workspace simulation, database, methodology, reports, saved snapshot entry, and data review at 320 and 1440 CSS pixels in light and dark themes. Keyboard checks included skip links, methodology navigation, the Nexon results ribbon and the Source Inspector. The browser used illustrative data. The standard contract suite separately covers API-backed UI states with mocked responses.

## Implemented

- Workspace skip-link activation now focuses the main landmark in the simulation and on pages using the shared `Page` wrapper. The simulation also keeps the active step visible by scrolling inside its step strip, preserving the browser's initial Tab position.
- The lifecycle ribbon uses native radios for the existing Lifetime and Per km controls. The browser provides arrow-key selection and a single sequential tab stop for the group. The visible option retains the existing focus outline. Results, unit formatting and scientific disclosures use the existing calculation and rendering paths.
- Playwright checks actual skip-link focus and verifies both directions of keyboard unit selection and their rendered units.

## Follow-up findings

| Priority | Evidence | Proposed fix |
| --- | --- | --- |
| High | Tab can leave the Source Inspector even though it declares a modal dialog. Opening focuses Close and Escape restores focus to the stage opener. | Coordinate with the Source Inspector owner. Contain focus while open, make background controls inert, and test forward and reverse Tab, Escape and return focus. |
| High | The homepage quality deck has label and counter text below the 4.5:1 threshold in both themes. Examples include a light-theme counter at 1.96:1 and a dark-theme counter at 2.00:1. Before the Instrument Sheet pass, light workspace navigation labels measured 4.48:1, the theme button label 4.24:1, and mobile database powertrain badge text 3.82:1. Workspace styles now use stronger ink for these controls. | Review contrast with Claude's design brief. Use compliant foregrounds for informative text and recheck default, hover, selected and focused states in both themes. Verify layered surfaces manually where axe could not compute a background. |
| Medium | Enter on a methodology contents link scrolls to the section and updates the fragment, while focus stays in the contents list. Axe also flagged five repeated methodology region names from nested named sections and panels. | Focus the target heading on activation and retain one named region per topic. Verify the heading announcement and the next Tab target. |
| Medium | Database quality panel heading skips a level. At phone width the workspace controls sit outside landmarks, and axe flags the data-review queue scroll container as unreachable by keyboard. | Correct the database heading hierarchy, give the mobile controls a named landmark, and verify a focusable, labelled scroll area for the review queue. |
| Low | Axe flagged the oversized public footer wordmark in both themes. | Confirm whether the repeated wordmark is decorative, then adjust its semantics or contrast accordingly. |

## Responsive coverage and limits

The scanned pages showed no document-level horizontal overflow at either width. The illustrative Nexon comparison results also fit at 320 CSS pixels. Local tables use separate scroll areas and still need their own keyboard checks. This pass used Chromium and sampled states. Screen-reader announcements, touch target sizes, browser zoom and authenticated production data still need verification. The audit does not establish WCAG conformance.

The initial keyboard patch preceded the approved Instrument Sheet pass. The Source Inspector focus behavior, public story contrast and remaining semantic findings are follow-up work.

## Instrument Sheet handoff

Branch `t4/frontend-refinement` is stacked on `9205fa080549858f1925e46aae4819492eb0775f`, the head of PR #106. The code keeps the dataset switch and research sign-in isolation from that PR. The Source Inspector received one status prop so an explicit source gap continues to read SOURCE REQUIRED.

- `868d87d` makes missing quality labels distinct from a missing source. Licence holds still take precedence in catalogue rows.
- `0c19995` separates LIVE connectivity from synthetic content. The results, charts, CSV and reports use stored run metadata for their synthetic disclosure.
- `206dcdc` gives illustrative workspace labels a hatched ink treatment. The stage palette and public story styling retain their existing colours.
- `95649ca` uses one result direction in both readouts. The browser model and API both subtract the combustion lifetime total from the EV lifetime total before credits. The test checks that convention against the API response and the two displayed readouts. The research-proxy hold has its own API-backed test.
- The remaining commits introduce workspace tokens, frosted chrome, solid sheets, consistent selection and native controls, a vehicle specification comparison, dataset status readouts, in-sheet empty states, labelled mobile navigation and clearer chart annotations.

Open scope items for the next design pass include Source Inspector focus containment, methodology anchor focus, the public story contrast findings and approved coordination on `CuratorReview.tsx`. Pending vehicle categories stay keyboard-browsable for their mapped taxonomy. The comparison uses existing catalogue fields and reports unavailable per-field citations explicitly.

### Verification environment

- Node 22.23.1, npm 10.9.8 and Chromium 155.0.8059.79.
- `npm run typecheck`, `npm run lint` and `npm run build` passed. Vitest passed 125 tests. The build retains the existing large-bundle warning.
- The isolated standard Playwright suite passed 55 tests. One earlier concurrent run encountered a Vite dynamic-import fetch failure on the Database page. The follow-up ran the entire suite with one Vite server and passed with the original assertions and timeouts.
- The opt-in Playwright test passed against the test API and disposable PostgreSQL 16.16 with migrations through 0032. It verified two synthetic runs, sensitivity, the held ranking, the report, pinned hashes and historical replay.
- The visual review covered 14 views at 390, 820 and 1440 px in each theme. The captured pages had no page errors or document-level horizontal overflow. A final axe contrast pass on Simulation and Database at 390 and 1440 px found no automatically detected text-contrast failures in either theme. The explicit illustrative-tag test verified the 4.5:1 threshold against the hatch in both themes.

Review the file list with `git diff --name-only 9205fa0..t4/frontend-refinement` and the commits with `git log --oneline 9205fa0..t4/frontend-refinement`.
