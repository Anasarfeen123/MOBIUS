import { useId, type ReactNode } from "react";
import { motion } from "motion/react";
import { Link } from "react-router-dom";
import type { DataMode, PairStatus, ParameterStatus, QualityFields } from "../api/types";
import { PAIR_STATUS_LABEL } from "../lib/labels";
import { LABEL_MEANING, labelsFor } from "../lib/quality";
import { BrandMark } from "./BrandMark";
import { Icon, type IconName } from "./Icon";
import { SkeletonRegion, SkeletonText } from "./Skeleton";
import { useData } from "../context/DataContext";

// ------------------------------------------------------------ brand
export function Mark({ size = 44, to = "/" }: { size?: number; to?: string }) {
  return (
    <Link className="mark" to={to} aria-label="MOBIUS home" style={{ width: size, height: size }}>
      <BrandMark size={size} />
    </Link>
  );
}

export function Wordmark({ to = "/" }: { to?: string }) {
  return (
    <Link className="wordmark" to={to} aria-label="MOBIUS home">
      <BrandMark size={32} />
      <span>MOBIUS</span>
    </Link>
  );
}

// ------------------------------------------------------------ panel
export function Panel({
  title,
  sub,
  actions,
  children,
  className = "",
  bodyClass = "panel-body",
  foot,
  label,
}: {
  title?: ReactNode;
  sub?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClass?: string;
  foot?: ReactNode;
  label?: string;
}) {
  return (
    <section className={`glass panel ${className}`} aria-label={label ?? (typeof title === "string" ? title : undefined)}>
      {(title || actions) && (
        <header className="panel-head">
          <div>
            {title && <h2>{title}</h2>}
            {sub && <p className="sub">{sub}</p>}
          </div>
          {actions && <div className="row" style={{ gap: 6 }}>{actions}</div>}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
      {foot && <footer className="panel-foot">{foot}</footer>}
    </section>
  );
}

// ------------------------------------------------------------ badges
/**
 * Quality labels derived from the six fields. Every badge carries its word.
 * With no quality record, `hasSource` decides the word: a cited value without labels reads
 * NO QUALITY LABELS; SOURCE REQUIRED is kept for values that have no source at all.
 */
export function QualityBadges({
  quality,
  userAssumption,
  hasSource = false,
}: {
  quality: QualityFields | null;
  userAssumption?: boolean;
  hasSource?: boolean;
}) {
  if (userAssumption)
    return (
      <span className="badge-row">
        <span className="badge badge-user" title="A value you entered to fill a gap. Exploratory only.">
          <i /> USER ASSUMPTION
        </span>
      </span>
    );
  if (!quality && hasSource)
    return (
      <span className="badge-row">
        <span className="badge badge-unlabelled" title="Cited, but no quality labels are recorded for this value yet">
          <i /> NO QUALITY LABELS
        </span>
      </span>
    );
  if (!quality)
    return (
      <span className="badge-row">
        <span className="badge badge-source_required">
          <i /> SOURCE REQUIRED
        </span>
      </span>
    );
  const labels = labelsFor(quality);
  return (
    <span className="badge-row">
      {labels.map((l) => (
        <span key={l} className={`badge badge-${l.toLowerCase()}`} title={LABEL_MEANING[l]}>
          <i /> {l.replace("_", " ")}
        </span>
      ))}
      {quality.verification === "unverified" && (
        <span className="badge badge-unverified" title="Not yet read from the primary source by a curator">
          <i /> UNVERIFIED
        </span>
      )}
    </span>
  );
}

export function ParamStatusBadge({ status }: { status: ParameterStatus }) {
  const label = { sourced: "SOURCED", assumption: "DEFAULT", source_required: "SOURCE REQUIRED" }[status];
  return (
    <span className={`badge badge-${status}`}>
      <i /> {label}
    </span>
  );
}

export function PairBadge({ status }: { status: PairStatus }) {
  return <span className={`badge badge-${status}`}>{PAIR_STATUS_LABEL[status].toUpperCase()}</span>;
}

// ------------------------------------------------------------ data mode
const MODE_COPY: Record<DataMode, { word: string; text: string }> = {
  live: { word: "LIVE", text: "Results calculated on the engine for the pinned dataset version." },
  cached: { word: "CACHED", text: "Showing stored, verified run snapshots. No new calculation is running." },
  illustrative: {
    word: "ILLUSTRATIVE",
    text: "Interface development data. These are not MOBIUS results and must not be quoted.",
  },
};

/**
 * The word for data that is not a MOBIUS result. In LIVE mode such data can only come from the
 * synthetic test fixture, so it says SYNTHETIC; offline it is the bundled ILLUSTRATIVE example.
 */
export function useNotMobiusWord(): "Synthetic" | "Illustrative" {
  return useData().mode === "live" ? "Synthetic" : "Illustrative";
}

export function ModePill({ mode, demo = false, synthetic = false }: { mode: DataMode; demo?: boolean; synthetic?: boolean }) {
  // The demo dataset is LIVE (a real API and engine) but synthetic: it says so instead of LIVE.
  if (demo && mode === "live")
    return (
      <span className="mode-pill demo" title="Demo dataset: synthetic vehicles and values, labelled and never to be quoted. Switch to Real data in the sidebar.">
        DEMO
      </span>
    );
  // A live API that can run only the synthetic fixture: the source is live, the data is not MOBIUS data.
  if (synthetic && mode === "live")
    return (
      <span
        className="mode-pill synthetic"
        title="Live API, synthetic test data: labelled, not MOBIUS results, never to be quoted."
      >
        LIVE · SYNTHETIC
      </span>
    );
  return (
    <span className={`mode-pill ${mode}`} title={MODE_COPY[mode].text}>
      {MODE_COPY[mode].word}
    </span>
  );
}

/** Full-width explanation strip; shown for CACHED and ILLUSTRATIVE, where it changes what numbers mean. */
/** The short form of the mode explanation, beside the pill in every top bar. */
export function ModeNote({ mode }: { mode: DataMode }) {
  const { calculations, blockers } = useData();
  const blocked = mode === "live" && !calculations && blockers.length > 0;
  return (
    <span className="mode-note" role="note" title={blocked ? `Real runs need:\n• ${blockers.join("\n• ")}` : undefined}>
      {mode === "illustrative"
        ? "Not MOBIUS results · do not quote"
        : mode === "cached"
          ? "Stored snapshots · no new calculation"
          : calculations
            ? "Calculations use a pinned dataset"
            : blocked
              ? `Database live · real runs blocked (${blockers.length})`
              : "Database live · runs need the calculation engine"}
    </span>
  );
}

export function ModeBanner({ mode, reason }: { mode: DataMode; reason?: string | null }) {
  const c = MODE_COPY[mode];
  return (
    <div role="status" className={`mode-strip ${mode}`}>
      <strong>{c.word}</strong>
      <span>{c.text}</span>
      {reason && mode !== "illustrative" && <span className="ink-3">({reason})</span>}
    </div>
  );
}

// ------------------------------------------------------------ banners and states
export function Banner({
  tone = "info",
  title,
  children,
  icon,
}: {
  tone?: "info" | "warning" | "critical" | "good";
  title?: ReactNode;
  children?: ReactNode;
  icon?: IconName;
}) {
  const i: IconName = icon ?? (tone === "good" ? "check" : tone === "info" ? "info" : "alert");
  return (
    <div className={`banner banner-${tone}`} role={tone === "critical" ? "alert" : undefined}>
      <Icon name={i} />
      <div>
        {title && <strong>{title}</strong>} {children}
      </div>
    </div>
  );
}

/** Generic placeholder for content without a shaped skeleton of its own (components/Skeleton.tsx). */
export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <SkeletonRegion label={label} className="sk-pad">
      <SkeletonText lines={3} />
    </SkeletonRegion>
  );
}

export function Empty({
  icon = "info",
  title,
  children,
  action,
}: {
  icon?: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="state">
      <Icon name={icon} />
      <h3>{title}</h3>
      {children && <p style={{ maxWidth: "56ch" }}>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const code = (error as { code?: string }).code;
  // An unpackaged cache is a build state, not a failure: retrying cannot change it.
  const empty = code === "CACHE_EMPTY";
  if (empty) onRetry = undefined;
  return (
    <div className="state" role={empty ? "status" : "alert"}>
      <Icon name="alert" style={{ color: empty ? "var(--ink-3)" : "var(--bad)" }} />
      <h3>{code === "NOT_AVAILABLE" ? "Not available yet" : empty ? "No cached results in this build" : "Something went wrong"}</h3>
      <p style={{ maxWidth: "58ch" }}>
        {error.message}
        {code && (
          <>
            {" "}
            <code className="mono">{code}</code>
          </>
        )}
      </p>
      {onRetry && (
        <button className="btn btn-glass btn-sm" onClick={onRetry}>
          <Icon name="refresh" /> Retry
        </button>
      )}
    </div>
  );
}

// ------------------------------------------------------------ tabs / segmented
export function Tabs<T extends string>({
  value,
  onChange,
  items,
  label,
  segmented = false,
}: {
  value: T;
  onChange: (v: T) => void;
  items: { value: T; label: string; disabled?: boolean }[];
  label: string;
  segmented?: boolean;
}) {
  const id = useId();
  return (
    <div className={segmented ? "segmented" : "tabs"} role={segmented ? "radiogroup" : "tablist"} aria-label={label}>
      {items.map((it) => (
        <button
          key={it.value}
          type="button"
          role={segmented ? "radio" : "tab"}
          className="tab"
          disabled={it.disabled}
          tabIndex={value === it.value ? 0 : -1}
          {...(segmented ? { "aria-checked": value === it.value } : { "aria-selected": value === it.value })}
          onClick={() => onChange(it.value)}
          onKeyDown={(e) => {
            if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
            e.preventDefault();
            const enabled = items.filter((x) => !x.disabled);
            const idx = enabled.findIndex((x) => x.value === value);
            const next = enabled[(idx + (e.key === "ArrowRight" ? 1 : enabled.length - 1)) % enabled.length];
            onChange(next.value);
            const parent = (e.currentTarget as HTMLElement).parentElement;
            requestAnimationFrame(() =>
              (parent?.querySelector('[aria-selected="true"],[aria-checked="true"]') as HTMLElement | null)?.focus(),
            );
          }}
        >
          {it.label}
          {value === it.value && (
            <motion.span layoutId={`tab-ink-${id}`} className={segmented ? "seg-pill" : "tab-ink"} transition={{ type: "spring", stiffness: 420, damping: 36 }} aria-hidden="true" />
          )}
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------ switch
export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
  disabled?: boolean;
}) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

/** Range input that paints its filled track (--p) so WebKit matches Firefox's progress fill. */
export function Range({
  value,
  min,
  max,
  step,
  onChange,
  label,
}: {
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  label: string;
}) {
  const p = max === min ? 0 : ((Math.min(Math.max(value, min), max) - min) / (max - min)) * 100;
  return (
    <input
      type="range"
      aria-label={label}
      min={min}
      max={max}
      step={step}
      value={Math.min(Math.max(value, min), max)}
      style={{ ["--p" as string]: `${p}%` }}
      onChange={(e) => onChange(Number(e.target.value))}
    />
  );
}
