// Development-only component gallery (/app/dev). Not routed in production builds.
import { ListSkeleton, ResultsSkeleton, TableSkeleton } from "../components/Skeleton";
import { useState, type ReactNode } from "react";
import type { QualityFields } from "../api/types";
import { Page } from "../components/AppShell";
import { Breakeven } from "../components/charts/Breakeven";
import { LifecycleRibbon } from "../components/charts/LifecycleRibbon";
import { StageBars } from "../components/charts/StageBars";
import { Tornado } from "../components/charts/Tornado";
import { Icon, type IconName } from "../components/Icon";
import { Banner, Empty, ErrorState, Loading, ModeBanner, ModePill, PairBadge, Panel, ParamStatusBadge, QualityBadges, Range, Switch, Tabs } from "../components/ui";
import { DEFAULT_SCENARIO } from "../context/AssessmentContext";
import { StageLensProvider } from "../context/StageLens";
import { EXAMPLES } from "../data/examples";
import { VARIANTS } from "../data/fixtures";
import { compare, computeResult, tornado } from "../data/model";
import { namesById } from "../lib/names";
import { useAsync } from "../lib/useAsync";

const Q = (p: Partial<QualityFields>): QualityFields => ({
  source_type: "government",
  verification: "unverified",
  origin: "india",
  transformation: "none",
  estimation_basis: "measured",
  publication_status: "draft",
  ...p,
});

const ICONS: IconName[] = ["2W", "3W", "CAR", "BUS", "LGV", "MHGV", "materials", "components", "assembly", "distribution", "use", "maintenance", "end_of_life", "assess", "database", "methodology", "reports", "curator", "arrowRight", "check", "alert", "info", "x", "external", "search", "play", "refresh", "link", "table", "chart", "download"];

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Panel title={title}>
      <div className="stack">{children}</div>
    </Panel>
  );
}

export function DevGallery() {
  const [tab, setTab] = useState("overview");
  const [seg, setSeg] = useState("a");
  const [on, setOn] = useState(true);
  const [r, setR] = useState(0.675);
  const charts = useAsync(async () => {
    const scenario = { ...DEFAULT_SCENARIO, ...EXAMPLES[0].scenario };
    const [ice, ev] = VARIANTS;
    const [ri, re] = await Promise.all([computeResult("dev-ice", ice, scenario), computeResult("dev-ev", ev, scenario)]);
    return { results: [ri, re], names: namesById(VARIANTS), comparison: compare({ result: ri, variant: ice }, { result: re, variant: ev }), tornado: tornado(ev, ice, scenario) };
  }, []);
  const colors = { [VARIANTS[0].id]: "var(--series-ice)", [VARIANTS[1].id]: "var(--series-ev)" };

  return (
    <Page title="Component gallery" crumbs={[{ to: "/", label: "MOBIUS" }, { label: "Dev" }]}>
      <div className="chart-grid">
        <Section title="Data modes">
          <div className="row">
            <ModePill mode="live" />
            <ModePill mode="cached" />
            <ModePill mode="illustrative" />
          </div>
          <div className="glass" style={{ overflow: "hidden", borderRadius: 14 }}>
            <ModeBanner mode="cached" reason="API unreachable" />
          </div>
        </Section>
        <Section title="Buttons">
          <div className="row">
            <button className="btn btn-primary">
              <Icon name="play" /> Run scenario
            </button>
            <button className="btn btn-glass">Glass</button>
            <button className="btn btn-ghost">Ghost</button>
            <button className="btn btn-glass btn-icon" aria-label="Next">
              <Icon name="arrowRight" />
            </button>
            <button className="btn btn-primary btn-sm">Small</button>
            <button className="btn btn-primary" disabled>
              Disabled
            </button>
          </div>
          <div className="row">
            <span className="chip">
              <span className="swatch" style={{ ["--c" as string]: "var(--series-ice)" }} /> Tata Nexon petrol <span className="meta">E20</span>
            </span>
            <span className="chip">
              <span className="swatch" style={{ ["--c" as string]: "var(--series-ev)" }} /> Tata Nexon.ev <span className="meta">LFP</span>
            </span>
          </div>
        </Section>
        <Section title="Quality badges (derived from the six fields)">
          <QualityBadges quality={Q({ verification: "verified" })} />
          <QualityBadges quality={Q({ source_type: "peer_reviewed", origin: "foreign_or_generic" })} />
          <QualityBadges quality={Q({ source_type: "industry", origin: "foreign_or_generic", transformation: "adapted" })} />
          <QualityBadges quality={Q({ transformation: "derived" })} />
          <QualityBadges quality={Q({ source_type: "team", estimation_basis: "estimated" })} />
          <QualityBadges quality={Q({ publication_status: "placeholder" })} />
          <div className="row" style={{ gap: 6 }}>
            <QualityBadges quality={null} />
            <QualityBadges quality={null} userAssumption />
            <ParamStatusBadge status="sourced" />
            <ParamStatusBadge status="assumption" />
            <PairBadge status="planned_mvp" />
            <PairBadge status="stretch_goal" />
            <PairBadge status="data_pending" />
          </div>
        </Section>
        <Section title="Banners">
          <Banner tone="info" title="Info.">Neutral context.</Banner>
          <Banner tone="good" title="Coverage complete.">Every input has a source or an explicit assumption.</Banner>
          <Banner tone="warning" title="Scenario changed since this run.">Re-run to update.</Banner>
          <Banner tone="critical" title="Not comparable.">Different functional units (V13).</Banner>
        </Section>
        <Section title="Controls">
          <Tabs label="Tabs" value={tab} onChange={setTab} items={[{ value: "overview", label: "Overview" }, { value: "sensitivity", label: "Sensitivity" }, { value: "inputs", label: "Inputs & sources" }]} />
          <Tabs segmented label="Segmented" value={seg} onChange={setSeg} items={[{ value: "a", label: "Constant" }, { value: "b", label: "Switch to renewables" }, { value: "c", label: "High ambition", disabled: true }]} />
          <Switch checked={on} onChange={setOn} label="Full chain, both vehicles" />
          <Range label="Grid factor" min={0.675} max={0.727} step={0.001} value={r} onChange={setR} />
          <div className="input-unit">
            <input className="input" defaultValue="0.675" aria-label="Number with unit" />
            <span className="unit">kg CO2/kWh</span>
          </div>
          <input className="input" defaultValue="1.4" aria-invalid aria-label="Invalid" />
          <span className="field-error">Must be between 0 and 1 fraction.</span>
        </Section>
        <Section title="States">
          <Loading />
          <ListSkeleton rows={3} />
        </Section>
        <Section title="Skeletons">
          <ResultsSkeleton />
          <TableSkeleton rows={3} />
          <Empty icon="chart" title="Empty">Nothing here yet.</Empty>
          <ErrorState error={Object.assign(new Error("/api/v1/runs is not available on this API yet."), { code: "NOT_AVAILABLE" })} onRetry={() => {}} />
        </Section>
        <div className="span-2">
          <Section title="Icons">
            <div className="row" style={{ gap: 16 }}>
              {ICONS.map((i) => (
                <span key={i} className="stack" style={{ justifyItems: "center", gap: 4, width: 72 }}>
                  <Icon name={i} width={22} height={22} />
                  <code className="hash">{i}</code>
                </span>
              ))}
            </div>
          </Section>
        </div>
      </div>
      {charts.data && (
        <StageLensProvider>
          <div className="chart-grid">
            <LifecycleRibbon series={charts.data.results.map((x) => ({ run: x, name: charts.data!.names[x.variant_id], color: colors[x.variant_id] }))} />
            <StageBars series={charts.data.results.map((x) => ({ run: x, name: charts.data!.names[x.variant_id] }))} colors={["var(--series-ice)", "var(--series-ev)"]} />
            <Breakeven data={charts.data.comparison} names={charts.data.names} colors={colors} lifetimeKm={150_000} />
            <div className="span-2">
              <Tornado data={charts.data.tornado} />
            </div>
          </div>
        </StageLensProvider>
      )}
    </Page>
  );
}
