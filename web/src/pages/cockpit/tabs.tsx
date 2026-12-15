import { lazy, Suspense, useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { InfoTip, Term } from "../../components/Tip";
import { BlendGauge, GridTrend, Occupants } from "./visuals";
import { motion } from "motion/react";
import { AutoHeight } from "../../components/animate/primitives";
import type { Ar6Edition, GridScenario, HydrogenPathway, ParameterDef } from "../../api/types";
import { Icon, type IconName } from "../../components/Icon";
import { ListSkeleton, SkeletonRegion, TableSkeleton } from "../../components/Skeleton";
import { Banner, ErrorState, Range, Switch } from "../../components/ui";
import { DEFAULT_SCENARIO, useAssessment } from "../../context/AssessmentContext";
import { Bone } from "../../components/Skeleton";

const StateMap = lazy(() => import("./StateMap"));
import { AR6_EDITION_LABEL, FUEL_BOUNDARY_LABEL, GRID_LABEL } from "../../lib/labels";
import { GROUPS, uniqueGaps, useBaselineGaps } from "./params";
import { GapRow, ParamRow } from "./rows";
import type { Simulation } from "./useSimulation";
import { VehicleStep } from "./VehicleStep";
import { BatteryReplacementControl } from "./BatteryReplacementControl";

/** Shared head for every setup tab: what this step decides, in one sentence. */
function TabHead({ title, lede, aside }: { title: string; lede: ReactNode; aside?: ReactNode }) {
  return (
    <header className="tab-head">
      <div>
        {/* Focus target after step navigation; -1 keeps it out of the tab order. */}
        <h2 tabIndex={-1}>{title}</h2>
        <p>{lede}</p>
      </div>
      {aside}
    </header>
  );
}

// ------------------------------------------------------------------ 1 · Vehicles
export function VehiclesTab() {
  return (
    <section className="tab-panel" aria-label="Vehicles">
      <TabHead
        title="Which vehicles are you comparing?"
        lede={
          <>
            Pick a <Term k="segment">segment</Term> and body type, then up to two vehicles.
          </>
        }
      />
      <VehicleStep />
    </section>
  );
}

// ------------------------------------------------------------------ 2 · Scenario
const GRID_TEXT: Record<Exclude<GridScenario, "user_defined">, string> = {
  constant: "Today's grid for the whole life. Base case.",
  switch_to_renewables: "The grid gets cleaner each year.",
  high_ambition: "The grid gets cleaner faster.",
};

const GRID_ICON: Record<Exclude<GridScenario, "user_defined">, IconName> = {
  constant: "grid",
  switch_to_renewables: "leaf",
  high_ambition: "use",
};

function moveRadio(e: KeyboardEvent<HTMLButtonElement>) {
  const delta = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
  if (delta === undefined) return;
  const group = e.currentTarget.closest('[role="radiogroup"]');
  const options = group ? Array.from(group.querySelectorAll<HTMLButtonElement>('button[role="radio"]')) : [];
  if (options.length < 2) return;
  e.preventDefault();
  const current = options.indexOf(e.currentTarget);
  const next = options[(current + delta + options.length) % options.length];
  next.focus();
  next.click();
}

function ChoiceCard({ on, disabled, title, text, onClick, icon, visual, tag, hue }: { on: boolean; disabled?: boolean; title: string; text: string; onClick: () => void; icon?: IconName; visual?: ReactNode; tag?: string; hue?: string }) {
  return (
    <button type="button" role="radio" aria-checked={on} disabled={disabled} tabIndex={on ? 0 : -1} className="choice-card" data-hue={hue} onClick={onClick} onKeyDown={moveRadio}>
      <span className="choice-top">
        {icon && <Icon name={icon} />}
        <strong>{title}</strong>
        <span className="radio-dot" aria-hidden="true" />
      </span>
      {visual && <span className="choice-visual">{visual}</span>}
      <span className="choice-text">{text}</span>
      {tag && <span className="choice-tag">{tag}</span>}
    </button>
  );
}

/** One decision: a short heading, a tip with the detail, and the control. */
function Decision({ title, tip, tipLabel, sub, children }: { title: ReactNode; tip?: ReactNode; tipLabel?: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="decision">
      <div className="decision-label">
        <h3>
          {title}
          {tip && <InfoTip label={tipLabel ?? "More about this choice"}>{tip}</InfoTip>}
        </h3>
        {sub && <p>{sub}</p>}
      </div>
      {children}
    </div>
  );
}

export function ScenarioTab({ sim }: { sim: Simulation }) {
  const { state, updateScenario, pts } = sim;
  const { state: assessment, setRegion } = useAssessment();
  const s = state.scenario;
  const cast = sim.researchScenario && sim.params.find((p) => p.code === "cast_al_recycled_share" && p.status === "sourced");
  const castOverride = s.overrides.cast_al_recycled_share;
  const fuelMode = s.fuel_boundary_mode ?? "legacy_ttw";
  const scenarioChanges = sim.switchChanges + Number(castOverride !== undefined);
  const selectedFcevs = sim.variants.filter((v) => v.powertrain_code === "FCEV");
  const passengerOnly = selectedFcevs.every((v) => v.subcategory_code.startsWith("CAR_"));
  return (
    <section className="tab-panel" aria-label="Scenario">
      <TabHead
        title="Under which conditions?"
        lede={
          <>
            These settings apply to both vehicles. Defaults are the <Term k="base_case">base case</Term>.
          </>
        }
        aside={
          scenarioChanges > 0 ? (
            <div className="tab-head-aside">
              <span className="small ink-3 num">
                {scenarioChanges} change{scenarioChanges === 1 ? "" : "s"} from base
              </span>
              <button className="btn btn-ghost btn-sm" onClick={() => {
                updateScenario({ grid_scenario: DEFAULT_SCENARIO.grid_scenario, blend: sim.defaultBlend, full_chain: false,
                  fuel_boundary_mode: undefined, ar6_edition: undefined, validation_mode: undefined,
                  hydrogen_pathway: undefined, battery_replacement: 0, occupancy: 1 });
                sim.setOverride("cast_al_recycled_share", null);
              }}>
                <Icon name="refresh" /> Back to base case
              </button>
            </div>
          ) : undefined
        }
      />
      <Decision
        title={<>Grid over the vehicle's life</>}
        sub={<>The <Term k="grid_factor">grid factor</Term> is the largest driver of the EV result.</>}
        tipLabel="About the grid scenarios"
        tip={
          <>
            Constant holds the latest CEA factor (V22.0, FY 2025-26) for the whole vehicle life. The two declining scenarios are
            illustrative until the CEA NEP trajectory is sourced; their names follow the ITF tool, for comparability.
          </>
        }
      >
        <div className="choice-grid" role="radiogroup" aria-label="Grid scenario">
          {(["constant", "switch_to_renewables", "high_ambition"] as const).map((g) => {
            const gridNeedsHackathon =
              g !== "constant" &&
              sim.researchScenario &&
              s.validation_mode !== "HACKATHON" &&
              (pts.has("BEV") || pts.has("PHEV"));
            return (
              <ChoiceCard
                key={g}
                icon={GRID_ICON[g]}
                on={s.grid_scenario === g}
                disabled={gridNeedsHackathon && s.validation_mode === "RESEARCH"}
                title={GRID_LABEL[g]}
                text={GRID_TEXT[g]}
                hue="elec"
                visual={<GridTrend kind={g} />}
                tag={
                  g === "constant"
                    ? "CEA V22.0 · FY 2025-26"
                    : gridNeedsHackathon
                      ? "Illustrative · requires Hackathon mode"
                      : "Illustrative trajectory"
                }
                onClick={() => updateScenario({ grid_scenario: g })}
              />
            );
          })}
        </div>
      </Decision>
      <Decision
        title={<>Where is it driven?</>}
        sub={<>Pick a state on the map. The grid factor stays all-India until a state factor is sourced.</>}
        tipLabel="About state grid factors"
        tip={
          <>
            CEA's CO2 database publishes one all-India grid factor; no state-level factor is in the MOBIUS database yet. The map is shaded by
            regional power grid. Your choice is saved with this comparison and shown in the summary, and it does not change any run.
            Boundaries: DataMeet India community, CC BY 4.0.
          </>
        }
      >
        <Suspense fallback={<Bone w="100%" h={420} r={14} />}>
          <StateMap value={assessment.region} onChange={setRegion} gridScenario={s.grid_scenario} />
        </Suspense>
      </Decision>
      {sim.researchScenario ? (
        <Decision title="Fuel and electricity boundary" sub="Use the same boundary for both vehicles in a comparison.">
          <div className="stack">
            <div className="choice-grid" role="radiogroup" aria-label="Fuel and electricity boundary">
              {([
                ["legacy_ttw", "Tailpipe fuel combustion and electricity generation."],
                ["e0_full_chain_research", "Fossil petrol/diesel WTT and the electricity supply chain."],
                ["e20_full_chain_research", "Ethanol-blended petrol and the electricity supply chain."],
              ] as const).map(([value, description]) => {
                const e0Ok = [...pts].every((pt) =>
                  ["BEV", "ICE_PETROL", "ICE_DIESEL", "HEV", "FFV", "PHEV"].includes(pt),
                );
                const e20Ok = [...pts].every((pt) => ["BEV", "ICE_PETROL"].includes(pt));
                const disabled =
                  (value === "e0_full_chain_research" && !e0Ok) ||
                  (value === "e20_full_chain_research" && !e20Ok);
                const tag =
                  value === "e0_full_chain_research" && !e0Ok
                    ? "Unavailable for selected fuel"
                    : value === "e20_full_chain_research" && !e20Ok
                      ? "Petrol / BEV only"
                      : undefined;
                return (
                  <ChoiceCard key={value} icon="fuel" hue="fuel" on={fuelMode === value} disabled={disabled}
                    title={FUEL_BOUNDARY_LABEL[value]} text={description} tag={tag}
                    onClick={() => updateScenario({ fuel_boundary_mode: value,
                      blend: value === "e20_full_chain_research" ? "E20" : "E0",
                      full_chain: value !== "legacy_ttw", ar6_edition: value === "legacy_ttw" ? undefined : (s.ar6_edition ?? "2021") })} />
                );
              })}
            </div>
            {s.full_chain && selectedFcevs.length > 0 && (
              <div className="stack">
                <p className="small ink-3">Comparative full-chain mode is unavailable for FCEV. Hydrogen WTT emissions are modeled separately through its supply pathway.</p>
                <button type="button" className="btn btn-glass btn-sm" onClick={() => updateScenario({
                  full_chain: false, fuel_boundary_mode: "legacy_ttw", blend: "E0", ar6_edition: undefined,
                })}>Turn full chain off</button>
              </div>
            )}
            {s.full_chain && <>
              <label>AR6 edition for grid gases{" "}<select className="input" value={s.ar6_edition ?? "2021"}
                onChange={(e) => updateScenario({ ar6_edition: e.target.value as Ar6Edition })}>
                {Object.entries(AR6_EDITION_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select></label>
              <p className="small ink-3">Full-chain research uses mixed GWP bases. This choice applies to specific grid gas factors.</p>
            </>}
          </div>
        </Decision>
      ) : sim.illustrativeScenario && pts.has("ICE_PETROL") ? (
        <Decision
          title={<Term k="ethanol_blend">Ethanol blend</Term>}
          sub={<>Only fossil carbon counts at the tailpipe.</>}
          tipLabel="About ethanol blends"
          tip={
            <>
              E20 is the reference fuel: MoPNG S.O. 860(E), up to 20% ethanol, RON 95, from 1 April 2026. E10 is the earlier blend, for
              comparison with older studies; E0 is a reference point only. Ethanol's combustion CO2 is biogenic, so only the petrol share
              counts at the tailpipe.
            </>
          }
        >
          <div className="choice-grid" role="radiogroup" aria-label="Ethanol blend">
            {([
              ["E20", "E20 · reference", "The fuel sold from 1 April 2026.", 20, "MoPNG S.O. 860(E)"],
              ["E10", "E10", "The earlier blend, to compare with older studies.", 10, undefined],
              ["E0", "E0", "Pure petrol, as a reference point.", 0, undefined],
            ] as const).map(([v, t, d, e, tag]) => (
              <ChoiceCard key={v} icon="fuel" hue="fuel" on={s.blend === v} title={t} text={d} visual={<BlendGauge ethanol={e} />} tag={tag} onClick={() => updateScenario({ blend: v })} />
            ))}
          </div>
        </Decision>
      ) : pts.has("ICE_PETROL") && (
        <Decision title="Fuel boundary" sub="E0 operational benchmark. E0 and E20 full-chain options require an eligible research dataset." />
      )}
      {sim.researchScenario && (
        <Decision title="Calculation validation" sub="Choose explicitly whether to allow documented hackathon estimates. This does not grant publication eligibility.">
          <label>Validation mode{" "}<select className="input" value={s.validation_mode ?? ""}
            onChange={(e) => updateScenario({
              validation_mode: e.target.value === "HACKATHON" ? "HACKATHON" : e.target.value === "RESEARCH" ? "RESEARCH" : undefined,
              hydrogen_pathway: undefined,
            })}>
            <option value="">Deployment default</option>
            <option value="RESEARCH">Research validation</option>
            <option value="HACKATHON">Hackathon · conditional estimates</option>
          </select></label>
        </Decision>
      )}
      {sim.researchScenario && selectedFcevs.length > 0 && s.validation_mode !== "HACKATHON" && (
        <Decision title="Hydrogen supply pathway" sub="Modeled hydrogen pathways require explicit Hackathon validation in this preview.">
          <button type="button" className="btn btn-glass btn-sm" onClick={() => updateScenario({ validation_mode: "HACKATHON" })}>
            Select Hackathon validation
          </button>
        </Decision>
      )}
      {sim.researchScenario && selectedFcevs.length > 0 && s.validation_mode === "HACKATHON" && (
        <Decision title="Hydrogen supply pathway" sub="Choose a modeled Indian literature scenario, not a measured pilot fuel supply. No pathway is selected automatically.">
          <div className="stack">
            <label>Hydrogen pathway{" "}<select className="input" value={s.hydrogen_pathway ?? ""}
              onChange={(e) => updateScenario({ hydrogen_pathway: e.target.value === "" ? undefined : e.target.value as HydrogenPathway })}>
              <option value="">Select explicitly</option>
              <option value="green">Green hydrogen</option>
              <option value="grey">Grey hydrogen</option>
              {passengerOnly && <option value="blue">Blue hydrogen</option>}
            </select></label>
            {!passengerOnly && <p className="small ink-3">Blue hydrogen is not registered for the selected heavy-duty category.</p>}
            {s.user_assumptions.includes("h2_wtt_kg_co2e_per_kg") && (
              <p className="small ink-3">Clear the manual hydrogen emissions assumption before selecting a literature pathway.</p>
            )}
          </div>
        </Decision>
      )}
      {cast && <Decision title="Cast-aluminium recycled share" sub="Sensitivity for cast aluminium only. The factor GWP basis is unconfirmed.">
        <div className="stack">
          <label>Secondary cast aluminium{" "}<select className="input" value={castOverride ?? ""}
            onChange={(e) => sim.setOverride(cast.code, e.target.value === "" ? null : Number(e.target.value))}>
            <option value="">Dataset baseline{cast.base == null ? "" : ` (${cast.base * 100}% secondary)`}</option>
            <option value={0} disabled={(cast.low !== null && 0 < cast.low) || (cast.high !== null && 0 > cast.high)}>0% secondary · 100% primary</option>
            <option value={0.5} disabled={(cast.low !== null && 0.5 < cast.low) || (cast.high !== null && 0.5 > cast.high)}>50% secondary · 50% primary</option>
            <option value={0.8} disabled={(cast.low !== null && 0.8 < cast.low) || (cast.high !== null && 0.8 > cast.high)}>80% secondary · 20% primary</option>
            <option value={1} disabled={(cast.low !== null && 1 < cast.low) || (cast.high !== null && 1 > cast.high)}>100% secondary · 0% primary</option>
          </select></label>
        </div>
      </Decision>}
      {(sim.illustrativeScenario || pts.has("BEV")) && <Decision title={sim.illustrativeScenario ? "Boundary and battery" : "Battery"}>
        <div className="toggle-list">
          {sim.illustrativeScenario && <div className="toggle-row">
            <div>
              <strong>
                <Term k="full_chain">Full chain</Term>
              </strong>
              <span>Adds fuel and electricity supply-chain emissions.</span>
              {s.full_chain ? (
                <span className="toggle-warn">
                  <Icon name="alert" />
                  The upstream electricity factor has no source yet, so Missing data will block this run. It cannot be assumed.
                </span>
              ) : (
                <span className="toggle-note">Not reported until an Indian upstream electricity factor is sourced.</span>
              )}
            </div>
            <Switch checked={s.full_chain} onChange={(v) => updateScenario({ full_chain: v })} label={<span className="sr-only">Full chain, both vehicles</span>} />
          </div>}
          {pts.has("BEV") && (
            <BatteryReplacementControl
              supported={sim.illustrativeScenario}
              replacement={s.battery_replacement}
              onChange={(replacement) => updateScenario({ battery_replacement: replacement })}
            />
          )}
        </div>
      </Decision>}
      <Decision title={<Term k="occupancy">Occupancy</Term>} sub="1 (driver only) gives the per-vehicle-km result.">
        <div className="occupancy">
          <Occupants n={s.occupancy} />
          {sim.illustrativeScenario ? <Range label="Occupancy" min={1} max={5} step={1} value={s.occupancy} onChange={(v) => updateScenario({ occupancy: v })} /> : <p className="small ink-3">Live occupancy scaling is unavailable; use 1. {s.occupancy !== 1 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => updateScenario({ occupancy: 1 })}>Reset to 1</button>}</p>}
          <div className="occupancy-scale" aria-hidden="true">
            {[1, 2, 3, 4, 5].map((n) => (
              <span key={n} data-on={s.occupancy === n}>
                {n}
              </span>
            ))}
          </div>
          <span className="small ink-3">
            {s.occupancy === 1 ? "Results read per vehicle-km, matching the base case." : sim.illustrativeScenario ? `Results read per passenger-km, divided by ${s.occupancy} occupants.` : "Reset occupancy to 1 before running."}
          </span>
        </div>
      </Decision>
    </section>
  );
}

// ------------------------------------------------------------------ 3 · Missing data
export function DataTab({ sim }: { sim: Simulation }) {
  const { gaps, state, params } = sim;
  const baseline = useBaselineGaps(sim.selectedIds);
  const baselineRows = uniqueGaps(baseline.data).map((x) => ({ ...x, variant: x.scope === "scenario" ? "Both vehicles" : (sim.names[x.variantId] ?? "") }));
  // Live refusals can appear only after an override/assumption. Never hide them
  // just because the baseline request strips assumptions.
  const currentByCode = new Map(gaps.map((x) => [x.g.code, x]));
  const all = [
    ...baselineRows.map((x) => currentByCode.get(x.g.code) ?? x),
    ...gaps.filter((x) => !baselineRows.some((base) => base.g.code === x.g.code)),
  ].filter((x) => x.g.code !== "INVALID_OVERRIDE" || currentByCode.has(x.g.code));
  const byCode = new Map(params.map((p) => [p.code, p]));
  const total = all.length;
  const checking = sim.coverage.loading || !sim.coverage.data;
  const done = Math.max(0, total - gaps.length);
  const catalog = sim.catalog.data?.parameters ?? [];
  const s = state.scenario;
  // Every assumption still in the scenario, resolved to its label and unit, so the
  // audit trail is readable before a run rather than only on the result.
  const assumptions = s.user_assumptions.map((code) => {
    const p = byCode.get(code) ?? catalog.find((x) => x.code === code);
    const gap = all.find((x) => x.g.code === code)?.g;
    return { code, label: p?.label ?? gap?.label ?? code, value: s.overrides[code], unit: p?.unit ?? gap?.unit ?? "" };
  });
  const clearAll = () => assumptions.forEach((a) => sim.setAssumption(a.code, null));
  return (
    <section className="tab-panel" aria-label="Missing data">
      <TabHead
        title="What is still missing?"
        lede={
          <>
            Resolve missing evidence or invalid scenario settings below. Only permitted inputs can be assumed for an <Term k="exploratory">exploratory</Term> result.
          </>
        }
      />
      {baseline.error || sim.coverage.error ? (
        <ErrorState error={baseline.error ?? sim.coverage.error!} onRetry={() => { baseline.reload(); sim.coverage.reload(); }} />
      ) : !baseline.data ? (
        <SkeletonRegion label="Checking sources and coverage">
          <ListSkeleton rows={4} />
        </SkeletonRegion>
      ) : (
        <>
          {checking && <p role="status" className="small ink-3">Checking current scenario coverage…</p>}
          {!checking && total > 0 && (
            <div className="progress" aria-label={`${done} of ${total} gaps filled with assumptions`}>
              <div className="progress-bar">
                <span style={{ transform: `scaleX(${done / total})` }} />
              </div>
              <span className="progress-label small num" data-done={gaps.length === 0 || undefined}>
                {gaps.length === 0 ? (
                  <>
                    <Icon name="check" /> Coverage complete. {done} of {total} filled
                  </>
                ) : (
                  <>
                    {done} of {total} filled · <strong>{gaps.length} open</strong>
                  </>
                )}
              </span>
            </div>
          )}
          {!checking && total === 0 && (
            <Banner tone="good" title="No missing inputs.">
              All required inputs are sourced for the selected vehicles and scenario.
            </Banner>
          )}
          {/* Keep each gap in place when its status changes so the list remains easy to scan. */}
          {total > 0 && <div className="gap-list">
            {all.map(({ g, variant }) => {
              const p = byCode.get(g.code) ?? sim.catalog.data?.parameters.find((x) => x.code === g.code);
              return p ? <ParamRow key={g.code} p={p} hint={g.hint} /> : <GapRow key={g.code} g={g} variant={variant} />;
            })}
          </div>}
        </>
      )}
      {!baseline.error && !sim.coverage.error && baseline.data && assumptions.length > 0 && (
        <section className="assume-review" aria-label="Assumptions you entered">
          <details>
            <summary>
              <span>
                <strong>
                  {assumptions.length} assumption{assumptions.length === 1 ? "" : "s"} entered
                </strong>
                <span className="small ink-3"> · results carry the <Term k="user_assumption">USER ASSUMPTION</Term> label</span>
              </span>
            </summary>
            <ul>
              {assumptions.map((a) => (
                <li key={a.code}>
                  <span>{a.label}</span>
                  <span className="num ink-2">
                    {a.value ?? "—"} <span className="ink-3">{a.unit}</span>
                  </span>
                  <button type="button" className="btn btn-ghost btn-sm btn-icon" aria-label={`Clear ${a.label}`} onClick={() => sim.setAssumption(a.code, null)}>
                    <Icon name="x" />
                  </button>
                </li>
              ))}
            </ul>
          </details>
          <button className="btn btn-ghost btn-sm assume-clear" onClick={clearAll}>
            <Icon name="refresh" /> Clear all
          </button>
        </section>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ 4 · Parameters
const GROUP_ICON: Record<string, IconName> = { life: "use", elec: "grid", fuel: "fuel", batt: "battery" };
const GROUP_HUE: Record<string, string> = { life: "life", elec: "elec", fuel: "fuel", batt: "battery" };
export function ParametersTab({ sim }: { sim: Simulation }) {
  const { params, state } = sim;
  const s = state.scenario;
  const byCode = new Map(params.map((p) => [p.code, p]));
  const groups = GROUPS.map((g) => ({ ...g, params: g.codes.map((c) => byCode.get(c)).filter((p): p is ParameterDef => !!p && p.status !== "source_required") })).filter((g) => g.params.length);
  const [active, setActive] = useState(groups[0]?.id ?? "life");
  const [onlyAdjusted, setOnlyAdjusted] = useState(false);
  const pill = useId();
  const grp = groups.find((g) => g.id === active) ?? groups[0];
  const isChanged = (p: ParameterDef) => (p.code === "lifetime_km" ? s.lifetime_km !== DEFAULT_SCENARIO.lifetime_km : p.code in s.overrides);
  const changedIn = (g: (typeof groups)[number]) => g.params.filter(isChanged).length;
  const shown = (onlyAdjusted && grp ? grp.params.filter(isChanged) : grp?.params) ?? [];
  const resetAll = () => {
    // Reset even overrides that are hidden from the currently selected models.
    // Explicit assumptions are reviewed separately in Missing data.
    const overrides = Object.fromEntries(Object.entries(s.overrides).filter(([code]) => s.user_assumptions.includes(code)));
    sim.updateScenario({ lifetime_km: DEFAULT_SCENARIO.lifetime_km, overrides });
  };
  if (sim.paramsLoading)
    return (
      <section className="tab-panel" aria-label="Parameters">
        <SkeletonRegion label="Loading parameters">
          <TableSkeleton rows={5} cols={3} />
        </SkeletonRegion>
      </section>
    );
  return (
    <section className="tab-panel" aria-label="Parameters">
      <TabHead
        title="Sourced values, and how far they may move"
        lede={
          <>
            Each value starts at its source. Slide within its <Term k="sourced_range">sourced range</Term> to test it.
            {sim.scopedControls && " Only model-consumed, compatible shared adjustments are shown. Different vehicle-specific defaults remain independent."}
          </>
        }
        aside={
          <div className="tab-head-aside">
            <Switch checked={onlyAdjusted} onChange={setOnlyAdjusted} label="Only adjusted" />
            {(sim.paramChanges > 0 || Object.keys(s.overrides).some((code) => !s.user_assumptions.includes(code))) && (
              <button className="btn btn-ghost btn-sm" onClick={resetAll}>
                <Icon name="refresh" /> Reset all
              </button>
            )}
          </div>
        }
      />
      {sim.scopedControls && !sim.scopedReady && (
        <Banner tone="info" title="Model-specific parameter ranges unavailable">
          Resolve any Missing data issues first. Until the API confirms the selected models' effective ranges, numerical overrides are not offered. Lifetime remains a scenario setting.
        </Banner>
      )}
      <div className="param-layout">
        <nav className="param-nav" aria-label="Parameter groups">
          {groups.map((g) => {
            const c = changedIn(g);
            return (
              <button key={g.id} type="button" data-hue={GROUP_HUE[g.id]} aria-current={g.id === active ? "true" : undefined} onClick={() => setActive(g.id)}>
                {g.id === active && <motion.span layoutId={`${pill}-pill`} className="param-nav-pill" transition={{ type: "spring", stiffness: 420, damping: 36 }} />}
                <Icon name={GROUP_ICON[g.id] ?? "layers"} className="param-nav-icon" />
                <span>{g.title}</span>
                <span className="ink-3 small">{c ? `${c} of ${g.params.length}` : `${g.params.length}`}</span>
              </button>
            );
          })}
        </nav>
        <AutoHeight>
        <motion.div
          key={`${active}-${onlyAdjusted}`}
          className="param-list"
          aria-label={grp?.title}
          initial="hide"
          animate="show"
          variants={{ show: { transition: { staggerChildren: 0.04 } } }}
        >
          {shown.map((p) => (
            <motion.div key={p.code} variants={{ hide: { opacity: 0, y: 8 }, show: { opacity: 1, y: 0, transition: { duration: 0.28 } } }}>
              <ParamRow p={p} />
            </motion.div>
          ))}
          {shown.length === 0 && (
            <p className="param-empty">
              No adjusted values in this group.{" "}
              <button className="btn btn-ghost btn-sm" onClick={() => setOnlyAdjusted(false)}>
                Show all
              </button>
            </p>
          )}
        </motion.div>
        </AutoHeight>
      </div>
    </section>
  );
}
