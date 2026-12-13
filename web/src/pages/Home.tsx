import { type ReactNode } from "react";
import { Link } from "react-router-dom";
import { STAGES } from "../api/types";
import { Icon } from "../components/Icon";
import { QualityBadges } from "../components/ui";
import { pct, tonnes } from "../lib/format";
import { STAGE_LABEL } from "../lib/labels";
import { evGridUse, gaps, grid, PAIR, ribbon, useTitle } from "./site/data";
import { Audiences, LabelDeck, Methods, RunSteps } from "./site/sections";
import { LifecycleDrive, PairReveal } from "./site/LifecycleDrive";
import { HeroSheet } from "./site/HeroSheet";
import { FleetWall } from "./site/FleetWall";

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
      <HeroSheet />
      <LifecycleDrive />
      <PairReveal pair={PAIR} />
      <FleetWall />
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
