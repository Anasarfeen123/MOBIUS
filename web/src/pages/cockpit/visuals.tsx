/*
  Small explanatory drawings for the setup steps. They show the shape of a choice, never a value:
  every number stays in the records and the Source Inspector.
*/

/** The grid factor over the vehicle's life: flat, declining, or declining faster. Schematic. */
export function GridTrend({ kind }: { kind: "constant" | "switch_to_renewables" | "high_ambition" }) {
  const end = { constant: 14, switch_to_renewables: 26, high_ambition: 36 }[kind];
  const d = kind === "constant" ? `M6 14 L114 14` : `M6 14 C 40 ${14 + end * 0.15}, 70 ${14 + end * 0.75}, 114 ${14 + end * 0.9}`;
  return (
    <svg className="viz viz-grid" viewBox="0 0 120 62" aria-hidden="true" focusable="false">
      <line x1="6" y1="50" x2="114" y2="50" className="viz-axis" />
      <path d={`${d} L114 50 L6 50 Z`} className="viz-area" />
      <path d={d} className="viz-line" />
      <circle cx="6" cy="14" r="2.5" className="viz-dot" />
      <text x="6" y="60" className="viz-label">today</text>
      <text x="114" y="60" textAnchor="end" className="viz-label">end of life</text>
    </svg>
  );
}

/** What is in the tank: the ethanol share of the blend. */
export function BlendGauge({ ethanol }: { ethanol: number }) {
  const h = 40;
  const e = (ethanol / 100) * h;
  return (
    <svg className="viz viz-blend" viewBox="0 0 120 56" aria-hidden="true" focusable="false">
      <rect x="10" y="8" width="26" height={h} rx="5" className="viz-tank" />
      <rect x="10" y={8 + h - e} width="26" height={e} rx={e ? 3 : 0} className="viz-ethanol" />
      <rect x="10" y="8" width="26" height={h - e} className="viz-petrol" rx="5" />
      <text x="46" y="22" className="viz-label strong">{100 - ethanol}% petrol</text>
      <text x="46" y="38" className="viz-label">{ethanol}% ethanol</text>
    </svg>
  );
}

/** Seats filled for an occupancy of n (1 to 5). */
export function Occupants({ n }: { n: number }) {
  return (
    <span className="viz-occupants" aria-hidden="true">
      {[1, 2, 3, 4, 5].map((i) => (
        <svg key={i} viewBox="0 0 24 24" data-on={i <= n}>
          <circle cx="12" cy="7.5" r="3.5" />
          <path d="M5 21v-2.5A5.5 5.5 0 0 1 10.5 13h3a5.5 5.5 0 0 1 5.5 5.5V21" />
        </svg>
      ))}
    </span>
  );
}
