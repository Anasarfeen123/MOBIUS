// The landing page's scroll story: one car through its seven lifecycle stages.
// The section is tall and its scene is pinned; scrolling drives the world past the car, so each
// stage's landscape slides in behind it while the car is built, driven, serviced and recycled.
// Everything is drawn here (no stock art); stage hues are the chart's stage hues, so colour means
// the same thing on the landing page as in the simulation. Reduced motion gets a static list.
import { motion, useMotionValueEvent, useReducedMotion, useScroll, useSpring, useTransform, type MotionValue } from "motion/react";
import { useRef, useState, type ReactNode } from "react";
import { STAGES, type Stage } from "../../api/types";
import { STAGE_LABEL } from "../../lib/labels";
import { STAGE_TEXT } from "./data";

const N = STAGES.length;
const W = 1600; // one stage of world, in scene units
const hue = (s: Stage) => `var(--stage-${s})`;

/** 0..1 within stage i, from overall progress p. */
function useStageT(p: MotionValue<number>, i: number) {
  return useTransform(p, [i / N, (i + 1) / N], [0, 1], { clamp: true });
}

/* ---------------------------------------------------------------- the car */

function Car({ p }: { p: MotionValue<number> }) {
  // Materials: the outline draws. Components: battery cells light. Assembly: the body fills.
  const draw = useTransform(p, [0, 0.12], [1, 0]);
  const cells = useTransform(p, [1 / N, 2 / N], [0, 8]);
  const pack = useTransform(p, [0.85 / N, 1.1 / N], [0, 1]);
  const fill = useTransform(p, [2 / N, 2.8 / N], [0, 1]);
  const glass = useTransform(p, [2.4 / N, 3 / N], [0, 1]);
  const lights = useTransform(p, [2.8 / N, 3 / N, 6.3 / N, 6.5 / N], [0, 1, 1, 0]);
  // End of life: panels drift apart and fade as the loop forms.
  const apart = useTransform(p, [6.15 / N, 6.85 / N], [0, 1], { clamp: true });
  const roofY = useTransform(apart, [0, 1], [0, -70]);
  const frontX = useTransform(apart, [0, 1], [0, 90]);
  const rearX = useTransform(apart, [0, 1], [0, -90]);
  const fade = useTransform(apart, [0.4, 1], [1, 0]);
  // Wheels turn with distance; a small bounce while driving.
  const spin = useTransform(p, [0, 1], [0, 360 * 22]);
  const bounce = useTransform(p, (v) => (v > 3 / N && v < 6 / N ? Math.sin(v * 900) * 1.6 : 0));
  const [lit, setLit] = useState(0);
  useMotionValueEvent(cells, "change", (v) => setLit(Math.round(v)));

  return (
    <motion.g style={{ y: bounce }}>
      <ellipse cx="260" cy="176" rx="232" ry="10" className="car-shadow" />
      <motion.g style={{ opacity: fade }}>
        {/* battery pack under the floor */}
        <motion.g className="car-battery" style={{ opacity: pack }}>
          <rect x="150" y="128" width="222" height="20" rx="5" />
          {Array.from({ length: 8 }, (_, i) => (
            <rect key={i} x={157 + i * 26.5} y="132" width="22" height="12" rx="2.5" className={i < lit ? "cell on" : "cell"} />
          ))}
        </motion.g>
        {/* rear section */}
        <motion.path style={{ x: rearX, fillOpacity: fill, strokeDashoffset: draw }} pathLength={1} strokeDasharray="1 1" className="car-body" d="M34 150 L34 120 Q36 102 58 98 L128 92 L150 92 L150 150 Z" />
        {/* cabin and roof */}
        <motion.g style={{ y: roofY }}>
          <motion.path style={{ fillOpacity: fill, strokeDashoffset: draw }} pathLength={1} strokeDasharray="1 1" className="car-body" d="M128 92 Q160 62 200 54 L332 50 Q376 52 404 82 L404 92 L128 92 Z" />
          <motion.path style={{ opacity: glass }} className="car-glass" d="M160 88 Q180 68 206 62 L262 60 L262 88 Z M272 60 L326 60 Q356 62 380 88 L272 88 Z" />
          <motion.path style={{ strokeDashoffset: draw }} pathLength={1} strokeDasharray="1 1" className="car-line" d="M196 52 L340 48" />
        </motion.g>
        {/* middle: doors */}
        <motion.path style={{ fillOpacity: fill, strokeDashoffset: draw }} pathLength={1} strokeDasharray="1 1" className="car-body" d="M150 92 L404 92 L404 150 L150 150 Z" />
        <motion.path style={{ opacity: glass }} className="car-line" d="M266 94 L266 146 M190 116 L210 116 M300 116 L320 116" />
        {/* front section */}
        <motion.path style={{ x: frontX, fillOpacity: fill, strokeDashoffset: draw }} pathLength={1} strokeDasharray="1 1" className="car-body" d="M404 82 L446 94 Q482 100 490 120 L492 150 L404 150 Z" />
        <motion.path style={{ x: frontX, opacity: lights }} className="car-light" d="M470 104 L488 108 L488 116 L466 114 Z" />
        <motion.path style={{ x: rearX, opacity: lights }} className="car-tail" d="M36 108 L48 106 L48 118 L36 118 Z" />
      </motion.g>
      {/* wheels */}
      {[132, 404].map((cx) => (
        <motion.g key={cx} style={{ opacity: fade }}>
          <g transform={`translate(${cx} 150)`}>
            <circle r="31" className="car-tyre" />
            <circle r="24" className="car-rim" />
            <motion.g style={{ rotate: spin }}>
              <circle r="17" className="car-hub" />
              {[0, 72, 144, 216, 288].map((a) => (
                <line key={a} x1="0" y1="0" x2={15 * Math.cos((a * Math.PI) / 180)} y2={15 * Math.sin((a * Math.PI) / 180)} className="car-spoke" />
              ))}
              <circle r="4" className="car-cap" />
            </motion.g>
          </g>
        </motion.g>
      ))}
    </motion.g>
  );
}

/* ---------------------------------------------------------------- one prop per stage */

function Prop({ stage, children }: { stage: Stage; children: ReactNode }) {
  return (
    <g className="prop" style={{ ["--c" as string]: hue(stage) }}>
      {children}
    </g>
  );
}

const PROPS: Record<Stage, ReactNode> = {
  materials: (
    <Prop stage="materials">
      {/* headframe over a mine shaft, ore heaps, conveyor */}
      <path className="ps" d="M-230 300 L-170 70 L-110 300 M-205 200 L-135 200 M-190 140 L-150 140" />
      <circle className="ps pf" cx="-170" cy="70" r="26" />
      <path className="pf" d="M-60 300 L20 210 L110 300 Z" />
      <path className="pf soft" d="M60 300 L150 230 L250 300 Z" />
      <path className="ps" d="M120 250 L300 150 M120 262 L300 162" />
      {[0, 1, 2, 3].map((i) => (
        <rect key={i} className="pf" x={150 + i * 38} y={226 - i * 21} width="16" height="10" rx="2" />
      ))}
    </Prop>
  ),
  components: (
    <Prop stage="components">
      {/* sawtooth-roof cell plant with a stack, cells on a line */}
      <path className="pf soft" d="M-260 300 L-260 170 L-200 120 L-200 170 L-140 120 L-140 170 L-80 120 L-80 170 L-20 120 L-20 300 Z" />
      <path className="ps" d="M-260 300 L-260 170 L-200 120 L-200 170 L-140 120 L-140 170 L-80 120 L-80 170 L-20 120 L-20 300" />
      <rect className="ps pf" x="20" y="60" width="26" height="240" />
      {[0, 1, 2, 3, 4].map((i) => (
        <g key={i}>
          <rect className="ps" x={80 + i * 44} y="236" width="30" height="50" rx="5" />
          <rect className="pf" x={86 + i * 44} y={250 - (i % 3) * 6} width="18" height={30 + (i % 3) * 6} rx="2" />
        </g>
      ))}
    </Prop>
  ),
  assembly: (
    <Prop stage="assembly">
      {/* gantry with two robot arms */}
      <path className="ps" d="M-280 300 L-280 60 L260 60 L260 300 M-280 80 L260 80" />
      <path className="ps thick" d="M-150 80 L-150 140 L-90 190 L-40 170" />
      <circle className="pf" cx="-150" cy="140" r="9" />
      <circle className="pf" cx="-90" cy="190" r="9" />
      <path className="ps thick" d="M130 80 L130 130 L70 180 L20 160" />
      <circle className="pf" cx="130" cy="130" r="9" />
      <circle className="pf" cx="70" cy="180" r="9" />
      <path className="pf soft" d="M-40 170 l-14 -8 l4 18 Z M20 160 l14 -8 l-4 18 Z" />
    </Prop>
  ),
  distribution: (
    <Prop stage="distribution">
      {/* port crane over stacked containers */}
      <path className="ps" d="M-200 300 L-160 40 L-120 300 M-182 160 L-138 160 M-170 40 L170 40 M100 40 L100 120" />
      <rect className="ps pf" x="80" y="120" width="44" height="22" rx="2" />
      {[0, 1, 2].map((r) =>
        [0, 1, 2, 3].map((c) => (
          <rect key={`${r}${c}`} className={(r + c) % 2 ? "pf" : "pf soft"} x={-60 + c * 66} y={274 - r * 26} width="60" height="22" rx="2" />
        )),
      )}
    </Prop>
  ),
  use: (
    <Prop stage="use">
      {/* skyline, streetlights, a fuel pump and a charger side by side */}
      <path className="pf soft" d="M-300 300 L-300 150 L-240 150 L-240 110 L-180 110 L-180 170 L-130 170 L-130 90 L-70 90 L-70 300 Z" />
      <path className="pf soft" d="M120 300 L120 130 L170 130 L170 170 L230 170 L230 100 L290 100 L290 300 Z" />
      <path className="ps" d="M-20 300 L-20 150 L10 150 M70 300 L70 150 L100 150" />
      <circle className="pf" cx="14" cy="152" r="6" />
      <circle className="pf" cx="104" cy="152" r="6" />
      <rect className="ps pf" x="-230" y="226" width="34" height="74" rx="5" />
      <path className="ps" d="M-196 240 q20 0 20 24 v20" />
      <rect className="ps" x="170" y="222" width="30" height="78" rx="6" />
      <path className="pf" d="M188 236 l-8 18 h8 l-6 16 l14 -22 h-8 l6 -12 Z" />
    </Prop>
  ),
  maintenance: (
    <Prop stage="maintenance">
      {/* workshop with an open bay, a tyre stack and a wrench */}
      <path className="pf soft" d="M-280 300 L-280 140 L-130 80 L20 140 L20 300 Z" />
      <path className="ps" d="M-280 300 L-280 140 L-130 80 L20 140 L20 300 M-220 300 L-220 190 L-40 190 L-40 300" />
      {[0, 1, 2].map((i) => (
        <ellipse key={i} className="ps pf" cx="110" cy={286 - i * 26} rx="44" ry="13" />
      ))}
      <path className="ps thick" d="M210 140 L270 260" />
      <path className="ps" d="M196 126 a22 22 0 1 0 30 6 l-10 10 l-8 -4 l-2 -8 Z" />
    </Prop>
  ),
  end_of_life: (
    <Prop stage="end_of_life">
      {/* scrap heap and a crusher; the loop itself is drawn over the scene */}
      <path className="pf soft" d="M-300 300 L-250 230 L-200 250 L-150 200 L-90 240 L-40 300 Z" />
      <path className="ps" d="M-280 300 L-250 230 L-200 250 L-150 200 L-90 240 L-60 300" />
      <rect className="ps pf" x="140" y="140" width="120" height="160" rx="8" />
      <path className="ps thick" d="M160 180 L240 180 M160 210 L240 210" />
    </Prop>
  ),
};

/* ---------------------------------------------------------------- the scene */

function Scene({ p }: { p: MotionValue<number> }) {
  // The world strip moves left as you scroll; far and near layers move at different speeds.
  const worldX = useTransform(p, [0, 1], [0, -(N - 1) * W]);
  const farX = useTransform(p, [0, 1], [0, -(N - 1) * W * 0.25]);
  const roadDash = useTransform(p, [0, 1], [0, -(N - 1) * W * 1.4]);
  // The sun crosses the sky once over the whole life.
  const sun = useTransform(p, [0, 1], [120, 420]);
  const loop = useTransform(p, [6.4 / N, 6.95 / N], [0, 1], { clamp: true });
  const loopOpacity = useTransform(p, [6.3 / N, 6.5 / N], [0, 1]);

  return (
    <svg className="drive-scene" viewBox="0 0 1600 820" preserveAspectRatio="xMidYMax slice" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id="drive-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" className="sky-top" />
          <stop offset="1" className="sky-bottom" />
        </linearGradient>
        <radialGradient id="drive-sun">
          <stop offset="0" className="sun-core" />
          <stop offset="1" className="sun-edge" />
        </radialGradient>
      </defs>
      <rect width="1600" height="820" fill="url(#drive-sky)" />
      <motion.circle cx="1260" r="150" style={{ cy: sun }} fill="url(#drive-sun)" />
      <g transform="translate(0 260)">
      {/* far hills, slow */}
      <motion.g style={{ x: farX }} className="far">
        {Array.from({ length: 6 }, (_, i) => (
          <path key={i} d={`M${i * 1200 - 200} 430 Q${i * 1200 + 200} 300 ${i * 1200 + 600} 410 T${i * 1200 + 1400} 420 L${i * 1200 + 1400} 560 L${i * 1200 - 200} 560 Z`} />
        ))}
      </motion.g>
      {/* each stage's landscape, one stage width apart */}
      <motion.g style={{ x: worldX }}>
        {STAGES.map((s, i) => (
          <g key={s} transform={`translate(${i * W + 1080} 170)`}>
            {PROPS[s]}
          </g>
        ))}
      </motion.g>
      {/* road */}
      <rect className="road" x="0" y="472" width="1600" height="88" />
      <motion.line className="road-dash" x1="0" y1="516" x2="1600" y2="516" style={{ strokeDashoffset: roadDash }} />
      {/* the car, fixed in the frame */}
      <g transform="translate(520 300) scale(1.05)">
        <Car p={p} />
      </g>
      {/* the loop the parts return to */}
      <motion.g style={{ opacity: loopOpacity }} transform="translate(800 250)">
        <motion.path className="loop" style={{ pathLength: loop }} d="M-150 0 C-150 -90 -40 -90 0 0 C40 90 150 90 150 0 C150 -90 40 -90 0 0 C-40 90 -150 90 -150 0 Z" />
      </motion.g>
      </g>
    </svg>
  );
}

function StageCaption({ p, i, stage }: { p: MotionValue<number>; i: number; stage: Stage }) {
  const t = useStageT(p, i);
  const first = i === 0;
  const last = i === N - 1;
  const opacity = useTransform(t, [0, 0.12, 0.85, 1], [first ? 1 : 0, 1, 1, last ? 1 : 0]);
  const y = useTransform(t, [0, 0.12, 0.85, 1], [first ? 0 : 24, 0, 0, last ? 0 : -24]);
  const blur = useTransform(t, [0, 0.12, 0.85, 1], [first ? 0 : 8, 0, 0, last ? 0 : 8], { clamp: true });
  const filter = useTransform(blur, (b) => `blur(${b}px)`);
  return (
    <motion.div className="drive-caption" style={{ opacity, y, filter, ["--c" as string]: hue(stage) }}>
      <span className="drive-count num">
        Stage {i + 1} of {N}
      </span>
      <h3>{STAGE_LABEL[stage]}</h3>
      <p>{STAGE_TEXT[stage]}</p>
    </motion.div>
  );
}

function Ribbon({ p }: { p: MotionValue<number> }) {
  return (
    <ol className="drive-ribbon" aria-hidden="true">
      {STAGES.map((s, i) => (
        <RibbonSeg key={s} p={p} i={i} stage={s} />
      ))}
    </ol>
  );
}

function RibbonSeg({ p, i, stage }: { p: MotionValue<number>; i: number; stage: Stage }) {
  const t = useStageT(p, i);
  return (
    <li style={{ ["--c" as string]: hue(stage) }}>
      <motion.i style={{ scaleX: t }} />
      <span>{STAGE_LABEL[stage]}</span>
    </li>
  );
}

export function LifecycleDrive() {
  const ref = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end end"] });
  const p = useSpring(scrollYProgress, { stiffness: 140, damping: 28, mass: 0.4 });

  if (reduce) {
    return (
      <section className="drive drive-static" aria-labelledby="drive-title">
        <h2 id="drive-title">
          One car, <em className="serif">seven</em> stages
        </h2>
        <ol>
          {STAGES.map((s, i) => (
            <li key={s} style={{ ["--c" as string]: hue(s) }}>
              <span className="drive-count num">
                Stage {i + 1} of {N}
              </span>
              <h3>{STAGE_LABEL[s]}</h3>
              <p>{STAGE_TEXT[s]}</p>
            </li>
          ))}
        </ol>
      </section>
    );
  }

  return (
    <section ref={ref} className="drive" aria-labelledby="drive-title" style={{ height: `${N * 90 + 60}vh` }}>
      <div className="drive-pin">
        <Scene p={p} />
        <div className="drive-copy">
          <h2 id="drive-title">
            One car, <em className="serif">seven</em> stages
          </h2>
          <div className="drive-captions">
            {STAGES.map((s, i) => (
              <StageCaption key={s} p={p} i={i} stage={s} />
            ))}
          </div>
        </div>
        <Ribbon p={p} />
        {/* the same content for assistive tech, in reading order */}
        <ol className="sr-only">
          {STAGES.map((s) => (
            <li key={s}>
              {STAGE_LABEL[s]}: {STAGE_TEXT[s]}
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- the pair */

export function PairReveal({ pair }: { pair: readonly { key: string; name: string; spec: string; photo: { tile: string; reference: string; source: string; licence: string }; series: string }[] }) {
  const ref = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "center center"] });
  const p = useSpring(scrollYProgress, { stiffness: 120, damping: 26 });
  const leftX = useTransform(p, [0, 1], reduce ? ["0%", "0%"] : ["-18%", "0%"]);
  const rightX = useTransform(p, [0, 1], reduce ? ["0%", "0%"] : ["18%", "0%"]);
  const clipL = useTransform(p, [0, 1], reduce ? ["inset(0% 0% 0% 0% round 22px)", "inset(0% 0% 0% 0% round 22px)"] : ["inset(10% 60% 10% 0% round 22px)", "inset(0% 0% 0% 0% round 22px)"]);
  const clipR = useTransform(p, [0, 1], reduce ? ["inset(0% 0% 0% 0% round 22px)", "inset(0% 0% 0% 0% round 22px)"] : ["inset(10% 0% 10% 60% round 22px)", "inset(0% 0% 0% 0% round 22px)"]);
  const zoom = useTransform(p, [0, 1], reduce ? [1, 1] : [1.25, 1]);
  const vs = useTransform(p, [0.6, 1], [0, 1]);
  const xs = [leftX, rightX];
  const clips = [clipL, clipR];

  return (
    <section ref={ref} className="pair" aria-labelledby="pair-title">
      <div className="section-head">
        <h2 id="pair-title">
          Same body, <em className="serif">two</em> powertrains
        </h2>
        <p>The first pair MOBIUS calculates: Tata Nexon petrol against the Nexon.ev, each from its own sourced inputs.</p>
      </div>
      <div className="pair-stage">
        {pair.map((c, i) => (
          <motion.figure key={c.key} className="pair-card" style={{ x: xs[i], clipPath: clips[i], ["--c" as string]: c.series }}>
            <motion.img src={c.photo.tile} alt={`${c.name}, reference photo`} width={1200} height={675} style={{ scale: zoom }} />
            <figcaption>
              <strong>{c.name}</strong>
              <span>{c.spec}</span>
              <a href={c.photo.source} target="_blank" rel="noreferrer">
                {c.photo.reference} · {c.photo.licence}
              </a>
            </figcaption>
          </motion.figure>
        ))}
        <motion.span className="pair-vs" style={{ opacity: vs, scale: vs }} aria-hidden="true">
          vs
        </motion.span>
      </div>
    </section>
  );
}
