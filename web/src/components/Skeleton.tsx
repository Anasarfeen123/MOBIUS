// Loading placeholders shaped like the content they stand in for, so the page does not jump when
// data arrives. Each skeleton reuses the real layout class of what it replaces (db-stats, seg-list,
// the results hero) and announces itself once to assistive technology.
import type { CSSProperties, ReactNode } from "react";

/** One shimmering block. Width and height accept any CSS length. */
export function Bone({ w = "100%", h = 12, r, className, style }: { w?: number | string; h?: number | string; r?: number | string; className?: string; style?: CSSProperties }) {
  return <span className={`bone${className ? ` ${className}` : ""}`} style={{ width: w, height: h, borderRadius: r, ...style }} aria-hidden="true" />;
}

/** Wrapper that is announced as busy, with a visually hidden label. */
export function SkeletonRegion({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div className={`sk${className ? ` ${className}` : ""}`} role="status" aria-busy="true" aria-live="polite">
      <span className="sr-only">{label}…</span>
      {children}
    </div>
  );
}

/** A few lines of text, the last one shorter. */
export function SkeletonText({ lines = 3, gap = 10 }: { lines?: number; gap?: number }) {
  return (
    <span className="sk-text" style={{ gap }}>
      {Array.from({ length: lines }, (_, i) => (
        <Bone key={i} w={i === lines - 1 ? "62%" : i % 2 ? "88%" : "100%"} />
      ))}
    </span>
  );
}

/** Four stat cards, as on the Database overview. */
export function StatCardsSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="db-stats">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="db-stat sk-card">
          <Bone w={40} h={40} r={12} />
          <span className="sk-text" style={{ gap: 8 }}>
            <Bone w={56} h={26} r={6} />
            <Bone w="60%" />
            <Bone w="80%" h={10} />
          </span>
        </div>
      ))}
    </div>
  );
}

/** Filter chip rows. */
export function ChipsSkeleton({ rows = 2 }: { rows?: number }) {
  const widths = [52, 96, 84, 110, 76, 92, 70];
  return (
    <div className="sk-chips">
      {Array.from({ length: rows }, (_, r) => (
        <div key={r} className="sk-chip-row">
          <Bone w={64} h={10} />
          {widths.slice(0, r === 0 ? 2 : widths.length).map((w, i) => (
            <Bone key={i} w={w} h={30} r={999} />
          ))}
        </div>
      ))}
    </div>
  );
}

/** A table: a header strip and rows whose first column has a title and a code line. */
export function TableSkeleton({ rows = 6, cols = 5 }: { rows?: number; cols?: number }) {
  const tracks = `minmax(0, 2.2fr) repeat(${cols - 1}, minmax(0, 1fr))`;
  return (
    <div className="sk-table">
      <div className="sk-row sk-head" style={{ gridTemplateColumns: tracks }}>
        {Array.from({ length: cols }, (_, i) => (
          <Bone key={i} w={i === 0 ? 90 : 64} h={10} />
        ))}
      </div>
      {Array.from({ length: rows }, (_, r) => (
        <div key={r} className="sk-row" style={{ gridTemplateColumns: tracks }}>
          <span className="sk-text" style={{ gap: 7 }}>
            <Bone w={r % 2 ? "78%" : "92%"} h={13} />
            <Bone w="46%" h={10} />
          </span>
          {Array.from({ length: cols - 1 }, (_, i) => (
            <Bone key={i} w={i === 1 ? "50%" : i === cols - 2 ? "86%" : "64%"} h={i === 0 ? 22 : 12} r={i === 0 ? 999 : undefined} />
          ))}
        </div>
      ))}
    </div>
  );
}

/** A list of rows with a leading mark, a title and a trailing control. */
export function ListSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="sk-list">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="sk-list-row">
          <Bone w={18} h={18} r={999} />
          <span className="sk-text" style={{ gap: 7 }}>
            <Bone w={i % 2 ? "54%" : "70%"} h={13} />
            <Bone w="38%" h={10} />
          </span>
          <Bone w={120} h={32} r={10} />
        </div>
      ))}
    </div>
  );
}

/** Step 1 of the simulation: a heading and the six segment rows. */
export function VehicleStepSkeleton() {
  return (
    <SkeletonRegion label="Loading vehicle segments and parameters" className="sk-pad">
      <span className="sk-text" style={{ gap: 12 }}>
        <Bone w="44%" h={26} r={8} />
        <Bone w="36%" />
      </span>
      <Bone w={80} h={12} style={{ marginTop: 18 }} />
      <div className="seg-list sk-seg-list">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="sk-seg">
            <Bone w={18} h={18} r={999} />
            <Bone w={20} h={16} r={4} />
            <Bone w={i % 2 ? "46%" : "58%"} h={14} />
            <Bone w={72} h={10} style={{ marginLeft: "auto" }} />
          </div>
        ))}
      </div>
    </SkeletonRegion>
  );
}

/** Results: the hero (headline and two figures), the view tabs and a chart. */
export function ResultsSkeleton() {
  const bars = [62, 88, 40, 74, 30, 54, 22];
  return (
    <SkeletonRegion label="Loading results" className="sk-results">
      <div className="sk-hero">
        <Bone w={140} h={22} r={999} />
        <Bone w="58%" h={30} r={8} />
        <div className="sk-hero-figs">
          {[0, 1, 2].map((i) => (
            <span key={i} className="sk-text" style={{ gap: 8 }}>
              <Bone w={70} h={10} />
              <Bone w={120} h={34} r={8} />
              <Bone w={90} h={10} />
            </span>
          ))}
        </div>
      </div>
      <div className="sk-tabs">
        {[96, 84, 110, 92].map((w, i) => (
          <Bone key={i} w={w} h={14} />
        ))}
      </div>
      <div className="sk-chart">
        {bars.map((h, i) => (
          <span key={i} className="sk-bar-row">
            <Bone w={84} h={10} />
            <Bone w={`${h}%`} h={22} r={6} />
          </span>
        ))}
      </div>
    </SkeletonRegion>
  );
}

/**
 * A whole app page, for route changes and while the data source connects. `kind` picks the body
 * that matches the page being opened: the Database table, the Simulation steps, or reading text.
 */
export function PageSkeleton({ label = "Loading page", kind = "text" }: { label?: string; kind?: "table" | "simulation" | "text" }) {
  return (
    <SkeletonRegion label={label} className="sk-page">
      <div className="sk-page-head glass">
        <span className="sk-text" style={{ gap: 10 }}>
          <Bone w={110} h={10} />
          <Bone w={260} h={26} r={8} />
        </span>
        <Bone w={150} h={34} r={999} />
      </div>
      {kind === "table" ? (
        <>
          <StatCardsSkeleton />
          <div className="glass sk-pad">
            <ChipsSkeleton rows={1} />
            <TableSkeleton rows={5} />
          </div>
        </>
      ) : kind === "simulation" ? (
        <div className="sk-sim">
          <div className="glass">
            <VehicleStepSkeleton />
          </div>
          <div className="glass sk-pad sk-sim-side">
            <Bone w="60%" h={18} />
            <ListSkeletonCompact />
          </div>
        </div>
      ) : (
        <div className="sk-read">
          <div className="glass sk-pad">
            <Bone w="40%" h={22} r={8} />
            <SkeletonText lines={4} />
            <Bone w="100%" h={160} r={14} style={{ marginTop: 8 }} />
            <SkeletonText lines={3} />
          </div>
          <div className="glass sk-pad sk-read-side">
            <Bone w="50%" h={12} />
            <SkeletonText lines={5} gap={14} />
          </div>
        </div>
      )}
    </SkeletonRegion>
  );
}

function ListSkeletonCompact() {
  return (
    <span className="sk-text" style={{ gap: 18, marginTop: 6 }}>
      {[0, 1, 2, 3].map((i) => (
        <span key={i} className="row" style={{ gap: 12 }}>
          <Bone w={18} h={18} r={6} />
          <span className="sk-text" style={{ gap: 6 }}>
            <Bone w={70} h={10} />
            <Bone w="70%" h={13} />
          </span>
        </span>
      ))}
    </span>
  );
}

/** The skeleton for an app route, chosen by its path. */
export function AppRouteSkeleton({ pathname, label }: { pathname: string; label?: string }) {
  const kind = pathname.startsWith("/app/database") ? "table" : pathname === "/app" || pathname === "/app/" ? "simulation" : "text";
  return <PageSkeleton kind={kind} label={label} />;
}

/** The public site: a hero with a heading, text and two buttons, then three cards. */
export function SiteSkeleton() {
  return (
    <SkeletonRegion label="Loading page" className="sk-site">
      <span className="sk-text" style={{ gap: 16, maxWidth: 720 }}>
        <Bone w={120} h={12} />
        <Bone w="92%" h={44} r={10} />
        <Bone w="70%" h={44} r={10} />
        <Bone w="80%" h={14} />
        <Bone w="64%" h={14} />
        <span className="row" style={{ gap: 12, marginTop: 8 }}>
          <Bone w={160} h={44} r={999} />
          <Bone w={140} h={44} r={999} />
        </span>
      </span>
      <div className="sk-site-cards">
        {[0, 1, 2].map((i) => (
          <div key={i} className="glass sk-pad">
            <Bone w={36} h={36} r={10} />
            <SkeletonText lines={3} />
          </div>
        ))}
      </div>
    </SkeletonRegion>
  );
}

/** Thin progress line pinned to the top of the window while something loads. */
export function TopLoader({ active }: { active: boolean }) {
  return <div className="top-loader" data-active={active || undefined} aria-hidden="true" />;
}
