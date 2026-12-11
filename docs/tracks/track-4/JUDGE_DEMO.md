# Judge walkthrough

Allow about three minutes. Use the illustrated Nexon example during rehearsal or when the approved published pair is unavailable. Keep the data badge and the words **Illustrative · do not quote** visible when discussing any demonstration number.

## Local rehearsal

From `web/`, install dependencies with `npm ci` if needed. Start `npm run dev:mock` and open `http://localhost:5173`. For an offline test using the static package, build first with `VITE_DATA_MODE=mock npm run build`, then serve the build with `npm run preview -- --host 127.0.0.1` and open the localhost URL shown by Vite. Those commands use the repository's frontend dependencies and assets. Install dependencies before disconnecting the laptop. For an approved **CACHED** package, use Track 5's public cache manifest and build in auto mode with `MOBIUS_CACHE_DIR` pointing to it. Reopen **Reports** with the API unreachable, choose the historical runs and open **View snapshot charts**.

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:25 | Homepage → drag the Nexon visualization → choose **Use** on the lifecycle strip | “MOBIUS traces climate impact across seven stages, from materials to vehicle retirement.” |
| 0:25–0:55 | Open Simulation. In Vehicles, show **Passenger cars → Compact SUV → Nexon petrol and Nexon.ev**. Use **Load example** to fill the labelled illustrative assumptions, then show Scenario and Missing data. | “The two vehicles use the same scenario. Missing inputs remain visible. The example uses explicitly labelled user assumptions.” |
| 0:55–1:45 | Run. Open **Lifecycle** and **Table**. Point out the separate retirement credit row. Open **Break-even** and **Sensitivity**, then open a source from the lifecycle stage. | “The stored run supplies the stage totals and sensitivity ranges. The crossover depends on the modeled scenario. The source drawer shows what supports each input and where to find it.” |
| 1:45–2:35 | Open **Database** to show vehicle coverage and parameter verification. Return to Results and open **Assessment report → Print or save PDF**. | “The report carries the run IDs, snapshot hashes, sources, scenario and scientific limitations. Restricted research results are excluded from PDF and CSV exports.” |
| 2:35–3:00 | Switch to the pre-opened offline localhost demo or approved **CACHED** replay. | “The offline build brings its own assets. Cached results are replayed with their historical dataset version and cannot start a new calculation.” |

If you use the authorized research deployment during an internal rehearsal, keep its session separate from the judge broadcast and use the clearly labelled illustrative build for any publicly shared screenshot or PDF. Open the scientific suitability panel when discussing mixed-GWP, missing-stage or partial-inventory output.

## Screenshot pack

[Homepage and vehicle visualization](judge/01-home.webp) · [Vehicle selection](judge/02-vehicles.webp) · [Lifecycle results](judge/03-results.webp) · [Source Inspector](judge/04-inspector.webp) · [Sensitivity](judge/05-sensitivity.webp) · [Assessment report first page](judge/06-report.webp) · [Dataset coverage](judge/07-coverage.webp)

## Research discussion and team decisions

**Opening line.** “The Nexon comparison shows how a lifecycle result changes with the fuel, grid and material assumptions. Every figure in this walk-through has an evidence trail.”

**Evidence stop.** In Database, choose the dataset version, then open **Processes & observations**. In a dataset with the unresolved composition flow, show its kilogram entry when the licence permits. Explain that the inventory identifies the mass and excludes its associated emissions. Open the Source Inspector to show the locator and available document history. If the value is withheld, point to the citation key and licence. Use the illustrative lifecycle and source drawer during a public rehearsal.

**Scenario stop.** In an authorized rehearsal, start with **E0 operational benchmark**. Show **E0 full-chain research** and **E20 full-chain research** as paired boundary choices. Changing from the operational E0 benchmark to full-chain E20 changes both the fuel and the boundary. Use the E0 full-chain result as the like-for-like comparison for E20. The scoped AR6 choice applies to the grid gas factors. Point to mixed GWP, ethanol pathway and grid methane uncertainties, unresolved mass and excluded emissions before discussing a difference. Use the cast-aluminium setting to show how the secondary share can change the outcome.

**Close.** “The result is conditional on this inventory and scenario. The stored run tells us what to verify next and lets us repeat the comparison once that evidence is available.”

| Decision | Proposal for Udarsh and Adnan to review with Anas |
| --- | --- |
| AR6 edition | Assess the 2025 errata as the candidate edition for future production runs. Pin the selected method and factor-set hash, verify openLCA equivalence where applicable, and preserve earlier runs on their recorded edition. The full-chain research grid gas control keeps the existing 2021 default. Formal method approval follows the method owners’ process. |
| E20 headline vs E0 | Use E20 as the lead **internal research scenario** only after the team approves its evidence and coverage. Keep E0 operational as the reproducible benchmark and E0 full-chain as the matched boundary sensitivity. Use a labelled illustrative run for public judging until a shareable result is approved. |

Both decisions are pending team sign-off. The research walkthrough carries no production approval or public result figures.
