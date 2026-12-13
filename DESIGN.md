---
name: MOBIUS
description: Lifecycle emissions instrument for Indian mobility; every figure traceable to its source.
colors:
  forest: "#0E1F17"
  sage: "#2E5E45"
  moss: "#8DAF8F"
  pale-moss: "#C6D8B8"
  sand: "#EDEBE3"
  charcoal: "#1A1A1A"
  bg: "#EEF0ED"
  bg-2: "#F6F7F5"
  panel: "rgba(255, 255, 255, 0.84)"
  panel-raised: "rgba(255, 255, 255, 0.96)"
  panel-solid: "#FFFFFF"
  overlay: "rgba(255, 255, 255, 0.97)"
  edge: "rgba(17, 22, 19, 0.07)"
  edge-strong: "rgba(17, 22, 19, 0.13)"
  ink: "#111613"
  ink-2: "#3D4540"
  ink-3: "#5C655F"
  action-bg: "#111613"
  action-ink: "#FFFFFF"
  action-hover: "#2B322E"
  accent-fill: "#3F8F60"
  accent-wash: "rgba(141, 175, 143, 0.2)"
  accent-line: "rgba(46, 94, 69, 0.35)"
  control-bg: "#F4F5F3"
  control-bg-hover: "#ECEEEB"
  control-edge: "rgba(17, 22, 19, 0.14)"
  track: "rgba(17, 22, 19, 0.12)"
  thead-bg: "#F7F8F6"
  inset-bg: "#F5F6F4"
  row-hover: "#F3F5F2"
  good: "#1E8A3A"
  warn: "#B5520C"
  bad: "#C62828"
  b-verified: "#1D6B33"
  b-info: "#22508F"
  b-warn: "#8F3D06"
  b-est: "#7A4A1E"
  b-user: "#5B3FB5"
  b-req: "#A32020"
  b-neutral: "#3D4540"
  mode-live: "#1E8A3A"
  mode-cached: "#B06D00"
  mode-illustrative: "#3D4540"
  chart-surface: "#FFFFFF"
  grid: "rgba(17, 22, 19, 0.07)"
  axis: "rgba(17, 22, 19, 0.28)"
  series-ice: "#3B403D"
  series-ev: "#2F8A57"
  stage-materials: "#257DE0"
  stage-components: "#F47230"
  stage-assembly: "#00B894"
  stage-distribution: "#F2A600"
  stage-use: "#EE7FAC"
  stage-maintenance: "#008A17"
  stage-end-of-life: "#6A4CE2"
  credit: "#7A817C"
  q-solid: "#111613"
  q-hatch-a: "#3D4540"
  q-hatch-b: "#C9CDC9"
  q-dot: "#3D4540"
  q-dot-bg: "#E3E6E2"
typography:
  display:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "clamp(2.5rem, 5vw, 4.25rem)"
    fontWeight: 600
    lineHeight: 1.02
    letterSpacing: "-0.035em"
  figure:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 620
    lineHeight: 1
    letterSpacing: "-0.03em"
    fontFeature: "\"tnum\""
  headline:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  title:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 650
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  panel-title:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 650
    lineHeight: 1.2
  lede:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 400
    lineHeight: 1.55
  body:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "\"cv11\", \"ss01\""
  label:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 600
    lineHeight: 1.3
  label-caps:
    fontFamily: "Hanken Grotesk Variable, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 650
    letterSpacing: "0.07em"
  mono:
    fontFamily: "JetBrains Mono Variable, JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.6875rem"
    fontWeight: 400
    letterSpacing: "0em"
rounded:
  xs: "6px"
  sm: "10px"
  md: "14px"
  lg: "18px"
  pill: "999px"
spacing:
  s-1: "4px"
  s-2: "8px"
  s-3: "12px"
  s-4: "16px"
  s-5: "20px"
  s-6: "24px"
  s-8: "32px"
  s-10: "40px"
  s-12: "48px"
components:
  button-primary:
    backgroundColor: "{colors.action-bg}"
    textColor: "{colors.action-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.action-hover}"
  button-glass:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "36px"
  button-glass-hover:
    backgroundColor: "{colors.control-bg-hover}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.pill}"
    padding: "0 10px"
    height: "36px"
  button-ghost-hover:
    backgroundColor: "{colors.control-bg-hover}"
    textColor: "{colors.ink}"
  chip:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0 12px 0 10px"
    height: "32px"
  badge:
    textColor: "{colors.b-neutral}"
    rounded: "{rounded.xs}"
    padding: "0 7px"
    height: "20px"
  input:
    backgroundColor: "{colors.control-bg}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "34px"
  mode-pill:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "30px"
  pill-option:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink-2}"
    rounded: "{rounded.pill}"
    padding: "6px 12px"
  pill-option-selected:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink}"
  choice-card:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "12px 14px"
  step-tab-current:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: "10px 14px"
  nav-link-active:
    backgroundColor: "{colors.panel-solid}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "38px"
  panel:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.lg}"
    padding: "16px 20px 20px"
---

# Design System: MOBIUS

## Overview

**Creative North Star: "The Clear Bench"**

MOBIUS is a well-lit lab bench: a soft grey page, whitish frosted panels laid on it, near-black type and controls, and one green that marks what is set, changed or done. The light theme is the default; a dark theme is the same token set re-valued for projectors and night use, toggled from the sidebar foot and remembered per viewer. It is the same system in both, never a second world.

The simulation is divided, not crammed. Setup runs as five URL-addressed tabs (Vehicles, Scenario, Missing data, Parameters, Results), one question per tab, beside a sticky summary card that states the scenario in four lines and names why a run is blocked. Density stays analyst-grade: 14px body, 12 to 13px labels, tabular figures, hairlines inside panels rather than nested cards, pill controls.

Every number carries its provenance and its data mode. The lifecycle ribbon is the signature chart: a seven-stage band per vehicle, linked to every chart and table by the stage lens. Colour never carries meaning alone; every signal pairs a hue with a word, an icon, a pattern or a direct label.

**Key Characteristics:**
- Soft grey ground (bg-2 to bg) with faint Moss and white glows and a 2.5% grain.
- Whitish frost panels (white 84%, blur 20px) with a 7% ink hairline and a soft two-step shadow.
- Near-black action: primary buttons, current step, checkboxes, radio dots, slider fill and the outline on selected pills.
- Green is the single accent: Sage text and links, Moss washes for changed rows, a green done-check, switch and progress fill.
- Hanken Grotesk for all UI and figures; JetBrains Mono only for IDs, hashes, codes and equations.
- Three separated encodings: stage hues, a vehicle pair (graphite and green), quality by neutral pattern.
- LIVE / CACHED / ILLUSTRATIVE always stated in words.
- One token set, two themes: light by default, dark via `data-theme="dark"`.

## Colors

Whitish and near-black with one green accent, plus three strictly separated data encodings. Frontmatter values are the light theme; the dark variant of each token lives in the sidecar's colorMeta and is listed here where it changes the role.

### Primary
- **Forest** (`action-bg`, `action-ink`, `action-hover`): the action colour inside the app. Primary buttons, slider fill and thumb ring. In dark it becomes Moss with near-black ink, hovering to Pale Moss. (Since 6 Dec 2026, `web/src/styles/color.css`; the public site keeps its near-black action.)
- **Marigold** (`spark`, `spark-on`, `spark-ink`, `spark-wash`, `spark-line`, `spark-glow`): the one sharp accent, meaning "you are here". The current step number and its top bar, the active sidebar page (wash plus a full hairline, never a side bar), the selected segment radio, body-type pill, option tick, pressed filter chip, selected tab ink, keyboard focus and text selection. Never a button, a status or a chart series.
- **Deep Sage** (`sage`, used as `accent`): green text, links, the active nav icon, the done-step number and the planned-MVP badge (7.3:1 on panels). In dark the accent lifts to a light Moss.

### Secondary
- **Done Green** (`accent-fill`): small filled marks only: the checked switch track and the gap-fill progress bar. Never body text.
- **Moss Wash / Sage Line** (`accent-wash`, `accent-line`): changed parameter rows, lit table rows under the lens, done-step rings, the input focus halo.

### Neutral
- **Bench Grey** (`bg`, `bg-2`): the page ground, a vertical gradient from bg-2 to bg by 60%.
- **Frost** (`panel`, `panel-raised`, `panel-solid`, `overlay`): panels at 84% white; overlays at 96 to 97%; solid white for controls, table frames, toggle lists, the current step and the fallback without backdrop-filter.
- **Ink** (`ink`, `ink-2`, `ink-3`): primary, secondary and tertiary text. ink-3 is the floor for readable text.
- **Hairlines** (`edge`, `edge-strong`, `control-edge`): panel edges, dividers and control borders.
- **Control surfaces** (`control-bg`, `control-bg-hover`, `track`, `thead-bg`, `inset-bg`, `row-hover`): input wells, hover fills, slider and switch tracks, table headers, inset boxes and row hover.
- **Forest, Moss, Pale Moss, Sand, Charcoal**: fixed brand colours. Moss is a wash and glow on light (2.4:1, never text); Sand, Moss and Pale Moss carry the dark theme.

### Status, badges and data modes
- **Good / Warn / Bad** (`good`, `warn`, `bad`): banner icons, status dots and their washes and edges, always with a word.
- **Badge inks** (`b-verified`, `b-info`, `b-warn`, `b-est`, `b-user`, `b-req`, `b-neutral`): the readable text tones for quality and status words, each on its own 5 to 11% wash. Badges have no border on light.
- **LIVE / CACHED / ILLUSTRATIVE** (`mode-live`, `mode-cached`, `mode-illustrative`): the mode pill dot, the strip under the top bar (CACHED, ILLUSTRATIVE) and the ILLUSTRATIVE tag on every chart. Data that is not a MOBIUS result (ILLUSTRATIVE, and SYNTHETIC on a live API) is ink on a 135° hatch, never a hue, so it cannot be read as a stage or a vehicle. A live API that can run only the synthetic fixture says **LIVE · SYNTHETIC**, and its results and charts say *Synthetic*.

### Data encodings
- **Stage hues** (`stage-*`): seven hues in the validated order. Used only where colour means stage: the lifecycle ribbon, stage bars, the homepage stage section and the landing page's lifecycle drive (each stage's scenery is drawn in its hue). On light, ribbon fills are the hue at 88% over white with near-black labels; end of life is a full fill with white labels.
- **Vehicle pair** (`series-ice` graphite, `series-ev` green): never a stage hue, always with a legend and direct labels. Dark: Sand and Moss.
- **Credits** (`credit`, hatched): end-of-life credits.
- **Quality bars** (`q-*`): neutral fill plus pattern, never hue. VERIFIED solid ink, PROXY and ADAPTED a 135° hatch, ESTIMATED a dot grid, USER ASSUMPTION a 1.5px outline. Each bar keeps its labelled badge.

### Named Rules
**The Two Accent Rule.** Green means act, changed or done; marigold means where you are and what you picked. Nothing else is marigold, and marigold never carries a status. Warn is burnt orange (`#B5520C`, dark `#F08A4B`) so it never reads as a selection. Petrol, fuel and ICE are graphite on light and Sand on dark, so no category competes with marigold. (Replaced the One Green Rule on 6 Dec 2026.)

**The One Chart, One Encoding Rule.** Hue in a chart means stage or vehicle, never both, and quality is shown by pattern, not hue. In the ribbon, colour means stage only, so no vehicle swatch sits beside it.

**The Mode Is Always Stated Rule.** Every surface shows its data mode in words. ILLUSTRATIVE data carries the tag on every chart.

**The Badge Says What Is Known Rule.** SOURCE REQUIRED means a value has no source. A cited value with no quality record reads NO QUALITY LABELS, in the neutral badge.

**The Headline Is Ink Rule.** The result headline states the lower vehicle in words, "X is N t CO2e lower than Y", in ink; the vehicle's series swatch names it. The figure is never coloured, and every card uses the same direction.

**The Status Is Never Text Rule.** `good`, `warn` and `bad` colour icons, dots and edges; words in a status take the matching badge ink (`b-verified`, `b-warn`, `b-req`), which holds 4.5:1 or more.

## Typography

**Display Font:** Hanken Grotesk Variable (with Hanken Grotesk, system-ui)
**Body Font:** Hanken Grotesk Variable
**Label/Mono Font:** JetBrains Mono Variable (with ui-monospace), for run IDs, hashes, codes and equations only

**Character:** One grotesk carries everything from the 68px hero line to 11px axis ticks, tightened as it grows. Mono is a data type, not a style.

### Hierarchy
- **Display** (600, clamp 40 to 68px, 1.02, -0.035em): the homepage hero headline only, max 13ch.
- **Figure** (620, 36px, 1, -0.03em, tabular): Results ledger values; units sit beside at 13px ink-2. A 28px variant serves smaller figures.
- **Headline** (600, 28px, -0.025em): homepage band headings.
- **Title** (650, 22px, -0.02em): the tab question at the head of each simulation tab and page h1s; the top bar title is 18px 650.
- **Panel title** (650, 14px): panel, summary card and decision headings; subtitles 12px ink-3.
- **Lede** (400, 18px, 1.55, ink-2): homepage support line, max 48ch.
- **Body** (400, 14px, 1.5, cv11 + ss01): all UI copy; tab descriptions cap at 68ch.
- **Label** (600, 13px): field labels, chips, nav links (560), tab labels, legend (12px).
- **Label caps** (650, 11px, 0.06 to 0.07em, uppercase, ink-3): table column headers, summary terms and field-group captions (Segment, Body type) only.

### Named Rules
**The Tabular Figure Rule.** Every number in a table, input, ledger, tooltip, range readout, step number or chart tick uses tabular numerals.

**The Caps Label Data Rule.** Uppercase tracked text labels data: a column, a summary term, a field group, a badge, a mode word, the wordmark (0.3em) and the brand tagline (0.34em). It never sits above a heading as a decorative label.

## Layout

The app is a shell: a 216px labelled glass sidebar (wordmark, five section links, theme toggle at the foot) and a sticky 64px glass top bar, all inset 12px from the viewport with 12px gaps between panels. The sidebar collapses to a 76px icon column at 1360px and becomes a fixed bottom bar at 900px.

The simulation stacks a glass tab bar (five numbered step tabs) over a two-column body: the active tab panel (24px padding, a one-question head, its controls, Back / Next at the foot) and a 320px sticky summary card. Inside tabs, a decision is a 220px label column beside its controls, separated by hairlines; choices sit in a 3-column grid; Missing data is one solid-white hairline list of gap rows under a progress bar; Parameters is a 200px sticky group nav beside the parameter list.

Spacing runs on a 4px base (4, 8, 12, 16, 20, 24, 32, 40, 48). Panel heads pad 16px 20px; bodies 16px 20px 20px. Panels sit 12px apart; inside a panel, structure is hairlines and solid-white lists, never nested frost.

The public site centres at 1280px. The hero is two columns (copy 1.05fr, pane stack 1fr) up to 780px tall, with a blurred local glow behind the pane stack; the site clips horizontal overflow so the glow never causes a page scroll.

Responsive: at 1280px the ledger goes 2 by 2; at 1180px the summary drops below the tab panel, the choice grid goes single column, decisions stack and vehicle segments go 3 across; at 1100px charts go single column; at 640px tab panels pad 16px, step tabs show only the current label, the parameter group nav becomes a horizontal scroller, ribbon tracks take their own row, the mode pill hides because the strip states it, and a glass run bar pinned above the bottom nav replaces the summary's Run button and the top-bar run status.

## Elevation & Depth

Depth is frost plus soft shadow. Panels are 84% white over the grey ground with a 7% ink hairline and a two-step shadow; overlays are near-opaque with a stronger edge and a deeper shadow. Selected things rise to solid white (current step, active nav link, active parameter group); wells and tracks sink to a faint grey. In dark the same tokens become translucent Sand frost over near-black, with an inset top highlight.

### Shadow Vocabulary
- **Panel** (`0 1px 2px rgba(17,22,19,0.04), 0 10px 28px -14px rgba(17,22,19,0.14)`): every glass panel and the current step tab.
- **Raised** (`0 2px 6px rgba(17,22,19,0.06), 0 24px 48px -18px rgba(17,22,19,0.24)`): drawers, popovers and tooltips.
- **Selected lift** (`0 1px 2px rgba(17,22,19,0.05)`): the active nav link and the active parameter group.
- **Selected outline** (`inset 0 0 0 0.5px` in `selected-edge` plus a 1px `selected-edge` border): selected pills, choice cards, segments and variant options.

### Named Rules
**The Real Panel Rule.** Frost goes on real panels and overlays only. Inside a panel, structure is hairlines and solid-white lists.

**The Instrument Sheet Rule (12 Dec 2026).** In the app, frost is kept for the shell only: the sidebar and the top bar, which float over the work. Content panels are solid sheets (`panel-solid`, a hairline edge, a 1px shadow). Readouts (result totals, database counts) are one hairline-ruled strip of cells, never a row of tinted cards. Implemented in `web/src/styles/sheet.css`, loaded last.

**The Frost Fallback Rule.** Without backdrop-filter, or under prefers-reduced-transparency, panels become `panel-solid`. Legibility never depends on blur.

**The Outline Selects Rule.** Selection is a near-black outline on white, not a fill, plus a marigold marker (radio dot, check, or a dot before the label). Fills are reserved for the primary action, the current step number and checked ticks. The same rule covers segment rows, body-type pills, choice cards, vehicle cards and option rows. The active sidebar page is ink on a neutral tint with a marigold dot; a pressed database count takes a marigold underline.

## Shapes

Softly rounded, never sharp. Panels 18px; step tabs, choice cards, segments, inner lists and table frames 14px; inputs, nav links, parameter rows and tooltips 10px; badges 6px. Buttons, chips, mode pills, option pills and legend toggles are full pills. Radio dots are circles that fill to a 5px ring when chosen; ticks are 18px squares at 5px. The ribbon is a capsule: 12px ends, 2px gaps, the credit tail a half capsule. The brand mark is an image (the ribbon loop) in a 9px rounded tile beside the 0.3em-tracked wordmark.

## Components

### Buttons
Pill-shaped and quiet; one near-black action per view.
- **Shape:** full pill; 36px default, 28px small, 44px large; 16px SVG line icons; square icon-only variant.
- **Primary:** `action-bg` with `action-ink`; hover to `action-hover`.
- **Glass (secondary):** solid white with a control edge; hover to `control-bg-hover`.
- **Ghost:** ink-2 text, no fill; hover to ink on `control-bg-hover`.
- **States:** press drops 1px; disabled at 40%; transitions on the fast step.

### Chips, pills and badges
- **Chip:** 32px white pill with a control edge, a 10px swatch and a muted meta part (vehicle and dataset chips).
- **Option pills (segmented):** separate 12px pills with a control edge, wrapping; selected takes the near-black outline.
- **Badge:** 20px, 6px radius, 10.5px 650 tracked word with a 6px square dot, in its badge ink on its wash.

### Cards / Containers
- **Corner Style:** 18px.
- **Background:** `panel` frost, blur 20px, saturate 140%.
- **Shadow Strategy:** Panel shadow (see Elevation).
- **Border:** 1px `edge`.
- **Internal Padding:** 16px 20px; tab panels 24px.

### Inputs / Fields
- **Style:** 34px `control-bg` well, control edge, 10px radius, tabular 13px at 560; units sit inside at 11px ink-3.
- **Focus:** `focus` (Sage) border, white well, 3px accent-wash halo.
- **Error:** `bad` border and error text.
- **Range:** 4px track filled with ink to the value; white thumb ringed in ink; focus adds a wash halo and a Sage ring.
- **Switch:** 34 by 20 pill on `track`, `accent-fill` when checked, white knob with a soft shadow.

### Navigation
- **Sidebar:** 38px links with 18px icons in the page's hue and 13px labels in ink-2; hover `control-bg-hover`; active takes a wash of its hue. Optional counts sit right in ink-3. At the foot: the current-scenario card (each vehicle on its own line behind an 8px square in its powertrain hue, then the run state and an arrow) and a two-option Light | Dark switch with the current theme pressed.
- **Collapsed sidebar:** icons only; every icon shows its label in an ink tooltip on hover or focus, and the Simulation icon carries the run state as a dot (green up to date, amber stale). The theme switch shows only the theme you can switch to.
- **Tabs:** ink-3 to ink, the active tab marked by a 2px ink underline.

### Top bar
Title row: the page title, with one line under it saying what is open (on Simulation, the pair being compared in powertrain hues) or a breadcrumb on other pages; on the right, one status capsule whose last segment holds the mode pill and its meaning ("Not MOBIUS results · do not quote"). Past 72px of scroll the bar tightens (subline folds away, title and step row shrink) and only relaxes back near the top, so its own shrink cannot make it flicker. Sticky panels below it follow its measured height (`--topbar-live`).

### Step tabs (signature)
On desktop the step row is a full-width progress line: five equal shares of the width, each with a 3px bar along its top edge (Sage when done or current, `warn` when it needs input, grey ahead), a numbered circle and a label. On phones it falls back to the scrolling pill track. Each tab is a 26px numbered circle and a label. Current: solid white, hairline and panel shadow, its number filled `action-bg`. Done: the number becomes a Sage check on a Moss wash ring. Locked: a lock icon, disabled at 60% with a reason in the title. Attention: a red count flag (gap count, or "stale" on Results), filled solid `b-req` with white when current. Each tab is URL-addressed.

### Summary card
Sticky beside the tab panel: four hairline-separated rows (caps term, value, Edit link back to its tab), a warning row in `b-req` when something blocks the run, and a solid-white footer holding the full-width Run button.

### Choice cards, toggle rows, gap rows, parameter rows
- **Choice card:** white 14px card, control edge, a title row with a right-aligned radio dot and a 12px ink-3 explanation; selected takes the near-black outline and filled radio dot. Cards in one group share rows (CSS subgrid), so drawings, sentences and source tags line up even when a title wraps.
- **Metric card:** a 34px rounded-square icon tile in the card's hue beside the label, the figure under it, one line of context, and any footer (run hash) pinned to the bottom so a row of cards lines up.
- **Toggle row:** rows in one white hairline list, a 13px bold title and 12px ink-3 note on the left, a switch on the right.
- **Gap list:** every missing value is a parameter row inside one white 14px hairline list (rows pad 14px 16px, divided by hairlines). An open gap takes the `bad` wash; once filled it turns to the user-assumption wash.
- **Parameter row:** label, right-aligned 30px input and unit, a meta line (underlined source link, badges) and a range readout; changed rows take accent-wash.
- **Parameter group nav:** 13px buttons; the current group is solid white with a hairline and the selected lift.

### Run context
A glass strip above the results stating what they rest on: 12px ink-2 facts separated by ink-3 middots, with Sage underlined link buttons pushed right. Ledger hashes truncate on one line.

### Mode pill and strip
A 30px white pill with an 8px dot in the mode colour, ringed at 22%, and the mode word in 0.08em caps. CACHED and ILLUSTRATIVE add a strip under the top bar on the mode's wash.

### Lifecycle ribbon (signature)
One 40px band per vehicle on a shared scale. Each segment is the stage hue mixed into `seg-base` at `seg-mix` (88% over white on light, 50% over #181B1A on dark) with a crisp hue edge and a lit top line; share labels appear on segments at or above 8%; a narrower segment's share sits in a lane under the band on a 1px leader line, pushed apart so labels never overlap, and dropped (still in the tooltip and table) only when they cannot all fit. A present stage under half a percent reads "<1%", never "0%". End-of-life credits hang left of a shared zero as a hatched half capsule, are never netted, and are named under the vehicle ("credits −1,200 kg, separate"). The legend is numbered 01–07 and wraps rather than scrolling a stage out of view. Segments morph widths on the slow step when a run lands; every segment is a button that opens its source.

### Linked stage lens
Hovering, focusing or toggling a stage (ribbon segment, legend pill, stage bar, table row) lights it everywhere at once: other ribbon segments drop to 22% at 40% saturation, other chart marks to 18%, table rows dim to 45% and the lit row takes accent-wash. The homepage stage section rests at full strength; on hover or focus unlit segments drop to 32%, and the pressed stage takes a 2px inset ink ring.

### Source Inspector drawer
A raised glass drawer inset 12px from the right (max 460px) over a soft scrim, entering from 28px right with a 6px blur on the slow step.

### Charts
Drawn on `chart-surface`; grid at 7% ink, axes at 28%; 11px text in ink-2, ticks in ink-3 and tabular. Every chart has a legend, direct labels, a table view, focusable hit targets with an ink focus stroke, and the ILLUSTRATIVE (or SYNTHETIC) tag when data is not a MOBIUS result: 11px 650 caps at 0.06em, ink on a hatched, hairline-edged chip, in the chart header beside the Table toggle.

**Chart rules (12 Dec 2026).** Hue means stage or vehicle, never a third thing. The sensitivity (tornado) chart encodes the parameter's bound in ink: light ink (50% ink over the panel) at the low bound, dark ink (90%) at the high bound; both clear 3:1 against the panel in each theme. Zero is the baseline, the axis is symmetric and titled "Change from baseline, kg CO2e"; the three widest bars carry their end values, every bar has them in its tooltip and the table. Two ends on one side of zero are both drawn: the shorter on top, inset and ringed in the panel colour. Break-even end labels give name and final total, pushed apart when the lines end close. Negative numbers use the true minus (U+2212) on screen; CSV exports keep raw numbers. A per-stage difference is never rounded away: tonnes from 50 kg, whole kilograms below, "<1 kg" for a non-zero remainder.

### Motion grammar
One easing curve, an expo-out (`cubic-bezier(0.16, 1, 0.3, 1)`), on four steps: fast 140ms for hover, colour and press; medium 200ms for popovers, the scrim, lens dimming and the switch knob; slow 420ms for the drawer, route and sheet entrances and ribbon morphs; draw 700ms (`--draw`) for data arriving: ribbon bands wipe in from zero, tornado and difference bars grow from their baseline 28ms apart, break-even lines trace from year 0. Motion is entrance only: a value never counts up, pulses or loops, so illustrative and synthetic results gain no emphasis from it. No raw durations in CSS; every animation uses a token. A stale result dims (ledger values to 45%) rather than animating. The homepage panes drift 10px over 14s. On the public site a block entering view is plotted in, a mask wiping left to right along the pen's path (`--draw` × 1.6), and the dimension line under each centred heading draws out from the middle; body-type drawings plot their outline once, then ink their wheels and details. The fleet wall's two rows of vehicle plates drift slowly while on screen and pause under the pointer or focus: it carries pictures, never values, so the entrance-only rule for figures still holds. Under prefers-reduced-motion every step (draw included) goes to 0ms and chart entrances are removed (covered by an end-to-end test), the drift stops and loaders slow to 4s.

## Do's and Don'ts

### Do:
- **Do** keep the page `bg` grey, panels whitish frost and the action near-black; let green mark only what is set, changed or done.
- **Do** keep text at or above these floors on light: ink 16:1, ink-2 8.5:1, ink-3 5.2:1 on the hover layer, Sage 6.4:1 or more, badge inks 5.5:1 or more, ribbon labels 4.9:1 or more, ILLUSTRATIVE tag 4.9:1 on white; on dark, ink-3 4.9:1 on the strongest composited layer.
- **Do** give every simulation tab one question, a Back / Next foot and a state on its step tab (done, attention, locked).
- **Do** pair every colour signal with a word, an icon, a pattern or a direct label, and give every chart a table view.
- **Do** show the data mode on every surface and tag every illustrative chart.
- **Do** use tabular numerals for every figure and JetBrains Mono only for IDs, hashes, codes and equations.
- **Do** define every new colour as a token in both the light root and the dark variant.
- **Do** wire any new stage-bearing view into the stage lens.

### Don't:
- **Don't** fill a panel, page or primary button with green, or use Moss as text on light (2.4:1).
- **Don't** set status words in `good`, `warn` or `bad`; use the badge inks.
- **Don't** use a stage hue for a vehicle, a quality mark or decoration, or put a vehicle swatch beside the ribbon.
- **Don't** net end-of-life credits into a total or draw stages as a donut or pie.
- **Don't** nest frosted cards inside frosted panels; use hairlines and solid-white lists.
- **Don't** put several setup decisions on one screen; one question per tab.
- **Don't** add a second display face or a tracked-caps label above headings.
- **Don't** use raw colours in components; components use semantic tokens only.
- **Don't** let a layout depend on blur for legibility.

## Brand mark (6 Dec 2026)
One band with a single twist, ink with a marigold segment (`web/src/components/BrandMark.tsx`, traced from `docs/design/assets/mobius_logo_2026-12-06.webp`). It is drawn inline: the ink takes `--ink` (`--sheet-ink` on the paper sheets) and the marigold is fixed at `#E3A73B`. The wordmark beside it is Hanken Grotesk 700 with 0.08em tracking. The favicon and app icons put the mark on paper `#F6F2E8`; `public/brand/mark.svg` switches its ink to cream under a dark colour scheme.

## Landing top bar (6 Dec 2026)
`PillNav` in `web/src/pages/site/SiteLayout.tsx`, styled in `web/src/styles/site.css`. It reads as the drawing sheet's header strip.
- **Width:** the same 1,320 px and side gutter as the hero frame, so the mark sits on the frame's left edge and the call to action on its right edge.
- **Left:** the mark, the wordmark, a hairline and the caption "Vehicle life cycle assessment · India" (hidden under 1,180 px).
- **Centre:** plain text links. Hover draws an ink underline; the current page keeps a marigold underline, the "you are here" colour.
- **Right:** the theme toggle (a hairline square) and "Open the simulation →" ("Simulate" on phones).
- **Scrolled:** the strip gains translucent paper, a blur and a hairline rule; nothing collapses or moves.
- **Phones:** a menu icon opens the links as a solid paper sheet under the bar, one ruled row per link.

## Landing hero: the cover sheet (6 Dec 2026)
`web/src/pages/site/HeroSheet.tsx`, styled in `web/src/styles/hero.css`. The hero is sheet 00 of the same drawing set as the stage sheets: the same paper, grid and ruled frame, full-bleed under the sticky nav.
- **Left:** the headline (accent word in Prussian blue), one paragraph and the two actions. No label above the heading.
- **Right:** a 3D Nexon from the rear, drawn as a pencil sketch. There is no still image: the car fades in as soon as it has loaded, then the balloons appear. Three numbered balloons on the car (charging flap, rear wheel, NEXON.ev badge) point to three drawing notes, which carry the simulation's illustrative grid factor, open data gap and run hash. Hovering a note or a balloon marks both in marigold. A seven-stage scale bar sits under the drawing.
- **3D car:** `public/hero/car.glb` (see its `ATTRIBUTION.md`), rendered as a pencil sketch by `web/src/pages/site/hero3d/`. The model writes normals and a light tone; a full-screen pass draws ink outlines where normals or depth jump, and up to three hatching layers as the tone darkens, with hand wobble and graphite grain. Ink is `--sheet-ink`, so it follows the theme. Line weight and hatch spacing scale with the drawing's width, so a phone shows the same drawing smaller rather than heavier. A long lens near roof height keeps the car level. It rests at a rear three-quarter view, sways slowly and turns on a sideways drag, always on its wheels. The balloons travel with their parts (anchors in `hero3d/car.ts`, dropped onto the body itself) and dim when a part turns away; a paper-coloured line under each leader clears the pencil around it. While the page loads, only the empty paper shows. three.js is a lazy chunk and the model is preloaded beside it; without WebGL or the model, the drawing closes up and the notes stay.
- **Title block:** subject, boundary, stage count, study distance, open gaps and sheet number, read like an engineering drawing's block. The old stats row lives here. Its numbers start counting just before they scroll in, so a block at the fold never reads 0.
- **Reduced motion:** everything is drawn at once, and the 3D car holds still unless dragged.

## Landing page scroll story (6 Dec 2026)
`web/src/pages/site/LifecycleDrive.tsx`, styled in `web/src/styles/drive.css`, sits after the hero.
- **Engineering sheets:** a pinned section about six screens tall, drawn as a ruled drawing sheet on warm paper with a fine grid. Each lifecycle stage is one sheet: a title row ("Sheet 03 / 07"), the stage copy from `STAGE_TEXT`, a key plan, a photo plate and a scale strip.
- **Photo plates:** real, openly licensed photos from Wikimedia Commons (an Indian iron ore mine, a battery pack, Tata's Pune plant, an Indian port, Pune traffic, a roadside tyre shop, a scrapyard), printed as a duotone in the stage hue. Each new plate wipes in from the right and settles from a slight zoom. Credits are on every plate and in `web/public/drive/ATTRIBUTION.md`.
- **Key plan:** the Nexon.ev from the front, sketched the same way (`public/drive/nexon-ev-front-sketch.webp`). A marigold ring moves to the part of the car the stage concerns.
- **Pair reveal:** the two Nexon reference photos slide in from either side, meeting at a marigold "vs".
- **Reduced motion:** the sheets become a static grid of seven cards with their photos.
- **Sketch recipe:** a colour-dodge pencil pass for the lines, diagonal hatching (cross-hatched where darkest) for glass, tyres and trim, a light single hatch for mid-tones, a firm silhouette outline and a faint grain, with a slow hand wobble in the hatching.
- **Never:** clip-art scenery, glowing blobs, invented vehicles, or raw edge-traced line art. Every image is a real photo or sketched from the maker's own illustration, credited on the page.

## Neutral ground (6 Dec 2026)
Surfaces are warm stone on light (`#EFECE6` ground, white cards) and neutral graphite on dark (`#0D0E10` ground, `#18191D` cards), for both the site and the app (`web/src/styles/color.css`). The only colour in the ground is faint light in blue, marigold and rose. The public site sits on one drafting paper from the first sheet to the footer (`web/src/styles/drafting.css`): warm paper `#F3EFE5` (dark `#141310`) ruled with a 24 px grid and a 120 px major grid, hairline sheets with registration marks instead of floating white cards. The earlier animated dither background was removed on 13 Dec 2026 because it changed the page's world halfway down. The hero print is ink, Prussian blue, marigold and paper. On the site, the emphasis colour is Prussian blue (`#284A7E`, dark `#9DB8EC`) and the primary button is ink, or paper on dark. Green appears only inside the app, as the action colour.

## Scenario: where it is driven (6 Dec 2026)
`web/src/pages/cockpit/StateMap.tsx`, styled in `web/src/styles/statemap.css`: a clickable map of India's 28 states and 8 union territories (DataMeet boundaries, CC BY 4.0, generated into `web/src/data/indiaStates.ts`), with a select beside it as the keyboard path.
- **Shading:** each region is tinted by its regional power grid: Northern blue, Western terracotta, Southern teal, Eastern violet, North-Eastern rose. The two island territories are hatched as off-grid. The selected state is marigold.
- **No invented numbers:** no state grid factor is sourced, so the side card says "State factor: Not sourced yet" and the grid factor stays all-India. The choice lives in the assessment state as `region`, not in the API scenario, so it changes no run and never makes results stale. The summary shows it.

## Database analysis (6 Dec 2026)
`web/src/pages/database/Insights.tsx`, styled in `web/src/styles/insights.css`: three read-outs between the overview and the table, all computed from the parameters on screen.
- **Quality labels:** count per label, coloured by badge. Click a label to filter.
- **Widest sourced ranges:** range width as a share of the base value, with a tick where the base sits. Click a row to open its record.
- **Who supplies the data:** parameters per publisher. Click one to search by it.

The table's Sourced range column carries the same range glyph and sorts by range width.

**Licence hold.** Under the 6 Dec rights review (#35) the API withholds a value whose licence does not allow redistributing it, together with its source title, publisher, link and quality labels; only the citation key and licence remain. Such a row is never shown as missing data:
- Table and mobile list: value cell "Withheld · licence", quality cell a neutral LICENCE HOLD badge, source cell "citation key · licence".
- Overview: the coverage bar gives held rows their own grey hatched segment ("N on licence hold"), so the shown counts add up; "Licence hold" is a quality filter and a bar in Quality labels; the publishers panel counts held rows apart.
- Source Inspector says which details are held back. In the Simulation's Parameters step a held value is a read-only row with the reason, never an empty field.

### Vehicle pictures
One rule, one frame. A named model in the catalogue shows a front three-quarter picture of its model family, checked by eye to show that model (`web/scripts/vehicle-photos/`, sources in `web/public/vehicles/SOURCES.md`). Studio shots are cut out onto a transparent 1200 × 675 frame, scaled into one box and stood on one ground line, and shown with `object-fit: contain`; a picture with a real scene is cropped to 16:9 instead. The caption says it is the model family, not the exact trim or year. A representative or sector-average entry ("Representative Hatchback", "PSI-2025/NITI Van") names no single model, so it never gets a photograph: it shows a line drawing of its body type (`components/VehicleSketch.tsx`, 23 body types on a 240 × 120 plate, ink on paper). A model without a checked photo also shows its drawing. Never substitute a different model's photo.

### Drafting cursor
The pointer carries drafting instruments (`components/DraftingCursor.tsx`), on the public site and in the app; the system cursor always stays. Two marigold hairlines cross at the pointer: full-sheet on the public site, 44 px arms in the app so they never cross a table being read. A tag names what is under the pointer ("Open", "Open source ↗", "Select", "Drag to turn", a vehicle's name; on the site, otherwise the grid reference such as C4); in the app it stays silent where a tooltip already speaks. Corner brackets snap onto the card, plate, tile or table row under the pointer, clipped to what can be seen. Over a link or control a ring trails the pointer; a click leaves a prick that fades. The site adds a scroll ruler on the right edge. The instruments step aside over text fields and while the keyboard moves focus, appear only for a mouse on a wide screen, are aria-hidden, are left out of print, and under reduced motion follow the pointer without trailing or fading. A switch beside the theme control (site header, app sidebar) turns them off; the choice is remembered on the device.

