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
