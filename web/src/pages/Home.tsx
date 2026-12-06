import { lazy, Suspense, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { STAGES } from "../api/types";
import { Icon } from "../components/Icon";
import { QualityBadges } from "../components/ui";
import { pct, tonnes } from "../lib/format";
import { useTheme } from "../lib/theme";
import { STAGE_LABEL } from "../lib/labels";
import { evGridUse, gaps, grid, PAIR, ribbon, useTitle } from "./site/data";
import { Audiences, LabelDeck, Methods, RunSteps } from "./site/sections";
import { LifecycleDrive, PairReveal } from "./site/LifecycleDrive";
import { GapTile, GridTile, HashTile } from "./site/tiles";
import { CountingNumber, Reveal } from "../components/animate/primitives";

const DitherImage = lazy(() => import("@/components/ui/dither-image"));

/**
 * Darkest to lightest, per theme. The photo's sky lands on the end that equals the page ground:
 * inverted in light (sky → ground #eef0ed), straight in dark (sky → ground #0b0e0c).
 */
/**
 * Darkest to lightest: a duotone print in brand greens, positive in both themes so the picture reads
 * as a photograph. Light prints on sand; dark prints on forest.
 */
const HERO_PALETTE: Record<"light" | "dark", [string, string, string, string]> = {
  // ink, Prussian blue, marigold, paper: a two-ink print, not a green wash
  light: ["#16140f", "#284a7e", "#e3a73b", "#f6f2e8"],
  dark: ["#0b0c0e", "#24406e", "#d6a140", "#efe8d8"],
};

const CARDS: { id: string; label: string; node: ReactNode }[] = [
  { id: "grid", label: "A sourced input with its quality labels", node: <GridTile /> },
  { id: "gap", label: "An open data gap", node: <GapTile /> },
  { id: "hash", label: "A hashed run snapshot", node: <HashTile /> },
];

function Hero() {
  const palette = HERO_PALETTE[useTheme()];
  return (
    <section className="dhero" aria-labelledby="hero-title">
      <div className="dhero-copy">
        <Reveal onMount delay={0.05} className="dhero-eyebrow">
          <img src="/brand/mark-64.png" alt="" width={22} height={22} />
          Cradle to grave · Indian vehicles
        </Reveal>
        <Reveal onMount delay={0.15} as="div">
          <h1 id="hero-title">
            Trace the <em className="serif">true</em> environmental impact of mobility in India.
          </h1>
        </Reveal>
        <Reveal onMount delay={0.3} as="p">
          A life cycle assessment platform for Indian vehicles where every input opens at its source, and every result says how sure it is.
        </Reveal>
        <Reveal onMount delay={0.42} className="hero-actions">
          <Link className="btn btn-primary btn-lg" to="/app">
            Open the simulation <Icon name="arrowRight" />
          </Link>
          <Link className="btn btn-glass btn-lg" to="/stages">
            How it works
          </Link>
        </Reveal>
        <Reveal onMount delay={0.52} as="ul" className="dhero-stats" aria-label="What a run covers">
          <li>
            <strong>
              <CountingNumber value={STAGES.length} />
            </strong>
            lifecycle stages
          </li>
          <li>
            <strong>
              <CountingNumber value={150000} />
            </strong>
            km study distance
          </li>
          <li>
            <strong>
              <CountingNumber value={gaps.length} />
            </strong>
            open data gaps, shown
          </li>
        </Reveal>
      </div>
      <Reveal onMount delay={0.2} y={0} blur={10} className="dhero-media">
        <figure className="dhero-print">
          <Suspense fallback={null}>
            <DitherImage src="/hero/car-park.jpg" palette={palette} pixel={2} steps={6} contrast={1.12} lift={0.02} />
          </Suspense>
          <figcaption>
            <span>Every car here has a lifecycle footprint</span>
            <a href="https://unsplash.com/photos/qLxdAoLB_co" target="_blank" rel="noreferrer">
              Photo: Arjun Myanger, Unsplash
            </a>
          </figcaption>
        </figure>
        <ul className="dhero-cards" aria-label="A slice of the simulation, illustrative data">
          {CARDS.map((c, i) => (
            <Reveal key={c.id} as="li" onMount delay={0.55 + i * 0.12} x={-20} y={0} className="dhero-card" aria-label={c.label}>
              {c.node}
            </Reveal>
          ))}
        </ul>
        <span className="hero-mode">
          <i /> Cards show illustrative data from the simulation
        </span>
      </Reveal>
    </section>
  );
}

function BentoCard({
  to,
  title,
  text,
  cta,
  className,
  children,
}: {
  to: string;
  title: string;
  text: string;
  cta: string;
  className: string;
  children: ReactNode;
}) {
  return (
    <Link to={to} className={`bento-card dither-dots ${className}`}>
      <div className="bento-vignette" aria-hidden="true">
        {children}
      </div>
      <div className="bento-copy">
        <h3>{title}</h3>
        <p>{text}</p>
        <span className="bento-cta">
          {cta} <Icon name="arrowRight" />
        </span>
      </div>
    </Link>
  );
}

function Bento() {
  return (
    <section className="bento-section" aria-labelledby="bento-title">
      <div className="section-head">
        <h2 id="bento-title">
          Built to be <em className="serif">checked</em>
        </h2>
        <p>Three short pages explain what MOBIUS calculates, where each number comes from, and what is still missing.</p>
      </div>
      <div className="bento">
        <BentoCard
          to="/stages"
          className="bento-stages"
          title="Seven stages, one loop"
          text="Cradle to grave, from steel and battery cells to Indian scrapping, on the simulation's own chart."
          cta="Explore the stages"
        >
          <div className="v-ribbon">
            {ribbon.map(({ v, b, total, name }) => (
              <div key={v.id} className="v-ribbon-row">
                <span>{name}</span>
                <span className="v-ribbon-track">
                  {STAGES.map((st) => (
                    <i key={st} style={{ flex: b.stages[st], ["--c" as string]: `var(--stage-${st})` }}>
                      {b.stages[st] / total >= 0.14 && pct(b.stages[st] / total, 0)}
                    </i>
                  ))}
                </span>
                <span className="num">{tonnes(total)} t</span>
              </div>
            ))}
            <div className="v-legend">
              {STAGES.map((st) => (
                <span key={st}>
                  <i style={{ ["--c" as string]: `var(--stage-${st})` }} />
                  {STAGE_LABEL[st]}
                </span>
              ))}
            </div>
          </div>
        </BentoCard>
        <BentoCard
          to="/provenance"
          className="bento-trace"
          title="Every number traced"
          text="What a source published, what the team interpreted and what the engine calculated, recorded as three states."
          cta="Follow one number"
        >
          <ol className="v-trace">
            <li>
              <span className="v-trace-k">Published</span>
              <span className="v-trace-v num">
                {grid.base} <small>{grid.unit}</small>
              </span>
              <span className="v-trace-s">{grid.source?.publisher}</span>
            </li>
            <li>
              <span className="v-trace-k">Interpreted</span>
              <QualityBadges quality={grid.quality} />
            </li>
            <li>
              <span className="v-trace-k">Calculated</span>
              <span className="v-trace-v num">
                {tonnes(evGridUse)} <small>t CO2, Nexon.ev use</small>
              </span>
            </li>
          </ol>
        </BentoCard>
        <BentoCard
          to="/study"
          className="bento-study"
          title="Nexon petrol vs Nexon.ev"
          text="The first comparison MOBIUS calculates and validates, over 150,000 km."
          cta="See the study"
        >
          <div className="v-pair">
            {PAIR.map((c) => (
              <img key={c.key} src={c.photo.tile} alt="" width={1200} height={675} />
            ))}
          </div>
        </BentoCard>
        <BentoCard
          to="/study#gaps"
          className="bento-gaps"
          title="Missing data stays missing"
          text={`${gaps.length} inputs for the Nexon pair have no source yet. The simulation blocks official runs until they do.`}
          cta="See what is open"
        >
          <ul className="v-gaps">
            {gaps.slice(0, 3).map((g) => (
              <li key={g.code}>
                <span className="v-gap-label">{g.label}</span>
                <span className="v-gap-input">
                  <span>No source</span>
                  {g.unit && <small>{g.unit}</small>}
                </span>
                <span className="badge badge-source_required">
                  <i /> SOURCE REQUIRED
                </span>
              </li>
            ))}
          </ul>
        </BentoCard>
      </div>
    </section>
  );
}

export function Home() {
  useTitle("MOBIUS · India-specific vehicle life cycle assessment");
  return (
    <>
      <Hero />
      <LifecycleDrive />
      <PairReveal pair={PAIR} />
      <Bento />
      <RunSteps />
      <LabelDeck />
      <Audiences />
      <Methods />
      <section className="closing">
        <h2>
          Ask the simulation when an EV is <em className="serif">cleaner</em>.
        </h2>
        <p>Pick the pair, set India-specific assumptions, and see how much of the answer rests on proxies or open gaps.</p>
        <Link className="btn btn-primary btn-lg" to="/app">
          Open the simulation <Icon name="arrowRight" />
        </Link>
      </section>
    </>
  );
}
