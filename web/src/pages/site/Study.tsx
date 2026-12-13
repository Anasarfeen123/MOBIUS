import { STAGE_LABEL } from "../../lib/labels";
import { gaps, useTitle } from "./data";
import { NextPage, PageHero } from "./SiteLayout";
import { VehicleTile } from "./tiles";

export function Study() {
  useTitle("Study · MOBIUS");
  return (
    <>
      <PageHero title="Nexon petrol vs Nexon.ev">
        The first comparison MOBIUS calculates and validates, over 150,000 km. No lifecycle total is quoted until all seven stages run on pinned inputs and pass checks V1–V18.
      </PageHero>
      <section className="story-body">
        <div className="study-pair">
          <VehicleTile which="ICE_PETROL" />
          <span className="study-vs" aria-hidden="true">
            vs
          </span>
          <VehicleTile which="BEV" />
        </div>
      </section>
      <section className="story-body" id="gaps" aria-labelledby="gaps-title">
        <div className="section-head">
          <h2 id="gaps-title">Missing data stays missing</h2>
          <p>These inputs for the pair have no source yet. The simulation blocks official runs until each one is sourced.</p>
        </div>
        <ul className="story-card open-gaps">
          {gaps.map((g) => (
            <li key={g.code}>
              <span className="badge badge-source_required">
                <i /> SOURCE REQUIRED
              </span>
              <div>
                <strong>{g.label}</strong>
                <span>{g.reason}</span>
              </div>
              <span className="open-gap-stage">{g.stage === "parameter" ? "Parameter" : g.stage === "scenario" ? "Scenario" : STAGE_LABEL[g.stage]}</span>
            </li>
          ))}
        </ul>
      </section>
      <NextPage current="/study" />
    </>
  );
}
