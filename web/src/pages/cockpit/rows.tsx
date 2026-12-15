import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import type { CoverageGap, ParameterDef } from "../../api/types";
import { InfoTip } from "../../components/Tip";
import { ParamStatusBadge, QualityBadges, Range } from "../../components/ui";
import { useAssessment } from "../../context/AssessmentContext";
import { useCatalog } from "../../context/CatalogContext";
import { useInspector } from "../../context/InspectorContext";
import { num } from "../../lib/format";
import { DEMO_DATASET_VERSION } from "../../lib/datasetLineage";
import { STAGE_LABEL } from "../../lib/labels";
import { rangeError, validate } from "./params";
import { needsHydrogenPathway, scenarioFix, sentence } from "./scenarioGaps";

// ------------------------------------------------------------------ parameter row
export function ParamRow({ p, hint }: { p: ParameterDef; hint?: string }) {
  const { state, setOverride, setAssumption, updateScenario } = useAssessment();
  const { inspect } = useInspector();
  const s = state.scenario;
  const required = p.status === "source_required";
  const current = p.code === "lifetime_km" ? s.lifetime_km : (s.overrides[p.code] ?? p.base);
  const [draft, setDraft] = useState(current === null || current === undefined ? "" : String(current));
  useEffect(() => {
    if (document.activeElement?.id === `p-${p.code}`) return; // never rewrite what the user is typing
    setDraft(current === null || current === undefined ? "" : String(current));
  }, [current, p.code]);
  const [focused, setFocused] = useState(false);
  const value = draft === "" ? NaN : Number(draft.replace(/,/g, ""));
  // Large numbers read with grouping (150,000) except while the field is being edited.
  const shown = !focused && Number.isFinite(value) && Math.abs(value) >= 10_000 ? value.toLocaleString("en-GB") : draft;
  const error =
    draft === "" ? (required ? null : "Enter a number.") : (validate(value, p.unit, p.code) ?? (required ? null : rangeError(p, value)));
  const ranged = p.low !== null && p.high !== null && p.low !== p.high;
  const changed = !required && p.base !== null && Number.isFinite(value) && value !== p.base;
  const filled = required && draft !== "" && !error;
  const id = `p-${p.code}`;

  const commit = (raw: string) => {
    setDraft(raw);
    const v = raw === "" ? NaN : Number(raw.replace(/,/g, ""));
    // An empty required field clears the assumption. An empty or invalid sourced field keeps the
    // last good value until a valid number is typed: nothing the API would refuse is ever sent.
    if (required && raw === "") return setAssumption(p.code, null);
    if (validate(v, p.unit, p.code) || (!required && rangeError(p, v))) return;
    if (required) return setAssumption(p.code, v);
    if (p.code === "lifetime_km") return updateScenario({ lifetime_km: v });
    setOverride(p.code, v === p.base ? null : v);
  };

  // On licence hold the value can't be shown or adjusted here: say so instead of an empty field.
  if (p.withheld)
    return (
      <div className="prow" id={`param-${p.code}`} data-withheld="true">
        <div className="prow-top">
          <span className="prow-label">{p.label}</span>
          <span className="badge badge-neutral" title={p.withheld}>
            WITHHELD · LICENCE
          </span>
        </div>
        <div className="prow-meta">
          <button type="button" className="src" onClick={() => inspect({ kind: "parameter", parameter: p })}>
            {p.source ? p.source.publisher || p.source.title || `${p.source.citation_key} · ${p.source.licence_code ?? "?"} licence` : "No source yet"}
          </button>
        </div>
        <span className="why">{p.withheld}.</span>
      </div>
    );

  return (
    <div className="prow" id={`param-${p.code}`} data-changed={changed} data-required={required} data-filled={filled}>
      <div className="prow-top">
        <span className="prow-label">
          <label htmlFor={id}>{p.label}</label>
          {!required && p.why && (
            <InfoTip label={`Why ${p.label} matters`} title={p.label}>
              {p.why}
            </InfoTip>
          )}
        </span>
        <input
          id={id}
          className="input"
          inputMode="decimal"
          value={shown}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          placeholder={required ? "Assume…" : undefined}
          aria-invalid={!!error}
          aria-describedby={`${id}-unit ${id}-meta${error ? ` ${id}-err` : ""}`}
          onChange={(e) => commit(e.target.value.trim())}
        />
        <span className="prow-unit" id={`${id}-unit`}>
          {p.unit}
        </span>
      </div>
      {ranged && (
        <div className="prow-range">
          <span>{num(p.low!)}</span>
          <Range label={`${p.label} within sourced range`} min={p.low!} max={p.high!} step={p.step} value={Number.isFinite(value) ? value : (p.base ?? p.low!)} onChange={(v) => commit(String(v))} />
          <span>{num(p.high!)}</span>
        </div>
      )}
      <div className="prow-meta" id={`${id}-meta`}>
        {filled ? <QualityBadges quality={null} userAssumption /> : <ParamStatusBadge status={p.status} />}
        {changed && <span className="badge">ADJUSTED</span>}
        <button
          type="button"
          className="src"
          title={p.why}
          onClick={() => inspect({ kind: "parameter", parameter: p, value: Number.isFinite(value) ? value : undefined, userAssumption: filled })}
        >
          {p.source ? `${p.source.publisher ?? p.source.title}${p.source.edition ? ` · ${p.source.edition}` : ""}` : "No source yet"}
        </button>
        {changed && (
          <button type="button" className="btn btn-ghost btn-sm" style={{ marginLeft: "auto", height: 22 }} onClick={() => commit(String(p.base))}>
            Reset
          </button>
        )}
      </div>
      {error && (
        <span className="field-error" id={`${id}-err`}>
          {error}
        </span>
      )}
      {required && (
        <span className="why">
          {p.why}
          {!filled && hint && <> <span className="ink-2">{hint}</span></>}
        </span>
      )}
    </div>
  );
}

export function GapRow({ g, variant }: { g: CoverageGap; variant: string }) {
  // Same anatomy as ParamRow: label · input · unit on one line, badge and reason below.
  const { state, setAssumption, updateScenario } = useAssessment();
  const v = state.scenario.overrides[g.code];
  // A refused scenario setting names its setting and offers the change that clears it.
  const invalidOverride = g.stage === "scenario" && !g.assumable && (
    g.code === "INVALID_OVERRIDE" ||
    /Override parameter is not consumed by this production model|Unknown parameter overrides|Override outside source range/i.test(g.reason)
  );
  const rejectedCodes = (g.override_codes ?? []).filter((code) => code in state.scenario.overrides);
  // Older API builds omit the rejected keys; offer an explicit reset, not a silent guess.
  const resetCodes = g.override_codes?.length ? rejectedCodes : Object.keys(state.scenario.overrides);
  const hydrogenPathway = !g.assumable && (
    g.code === "HYDROGEN_PATHWAY_REQUIRED" ||
    (g.stage === "scenario" && needsHydrogenPathway(g.reason)) ||
    g.code === "h2_wtt_kg_co2e_per_kg"
  );
  const fix = g.stage === "scenario" && !g.assumable && !invalidOverride && !hydrogenPathway ? scenarioFix(g.reason) : null;
  // VERSION_MISMATCH is an integrity check on the dataset (for example a product system edited after
  // it was pinned), not missing evidence: label it as out of date and offer a dataset that runs.
  const stale = g.code === "VERSION_MISMATCH";
  // The API has no enabled method for this dataset's characterisation: a setting of the deployment, not
  // missing evidence. No assumption changes it, so say so and point to the stored runs instead.
  const noMethod = !stale && /is not approved for production runs|No enabled characterisation method/i.test(g.reason ?? "");
  // Unique per row: two vehicles can lack the same input, and every refused scenario setting shares one code.
  const id = `g-${g.code}-${useId().replace(/[^A-Za-z0-9_-]/g, "")}`;
  const [draft, setDraft] = useState(v === undefined ? "" : String(v));
  useEffect(() => {
    if (document.activeElement?.id === id) return;
    setDraft(v === undefined ? "" : String(v));
  }, [v, id]);
  const filled = v !== undefined;
  const value = draft === "" ? NaN : Number(draft);
  const error = draft === "" ? null : validate(value, g.unit ?? "", g.code);
  // The input's description: its unit, its status, why it is missing, and any validation message.
  const described = [g.unit && `${id}-unit`, `${id}-status`, `${id}-why`, error && `${id}-err`].filter(Boolean).join(" ");
  return (
    <div className="prow" data-required="true" data-filled={filled}>
      <div className="prow-top">
        <label htmlFor={id}>
          {hydrogenPathway ? "Hydrogen supply pathway" : invalidOverride ? "Parameter overrides" : stale ? "Dataset version" : noMethod ? "Calculation method" : fix ? `Scenario: ${fix.label}` : g.label} <span className="ink-3" style={{ fontWeight: 500 }}>· {variant}</span>
        </label>
        {g.assumable ? (
          <input
            id={id}
            className="input"
            inputMode="decimal"
            aria-label={`Assumption for ${g.label}`}
            placeholder="Assume…"
            value={draft}
            aria-invalid={!!error}
            aria-describedby={described}
            onChange={(e) => {
              const raw = e.target.value.trim();
              setDraft(raw);
              const n = Number(raw);
              if (raw === "") setAssumption(g.code, null);
              else if (!validate(n, g.unit ?? "", g.code)) setAssumption(g.code, n);
            }}
          />
        ) : stale ? (
          <DemoPairFix describedBy={`${id}-why`} />
        ) : noMethod ? (
          <Link className="btn btn-glass btn-sm prow-fix" to="/app/reports" aria-describedby={`${id}-why`}>
            Open stored runs
          </Link>
        ) : hydrogenPathway ? (
          <Link className="btn btn-glass btn-sm prow-fix" to="/app?step=scenario" aria-describedby={`${id}-why`}>
            Choose hydrogen pathway
          </Link>
        ) : invalidOverride ? (
          <button type="button" className="btn btn-glass btn-sm prow-fix" aria-describedby={`${id}-why`}
            disabled={!resetCodes.length}
            onClick={() => {
              const overrides = { ...state.scenario.overrides };
              resetCodes.forEach((code) => delete overrides[code]);
              updateScenario({ overrides, user_assumptions: state.scenario.user_assumptions.filter((code) => !resetCodes.includes(code)) });
            }}>
            {g.override_codes?.length ? "Remove rejected overrides" : "Reset all overrides"}
          </button>
        ) : fix ? (
          <button type="button" className="btn btn-glass btn-sm prow-fix" aria-describedby={`${id}-why`} onClick={() => updateScenario(fix.patch)}>
            {fix.action}
          </button>
        ) : (
          <span className="small prow-cannot">Cannot be assumed</span>
        )}
        {g.assumable && (
          <span className="prow-unit" id={g.unit ? `${id}-unit` : undefined}>
            {g.unit}
          </span>
        )}
      </div>
      <div className="prow-meta" id={`${id}-status`}>
        <span className="badge">{g.stage === "parameter" ? "Parameter" : g.stage === "scenario" ? "Scenario" : STAGE_LABEL[g.stage]}</span>
        {filled ? (
          <QualityBadges quality={null} userAssumption />
        ) : stale ? (
          <span className="badge badge-stale">
            <i /> OUT OF DATE
          </span>
        ) : noMethod ? (
          <span className="badge badge-stale">
            <i /> NOT ENABLED HERE
          </span>
        ) : hydrogenPathway ? (
          <span className="badge badge-stale"><i /> PATHWAY REQUIRED</span>
        ) : invalidOverride ? (
          <span className="badge badge-stale"><i /> INVALID OVERRIDE</span>
        ) : (
          <span className="badge badge-source_required">
            <i /> SOURCE REQUIRED
          </span>
        )}
      </div>
      {error && (
        <span className="field-error" id={`${id}-err`}>
          {error}
        </span>
      )}
      <span className="why" id={`${id}-why`}>
        {g.assumable ? (
          <>
            {sentence(g.reason)}
            {g.hint && <> <span className="ink-2">{g.hint}</span></>}
          </>
        ) : stale ? (
          `${sentence(g.reason)} This dataset version failed its integrity check, so it can't be calculated until Track 3 re-pins it. Choose another dataset version.`
        ) : noMethod ? (
          `${sentence(g.reason)} This deployment doesn't have that method switched on, so it can't calculate this dataset, and no value entered here changes that. The stored runs for this pair are in Reports.`
        ) : hydrogenPathway ? (
          <>{sentence(g.reason)} In an authorized hackathon scenario, explicitly select an available hydrogen supply pathway in Scenario. The comparative full-chain setting must be off for FCEV; hydrogen upstream emissions remain included through the selected WTT factor.</>
        ) : invalidOverride ? (
          <>{sentence(g.reason)} {g.override_codes?.length
            ? `Rejected inputs: ${g.override_codes.join(", ")}. Remove these adjustments to use the model's base values; other inputs are kept.`
            : "This API did not identify the rejected inputs. Reset all overrides and assumptions, then reapply only supported adjustments."}</>
        ) : fix ? (
          `${sentence(g.reason)} Calculations can't use this setting until its data is sourced.`
        ) : (
          `${sentence(g.reason)} This needs sourced data and can't be filled with an assumption.`
        )}
      </span>
    </div>
  );
}

/** Switches to the Nexon demo pair, whose pins verify. Shown only when that pair is listed and not already chosen. */
function DemoPairFix({ describedBy }: { describedBy: string }) {
  const { versions, selectedVersion, selectVersion } = useCatalog();
  const { state, toggleVariant } = useAssessment();
  if (selectedVersion === DEMO_DATASET_VERSION || !versions.some((v) => v.label === DEMO_DATASET_VERSION)) {
    return <span className="small prow-cannot">Needs re-pinning</span>;
  }
  return (
    <button
      type="button"
      className="btn btn-glass btn-sm prow-fix"
      aria-describedby={describedBy}
      onClick={() => {
        // Vehicle ids belong to one dataset version, so the choice is cleared as the Vehicles step does.
        state.variantIds.forEach((v) => toggleVariant(v));
        selectVersion(DEMO_DATASET_VERSION);
      }}
    >
      Use the demo pair
    </button>
  );
}
