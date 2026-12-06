// Landing hero: the cover sheet of the drawing set that the stage sheets below continue.
// The Nexon.ev (rear view, from Tata Motors' owner's manual) is revealed as a plotter would draw it;
// numbered balloons on the car point to three drawing notes (the simulation's illustrative data);
// the seven-stage scale sits under the drawing, and the run's facts fill the title block.
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { STAGES } from "../../api/types";
import { BrandMark } from "../../components/BrandMark";
import { Icon } from "../../components/Icon";
import { CountingNumber } from "../../components/animate/primitives";
import { STAGE_LABEL } from "../../lib/labels";
import { gaps, PAIR } from "./data";
import { GapTile, GridTile, HashTile } from "./tiles";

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
  const after = reduce ? 0 : PLOT.delay + PLOT.duration;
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
            <figure className="hsheet-art" aria-label={`Illustration of the ${PAIR[1].name} from the rear, with three numbered notes`}>
              <motion.img
                className="hsheet-car"
                src="/drive/nexon-ev-rear.webp"
                alt=""
                width={1118}
                height={736}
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
              <svg className="hsheet-balloons" viewBox="0 0 1118 736" aria-hidden="true">
                {BALLOONS.map((b, i) => {
                  const d = after + i * 0.18;
                  return (
                    <g key={b.n} className="hsheet-balloon" data-on={on === b.n || undefined} onMouseEnter={() => setOn(b.n)} onMouseLeave={() => setOn(null)}>
                      <motion.path
                        d={leader(b.at, b.ball)}
                        initial={reduce ? false : { pathLength: 0 }}
                        animate={{ pathLength: 1 }}
                        transition={{ duration: 0.45, delay: d, ease: EASE_OUT }}
                      />
                      <motion.circle
                        className="hsheet-dot"
                        cx={b.at[0]}
                        cy={b.at[1]}
                        r="7"
                        initial={reduce ? false : { scale: 0 }}
                        animate={{ scale: 1 }}
                        transition={{ duration: 0.3, delay: d + 0.35, ease: EASE_OUT }}
                      />
                      <motion.g initial={reduce ? false : { opacity: 0, scale: 0.6 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.4, delay: d, ease: EASE_OUT }} style={{ transformOrigin: `${b.ball[0]}px ${b.ball[1]}px` }}>
                        <circle className="hsheet-ball" cx={b.ball[0]} cy={b.ball[1]} r={R} />
                        <text x={b.ball[0]} y={b.ball[1] + 9}>
                          {b.n}
                        </text>
                      </motion.g>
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
              <i /> Notes show illustrative data from the simulation · Illustration: Tata Motors, Nexon.ev owner's manual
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
