// The landing page's scroll story, drawn as a set of engineering sheets: one sheet per lifecycle
// stage. The section is tall and its sheet is pinned; scrolling turns the sheets. Each sheet's
// plate is a real, openly licensed photograph of that stage (credits on the plate and in
// public/drive/ATTRIBUTION.md), printed as a duotone in the stage's hue, so colour means stage here
// exactly as it does in the charts. A key plan, a line drawing traced from a public-domain photo
// of a Nexon, marks which part of the car each stage is about. Reduced motion gets a static list.
import { motion, useMotionValueEvent, useReducedMotion, useScroll, useSpring, useTransform, type MotionValue } from "motion/react";
import { useRef, useState } from "react";
import { STAGES, type Stage } from "../../api/types";
import { STAGE_LABEL } from "../../lib/labels";
import { STAGE_TEXT } from "./data";

const N = STAGES.length;
const hue = (s: Stage) => `var(--stage-${s})`;
const pad = (n: number) => String(n).padStart(2, "0");

/** One photograph per stage, with its credit. */
export const PLATE: Record<Stage, { src: string; place: string; author: string; licence: string; page: string; focus: string }> = {
  materials: { src: "/drive/materials.webp", place: "Opencast iron ore mine, India", author: "Pratheep.mn", licence: "CC BY-SA 4.0", page: "https://commons.wikimedia.org/wiki/File:Opencast_iron_ore_mine.jpg", focus: "Body steel, aluminium, glass, copper" },
  components: { src: "/drive/components.webp", place: "Lithium-ion traction battery pack, opened", author: "RudolfSimon", licence: "CC BY-SA 3.0", page: "https://commons.wikimedia.org/wiki/File:Lithium-Ion_Battery_for_BMW_i3_-_Battery_Pack.JPG", focus: "Battery pack, electronics, tyres" },
  assembly: { src: "/drive/assembly.webp", place: "Tata Motors plant, Pune", author: "Rameshng", licence: "CC BY-SA 3.0", page: "https://commons.wikimedia.org/wiki/File:Tata_motors_Pune_plant_1315.jpg", focus: "Body, paint and final assembly" },
  distribution: { src: "/drive/distribution.webp", place: "New cars waiting at an Indian port", author: "KiranSravan", licence: "CC BY-SA 3.0", page: "https://commons.wikimedia.org/wiki/File:Hyundai_Cars_at_the_port.jpg", focus: "The whole car, plant to dealer" },
  use: { src: "/drive/use.webp", place: "Mixed traffic on a Pune road", author: "Ganesh Dhamodkar", licence: "CC BY 4.0", page: "https://commons.wikimedia.org/wiki/File:Mix_of_traffic_on_Pune_roads.jpg", focus: "Fuel or charge, every kilometre" },
  maintenance: { src: "/drive/maintenance.webp", place: "Roadside tyre and puncture shop", author: "Arne Hückelheim", licence: "CC BY-SA 3.0", page: "https://commons.wikimedia.org/wiki/File:PunctureRepairWorkshop.JPG", focus: "Tyres, fluids and wear parts" },
  end_of_life: { src: "/drive/end_of_life.webp", place: "Scrapyard of crushed cars", author: "IFCAR", licence: "Public domain", page: "https://commons.wikimedia.org/wiki/File:Auto_scrapyard_1.jpg", focus: "Every part, recovered or lost" },
};

/** Where each stage points on the key plan, as a share of the drawing's width and height. */
const MARK: Record<Stage, { x: number; y: number; r: number }> = {
  materials: { x: 0.56, y: 0.44, r: 0.2 }, // the body shell
  components: { x: 0.33, y: 0.72, r: 0.12 }, // the floor, where the pack sits
  assembly: { x: 0.52, y: 0.5, r: 0.25 },
  distribution: { x: 0.5, y: 0.52, r: 0.29 },
  use: { x: 0.44, y: 0.81, r: 0.1 }, // the front wheel on the road
  maintenance: { x: 0.08, y: 0.57, r: 0.08 }, // the far wheel: tyres and wear parts
  end_of_life: { x: 0.5, y: 0.5, r: 0.32 },
};

/** 0..1 within stage i, from overall progress p. */
function useStageT(p: MotionValue<number>, i: number) {
  return useTransform(p, [i / N, (i + 1) / N], [0, 1], { clamp: true });
}

function Plate({ p, i, stage }: { p: MotionValue<number>; i: number; stage: Stage }) {
  // Each plate wipes in from the right as its stage begins and settles from a slight zoom.
  const start = Math.max(0, (i - 0.22) / N);
  const end = i / N + 0.01;
  const open = useTransform(p, [start, end], i === 0 ? [0, 0] : [100, 0], { clamp: true });
  const clipPath = useTransform(open, (v) => `inset(0 0 0 ${v}%)`);
  const scale = useTransform(p, [Math.max(0, (i - 0.2) / N), (i + 1) / N], [1.1, 1], { clamp: true });
  return (
    <motion.figure className="plate-photo" style={{ clipPath, zIndex: i + 1, ["--c" as string]: hue(stage) }}>
      <motion.img src={PLATE[stage].src} alt="" loading={i < 2 ? "eager" : "lazy"} decoding="async" style={{ scale }} />
    </motion.figure>
  );
}

function Caption({ p, i, stage }: { p: MotionValue<number>; i: number; stage: Stage }) {
  const t = useStageT(p, i);
  const first = i === 0;
  const last = i === N - 1;
  const opacity = useTransform(t, [0, 0.14, 0.86, 1], [first ? 1 : 0, 1, 1, last ? 1 : 0]);
  const y = useTransform(t, [0, 0.14, 0.86, 1], [first ? 0 : 18, 0, 0, last ? 0 : -18]);
  return (
    <motion.div className="sheet-caption" style={{ opacity, y, ["--c" as string]: hue(stage) }}>
      <h3>{STAGE_LABEL[stage]}</h3>
      <p>{STAGE_TEXT[stage]}</p>
      <dl className="sheet-focus">
        <dt>On the car</dt>
        <dd>{PLATE[stage].focus}</dd>
      </dl>
    </motion.div>
  );
}

function ScaleSeg({ p, i, stage, on, onSelect }: { p: MotionValue<number>; i: number; stage: Stage; on: boolean; onSelect: () => void }) {
  const t = useStageT(p, i);
  return (
    <li style={{ ["--c" as string]: hue(stage) }} data-on={on || undefined}>
      <button type="button" aria-label={`Jump to ${STAGE_LABEL[stage]} stage`} aria-pressed={on} onClick={onSelect}>
        <span className="num" aria-hidden="true">{pad(i + 1)}</span>
        <i aria-hidden="true"><motion.b style={{ scaleX: t }} /></i>
        <em>{STAGE_LABEL[stage]}</em>
      </button>
    </li>
  );
}

function KeyPlan({ stage }: { stage: Stage }) {
  const m = MARK[stage];
  return (
    <figure className="keyplan" aria-hidden="true">
      <div className="keyplan-art">
        <span className="keyplan-car" />
        <motion.span
          className="keyplan-mark"
          initial={false}
          animate={{ left: `${m.x * 100}%`, top: `${m.y * 100}%`, width: `${m.r * 200}%` }}
          transition={{ type: "spring", stiffness: 160, damping: 24 }}
        />
      </div>
      <figcaption>
        <span>Key plan</span>
        <span>Nexon.ev · sketched from Tata Motors' owner's manual</span>
      </figcaption>
    </figure>
  );
}

export function LifecycleDrive() {
  const ref = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start start", "end end"] });
  const p = useSpring(scrollYProgress, { stiffness: 150, damping: 30, mass: 0.4 });
  const [active, setActive] = useState(0);
  useMotionValueEvent(p, "change", (v) => setActive(Math.min(N - 1, Math.max(0, Math.floor(v * N)))));
  const selectStage = (index: number) => {
    const section = ref.current;
    if (!section) return;
    const top = window.scrollY + section.getBoundingClientRect().top;
    const travel = Math.max(0, section.offsetHeight - window.innerHeight);
    window.scrollTo({ top: top + travel * ((index + 0.5) / N), behavior: reduce ? "auto" : "smooth" });
  };
  const stage = STAGES[active];
  const plate = PLATE[stage];

  if (reduce) {
    return (
      <section className="sheets sheets-static" aria-labelledby="sheets-title">
        <h2 id="sheets-title">One car, seven stages</h2>
        <ol>
          {STAGES.map((s, i) => (
            <li key={s} style={{ ["--c" as string]: hue(s) }}>
              <figure className="plate-photo">
                <img src={PLATE[s].src} alt="" loading="lazy" />
              </figure>
              <span className="sheet-no num">
                Sheet {pad(i + 1)} / {pad(N)}
              </span>
              <h3>{STAGE_LABEL[s]}</h3>
              <p>{STAGE_TEXT[s]}</p>
              <a className="plate-credit" href={PLATE[s].page} target="_blank" rel="noreferrer">
                {PLATE[s].place} · {PLATE[s].author}, {PLATE[s].licence}
              </a>
            </li>
          ))}
        </ol>
      </section>
    );
  }

  return (
    <section ref={ref} className="sheets" aria-labelledby="sheets-title" style={{ height: `${N * 85 + 60}vh` }}>
      <div className="sheets-pin" style={{ ["--c" as string]: hue(stage) }}>
        <div className="sheet">
          <header className="sheet-head">
            <h2 id="sheets-title">One car, seven stages</h2>
            <span className="sheet-no num">
              Sheet {pad(active + 1)} / {pad(N)}
            </span>
          </header>

          <div className="sheet-body">
            <div className="sheet-copy">
              <div className="sheet-captions">
                {STAGES.map((s, i) => (
                  <Caption key={s} p={p} i={i} stage={s} />
                ))}
              </div>
              <KeyPlan stage={stage} />
            </div>

            <div className="plate">
              <div className="plate-frame">
                {STAGES.map((s, i) => (
                  <Plate key={s} p={p} i={i} stage={s} />
                ))}
                <span className="plate-tag num">
                  Fig. {pad(active + 1)} · {STAGE_LABEL[stage]}
                </span>
              </div>
              <a className="plate-credit" href={plate.page} target="_blank" rel="noreferrer">
                {plate.place} · Photo {plate.author}, {plate.licence}
              </a>
            </div>
          </div>

          <ol className="sheet-scale" aria-label="Select a lifecycle stage">
            {STAGES.map((s, i) => (
              <ScaleSeg key={s} p={p} i={i} stage={s} on={i === active} onSelect={() => selectStage(i)} />
            ))}
          </ol>
        </div>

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
