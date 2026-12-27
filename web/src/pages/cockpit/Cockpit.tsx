import { Fragment, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { TopBar } from "../../components/AppShell";
import { Icon, type IconName } from "../../components/Icon";
import { InfoTip } from "../../components/Tip";
import { SignInPrompt } from "../../components/SignIn";
import { VehicleStepSkeleton } from "../../components/Skeleton";
import { Banner, ErrorState, Panel } from "../../components/ui";
import { StageLensProvider } from "../../context/StageLens";
import { useIsMobile } from "../../lib/useIsMobile";
import { GRID_LABEL } from "../../lib/labels";
import { POWERTRAIN_HUE, displayName } from "../../lib/names";
import { ResultsCanvas } from "./ResultsCanvas";
import { DataTab, ParametersTab, ScenarioTab, VehiclesTab } from "./tabs";
import { TABS, useSimulation, type Simulation, type TabId } from "./useSimulation";
import { AutoHeight, SwapPanel } from "../../components/animate/primitives";


/**
 * The loop at the top of each step: the MOBIUS mark fills as steps are done, so a first-time
 * visitor always sees where they are, what this screen decides and what comes next.
 */

/** Marks the shell while the phone run bar exists, so the top bar can drop its duplicate status. */
function HasRunbar() {
  useEffect(() => {
    document.body.classList.add("has-runbar");
    return () => document.body.classList.remove("has-runbar");
  }, []);
  return null;
}

/**
 * The five steps. A locked step stays focusable: pressing it explains what unblocks it, instead of
 * being a dead button a keyboard user can never reach.
 */
function StepTabs({ sim, active, go }: { sim: Simulation; active: TabId; go: (t: TabId) => void }) {
  const [hint, setHint] = useState<string | null>(null);
  const nav = useRef<HTMLElement>(null);
  // A new step answers the question, so the previous explanation no longer applies.
  useEffect(() => setHint(null), [active]);
  // Keep the active step visible on narrow screens after Next, Edit or a successful run.
  useEffect(() => {
    const current = nav.current?.querySelector<HTMLElement>('[aria-current="step"]');
    if (typeof current?.scrollIntoView === "function") current.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [active]);
  const lockedReason = (id: TabId) =>
    id === "results" ? "Results opens after a run. Fill any open input, then run the scenario." : "Choose a vehicle first: the remaining steps need one.";
  return (
    <div className="step-tabs-wrap">
      <nav ref={nav} className="step-tabs" aria-label="Simulation steps">
        {TABS.map((t) => {
          const st = sim.tabState[t.id];
          const locked = st === "locked";
          return (
            <button
              key={t.id}
              type="button"
              className="step-tab"
              aria-current={active === t.id ? "step" : undefined}
              aria-disabled={locked || undefined}
              data-state={st}
              title={locked ? "Not available yet" : undefined}
              onClick={() => (locked ? setHint(lockedReason(t.id)) : go(t.id))}
            >
            <span className="step-tab-num" aria-hidden="true">
              {/* Desktop shows a check or lock; phones always show the number so tabs stay distinguishable. */}
              <span className="n">{t.n}</span>
              {st === "done" && active !== t.id && <Icon name="check" className="mark" />}
              {st === "locked" && <Icon name="lock" className="mark" />}
            </span>
            <span className="step-tab-label">
              <span className="sr-only">Step {t.n}:</span> {t.label}
            </span>
            {st === "attention" && (
              <span className="step-tab-flag" aria-label={t.id === "results" ? "out of date" : "needs input"}>
                {t.id === "results" ? "stale" : sim.gaps.length}
              </span>
            )}
          </button>
        );
        })}
      </nav>
      {hint && (
        <p className="step-hint" role="status">
          <Icon name="info" />
          {hint}
        </p>
      )}
    </div>
  );
}



/** How many inputs rest on a source, on your own value, or nothing yet. Counts, not shares of the result. */
function Coverage({ sim }: { sim: Simulation }) {
  const sourced = sim.params.filter((p) => p.status === "sourced").length;
  const defaults = sim.params.filter((p) => p.status === "assumption").length;
  const assumed = sim.state.scenario.user_assumptions.length;
  const open = sim.gaps.length;
  const total = sourced + defaults + assumed + open || 1;
  const parts = [
    { k: "c-sourced", label: "Sourced", n: sourced + defaults, c: "var(--action-bg)" },
    { k: "c-assumed", label: "Your assumptions", n: assumed, c: "var(--mode-illustrative)" },
    { k: "c-open", label: "Still open", n: open, c: "var(--warn)" },
  ];
  return (
    <section className="coverage" aria-label="Input coverage">
      <h3>
        Input coverage
        <InfoTip label="About input coverage">
          A count of the inputs this comparison needs. Each input's share of the result, and its quality labels, appear on the
          result itself.
        </InfoTip>
      </h3>
      <div className="coverage-bar" aria-hidden="true">
        {parts.map((p) => p.n > 0 && <span key={p.k} className={p.k} style={{ width: `${(p.n / total) * 100}%` }} />)}
      </div>
      <ul>
        {parts.map((p) => (
          <li key={p.k}>
            <i style={{ background: p.c }} />
            <span>{p.label}</span>
            <strong>{p.n}</strong>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Summary({ sim, go, onRun, mobile }: { sim: Simulation; go: (t: TabId) => void; onRun: () => void; mobile: boolean }) {
  const s = sim.state.scenario;
  const reviewStatus = !sim.variants.length
    ? "choose a vehicle"
    : sim.gaps.length
      ? `${sim.gaps.length} open input${sim.gaps.length === 1 ? "" : "s"}`
      : sim.blockReason
        ? "run unavailable"
        : "ready to run";
  const rows: { tab: TabId; label: string; value: string; warn?: boolean; icon: IconName; hue: string }[] = [
    { tab: "vehicles", icon: "CAR", hue: "green", label: "Vehicles", value: sim.variants.length ? sim.variants.map((v) => displayName(v)).join(" vs ") : "None chosen" },
    {
      tab: "scenario",
      icon: "grid",
      hue: "elec",
      label: "Scenario",
      value: `${GRID_LABEL[s.grid_scenario]} grid${sim.state.region ? ` · ${sim.state.region}` : ""}${sim.pts.has("ICE_PETROL") ? ` · ${s.blend}` : ""} · full chain ${s.full_chain ? "on" : "off"}${s.battery_replacement ? " · battery replaced" : ""}${s.validation_mode ? ` · ${s.validation_mode}` : ""}${s.hydrogen_pathway ? ` · ${s.hydrogen_pathway} hydrogen` : ""}`,
    },
    {
      tab: "data",
      icon: "alert",
      hue: "fuel",
      label: "Missing data",
      value: !sim.variants.length
        ? "—"
        : sim.gaps.length
          ? `${sim.gaps.length} open · ${s.user_assumptions.length} assumed`
          : `Complete · ${s.user_assumptions.length} assumed`,
      warn: sim.gaps.length > 0,
    },
    {
      tab: "parameters",
      icon: "layers",
      hue: "battery",
      label: "Parameters",
      value: !sim.variants.length ? "—" : sim.paramChanges ? `${sim.paramChanges} adjusted from base` : "All at base values",
    },
  ];
  const details = rows.map((r) => (
    <div key={r.tab} className="summary-row" data-hue={r.hue}>
      <Icon name={r.icon} />
      <dt>{r.label}</dt>
      <dd data-warn={r.warn} style={{ gridColumn: 2 }}>
        <span key={r.value} className="value-flash">{r.value}</span>
        {sim.variants.length > 0 && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => go(r.tab)} aria-label={`Edit ${r.label}`}>
            Edit
          </button>
        )}
      </dd>
    </div>
  ));
  if (mobile) {
    return (
      <details className="glass summary-mobile">
        <summary>
          <span><strong>Review setup</strong><small>{sim.variants.length} vehicle{sim.variants.length === 1 ? "" : "s"} · {reviewStatus}</small></span>
          <Icon name="chevron" />
        </summary>
        <dl>{details}</dl>
      </details>
    );
  }
  return (
    <aside className="glass summary summary-desktop" aria-label="Simulation summary">
      <header>
        <div>
          <h2>Simulation summary</h2>
          <span className="small ink-3">{sim.variants.length ? sim.variants.map((v) => displayName(v)).join(" vs ") : "Nothing chosen yet"}</span>
        </div>

      </header>
      <dl>
        {details}
      </dl>
      {sim.variants.length > 0 && <Coverage sim={sim} />}
      <footer data-state={sim.running ? "running" : sim.canRun ? (sim.runLabel === "Re-run" && sim.status.cls === "stale" ? "stale" : "ready") : "blocked"}>
        <span className={`run-status ${sim.status.cls}`} role="status">
          <span className="dot" style={{ ["--c" as string]: sim.status.c }} />
          {sim.status.text}
        </span>
        {sim.blockReason && !sim.runBlockers.length && <p className="small ink-3">{sim.blockReason}</p>}
        <button className="btn btn-primary" onClick={onRun} disabled={!sim.canRun} aria-busy={sim.running}>
          {sim.running ? <span className="spinner" /> : <Icon name="play" />} {sim.runLabel}
        </button>
      </footer>
    </aside>
  );
}

/** The simulation: five tabs, one decision per screen, with a live summary and the run gate beside them. */
export function Cockpit() {
  const sim = useSimulation();
  const isMobile = useIsMobile();
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const main = useRef<HTMLDivElement>(null);

  const requested = params.get("step") as TabId | null;
  // Arriving without a step (the site's "Open the simulation") always starts at step 1; earlier
  // choices and results are kept, and step 1 offers them. Only a locked step falls back further on.
  const fallback: TabId = !requested || !sim.variants.length ? "vehicles" : sim.state.runIds.length ? "results" : sim.gaps.length ? "data" : "scenario";
  const active: TabId = requested && TABS.some((t) => t.id === requested) && sim.tabState[requested] !== "locked" ? requested : fallback;
  const idx = TABS.findIndex((t) => t.id === active);
  // Remember where we came from so the panel slides in from the side we are moving towards.
  const lastIdx = useRef(idx);
  const dir = idx >= lastIdx.current ? "fwd" : "back";
  useEffect(() => {
    lastIdx.current = idx;
  }, [idx]);
  // Pin the tab in the URL on arrival so later state changes (choosing a vehicle, filling a gap)
  // never move the user to another tab; only explicit navigation does.
  useEffect(() => {
    if (sim.catalog.data && requested !== active) setParams((prev) => { const n = new URLSearchParams(prev); n.set("step", active); return n; }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sim.catalog.data, active]);

  const go = (t: TabId) => {
    setParams((prev) => { const n = new URLSearchParams(prev); n.set("step", t); return n; });
    // jsdom and some embedded webviews have no scrollIntoView; navigation still works without it.
    if (typeof main.current?.scrollIntoView === "function") main.current.scrollIntoView({ block: "start", behavior: "smooth" });
    // Land keyboard and screen-reader users on the new step's question, not back at the top of the page.
    window.setTimeout(() => main.current?.querySelector<HTMLElement>(`[data-panel="${t}"] .tab-panel h2`)?.focus({ preventScroll: true }), 0);
  };
  const onRun = async () => {
    if (await sim.run()) nav("/app?step=results");
  };
  const onRerun = async () => {
    await sim.rerun();
  };
  const prev = idx > 0 ? TABS[idx - 1] : null;
  const next = idx < TABS.length - 1 ? TABS[idx + 1] : null;
  const nextLocked = next ? sim.tabState[next.id] === "locked" : true;

  return (
    <StageLensProvider>
      <TopBar
        below={sim.catalog.data ? <StepTabs sim={sim} active={active} go={go} /> : undefined}
        title="Simulation"
        sub={
          sim.variants.length ? (
            <span className="topbar-pair">
              {sim.variants.map((v, i) => (
                <Fragment key={v.id}>
                  {i > 0 && <span className="topbar-vs">vs</span>}
                  <span className="topbar-car" data-hue={POWERTRAIN_HUE[v.powertrain_code]} title={displayName(v)}>
                    <i aria-hidden="true" />
                    <span className="topbar-car-name">{displayName(v)}</span>
                  </span>
                </Fragment>
              ))}
            </span>
          ) : (
            "Choose two vehicles to compare"
          )
        }
        actions={
          <>
            <span className="chip dataset-chip" title="Dataset version these runs use">
              <Icon name="database" style={{ width: 14, height: 14 }} />
              {sim.datasetLabel ?? (sim.catalog.loading ? "Loading catalogue" : "No dataset selected")}
            </span>
            <span className={`run-status ${sim.status.cls}`} role="status">
              <span className="dot" style={{ ["--c" as string]: sim.status.c }} data-pulse={sim.running || undefined} />
              {sim.status.text}
            </span>
          </>
        }
      />
      <main className="page page-pad" id="main" ref={main}>
        {sim.catalog.error ? (
          <Panel>
            {sim.catalog.needsSignIn ? <SignInPrompt /> : <ErrorState error={sim.catalog.error} onRetry={sim.catalog.reload} />}
          </Panel>
        ) : !sim.catalog.data ? (
          <Panel>
            <VehicleStepSkeleton />
          </Panel>
        ) : (
          <>
            {sim.error && (
              <Banner tone="critical" title={sim.error.code ?? "Run failed"}>
                {sim.error.message}
              </Banner>
            )}
            {sim.catalog.data.missing.includes("parameters") && (
              <Banner tone="warning" title="Parameter catalogue request failed">
                {sim.catalog.data.catalogueError}{" "}
                <button type="button" className="link-btn" onClick={sim.catalog.reload}>Try again</button>
              </Banner>
            )}
            {!!sim.state.clearedOverrides?.length && (
              <Banner tone="info" title="Vehicle-specific adjustments reset">
                Changing the vehicle selection restores its own sourced parameter defaults.
                Removed adjustments: {sim.state.clearedOverrides.join(", ")}.
                {" "}<button type="button" className="link-btn" onClick={sim.dismissClearedOverrides}>Dismiss</button>
              </Banner>
            )}
            {sim.clearedOnSwitch && (
              <Banner tone="warning" title="Scenario values cleared for the new dataset version">
                {sim.clearedOnSwitch.codes.length === 1 ? "1 value was" : `${sim.clearedOnSwitch.codes.length} values were`} set against {sim.clearedOnSwitch.from} and
                {" "}{sim.clearedOnSwitch.codes.length === 1 ? "does" : "do"} not carry to {sim.clearedOnSwitch.to}: {sim.clearedOnSwitch.codes.join(", ")}.
                {" "}Defaults now come from {sim.clearedOnSwitch.to}. Set any value again in Scenario or Parameters.
                {" "}<button type="button" className="link-btn" onClick={sim.dismissClearedOnSwitch}>Dismiss</button>
              </Banner>
            )}
            {sim.mode === "cached" && <Banner tone="info" title="Cached historical results">
              <Link to="/app/reports">Browse public snapshots and reports</Link>
            </Banner>}
            {active === "results" && <RunBlockers blockers={sim.runBlockers} />}
            {active === "results" ? (
              <SwapPanel id="results" dir={1}>
                <ResultsCanvas onRun={onRun} onRerun={onRerun} canRun={sim.canRun} canRerun={sim.canRerun} running={sim.running} hasVehicles={sim.variants.length > 0} onEdit={go} />
              </SwapPanel>
            ) : (
              <div className="sim-layout">
                <div className="glass sim-main" role="tabpanel" aria-label={TABS[idx].label}>
                  <RunBlockers blockers={sim.runBlockers} />
                  <AutoHeight>
                    <SwapPanel id={active} dir={dir === "fwd" ? 1 : -1}>
                      {active === "vehicles" && <VehiclesTab />}
                      {active === "scenario" && <ScenarioTab sim={sim} />}
                      {active === "data" && <DataTab sim={sim} />}
                      {active === "parameters" && <ParametersTab sim={sim} />}
                    </SwapPanel>
                  </AutoHeight>
                  <div className="step-nav">
                    {prev ? (
                      <button className="btn btn-glass" onClick={() => go(prev.id)}>
                        <Icon name="arrowLeft" /> {prev.label}
                      </button>
                    ) : (
                      <span />
                    )}
                    {next && next.id !== "results" ? (
                      <button className="btn btn-primary" onClick={() => go(next.id)} disabled={nextLocked}>
                        Next: {next.label} <Icon name="arrowRight" />
                      </button>
                    ) : sim.tabState.results !== "locked" ? (
                      <button className="btn btn-glass" onClick={() => go("results")}>
                        View results <Icon name="arrowRight" />
                      </button>
                    ) : sim.canRun ? (
                      <button className="btn btn-primary" onClick={onRun} disabled={sim.running} aria-busy={sim.running}>
                        {sim.running ? <span className="spinner" /> : <Icon name="play" />} Run scenario
                      </button>
                    ) : (
                      <span className="small ink-3">
                        {sim.gaps.length
                          ? `Resolve ${sim.gaps.length} open input${sim.gaps.length === 1 ? "" : "s"} in Missing data before running.`
                          : sim.blockReason
                            ? sim.blockReason
                            : "Run the scenario to unlock Results."}
                      </span>
                    )}
                  </div>
                </div>
                <Summary sim={sim} go={go} onRun={onRun} mobile={isMobile} />
              </div>
            )}
            {isMobile && sim.variants.length > 0 && active !== "results" && (
              <>
                <HasRunbar />
                <div className="glass glass-raised mobile-runbar">
                  <span className={`run-status ${sim.status.cls}`}>
                    <span className="dot" style={{ ["--c" as string]: sim.status.c }} />
                    {sim.status.text}
                  </span>
                  <button className="btn btn-primary btn-sm" onClick={onRun} disabled={!sim.canRun} aria-label="Run scenario (sticky)">
                    {sim.running ? <span className="spinner" /> : <Icon name="play" />} {sim.runLabel === "Re-run" ? "Re-run" : "Run"}
                  </button>
                </div>
              </>
            )}
          </>
        )}
      </main>
    </StageLensProvider>
  );
}

/**
 * Why a new run cannot start, as one status strip inside the sheet it concerns. The reasons are all
 * kept, behind a disclosure that is open when there is only one, so the strip never pushes the step
 * content down the page.
 */
export function RunBlockers({ blockers }: { blockers: string[] }) {
  if (blockers.length === 0) return null;
  return (
    <details className="status-strip" data-tone="info" open={blockers.length === 1 || undefined}>
      <summary>
        <Icon name="info" />
        <strong>New run unavailable</strong>
        <span className="status-strip-meta">
          {blockers.length} reason{blockers.length === 1 ? "" : "s"}
        </span>
      </summary>
      <ul>
        {blockers.map((blocker) => (
          <li key={blocker}>{blocker}</li>
        ))}
      </ul>
    </details>
  );
}
