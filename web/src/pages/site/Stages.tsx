import { useState } from "react";
import { STAGES, type Stage } from "../../api/types";
import { Icon } from "../../components/Icon";
import { pct, tonnes } from "../../lib/format";
import { STAGE_LABEL } from "../../lib/labels";
import { ev, maxTotal, petrol, ribbon, STAGE_TEXT, useTitle } from "./data";
import { NextPage, PageHero } from "./SiteLayout";
import { PLATE } from "./LifecycleDrive";

export function Stages() {
  useTitle("Stages · MOBIUS");
  const [stage, setStage] = useState<Stage>("use");
  const [lens, setLens] = useState<Stage | null>(null);
  const pick = (st: Stage) => {
    setLens(st);
    setStage(st);
  };
  return (
    <>
      <PageHero title="Seven stages, one loop">
        Cradle to grave, climate change only (GWP100, IPCC AR6). This is the simulation's own ribbon: pick a stage to see what it counts.
      </PageHero>
      <section className="story-body">
        <div className="story-card stage-explorer">
          <div className="home-ribbon" data-lens={lens ?? undefined} onMouseLeave={() => setLens(null)}>
            {ribbon.map(({ v, b, total, name }) => (
              <div key={v.id} className="ribbon-row">
                <span className="who">{name}</span>
                <div className="ribbon-track" role="group" aria-label={`${name} stages`}>
                  {STAGES.map((st) => (
                    <button
                      key={st}
                      type="button"
                      className="ribbon-seg"
                      data-stage={st}
                      aria-pressed={stage === st}
                      data-on={lens === st}
                      aria-label={`${STAGE_LABEL[st]}: ${pct(b.stages[st] / total, 0)} of the lifecycle`}
                      style={{ ["--c" as string]: `var(--stage-${st})`, flex: `0 1 ${(b.stages[st] / maxTotal) * 100}%` }}
                      onClick={() => setStage(st)}
                      onMouseEnter={() => pick(st)}
                      onFocus={() => pick(st)}
                      onBlur={() => setLens(null)}
                    >
                      {b.stages[st] / total >= 0.1 && <span>{pct(b.stages[st] / total, 0)}</span>}
                    </button>
                  ))}
                </div>
                <span className="total">{tonnes(total)} t</span>
              </div>
            ))}
          </div>
          <div className="stage-picker" role="group" aria-label="Lifecycle stages">
            {STAGES.map((st) => (
              <button key={st} type="button" className="stage-pick" aria-pressed={stage === st} onClick={() => setStage(st)} onMouseEnter={() => setLens(st)} onMouseLeave={() => setLens(null)}>
                <span className="icon-chip" aria-hidden="true" style={{ ["--c" as string]: `var(--stage-${st})` }} data-tone="stage">
                  <Icon name={st} />
                </span>
                <span>{STAGE_LABEL[st]}</span>
              </button>
            ))}
          </div>
          <div className="stage-detail" aria-live="polite">
            <div className="stage-detail-head">
              <h2>{STAGE_LABEL[stage]}</h2>
              <div className="stage-detail-shares">
                {[petrol, ev].map((r) => (
                  <span key={r.v.id} className="chip">
                    <span className="swatch" style={{ ["--c" as string]: r === ev ? "var(--series-ev)" : "var(--series-ice)" }} />
                    {r.name} <span className="meta num">{pct(r.b.stages[stage] / r.total, 0)}</span>
                  </span>
                ))}
              </div>
            </div>
            <div className="stage-detail-body">
              <div className="stage-detail-copy">
                <p>{STAGE_TEXT[stage]}</p>
                <p className="stage-detail-focus">
                  <span>On the car</span> {PLATE[stage].focus}
                </p>
                <span className="small ink-3">Stage shares from the illustrative model; not MOBIUS results.</span>
              </div>
              {/* Keyed by stage, so each pick plots its own photograph in. */}
              <figure key={stage} className="stage-figure" style={{ ["--c" as string]: `var(--stage-${stage})` }}>
                <div className="plate-photo">
                  <img src={PLATE[stage].src} alt={PLATE[stage].place} loading="lazy" decoding="async" />
                </div>
                <figcaption>
                  {PLATE[stage].place} ·{" "}
                  <a href={PLATE[stage].page} target="_blank" rel="noreferrer">
                    {PLATE[stage].author}, {PLATE[stage].licence}
                  </a>
                </figcaption>
              </figure>
            </div>
          </div>
        </div>
      </section>
      <NextPage current="/stages" />
    </>
  );
}
