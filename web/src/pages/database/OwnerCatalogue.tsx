import { useState, type FormEvent } from "react";
import type { LiveSource } from "../../data/source";
import { Panel } from "../../components/ui";

interface OwnerVehicle {
  id: string;
  make: string | null;
  model: string;
  variant: string;
  model_year: number | null;
  category: string;
  powertrain: string;
  status: string;
  dataset_version: string;
  kerb_weight_kg: number | null;
  kerb_weight_evidence: { grade: string; locator: string } | null;
  functional_unit: string;
  evidence_grades: string[];
  uncertainty: string;
  source_key: string | null;
  source_locator: string | null;
  specification_count: number;
  model_boundary: string | null;
  cutoff_reasons: string[];
  model_form?: string;
  study_exclusions?: string[];
  cutoff_scope?: {
    vehicle_reachable: number | null;
    dataset_background: number;
    other_vehicle_reachable: number | null;
    dataset_total: number;
  };
  engine: string | null;
  calculation_readiness?: string | null;
  archived_relationship_count?: number | null;
  historical_run_id?: string | null;
}

export interface OwnerCatalogueData {
  vehicles: OwnerVehicle[];
  archive: OwnerVehicle[];
  model_versions?: OwnerVehicle[];
  competition_demo?: {
    dataset_version: string;
    engine: string;
    functional_unit: string;
    results: { powertrain: string; total_kg_co2e: number }[];
  };
  coverage_summary?: {
    structural_pairs: number;
    version_consistent_pairs: number;
    currently_calculable_research_pairs: number;
    publicly_calculable_pairs: number;
  };
  pairs: {
    subcategory: string;
    powertrain: string;
    functional_unit: string;
    identity_status: string;
    existing_limitations: string | null;
    same_version_structure?: boolean;
  }[];
  corrections: {
    type: string; table: string; row_id: string;
    projection: Record<string, string | number | null>;
  }[];
}

function label(code: string) {
  return code.replaceAll("_", " ");
}

export function OwnerCatalogue({ source }: { source: LiveSource }) {
  const [data, setData] = useState<OwnerCatalogueData>();
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(false);
  const [view, setView] = useState("vehicles");
  const [query, setQuery] = useState("");
  const unlock = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const token = new FormData(form).get("ownerToken");
    if (typeof token !== "string" || !token) return;
    form.reset();
    setError(false);
    setLoading(true);
    try {
      setData(await source.ownerCatalogue(token));
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  };
  if (!data) return <form onSubmit={unlock}>
    <label>Owner catalogue access <input className="input" name="ownerToken" type="password" required autoComplete="off" /></label>
    <button className="btn" disabled={loading} type="submit">Unlock owner catalogue</button>
    {error && <p role="alert">Owner catalogue access is unavailable.</p>}
  </form>;
  const needle = query.trim().toLowerCase();
  const sourceRows = view === "archive" ? data.archive : view === "models" ? data.model_versions ?? [] : data.vehicles;
  const vehicles = sourceRows.filter((v) =>
    [v.make, v.model, v.variant, v.category, v.powertrain, v.dataset_version, label(v.status)].join(" ").toLowerCase().includes(needle));
  const pairs = data.pairs.filter((p) =>
    [p.subcategory, p.powertrain, label(p.identity_status)].join(" ").toLowerCase().includes(needle));
  const corrections = data.corrections.filter((c) =>
    [label(c.type), c.table, c.row_id, ...Object.values(c.projection)].join(" ").toLowerCase().includes(needle));
  return <Panel title="Owner-reviewed vehicle catalogue">
    <p>{data.pairs.length} category-powertrain pairs · {data.vehicles.length + data.archive.length} representative identities</p>
    {data.coverage_summary && <p>
      {data.coverage_summary.structural_pairs} pairs with inventory · {data.coverage_summary.version_consistent_pairs} with same-version inventory
      {" · "}{data.coverage_summary.currently_calculable_research_pairs} with a verified research calculation
      {" · "}{data.coverage_summary.publicly_calculable_pairs} publicly calculable
    </p>}
    {data.competition_demo && <details>
      <summary>Nexon comparison · research only</summary>
      <p>Partial lifecycle inventory. Scientific ranking, definitive breakeven and public release are unavailable.</p>
      <p>{data.competition_demo.dataset_version} · {data.competition_demo.engine} · functional unit {label(data.competition_demo.functional_unit)}</p>
      <ul>{data.competition_demo.results.map((r) => <li key={r.powertrain}>
        {r.powertrain === "BEV" ? "Nexon EV" : "Nexon petrol"} · {r.total_kg_co2e.toLocaleString("en-IN", {maximumFractionDigits: 1})} kg CO₂e over the modeled lifetime
      </li>)}</ul>
    </details>}
    <div className="row database-toolbar">
      <label>Owner catalogue view <select className="input" value={view} onChange={(e) => setView(e.target.value)}>
        <option value="vehicles">Current vehicle records</option>
        {data.model_versions && <option value="models">Product system versions</option>}
        <option value="pairs">Category-powertrain coverage</option>
        <option value="archive">Historical and synthetic records</option>
        <option value="corrections">Presentation corrections</option>
      </select></label>
      <label>Filter owner catalogue <input className="input" type="search" value={query}
        onChange={(e) => setQuery(e.target.value)} /></label>
    </div>
    {view === "pairs" ? <ul>{pairs.map((p) => <li key={`${p.subcategory}/${p.powertrain}`}>
      {p.subcategory} · {p.powertrain} · {label(p.identity_status)} · {label(p.functional_unit)}
      {p.existing_limitations && <p>{p.existing_limitations}</p>}
    </li>)}</ul> : view === "corrections" ? <ul>{corrections.map((c) => <li key={`${c.type}/${c.row_id}`}>
      <strong>{label(c.type)}</strong> · {label(c.table)} · <code>{c.row_id}</code>
      <dl>{Object.entries(c.projection).map(([key, value]) =>
        <div key={key}><dt>{label(key)}</dt><dd>{value ?? "Unknown"}</dd></div>)}</dl>
    </li>)}</ul> : <ul>{vehicles.map((v) => <li key={v.id}><details>
      <summary>{[v.make, v.model, v.variant].filter(Boolean).join(" · ")} · {label(v.status)}</summary>
      <dl>
        <dt>Model year</dt><dd>{v.model_year ?? "Unknown"}</dd>
        <dt>Kerb weight</dt><dd>{v.kerb_weight_kg === null ? "Unavailable" : `${v.kerb_weight_kg} kg`}
          {v.kerb_weight_evidence && ` · ${label(v.kerb_weight_evidence.grade)} · ${v.kerb_weight_evidence.locator}`}</dd>
        <dt>Dataset</dt><dd>{v.dataset_version}</dd>
        <dt>Specifications</dt><dd>{v.specification_count || "Unavailable"}</dd>
        <dt>Evidence grades</dt><dd>{v.evidence_grades.map(label).join(", ") || "Unavailable"}</dd>
        <dt>Provenance</dt><dd>{[v.source_key, v.source_locator].filter(Boolean).join(" · ") || "Unavailable"}</dd>
        <dt>Uncertainty</dt><dd>{v.uncertainty}</dd>
        <dt>Functional unit</dt><dd>{label(v.functional_unit)}</dd>
        {v.model_form && <><dt>Model type</dt><dd>{label(v.model_form)}</dd></>}
        <dt>Model boundary</dt><dd>{v.model_boundary ? label(v.model_boundary) : "Unavailable"}</dd>
        {v.engine && <><dt>Engine</dt><dd>{v.engine}</dd></>}
        {v.calculation_readiness && <><dt>Calculation readiness</dt><dd>{v.calculation_readiness}</dd></>}
        {!!v.archived_relationship_count && <><dt>Archived material links</dt><dd>{v.archived_relationship_count}</dd></>}
        {v.historical_run_id && <><dt>Stored historical run</dt><dd><code>{v.historical_run_id}</code></dd></>}
        {v.cutoff_scope && <>
          <dt>Vehicle-reachable cutoff exchanges</dt>
          <dd>{v.cutoff_scope.vehicle_reachable ?? "Not applicable to this model type"}</dd>
          {v.cutoff_reasons.length > 0 && <dd><ul>
            {v.cutoff_reasons.map((reason) => <li key={reason}>{reason}</li>)}
          </ul></dd>}
          {v.cutoff_scope.other_vehicle_reachable !== null && <>
            <dt>Cutoffs reachable only from other vehicle models</dt>
            <dd>{v.cutoff_scope.other_vehicle_reachable}</dd>
          </>}
          <dt>Dataset background cutoffs outside all vehicle graphs</dt>
          <dd>{v.cutoff_scope.dataset_background}</dd>
          <dt>All registered dataset cutoffs</dt>
          <dd>{v.cutoff_scope.dataset_total}</dd>
        </>}
        {!!v.study_exclusions?.length && <><dt>Aggregate study boundaries and exclusions</dt><dd><ul>
          {v.study_exclusions.map((reason) => <li key={reason}>{reason}</li>)}
        </ul></dd></>}
      </dl>
    </details></li>)}</ul>}
  </Panel>;
}
