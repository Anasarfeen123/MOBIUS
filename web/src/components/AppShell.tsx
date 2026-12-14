import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { useIsMobile } from "../lib/useIsMobile";
import { applyTheme, readTheme, type Theme } from "../lib/theme";
import { CursorToggle, DraftingCursor } from "./DraftingCursor";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useAssessment } from "../context/AssessmentContext";
import { useCatalog } from "../context/CatalogContext";
import { useData } from "../context/DataContext";
import { POWERTRAIN_HUE, displayName } from "../lib/names";
import { ErrorBoundary } from "./ErrorBoundary";
import { Icon, type IconName } from "./Icon";
import { SignInButton, SignInDialog } from "./SignIn";
import { SourceInspector } from "./SourceInspector";
import { AppRouteSkeleton, TopLoader } from "./Skeleton";
import { ModeNote, ModePill, Wordmark } from "./ui";
import type { DataMode } from "../api/types";

const NAV_COLLAPSED_KEY = "mobius.navCollapsed";

function readNavCollapsed(): boolean {
  try {
    const saved = window.localStorage.getItem(NAV_COLLAPSED_KEY);
    if (saved === "true") return true;
    if (saved === "false") return false;
  } catch {
    /* storage unavailable */
  }
  return window.innerWidth <= 1360;
}

type NavItem = { to: string; label: string; icon: IconName; end?: boolean; meta?: string; hue?: string };
const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Workspace",
    items: [
      { to: "/app", label: "Simulation", icon: "assess", end: true, hue: "green" },
      { to: "/app/database", label: "Database", icon: "database", hue: "life" },
      { to: "/app/methodology", label: "Methodology", icon: "methodology", hue: "battery" },
    ],
  },
  {
    label: "Evidence",
    items: [
      { to: "/app/reports", label: "Reports", icon: "reports", hue: "fuel" },
      { to: "/app/curate", label: "Data review", icon: "curator", hue: "elec" },
    ],
  },
];

type ScenarioTone = "idle" | "stale" | "good";

/** Where the comparison in progress stands; the sidebar card and the collapsed Simulation icon both read it. */
function useScenarioStatus() {
  const { state, stale } = useAssessment();
  const { data } = useCatalog();
  const chosen = data?.variants.filter((v) => state.variantIds.includes(v.id)) ?? [];
  const status: { tone: ScenarioTone; text: string } = !chosen.length
    ? { tone: "idle", text: "No vehicles chosen" }
    : stale
      ? { tone: "stale", text: "Inputs changed · re-run" }
      : state.runIds.length
        ? { tone: "good", text: `${state.runIds.length} run${state.runIds.length === 1 ? "" : "s"} up to date` }
        : { tone: "idle", text: "Not run yet" };
  const to = chosen.length && state.runIds.length ? "/app?step=results" : "/app";
  return { chosen, status, to };
}

/**
 * Shortens a long name in the middle so two vehicles that share a long prefix stay distinguishable
 * ("Browser reference … petrol" vs "Browser reference … EV"). The full name stays in the title and for screen readers.
 */
export function middleTruncate(name: string, max = 24): string {
  if (name.length <= max) return name;
  const tail = Math.ceil((max - 1) * 0.45);
  const head = max - 1 - tail;
  return `${name.slice(0, head).trimEnd()}…${name.slice(name.length - tail).trimStart()}`;
}

/** The scenario in progress, always one glance away from any page: each vehicle in its powertrain hue. */
function ScenarioCard() {
  const { chosen, status, to } = useScenarioStatus();
  return (
    <Link to={to} className="scenario-card" data-tone={status.tone}>
      <span className="scenario-card-label">Current scenario</span>
      {chosen.length ? (
        <span className="scenario-card-cars">
          {chosen.map((v, i) => (
            <span key={v.id} className="scenario-card-car" data-hue={POWERTRAIN_HUE[v.powertrain_code]}>
              {i > 0 && <span className="sr-only"> vs </span>}
              <i aria-hidden="true" />
              <span className="scenario-card-name" title={displayName(v)}>
                <span aria-hidden="true">{middleTruncate(displayName(v))}</span>
                <span className="sr-only">{displayName(v)}</span>
              </span>
            </span>
          ))}
        </span>
      ) : (
        <strong>Start a comparison</strong>
      )}
      <span className="scenario-card-status">
        <i aria-hidden="true" />
        {status.text}
        <Icon name="arrowRight" />
      </span>
    </Link>
  );
}

/**
 * Real or demo dataset, shown only where a demo API is deployed beside the real one.
 */
function DatasetSwitch() {
  const { dataset, demoAvailable, setDataset } = useData();
  if (!demoAvailable) return null;
  const options = [
    { id: "real" as const, label: "Real", tip: "Real data: the project database, sourced values only", icon: "database" as IconName },
    { id: "demo" as const, label: "Demo", tip: "Demo data: synthetic vehicles to try the whole flow; never quote", icon: "layers" as IconName },
  ];
  return (
    <div className="dataset-switch">
      <span className="dataset-switch-label">Dataset</span>
      <div className="theme-switch" role="group" aria-label="Dataset">
        {options.map((o) => (
          <button key={o.id} type="button" aria-pressed={dataset === o.id} onClick={() => dataset !== o.id && setDataset(o.id)} data-tip={o.tip} aria-label={`${o.label} data`} data-dataset={o.id}>
            <Icon name={o.icon} />
            <span>{o.label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** Light and dark side by side, the current one pressed; collapsed, only the other one shows. */
function ThemeToggle({ theme, setTheme }: { theme: Theme; setTheme: (theme: Theme) => void }) {
  const choose = (t: Theme) => {
    if (t === theme) return;
    applyTheme(t);
    setTheme(t);
  };
  return (
    <div className="theme-switch" role="group" aria-label="Theme">
      {(["light", "dark"] as const).map((t) => (
        <button key={t} type="button" aria-pressed={theme === t} onClick={() => choose(t)} data-tip={t === "light" ? "Light theme" : "Dark theme"} aria-label={t === "light" ? "Light theme" : "Dark theme"}>
          <Icon name={t === "light" ? "sun" : "moon"} />
          <span>{t === "light" ? "Light" : "Dark"}</span>
        </button>
      ))}
    </div>
  );
}

/**
 * Scroll state for the floating top bar. `scrolled` turns on as soon as the page moves, so the band above
 * the bar is covered; `compact` turns on deeper and only turns off near the top. The gap between the two
 * thresholds is wider than the bar's own shrink, so the scroll shift that shrinking causes can never flip
 * it back (no jitter).
 */
function useScrollState() {
  const [state, setState] = useState({ scrolled: false, compact: false });
  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY;
      setState((prev) => {
        const scrolled = y > 4;
        const compact = prev.compact ? y > 8 : y > 72;
        return prev.scrolled === scrolled && prev.compact === compact ? prev : { scrolled, compact };
      });
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  return state;
}

/** The data mode on phones: the pill and its short note, at the top of every page. */
function MobileMode({ mode }: { mode: DataMode }) {
  const { dataset, syntheticCalculations, productionCalculations } = useData();
  return (
    <span className="mobile-mode">
      <ModePill mode={mode} demo={dataset === "demo"} synthetic={syntheticCalculations && !productionCalculations} />
      {mode !== "live" && <ModeNote mode={mode} />}
    </span>
  );
}

export function AppShell() {
  const { mode, reason, logoutError, researchEnded, internalConfigured } = useData();
  const catalog = useCatalog();
  const { pathname } = useLocation();
  const mobile = useIsMobile(900);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [navCollapsed, setNavCollapsed] = useState(readNavCollapsed);
  const { scrolled, compact } = useScrollState();
  const scenario = useScenarioStatus();

  const toggleNav = () => {
    setNavCollapsed((collapsed) => {
      const next = !collapsed;
      try {
        window.localStorage.setItem(NAV_COLLAPSED_KEY, String(next));
      } catch {
        /* storage unavailable */
      }
      return next;
    });
  };

  const controls = <>
    {catalog.internalAuthorized ? <button
      type="button"
      className="btn btn-glass btn-sm nav-lock"
      onClick={() => void catalog.logoutInternal()}
      aria-label="Sign out"
      data-tip="Signed in for research data · sign out"
    >
      <Icon name="lock" />
      <span>Sign out</span>
    </button> : internalConfigured && <SignInButton className="btn btn-glass btn-sm nav-lock" tip="Sign in for research data" />}
    <DatasetSwitch />
    <div className="nav-tools">
      <ThemeToggle theme={theme} setTheme={setTheme} />
      <CursorToggle className="nav-cursor" />
    </div>
  </>;

  return (
    <div className={`shell${navCollapsed ? " is-nav-collapsed" : ""}${scrolled ? " is-scrolled" : ""}${compact ? " is-compact" : ""}`}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="glass nav">
        <div className="nav-head">
          <Wordmark />
          <button
            type="button"
            className="nav-collapse"
            onClick={toggleNav}
            aria-label={`${navCollapsed ? "Expand" : "Collapse"} sidebar`}
            aria-expanded={!navCollapsed}
            title={`${navCollapsed ? "Expand" : "Collapse"} sidebar`}
          >
            <Icon name={navCollapsed ? "arrowRight" : "arrowLeft"} />
          </button>
        </div>
        <nav aria-label="Application">
          {NAV_GROUPS.map((g) => (
            <div key={g.label} className="nav-group">
              <span className="nav-group-label">{g.label}</span>
              {g.items.map((n) => {
                const tip = [n.label, n.meta, n.to === "/app" && scenario.chosen.length ? scenario.status.text : null].filter(Boolean).join(" · ");
                return (
                  <NavLink key={n.to} to={n.to} end={n.end} className="nav-link" aria-label={n.label} data-tip={tip} data-hue={n.hue}>
                    <Icon name={n.icon} />
                    <span>{n.label}</span>
                    {n.meta && <span className="meta">{n.meta}</span>}
                    {n.to === "/app" && scenario.status.tone !== "idle" && <i className="nav-badge" data-tone={scenario.status.tone} aria-hidden="true" />}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="nav-foot">
          <ScenarioCard />
          {import.meta.env.DEV && (
            <NavLink to="/app/dev" className="nav-link" aria-label="Component gallery (dev)" data-tip="Component gallery">
              <Icon name="overview" />
              <span>Gallery</span>
            </NavLink>
          )}
          {!mobile && controls}
        </div>
      </aside>
      <div className="main">
        {mobile && <div className="mobile-workspace-controls">
          {/* Phones hide the top bar's mode pill, so the mode is stated here, first, on every page. */}
          {mode && <MobileMode mode={mode} />}
          {controls}
        </div>}
        {logoutError && <p className="mode-strip" role="status">{logoutError}</p>}
        {researchEnded && <p className="mode-strip" role="status">{researchEnded}</p>}
        {mode ? (
          <ErrorBoundary resetKey={pathname}>
            <Suspense fallback={<AppRouteSkeleton pathname={pathname} />}>
              <div key={pathname} className="route-in">
                <Outlet context={{ mode, reason }} />
              </div>
            </Suspense>
          </ErrorBoundary>
        ) : (
          <>
            <p className="mode-strip" role="status">Connecting to the MOBIUS API…</p>
            <AppRouteSkeleton pathname={pathname} label="Connecting to MOBIUS" />
          </>
        )}
      </div>
      <SourceInspector />
      <SignInDialog />
      <DraftingCursor variant="app" />
      <TopLoader active={!mode || catalog.loading} />
    </div>
  );
}

/** Path whose heading last received focus; starts at the landing path so first load keeps focus at the top. */
let focusedPath = typeof window === "undefined" ? "" : window.location.pathname;

/** Glass top bar: title (h1), optional centre content, and actions that end with the mode pill. */
export function TopBar({
  title,
  crumbs,
  sub,
  center,
  actions,
  below,
}: {
  title: string;
  crumbs?: { to?: string; label: string }[];
  /** One line under the title saying what is open, such as the vehicles being compared. */
  sub?: ReactNode;
  center?: ReactNode;
  actions?: ReactNode;
  /** A second row inside the same card, such as the simulation's step bar. */
  below?: ReactNode;
}) {
  const { mode, calculations, dataset, syntheticCalculations, productionCalculations } = useData();
  const h1 = useRef<HTMLHeadingElement>(null);
  const bar = useRef<HTMLElement>(null);
  // Sticky panels below the bar (summary, parameter groups) sit under its real height, which changes
  // with the step row and the compact state; a fixed token let them slide beneath it.
  useEffect(() => {
    const el = bar.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => document.documentElement.style.setProperty("--topbar-live", `${el.offsetHeight}px`));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = `${title} · MOBIUS`;
  }, [title]);
  // After in-app navigation, move focus to the new heading so screen readers announce it. Not on
  // first load: there the skip link must stay the first Tab stop. (StrictMode-safe: compares paths.)
  useEffect(() => {
    if (pathname === focusedPath) return;
    focusedPath = pathname;
    const a = document.activeElement;
    if (a && a !== document.body && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName)) return;
    h1.current?.focus({ preventScroll: true });
  }, [pathname]);
  return (
    <header ref={bar} className="glass topbar" data-has-below={below ? true : undefined}>
      <div className="topbar-row">
      <div className="title">
        {crumbs && (
          <nav className="crumbs" aria-label="Breadcrumb">
            {crumbs.map((c, i) => (
              <span key={c.label}>
                {c.to ? <Link to={c.to}>{c.label}</Link> : c.label}
                {i < crumbs.length - 1 && " /"}
              </span>
            ))}
          </nav>
        )}
        <h1 ref={h1} tabIndex={-1}>
          {title}
        </h1>
        {sub && <p className="topbar-sub">{sub}</p>}
      </div>
      {center && <div className="center">{center}</div>}
      <div className="end">
        <div className="status-capsule">
          {actions}
          {mode && (
            <span className="mode-seg">
              <ModePill mode={mode} demo={dataset === "demo"} synthetic={syntheticCalculations && !productionCalculations} />
              {(mode !== "live" || !calculations) && <ModeNote mode={mode} />}
            </span>
          )}
        </div>
      </div>
      </div>
      {below && <div className="topbar-below">{below}</div>}
    </header>
  );
}

/** Standard page: top bar, then the mode explanation where it changes meaning, then content. */
export function Page({
  title,
  crumbs,
  actions,
  center,
  children,
}: {
  title: string;
  crumbs?: { to?: string; label: string }[];
  actions?: ReactNode;
  center?: ReactNode;
  lede?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      <TopBar title={title} crumbs={crumbs} actions={actions} center={center} />
      <main className="page page-pad" id="main">
        {children}
      </main>
    </>
  );
}
