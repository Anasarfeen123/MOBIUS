/*
  Side-view line drawings, one per body type, for vehicles that have no photograph: representative and
  sector-average entries (a "Representative Hatchback" or "PSI-2025/NITI Van" is not one real model, so a
  photo of any model would claim more than the record says). Drawn in the same ink as the drawing sheets,
  facing right, on a 240 x 120 plate with the ground at y = 104. Wheels are filled with the plate colour so
  they sit in front of the body line.
*/

type Wheel = [cx: number, r: number];
/** `open`: a frame drawing (two-wheelers, the e-rickshaw), so the body path is not filled. */
type Sketch = {
  body: string;
  detail?: string;
  wheels: Wheel[];
  cy?: number;
  open?: boolean;
};

const CAR_CY = 90;
const SKETCHES: Record<string, Sketch> = {
  hatchback: {
    body: "M24 90 V72 Q26 62 42 60 L74 57 L98 38 Q104 34 114 34 H168 Q176 34 182 44 L194 62 Q212 64 216 72 V90 Z",
    detail:
      "M80 57 L100 41 H134 V57 Z M140 41 H166 Q172 41 176 48 L182 57 H140 Z M30 76 H40 M206 70 H214",
    wheels: [
      [64, 14],
      [180, 14],
    ],
  },
  sedan: {
    body: "M16 90 V74 Q18 64 34 62 L68 58 L94 38 Q100 34 110 34 H150 Q160 34 168 42 L184 58 L214 62 Q224 64 224 74 V90 Z",
    detail:
      "M76 58 L96 41 H126 V58 Z M132 41 H150 Q158 41 164 48 L172 58 H132 Z M22 78 H32 M214 72 H222",
    wheels: [
      [58, 14],
      [190, 14],
    ],
  },
  compactSuv: {
    body: "M22 90 V66 Q24 56 40 54 L70 52 L90 32 Q94 28 104 28 H170 Q180 28 184 38 L192 54 Q214 56 218 66 V90 Z",
    detail:
      "M78 52 L94 35 H128 V52 Z M134 35 H168 Q176 35 178 42 L182 52 H134 Z M90 24 H176",
    wheels: [
      [62, 16],
      [180, 16],
    ],
  },
  suv: {
    body: "M14 90 V62 Q16 52 32 50 L64 48 L84 28 Q88 24 98 24 H196 Q206 24 210 34 L214 50 Q226 54 226 64 V90 Z",
    detail:
      "M72 48 L88 31 H124 V48 Z M130 31 H160 V48 H130 Z M166 31 H196 Q202 31 204 38 L206 48 H166 Z M88 20 H200",
    wheels: [
      [58, 17],
      [190, 17],
    ],
  },
  muv: {
    body: "M12 90 V66 Q14 56 30 54 L58 52 L82 30 Q86 26 96 26 H204 Q214 26 218 36 L222 54 Q228 58 228 68 V90 Z",
    detail:
      "M66 52 L86 33 H118 V52 Z M124 33 H160 V52 H124 Z M166 33 H204 Q210 33 212 40 L214 52 H166 Z",
    wheels: [
      [56, 15],
      [194, 15],
    ],
  },
  pickup: {
    body: "M12 90 V60 Q14 52 26 50 L48 48 L64 26 Q68 22 76 22 H118 Q124 22 124 28 V56 H224 Q228 56 228 60 V90 Z",
    detail: "M54 48 L68 29 H116 V48 Z M124 56 V90 M132 64 H220",
    wheels: [
      [52, 15],
      [190, 15],
    ],
  },
  van: {
    body: "M12 90 V56 Q14 46 22 40 L40 22 Q44 18 52 18 H222 Q228 18 228 24 V90 Z",
    detail: "M28 46 L44 26 H70 V46 Z M78 24 V84 M150 24 V84",
    wheels: [
      [50, 14],
      [196, 14],
    ],
  },
  miniTruck: {
    body: "M20 90 V52 Q22 40 34 38 H78 Q84 38 84 44 V60 H222 V90 Z",
    detail:
      "M28 52 V46 Q30 42 36 42 H72 V52 Z M84 60 V48 H222 V60 M120 48 V60 M160 48 V60 M200 48 V60",
    wheels: [
      [50, 13],
      [190, 13],
    ],
  },
  cityBus: {
    body: "M8 90 V24 Q8 14 18 14 H220 Q232 14 232 26 V90 Z",
    detail:
      "M34 24 H222 V48 H34 Z M70 24 V48 M106 24 V48 M142 24 V48 M178 24 V48 M14 28 H28 V86 H14 Z",
    wheels: [
      [54, 15],
      [186, 15],
    ],
  },
  coach: {
    body: "M8 90 V30 Q10 12 30 12 H222 Q232 12 232 24 V90 Z",
    detail:
      "M30 22 H224 V44 H30 Z M74 22 V44 M118 22 V44 M162 22 V44 M30 66 H224",
    wheels: [
      [56, 15],
      [188, 15],
    ],
  },
  minibus: {
    body: "M30 90 V30 Q30 18 44 18 H200 Q212 18 214 30 L222 60 V90 Z",
    detail:
      "M40 28 H190 V50 H40 Z M80 28 V50 M120 28 V50 M160 28 V50 M196 28 L204 50",
    wheels: [
      [66, 14],
      [184, 14],
    ],
  },
  schoolBus: {
    body: "M8 90 V22 Q8 14 16 14 H184 Q192 14 192 22 V50 H220 Q230 50 230 60 V90 Z",
    detail:
      "M24 24 H184 V44 H24 Z M56 24 V44 M88 24 V44 M120 24 V44 M152 24 V44 M14 62 H186",
    wheels: [
      [50, 14],
      [198, 14],
    ],
  },
  rigidTruck: {
    body: "M8 86 V20 H162 V86 Z M168 90 V36 Q168 30 174 30 H210 Q220 30 224 42 L230 58 V90 Z",
    detail: "M176 38 H208 Q214 38 216 46 L220 56 H176 Z M8 90 H230",
    wheels: [
      [44, 14],
      [76, 14],
      [204, 14],
    ],
  },
  tipper: {
    body: "M10 82 L22 32 H152 L160 82 Z M168 90 V36 Q168 30 174 30 H210 Q220 30 224 42 L230 58 V90 Z",
    detail:
      "M176 38 H208 Q214 38 216 46 L220 56 H176 Z M8 90 H230 M40 32 L48 82 M130 32 L126 82",
    wheels: [
      [42, 14],
      [74, 14],
      [204, 14],
    ],
  },
  tractor: {
    body: "M4 84 V22 H174 V84 Z M180 90 V32 Q180 26 188 26 H212 Q222 26 226 40 L232 58 V90 Z",
    detail: "M188 34 H210 Q216 34 218 42 L222 54 H188 Z M4 88 H232",
    wheels: [
      [24, 12],
      [50, 12],
      [150, 12],
      [208, 12],
    ],
  },
  scooter: {
    body: "M56 88 Q48 66 70 60 H118 Q132 60 134 72 L136 82 H156 L178 30 M174 30 Q164 58 176 88",
    detail:
      "M64 54 Q66 46 80 46 H120 Q128 46 128 52 Q128 56 120 56 H72 Q64 56 64 54 Z M168 28 L190 25",
    wheels: [
      [68, 15],
      [178, 15],
    ],
    cy: 88,
    open: true,
  },
  motorcycle: {
    body: "M56 84 L98 58 H140 L184 84 M184 84 L168 34 M164 32 L184 26",
    detail:
      "M100 52 Q104 40 124 40 H144 Q150 40 150 48 L146 58 H100 Z M70 52 H104 Q106 48 100 46 H78 Q68 46 70 52 Z M106 62 H138 V78 H114 Z",
    wheels: [
      [56, 20],
      [184, 20],
    ],
    cy: 84,
    open: true,
  },
  moped: {
    body: "M58 86 L84 62 H150 L180 86 M150 62 L170 30 M164 28 L184 24 M84 62 V40",
    detail:
      "M72 38 H104 Q106 34 100 32 H78 Q70 32 72 38 Z M110 60 H140 V76 H114 Z",
    wheels: [
      [60, 16],
      [180, 16],
    ],
    cy: 86,
    open: true,
  },
  auto: {
    body: "M40 88 V40 Q40 18 66 16 H146 Q168 16 176 34 L188 66 Q192 76 192 88 Z",
    detail:
      "M150 22 Q164 24 170 36 L176 54 H150 Z M58 36 H140 V70 H58 Z M40 74 H58",
    wheels: [
      [76, 14],
      [186, 12],
    ],
    cy: 90,
  },
  autoGoods: {
    body: "M12 84 V36 H118 V84 Z M124 88 V40 Q124 20 144 20 H162 Q180 22 186 40 L194 88 Z",
    detail: "M150 26 Q166 28 172 40 L178 56 H150 Z M12 60 H118",
    wheels: [
      [58, 14],
      [184, 12],
    ],
  },
  eRickshaw: {
    body: "M30 26 H176 M36 26 V86 M100 26 V70 M168 26 Q182 30 186 46 L194 86 M36 70 H186",
    detail: "M52 56 H96 V70 H52 Z M104 58 H140 V70",
    wheels: [
      [70, 14],
      [184, 12],
    ],
    open: true,
  },
  eCart: {
    body: "M12 84 V60 H120 V84 Z M126 88 V40 Q126 26 140 24 H168 Q182 26 188 44 L194 88 Z",
    detail:
      "M12 60 V44 M40 60 V44 M68 60 V44 M96 60 V44 M120 60 V44 M12 44 H120 M150 30 Q166 32 172 44 L176 56 H150 Z",
    wheels: [
      [54, 13],
      [184, 12],
    ],
  },
};

/** Subcategory code → drawing. Unknown codes fall back by segment prefix. */
const BY_SUBCATEGORY: Record<string, keyof typeof SKETCHES> = {
  "2W_SCOOTER": "scooter",
  "2W_LOWSPEED_E": "scooter",
  "2W_MOTORCYCLE": "motorcycle",
  "2W_MOPED": "moped",
  "3W_PASSENGER": "auto",
  "3W_GOODS": "autoGoods",
  "3W_ERICKSHAW": "eRickshaw",
  "3W_ECART": "eCart",
  CAR_HATCHBACK: "hatchback",
  CAR_SEDAN: "sedan",
  CAR_COMPACT_SUV: "compactSuv",
  CAR_SUV: "suv",
  CAR_MUV: "muv",
  LGV_PICKUP: "pickup",
  LGV_VAN: "van",
  LGV_ECARGO: "miniTruck",
  BUS_CITY: "cityBus",
  BUS_COACH: "coach",
  BUS_MINI: "minibus",
  BUS_SCHOOL: "schoolBus",
  MHGV_RIGID: "rigidTruck",
  MHGV_TIPPER: "tipper",
  MHGV_TRACTOR: "tractor",
};
const BY_SEGMENT: Record<string, keyof typeof SKETCHES> = {
  "2W": "scooter",
  "3W": "auto",
  CAR: "hatchback",
  LGV: "van",
  BUS: "cityBus",
  MHGV: "rigidTruck",
};

export function sketchFor(subcategory: string): keyof typeof SKETCHES {
  return (
    BY_SUBCATEGORY[subcategory] ??
    BY_SEGMENT[subcategory.split("_")[0]] ??
    "hatchback"
  );
}

/** A plate-sized line drawing of the body type. Decorative: the caption beside it names the vehicle. */
export function VehicleSketch({
  subcategory,
  className,
}: {
  subcategory: string;
  className?: string;
}) {
  const key = sketchFor(subcategory);
  const s = SKETCHES[key];
  const cy = s.cy ?? CAR_CY;
  return (
    <svg
      className={`vehicle-sketch ${className ?? ""}`}
      viewBox="0 0 240 120"
      aria-hidden="true"
      data-sketch={key}
      focusable="false"
    >
      <line
        className="vehicle-sketch-ground"
        x1="0"
        x2="240"
        y1={cy + (s.wheels[0][1] ?? 14)}
        y2={cy + (s.wheels[0][1] ?? 14)}
      />
      <path
        className="vehicle-sketch-body"
        d={s.body}
        pathLength={1}
        data-open={s.open || undefined}
      />
      {s.detail && <path className="vehicle-sketch-detail" d={s.detail} />}
      {s.wheels.map(([cx, r]) => (
        <g key={cx} className="vehicle-sketch-wheel">
          <circle cx={cx} cy={cy} r={r} />
          <circle cx={cx} cy={cy} r={r * 0.42} />
        </g>
      ))}
    </svg>
  );
}
