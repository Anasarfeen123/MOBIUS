import { lazy, Suspense, useEffect, type ComponentType } from "react";
import { MotionLayer } from "./components/MotionLayer";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { SiteSkeleton, TopLoader } from "./components/Skeleton";
import { AssessmentProvider } from "./context/AssessmentContext";
import { CatalogProvider } from "./context/CatalogContext";
import { DataProvider, requestedMode, useData } from "./context/DataContext";
import { InspectorProvider } from "./context/InspectorContext";
import type { DataSource } from "./data/source";

/** Every page's code by route, so it can be fetched before anyone lands on it. */
const loaders: {
  match: (path: string) => boolean;
  load: () => Promise<unknown>;
}[] = [];
const page = <T extends string>(
  load: () => Promise<Record<T, ComponentType>>,
  name: T,
  match: (path: string) => boolean = () => false,
) => {
  let pending: Promise<{ default: ComponentType }> | undefined;
  const get = () => (pending ??= load().then((m) => ({ default: m[name] })));
  loaders.push({ match, load: get });
  return lazy(get);
};
const fetchFor = (path: string) =>
  loaders.forEach((l) => l.match(path) && void l.load().catch(() => {}));

/**
 * Pages fetch ahead only when a visitor expresses intent to open them. Large result and 3D chunks
 * stay out of the initial download until needed, including on production builds with idle time.
 */
function usePreloadPages() {
  useEffect(() => {
    const onIntent = (e: Event) => {
      const a = (e.target as Element | null)?.closest?.("a[href]");
      const href = a?.getAttribute("href");
      if (href?.startsWith("/")) fetchFor(href.split(/[?#]/)[0]);
    };
    document.addEventListener("pointerover", onIntent, { passive: true });
    document.addEventListener("focusin", onIntent);
    document.addEventListener("touchstart", onIntent, { passive: true });
    return () => {
      document.removeEventListener("pointerover", onIntent);
      document.removeEventListener("focusin", onIntent);
      document.removeEventListener("touchstart", onIntent);
    };
  }, []);
}

const is = (p: string) => (path: string) => path === p;
const site = (path: string) =>
  ["/", "/stages", "/provenance", "/study"].includes(path);
const Home = page(() => import("./pages/Home"), "Home", is("/"));
const SiteLayout = page(
  () => import("./pages/site/SiteLayout"),
  "SiteLayout",
  site,
);
const Stages = page(
  () => import("./pages/site/Stages"),
  "Stages",
  is("/stages"),
);
const Provenance = page(
  () => import("./pages/site/Provenance"),
  "Provenance",
  is("/provenance"),
);
const Study = page(() => import("./pages/site/Study"), "Study", is("/study"));
const Cockpit = page(
  () => import("./pages/cockpit/Cockpit"),
  "Cockpit",
  (p) => p === "/app" || p === "/app/",
);
const Database = page(
  () => import("./pages/Database"),
  "Database",
  is("/app/database"),
);
const Methodology = page(
  () => import("./pages/Methodology"),
  "Methodology",
  is("/app/methodology"),
);
const HistoricalResults = page(
  () => import("./pages/results/HistoricalResults"),
  "HistoricalResults",
  is("/app/snapshot"),
);
const Reports = page(
  () => import("./pages/Reports"),
  "Reports",
  is("/app/reports"),
);
const CuratorReview = page(
  () => import("./pages/CuratorReview"),
  "CuratorReview",
  is("/app/curate"),
);
const NotFound = page(() => import("./pages/NotFound"), "NotFound");
const DevGallery = page(() => import("./pages/DevGallery"), "DevGallery");

export function AppRoutes() {
  usePreloadPages();
  const { pathname } = useLocation();
  return (
    <>
      <MotionLayer />
      <Suspense
        fallback={
          <>
            <TopLoader active />
            {pathname === "/" ? (
              <div
                className="hsheet hsheet-blank"
                role="status"
                aria-label="Loading page"
              />
            ) : (
              <SiteSkeleton />
            )}
          </>
        }
      >
        <Routes>
          <Route element={<SiteLayout />}>
            <Route path="/" element={<Home />} />
            <Route path="/stages" element={<Stages />} />
            <Route path="/provenance" element={<Provenance />} />
            <Route path="/study" element={<Study />} />
          </Route>
          <Route path="/app" element={<AppShell />}>
            <Route index element={<Cockpit />} />
            {/* Earlier wizard and results URLs land in the cockpit. */}
            <Route path="assess/*" element={<Navigate to="/app" replace />} />
            <Route
              path="results"
              element={<Navigate to="/app?step=results" replace />}
            />
            <Route
              path="compare"
              element={
                <Navigate to="/app?step=results&tab=sensitivity" replace />
              }
            />
            <Route path="database" element={<Database />} />
            <Route path="methodology" element={<Methodology />} />
            <Route path="snapshot" element={<HistoricalResults />} />
            <Route path="reports" element={<Reports />} />
            <Route path="curate" element={<CuratorReview />} />
            {import.meta.env.DEV && (
              <Route path="dev" element={<DevGallery />} />
            )}
            <Route path="*" element={<NotFound />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </>
  );
}

/** Everything that holds data from one API: remounted when the dataset switches, so nothing carries over. */
function DatasetScope() {
  const { pathname } = useLocation();
  const { dataset, internalAuthorized, mode, syntheticCalculations } =
    useData();
  const illustrative =
    mode === "illustrative" || (!mode && requestedMode() === "illustrative");
  const defaultBlend =
    illustrative || dataset === "demo" || syntheticCalculations ? "E20" : "E0";
  const scopeKey = `${dataset}:${internalAuthorized}:${defaultBlend}`;
  return (
    <CatalogProvider key={scopeKey} operationalOnly={pathname === "/app" || pathname === "/app/"}>
      <AssessmentProvider
        scope={dataset === "demo" ? "demo" : undefined}
        persist={illustrative}
        defaultBlend={defaultBlend}
      >
        <InspectorProvider>
          <AppRoutes />
        </InspectorProvider>
      </AssessmentProvider>
    </CatalogProvider>
  );
}

export default function App({ source }: { source?: DataSource }) {
  return (
    <DataProvider source={source}>
      <DatasetScope />
    </DataProvider>
  );
}
