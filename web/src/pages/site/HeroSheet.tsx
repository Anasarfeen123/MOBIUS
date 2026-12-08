// Landing hero: the cover sheet of the drawing set that the stage sheets below continue.
// A 3D Nexon, drawn as a pencil sketch, fades in as soon as it has loaded;
// numbered balloons on the car point to three drawing notes (the simulation's illustrative data);
// the seven-stage scale sits under the drawing, and the run's facts fill the title block.
import { lazy, Suspense, useCallback, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { STAGES } from "../../api/types";
import { BrandMark } from "../../components/BrandMark";
import { Icon } from "../../components/Icon";
import { CountingNumber } from "../../components/animate/primitives";
import { STAGE_LABEL } from "../../lib/labels";
import { gaps, PAIR } from "./data";
import { GapTile, GridTile, HashTile } from "./tiles";
import { CAR } from "./hero3d/car";
import type { AnchorOnScreen } from "./hero3d/sketchScene";

// three.js is its own chunk; the model is preloaded beside it, so neither waits for the other.
const HeroCar3D = lazy(() => import("./hero3d/HeroCar3D"));
const VIEW: [number, number] = [1118, 736];

const EASE_OUT = [0.16, 1, 0.3, 1] as const;

/** Drawing units: the 1118 × 736 view. Starting positions; each 3D frame moves them. `at` is the part, `ball` the balloon. */
const R = 25;
const DOT = 8;
interface Mark {
  halo: SVGPathElement | null;
  path: SVGPathElement | null;
  dot: SVGCircleElement | null;
  ball: SVGGElement | null;
}
const NO_MARK: Mark = { halo: null, path: null, dot: null, ball: null };
const BALLOONS: { n: 1 | 2 | 3; at: [number, number]; ball: [number, number] }[] = [
  { n: 1, at: [544, 404], ball: [404, 318] }, // the charging flap: electricity from the grid
  { n: 2, at: [522, 604], ball: [380, 712] }, // the rear wheel: driving in the real world
  { n: 3, at: [944, 430], ball: [968, 300] }, // the NEXON.ev badge: this vehicle's hashed run
];

const NOTES: { n: 1 | 2 | 3; label: string; body: ReactNode }[] = [
  { n: 1, label: "A sourced input with its quality labels", body: <GridTile /> },
  { n: 2, label: "An open data gap", body: <GapTile /> },
  { n: 3, label: "A hashed run snapshot", body: <HashTile /> },
];

function leader(at: [number, number], ball: [number, number]) {
  const dx = at[0] - ball[0];
  const dy = at[1] - ball[1];
  const len = Math.hypot(dx, dy);
  const ex = ball[0] + (dx / len) * R;
  const ey = ball[1] + (dy / len) * R;
  return `M${ex} ${ey}L${at[0] - (dx / len) * DOT} ${at[1] - (dy / len) * DOT}`;
}

export function HeroSheet() {
  const reduce = useReducedMotion();
  const [on, setOn] = useState<number | null>(null);
  const [car3d, setCar3d] = useState<"loading" | "ready" | "failed">("loading");
  const marks = useRef<Record<number, Mark>>({});
  // Each 3D frame moves the dots onto the parts they name, and the balloons travel with them.
  const placeAnchors = useCallback((anchors: AnchorOnScreen[]) => {
    for (const a of anchors) {
      const b = BALLOONS.find((x) => x.n === a.n);
      const m = marks.current[a.n];
      if (!b || !m?.path || !m.dot || !m.ball) continue;
      const at: [number, number] = [a.x * VIEW[0], a.y * VIEW[1]];
      const ball: [number, number] = [at[0] + a.ball[0], at[1] + a.ball[1]];
      m.path.setAttribute("d", leader(at, ball));
      m.halo?.setAttribute("d", leader(at, ball));
      m.ball.setAttribute("transform", `translate(${ball[0] - b.ball[0]} ${ball[1] - b.ball[1]})`);
      m.dot.setAttribute("cx", String(at[0]));
      m.dot.setAttribute("cy", String(at[1]));
      const o = String(0.2 + 0.8 * a.visible);
      m.path.style.opacity = o;
      if (m.halo) m.halo.style.opacity = String(a.visible);
      m.dot.style.opacity = o;
    }
  }, []);
  const ready = car3d === "ready";
  const show = (delay: number, y = 12) =>
    reduce
      ? {}
      : { initial: { opacity: 0, y }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.7, delay, ease: EASE_OUT } };

  return (
    <section className="hsheet" aria-labelledby="hero-title">
      <div className="hsheet-frame">
        <div className="hsheet-body">
          <div className="hsheet-copy">
            <motion.h1 id="hero-title" {...show(0.1, 18)}>
              Every kilometre has a <em className="serif">footprint</em>. Every number has a source.
            </motion.h1>
            <motion.p {...show(0.25)}>
              MOBIUS compares Indian vehicles across their complete lifecycle, with transparent data, explicit assumptions and every input traceable to its source.
            </motion.p>
            <motion.div className="hero-actions" {...show(0.38)}>
              <Link className="btn btn-primary btn-lg" to="/app">
                Open the simulation <Icon name="arrowRight" />
              </Link>
              <Link className="btn btn-glass btn-lg" to="/app/database">
                Explore the database
              </Link>
            </motion.div>
          </div>

          <div className="hsheet-drawing" data-3d={car3d}>
            <figure
              className="hsheet-art"
              aria-label="3D pencil sketch of a Tata Nexon from the rear, with three numbered notes"
            >
              <link rel="preload" as="fetch" href={CAR.url} crossOrigin="anonymous" />
              {car3d === "failed" && <img className="hsheet-fallback" src={PAIR[1].photo.tile} alt="Tata Nexon.ev reference image" width={1200} height={675} />}
              {car3d !== "failed" && (
                <Suspense fallback={null}>
                  <HeroCar3D reduce={!!reduce} onReady={() => setCar3d("ready")} onFail={() => setCar3d("failed")} onAnchors={placeAnchors} />
                </Suspense>
              )}
              <svg className="hsheet-balloons" viewBox="0 0 1118 736" aria-hidden="true">
                {BALLOONS.map((b, i) => {
                  const d = reduce ? 0 : 0.5 + i * 0.18; // once the car has faded in
                  return (
                    <g key={b.n} className="hsheet-balloon" data-on={on === b.n || undefined} onMouseEnter={() => setOn(b.n)} onMouseLeave={() => setOn(null)}>
                      {/* The paper-coloured line under the leader clears the car's pencil lines around it. */}
                      {(["halo", "path"] as const).map((line) => (
                        <motion.path
                          key={line}
                          className={line === "halo" ? "hsheet-halo" : undefined}
                          ref={(el) => void ((marks.current[b.n] ??= { ...NO_MARK })[line] = el)}
                          d={leader(b.at, b.ball)}
                          initial={{ pathLength: 0 }}
                          animate={{ pathLength: ready ? 1 : 0 }}
                          transition={{ duration: reduce ? 0 : 0.45, delay: d, ease: EASE_OUT }}
                        />
                      ))}
                      <motion.circle
                        ref={(el) => void ((marks.current[b.n] ??= { ...NO_MARK }).dot = el)}
                        className="hsheet-dot"
                        cx={b.at[0]}
                        cy={b.at[1]}
                        r={DOT}
                        initial={{ scale: 0 }}
                        animate={{ scale: ready ? 1 : 0 }}
                        transition={{ duration: reduce ? 0 : 0.3, delay: reduce ? 0 : d + 0.35, ease: EASE_OUT }}
                      />
                      <g ref={(el) => void ((marks.current[b.n] ??= { ...NO_MARK }).ball = el)}>
                      <motion.g initial={{ opacity: 0, scale: 0.6 }} animate={ready ? { opacity: 1, scale: 1 } : { opacity: 0, scale: 0.6 }} transition={{ duration: reduce ? 0 : 0.4, delay: d, ease: EASE_OUT }} style={{ transformOrigin: `${b.ball[0]}px ${b.ball[1]}px` }}>
                        <circle className="hsheet-ball" cx={b.ball[0]} cy={b.ball[1]} r={R} />
                        <text x={b.ball[0]} y={b.ball[1] + 9}>
                          {b.n}
                        </text>
                      </motion.g>
                      </g>
                    </g>
                  );
                })}
              </svg>
            </figure>

            <ol className="hsheet-scale" aria-label="Lifecycle stages, cradle to grave">
              {STAGES.map((st, i) => (
                <li key={st} style={{ ["--c" as string]: `var(--stage-${st})` }}>
                  <i>
                    <motion.b initial={reduce ? false : { scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.5, delay: 0.6 + i * 0.09, ease: EASE_OUT }} />
                  </i>
                  <span className="num">{String(i + 1).padStart(2, "0")}</span>
                  <em>{STAGE_LABEL[st]}</em>
                </li>
              ))}
            </ol>

            <ol className="hsheet-notes" aria-label="Drawing notes, illustrative data from the simulation">
              {NOTES.map((note, i) => (
                <motion.li
                  key={note.n}
                  aria-label={note.label}
                  data-on={on === note.n || undefined}
                  onMouseEnter={() => setOn(note.n)}
                  onMouseLeave={() => setOn(null)}
                  {...show(0.75 + i * 0.12, 8)}
                >
                  <span className="hsheet-note-n" aria-hidden="true">
                    {note.n}
                  </span>
                  <div className="hsheet-note">{note.body}</div>
                </motion.li>
              ))}
            </ol>
            <span className="hero-mode">
              <i /> Notes show illustrative data from the simulation
              {car3d !== "failed" && " · 3D model: Tata Nexon by Nicky Reigns (BlenderKit), drawn as a sketch · drag to turn"}
            </span>
          </div>
        </div>

        <motion.div className="hsheet-block" {...show(0.5, 0)}>
          <div className="hsheet-block-id">
            <BrandMark size={30} />
            <span>
              <b>MOBIUS</b>
              Life cycle assessment
            </span>
          </div>
          <dl>
            <div>
              <dt>Subject</dt>
              <dd>
                {PAIR[0].name} vs {PAIR[1].name}
              </dd>
            </div>
            <div>
              <dt>Boundary</dt>
              <dd>Cradle to grave · Indian vehicles</dd>
            </div>
            <div>
              <dt>Lifecycle stages</dt>
              <dd className="num">
                <CountingNumber value={STAGES.length} />
              </dd>
            </div>
            <div>
              <dt>Study distance</dt>
              <dd className="num">
                <CountingNumber value={150000} /> km
              </dd>
            </div>
            <div>
              <dt>Open data gaps</dt>
              <dd className="num">
                <CountingNumber value={gaps.length} />, shown
              </dd>
            </div>
            <div>
              <dt>Sheet</dt>
              <dd className="num">00 / 07</dd>
            </div>
          </dl>
        </motion.div>
      </div>
    </section>
  );
}
