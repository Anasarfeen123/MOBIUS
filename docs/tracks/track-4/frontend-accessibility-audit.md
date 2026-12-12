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
| High | The homepage quality deck has label and counter text below the 4.5:1 threshold in both themes. Examples include a light-theme counter at 1.96:1 and a dark-theme counter at 2.00:1. Light workspace navigation labels measured 4.48:1, the theme button label 4.24:1, and mobile database powertrain badge text 3.82:1. | Review contrast with Claude's design brief. Use compliant foregrounds for informative text and recheck default, hover, selected and focused states in both themes. Verify layered surfaces manually where axe could not compute a background. |
| Medium | Enter on a methodology contents link scrolls to the section and updates the fragment, while focus stays in the contents list. Axe also flagged five repeated methodology region names from nested named sections and panels. | Focus the target heading on activation and retain one named region per topic. Verify the heading announcement and the next Tab target. |
| Medium | Database quality panel heading skips a level. At phone width the workspace controls sit outside landmarks, and axe flags the data-review queue scroll container as unreachable by keyboard. | Correct the database heading hierarchy, give the mobile controls a named landmark, and verify a focusable, labelled scroll area for the review queue. |
| Low | Axe flagged the oversized public footer wordmark in both themes. | Confirm whether the repeated wordmark is decorative, then adjust its semantics or contrast accordingly. |

## Responsive coverage and limits

The scanned pages showed no document-level horizontal overflow at either width. The illustrative Nexon comparison results also fit at 320 CSS pixels. Local tables use separate scroll areas and still need their own keyboard checks. This pass used Chromium and sampled states. Screen-reader announcements, touch target sizes, browser zoom and authenticated production data still need verification. The audit does not establish WCAG conformance.

The shared design token file, page layouts and Source Inspector implementation are outside this patch. Carry the open findings into Claude's design handoff and coordinate ownership before making broader changes.
