// Landing hero: the cover sheet of the drawing set that the stage sheets below continue.
// The Nexon.ev (rear view, from Tata Motors' owner's manual, redrawn as a pencil sketch) is revealed
// as a plotter would draw it;
// numbered balloons on the car point to three drawing notes (the simulation's illustrative data);
// the seven-stage scale sits under the drawing, and the run's facts fill the title block.
import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { STAGES } from "../../api/types";
import { BrandMark } from "../../components/BrandMark";
import { Icon } from "../../components/Icon";
import { CountingNumber } from "../../components/animate/primitives";
import { STAGE_LABEL } from "../../lib/labels";
import { gaps, PAIR } from "./data";
import { GapTile, GridTile, HashTile } from "./tiles";
import type { AnchorOnScreen } from "./hero3d/sketchScene";

// The 3D car (three.js and the model) loads after the page; the 2D sketch shows until it is ready.
const HeroCar3D = lazy(() => import("./hero3d/HeroCar3D"));
const VIEW: [number, number] = [1118, 736];

const EASE_OUT = [0.16, 1, 0.3, 1] as const;
const PLOT = { delay: 0.35, duration: 1.9, ease: [0.65, 0, 0.35, 1] as const };

/** Drawing units are the image's pixels (1118 × 736). `at` is the part, `ball` the balloon. */
const R = 25;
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
  return `M${ex} ${ey}L${at[0]} ${at[1]}`;
}

export function HeroSheet() {
  const reduce = useReducedMotion();
  const [on, setOn] = useState<number | null>(null);
  const [car3d, setCar3d] = useState<"loading" | "ready" | "failed">("loading");
  const [mount3d, setMount3d] = useState(false);
  const marks = useRef<Record<number, { path: SVGPathElement | null; dot: SVGCircleElement | null; ball: SVGGElement | null }>>({});
  // Each 3D frame moves the dots onto the parts they name, and the balloons travel with them.
  const placeAnchors = useCallback((anchors: AnchorOnScreen[]) => {
    for (const a of anchors) {
      const b = BALLOONS.find((x) => x.n === a.n);
      const m = marks.current[a.n];
      if (!b || !m?.path || !m.dot || !m.ball) continue;
      const at: [number, number] = [a.x * VIEW[0], a.y * VIEW[1]];
      const ball: [number, number] = [at[0] + a.ball[0], at[1] + a.ball[1]];
      m.path.setAttribute("d", leader(at, ball));
      m.ball.setAttribute("transform", `translate(${ball[0] - b.ball[0]} ${ball[1] - b.ball[1]})`);
      m.dot.setAttribute("cx", String(at[0]));
      m.dot.setAttribute("cy", String(at[1]));
      const o = String(0.2 + 0.8 * a.visible);
      m.path.style.opacity = o;
      m.dot.style.opacity = o;
    }
  }, []);
  const after = reduce ? 0 : PLOT.delay + PLOT.duration;
  // The plotter draws the 2D sketch first; the 3D car loads once it has finished and crossfades in.
  useEffect(() => {
    const t = window.setTimeout(() => setMount3d(true), after * 1000);
    return () => window.clearTimeout(t);
  }, [after]);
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
              Trace the <em className="serif">true</em> environmental impact of mobility in India.
            </motion.h1>
            <motion.p {...show(0.25)}>
              A life cycle assessment platform for Indian vehicles where every input opens at its source, and every result says how sure it is.
            </motion.p>
            <motion.div className="hero-actions" {...show(0.38)}>
              <Link className="btn btn-primary btn-lg" to="/app">
                Open the simulation <Icon name="arrowRight" />
              </Link>
              <Link className="btn btn-glass btn-lg" to="/stages">
                How it works
              </Link>
            </motion.div>
          </div>

          <div className="hsheet-drawing">
            <figure
              className="hsheet-art"
              data-3d={car3d}
              aria-label={`Pencil sketch of the ${PAIR[1].name} from the rear, with three numbered notes`}
            >
              <motion.div
                className="hsheet-car"
                aria-hidden="true"
                initial={reduce ? false : { clipPath: "inset(0 100% 0 0)" }}
                animate={{ clipPath: "inset(0 0% 0 0)" }}
                transition={PLOT}
              />
              {!reduce && (
                <motion.i
                  className="hsheet-head"
                  aria-hidden="true"
                  initial={{ left: "0%", opacity: 1 }}
                  animate={{ left: "100%", opacity: [1, 1, 0] }}
                  transition={{ ...PLOT, opacity: { duration: PLOT.duration + 0.2, delay: PLOT.delay, times: [0, 0.9, 1] } }}
                />
              )}
              {mount3d && car3d !== "failed" && (
                <Suspense fallback={null}>
                  <HeroCar3D reduce={!!reduce} onReady={() => setCar3d("ready")} onFail={() => setCar3d("failed")} onAnchors={placeAnchors} />
                </Suspense>
              )}
              <svg className="hsheet-balloons" viewBox="0 0 1118 736" aria-hidden="true">
                {BALLOONS.map((b, i) => {
                  const d = after + i * 0.18;
                  return (
                    <g key={b.n} className="hsheet-balloon" data-on={on === b.n || undefined} onMouseEnter={() => setOn(b.n)} onMouseLeave={() => setOn(null)}>
                      <motion.path
                        ref={(el) => void ((marks.current[b.n] ??= { path: null, dot: null, ball: null }).path = el)}
                        d={leader(b.at, b.ball)}
                        initial={reduce ? false : { pathLength: 0 }}
                        animate={{ pathLength: 1 }}
                        transition={{ duration: 0.45, delay: d, ease: EASE_OUT }}
                      />
                      <motion.circle
                        ref={(el) => void ((marks.current[b.n] ??= { path: null, dot: null, ball: null }).dot = el)}
                        className="hsheet-dot"
                        cx={b.at[0]}
                        cy={b.at[1]}
                        r="7"
                        initial={reduce ? false : { scale: 0 }}
                        animate={{ scale: 1 }}
                        transition={{ duration: 0.3, delay: d + 0.35, ease: EASE_OUT }}
                      />
                      <g ref={(el) => void ((marks.current[b.n] ??= { path: null, dot: null, ball: null }).ball = el)}>
                      <motion.g initial={reduce ? false : { opacity: 0, scale: 0.6 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.4, delay: d, ease: EASE_OUT }} style={{ transformOrigin: `${b.ball[0]}px ${b.ball[1]}px` }}>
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
              <i /> Notes show illustrative data from the simulation ·{" "}
              {car3d === "ready" ? "3D model: Tata Nexon by Nicky Reigns (BlenderKit), drawn as a sketch · drag to turn" : "Sketch after Tata Motors' Nexon.ev owner's manual"}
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
