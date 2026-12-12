// Scenario step: where the vehicles are driven, chosen by clicking a state on a map of India.
// No state-level grid factor is sourced yet (CEA publishes one all-India factor), so the choice is
// saved with the comparison and shown in the summary, but changes no run input. The map is shaded
// by regional power grid, which is a fact about each state, not an emissions value. Every state is
// also reachable from the select beside the map, so the map is never the only way to choose.
import { useMemo, useState } from "react";
import { Icon } from "../../components/Icon";
import { Banner } from "../../components/ui";
import { INDIA_REGIONS, INDIA_VIEWBOX, type IndiaRegion, type RegionalGrid } from "../../data/indiaStates";
import { GRID_LABEL } from "../../lib/labels";
import type { GridScenario } from "../../api/types";

const GRID_NAME: Record<RegionalGrid, string> = {
  northern: "Northern grid",
  western: "Western grid",
  southern: "Southern grid",
  eastern: "Eastern grid",
  north_eastern: "North-Eastern grid",
  islands: "Island systems, off the national grid",
};
const GRID_ORDER: RegionalGrid[] = ["northern", "western", "southern", "eastern", "north_eastern", "islands"];

export default function StateMap({ value, onChange, gridScenario }: { value: string | null; onChange: (name: string | null) => void; gridScenario: GridScenario }) {
  const [hover, setHover] = useState<IndiaRegion | null>(null);
  const selected = useMemo(() => INDIA_REGIONS.find((r) => r.name === value) ?? null, [value]);
  // Draw the selected region last so its outline sits on top of its neighbours.
  const ordered = useMemo(() => (selected ? [...INDIA_REGIONS.filter((r) => r !== selected), selected] : INDIA_REGIONS), [selected]);
  const shown = hover ?? selected;

  return (
    <div className="statemap">
      <figure className="statemap-map">
        <svg viewBox={`0 0 ${INDIA_VIEWBOX.w} ${INDIA_VIEWBOX.h}`} role="img" aria-label={`Map of India by state${selected ? `; ${selected.name} selected` : ""}`} onMouseLeave={() => setHover(null)}>
          <defs>
            <pattern id="statemap-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="8" height="8" className="statemap-hatch-bg" />
              <line x1="0" y1="0" x2="0" y2="8" className="statemap-hatch-line" />
            </pattern>
          </defs>
          {ordered.map((r) => (
            <path
              key={r.name}
              d={r.d}
              className="statemap-region"
              data-grid={r.grid}
              data-on={r === selected || undefined}
              data-hover={r === hover || undefined}
              onMouseEnter={() => setHover(r)}
              onClick={() => onChange(r === selected ? null : r.name)}
            >
              <title>{r.name}</title>
            </path>
          ))}
        </svg>
        <figcaption className="statemap-hover" aria-hidden="true">
          {shown ? (
            <>
              <strong>{shown.name}</strong>
              <span>{GRID_NAME[shown.grid]}</span>
            </>
          ) : (
            <span>Click a state or union territory</span>
          )}
        </figcaption>
        <ul className="statemap-legend" aria-label="Regional power grids">
          {GRID_ORDER.map((g) => (
            <li key={g} data-grid={g}>
              <i aria-hidden="true" />
              {g === "islands" ? "Islands, off-grid" : GRID_NAME[g].replace(" grid", "")}
            </li>
          ))}
        </ul>
      </figure>

      <div className="statemap-side">
        <label className="statemap-select">
          <span>State or union territory</span>
          <select className="input" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
            <option value="">All-India (default)</option>
            {INDIA_REGIONS.map((r) => (
              <option key={r.name} value={r.name}>
                {r.name}
              </option>
            ))}
          </select>
        </label>

        <div className="statemap-card" data-grid={selected?.grid}>
          <div className="statemap-card-head">
            <strong>{selected ? selected.name : "All-India"}</strong>
            <span className="small ink-3">{selected ? (selected.kind === "ut" ? "Union territory" : "State") : "Default"}</span>
          </div>
          <dl className="statemap-facts">
            {selected && (
              <div>
                <dt>Regional grid</dt>
                <dd>{GRID_NAME[selected.grid]}</dd>
              </div>
            )}
            <div>
              <dt>Grid factor used</dt>
              <dd>All-India · {GRID_LABEL[gridScenario]}</dd>
            </div>
            <div>
              <dt>State factor</dt>
              <dd>
                <span className="badge badge-neutral">Not sourced yet</span>
              </dd>
            </div>
          </dl>
          {selected?.grid === "islands" ? (
            <Banner tone="warning" title="Not on the national grid.">
              {selected.name} runs on its own island power systems, so the all-India factor does not describe the electricity an EV
              would charge from here.
            </Banner>
          ) : (
            <p className="small ink-2">
              {selected ? (
                <>
                  All five regional grids run as one synchronised national grid, and CEA publishes a single all-India factor. Your choice is
                  saved with the comparison; it changes the result once a state factor is sourced.
                </>
              ) : (
                <>CEA publishes one all-India grid factor. Pick a state to record where the vehicles are driven.</>
              )}
            </p>
          )}
          <div className="statemap-would">
            <span className="small ink-3">A state factor would change</span>
            <ul>
              <li>
                <Icon name="battery" /> EV charging electricity, every kilometre
              </li>
              <li className="ink-3">
                <Icon name="assembly" /> Not manufacturing: that follows where the plant is
              </li>
              <li className="ink-3">
                <Icon name="fuel" /> Not petrol: the tailpipe is the same everywhere
              </li>
            </ul>
          </div>
          {selected && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange(null)}>
              <Icon name="refresh" /> Use all-India
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
