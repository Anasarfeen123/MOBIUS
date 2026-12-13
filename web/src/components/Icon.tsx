// Restrained line-icon set (24px grid, 1.6 stroke). Icons support meaning, never decorate.
import type { SVGProps } from "react";

type Shape =
  | string
  | { tag: "circle"; cx: number; cy: number; r: number }
  | { tag: "rect"; x: number; y: number; width: number; height: number; rx?: number };

const ICONS: Record<string, readonly Shape[]> = {
  // vehicles (distinct 24px silhouettes for buttons, fallbacks & badges)
  "2W": [
    { tag: "circle", cx: 5.5, cy: 17, r: 2.5 },
    { tag: "circle", cx: 18.5, cy: 17, r: 2.5 },
    "M8 17h5.5l2.5-6h-4.5",
    "M14.5 6.5h2.5l1.5 8",
    "M6.5 14.5 10 10.5h3",
  ],
  "3W": [
    { tag: "circle", cx: 6, cy: 17.5, r: 2 },
    { tag: "circle", cx: 18, cy: 17.5, r: 2 },
    "M4 15.5V10c0-2.2 1.8-4 4-4h5.5l3 4.5h3a1.5 1.5 0 0 1 1.5 1.5v3.5H4Z",
    "M13 6v5H4",
  ],
  CAR: [
    { tag: "circle", cx: 6.5, cy: 16.5, r: 2 },
    { tag: "circle", cx: 17.5, cy: 16.5, r: 2 },
    "M3 16v-3c0-.7.4-1.3 1-1.6l2-1.1 1.8-3.2c.4-.7 1.1-1.1 1.8-1.1h4.8c.7 0 1.4.4 1.8 1.1L18 10.3l2 1.1c.6.3 1 .9 1 1.6v3",
    "M8.5 16.5h7M6 10.5h12",
  ],
  BUS: [
    { tag: "circle", cx: 7, cy: 18, r: 1.75 },
    { tag: "circle", cx: 17, cy: 18, r: 1.75 },
    { tag: "rect", x: 4, y: 4, width: 16, height: 12.5, rx: 2 },
    "M4 11h16M9.5 4v7M14.5 4v7",
  ],
  LGV: [
    { tag: "circle", cx: 7, cy: 17.5, r: 2 },
    { tag: "circle", cx: 17.5, cy: 17.5, r: 2 },
    "M3 16.5V7h11v9.5M14 10h4l3 3.5v3h-1.5",
    "M9 16.5h6.5",
  ],
  MHGV: [
    { tag: "circle", cx: 5.5, cy: 18, r: 1.8 },
    { tag: "circle", cx: 10.5, cy: 18, r: 1.8 },
    { tag: "circle", cx: 18.5, cy: 18, r: 1.8 },
    "M2.5 16.5V6h12v10.5M14.5 9.5h4.2l2.8 3.5v3.5h-1.2",
    "M12.3 16.5h4.4",
  ],

  // lifecycle stages (distinct semantic icons for all 7 stages)
  materials: [
    "M12 3 4.5 7.3v9.4L12 21l7.5-4.3V7.3Z",
    "M4.5 7.3 12 11.6l7.5-4.3",
    "M12 11.6V21",
  ],
  components: [
    { tag: "rect", x: 7, y: 7, width: 10, height: 10, rx: 1.5 },
    { tag: "rect", x: 10, y: 10, width: 4, height: 4, rx: 0.5 },
    "M9.5 4v3M14.5 4v3M9.5 17v3M14.5 17v3M4 9.5h3M4 14.5h3M17 9.5h3M17 14.5h3",
  ],
  assembly: [
    "M3 20V10l5 3V10l5 3V6.5l3-1.8L18.5 7v13H3Z",
    "M7.5 20v-3.5h3V20",
    "M15 4v1.5",
  ],
  distribution: [
    { tag: "circle", cx: 6, cy: 18, r: 2.2 },
    { tag: "circle", cx: 18, cy: 6, r: 2.2 },
    "M8.2 18H14a4 4 0 0 0 0-8h-4a4 4 0 0 1 0-8h5.8",
    "m13.5 3.8 2.3 2.2-2.3 2.2",
  ],
  use: ["M13 2.8 5.2 13.5h5.8L9.8 21.2l9-10.7h-5.8Z"],
  maintenance: [
    "M14.7 6.3a4 4 0 0 0-5.4 5.1L4 16.7 7.3 20l5.3-5.3a4 4 0 0 0 5.1-5.4l-2.5 2.5-2.4-.6-.6-2.4Z",
  ],
  end_of_life: [
    "M7.5 8.8 10 4.5a2.3 2.3 0 0 1 4 0l1.4 2.4",
    "M16.5 6.3 15.6 7l-.3-2.6",
    "M18.3 12l2.1 3.6a2.3 2.3 0 0 1-2 3.4h-3",
    "M15.4 16.7v2.3l2.3 1.3",
    "M9.4 19H5.6a2.3 2.3 0 0 1-2-3.4L5.2 13",
    "M3.7 14l1.4-.9 1.9 1.8",
  ],

  // navigation
  overview: [
    { tag: "rect", x: 4, y: 4, width: 7, height: 7, rx: 1.5 },
    { tag: "rect", x: 13, y: 4, width: 7, height: 4, rx: 1.2 },
    { tag: "rect", x: 13, y: 10, width: 7, height: 10, rx: 1.5 },
    { tag: "rect", x: 4, y: 13, width: 7, height: 7, rx: 1.5 },
  ],
  assess: [
    "M4 6h8M16 6h4",
    "M4 12h4M12 12h8",
    "M4 18h10M18 18h2",
    { tag: "circle", cx: 14, cy: 6, r: 2 },
    { tag: "circle", cx: 10, cy: 12, r: 2 },
    { tag: "circle", cx: 16, cy: 18, r: 2 },
  ],
  database: [
    "M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3Z",
    "M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6",
    "M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6",
  ],
  methodology: [
    "M4 5.5C4 4.7 4.7 4 5.5 4H11v16H5.5A1.5 1.5 0 0 1 4 18.5Z",
    "M20 5.5c0-.8-.7-1.5-1.5-1.5H13v16h5.5c.8 0 1.5-.7 1.5-1.5Z",
  ],
  compare: ["M4 20V10M10 20V4M16 20v-7M21 20H3"],
  reports: [
    "M6 3h8l4 4v14H6Z",
    "M14 3v4h4M9 12h6M9 16h6",
  ],
  curator: [
    "M12 3 4 6v6c0 4.4 3.4 8.3 8 9 4.6-.7 8-4.6 8-9V6Z",
    "M8.5 12l2.5 2.5L15.5 10",
  ],

  // scenario & domain
  grid: [
    "M12 3v18M6 7h12M7.5 12h9M5 21h14",
    "M8.5 7 6 21M15.5 7 18 21",
  ],
  fuel: [
    "M6 20V5.5A1.5 1.5 0 0 1 7.5 4h6A1.5 1.5 0 0 1 15 5.5V20",
    "M4 20h13",
    "M8 8h5v4H8Z",
    "M15 9h2a1.5 1.5 0 0 1 1.5 1.5V16a1.5 1.5 0 0 0 3 0v-5.5L19.5 8",
  ],
  battery: [
    { tag: "rect", x: 3, y: 7, width: 16, height: 10, rx: 2 },
    "M21 10.5v3",
    "M11.5 9.5 9.5 12h3l-2 2.5",
  ],
  target: [{ tag: "circle", cx: 12, cy: 12, r: 6 }, "M12 2.5V8M12 16v5.5M2.5 12H8M16 12h5.5"],
  hash: ["M9.5 4 7.5 20M16.5 4l-2 16M4 9h16M3 15h16"],

  // ui
  arrowRight: ["M5 12h14M13 6l6 6-6 6"],
  arrowLeft: ["M19 12H5M11 6l-6 6 6 6"],
  check: ["M5 12.5 10 17 19 7"],
  alert: ["M12 4 2.5 20h19Z", "M12 10v4.5M12 17.5v.01"],
  info: [{ tag: "circle", cx: 12, cy: 12, r: 9 }, "M12 11v5.5M12 7.5v.01"],
  x: ["M6 6l12 12M18 6 6 18"],
  external: ["M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"],
  search: [{ tag: "circle", cx: 11, cy: 11, r: 7 }, "m20 20-4-4"],
  play: ["M7 4.5v15l12-7.5Z"],
  refresh: ["M20 11a8 8 0 0 0-14.3-4.9L4 8M4 4v4h4M4 13a8 8 0 0 0 14.3 4.9L20 16M20 20v-4h-4"],
  lock: [{ tag: "rect", x: 6, y: 11, width: 12, height: 9, rx: 1.5 }, "M8.5 11V8a3.5 3.5 0 0 1 7 0v3"],
  leaf: ["M5 19c0-8 5-13 14-14-1 9-6 14-14 14ZM5 19l7-7"],
  layers: ["M12 3 3 8l9 5 9-5ZM3 13l9 5 9-5M3 17.5l9 5 9-5"],
  shield: ["M12 3 4 6v6c0 4.4 3.4 8.3 8 9 4.6-.7 8-4.6 8-9V6Z"],
  bars: ["M5 20v-6M10 20V9M15 20v-9M20 20V5"],
  table: ["M4 5h16v14H4ZM4 10h16M4 15h16M10 5v14"],
  chart: ["M4 19h16M6 15l4-4 3 3 5-6"],
  download: ["M12 4v11M7 10l5 5 5-5M5 20h14"],
  sun: [
    { tag: "circle", cx: 12, cy: 12, r: 4 },
    "M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  ],
  moon: ["M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z"],
  chevron: ["M6 9l6 6 6-6"],
  menu: ["M4 7h16M4 12h16M4 17h10"],
  link: ["M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"],
  flag: ["M5 21V4", "M5 4h11l-2 4 2 4H5"],
  delta: ["M12 4 3 20h18Z"],
} as const;

export type IconName = keyof typeof ICONS;

export function Icon({ name, ...rest }: { name: IconName } & SVGProps<SVGSVGElement>) {
  const shapes = ICONS[name];
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      {shapes.map((shape, index) => {
        if (typeof shape === "string") return <path key={index} d={shape} />;
        if (shape.tag === "circle") return <circle key={index} cx={shape.cx} cy={shape.cy} r={shape.r} />;
        return <rect key={index} x={shape.x} y={shape.y} width={shape.width} height={shape.height} rx={shape.rx} />;
      })}
    </svg>
  );
}
