import { STAGES, type RunResult } from "../../api/types";
import { STAGE_LABEL } from "../../lib/labels";
import { num } from "../../lib/format";

export function EvidenceList({ values }: { values: Record<string, string | number | null | undefined> }) {
  return <dl className="kv evidence-list">
    {Object.entries(values).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? "Unavailable"}</dd></div>)}
  </dl>;
}

export function HybridEvidence({ run }: { run: RunResult }) {
  if (run.engine !== "hybrid") return null;
  const hybrid = run.hybrid_detail;
  const amount = (value?: number | null) => value == null ? undefined : `${num(value, 2)} kg CO2e`;
  return <>
    <h4 className="evidence-subhead">Hybrid calculation</h4>
    <EvidenceList values={{
      "NumPy contribution": amount(hybrid?.numpy_kg_co2e),
      "openLCA contribution": amount(hybrid?.openlca_kg_co2e),
      "Combined lifecycle emissions": amount(run.total_kg_co2e),
      "Characterization method": hybrid?.characterisation_method,
      "Method version": hybrid?.characterisation_method_version,
      "Hybrid engine version": hybrid?.hybrid_engine_version,
      "Impact category": hybrid?.impact_category_id,
      "Missing stages": hybrid?.missing_stages?.map((stage) => STAGE_LABEL[stage as keyof typeof STAGE_LABEL] ?? stage).join(", ") || (hybrid?.missing_stages ? "None reported" : undefined),
      "Unharmonized exchanges": hybrid?.unharmonized_exchanges?.join(", ") || (hybrid?.unharmonized_exchanges ? "None reported" : undefined),
      "Execution plan SHA-256": hybrid?.execution_plan_sha256,
      "Characterization SHA-256": hybrid?.characterisation_sha256,
      "Method equivalence SHA-256": hybrid?.method_equivalence_sha256,
      ...Object.fromEntries(Object.entries(hybrid?.component_versions ?? {}).map(([key, value]) => [`Component · ${key}`, value])),
      ...Object.fromEntries(Object.entries(hybrid?.export_hashes ?? {}).map(([key, value]) => [`Export · ${key}`, value])),
    }} />
    {hybrid?.stage_contributions && <details>
      <summary>Hybrid stage contributions</summary>
      <EvidenceList values={Object.fromEntries(STAGES.map((stage) => [
        STAGE_LABEL[stage], hybrid.missing_stages?.includes(stage) ? "Missing" : amount(hybrid.stage_contributions?.[stage]),
      ]))} />
    </details>}
  </>;
}

export function RunLimitations({ run }: { run: RunResult }) {
  const inventory = run.inventory_completeness;
  const suitability = run.scientific_suitability;
  const notes = [...new Set([...(run.limitations ?? []), ...(suitability?.reasons ?? []), ...(inventory?.warning ? [inventory.warning] : [])])];
  return <>
    <EvidenceList values={{
      "Inventory status": inventory?.status,
      "Inventory flows": inventory && `${inventory.connected_flows} connected · ${inventory.cutoff_flows} cut off · ${inventory.recovered_coproduct_flows} recovered coproduct · ${inventory.total_flows} total`,
      "Cutoff codes": inventory?.cutoff_codes.join(", ") || (inventory ? "None reported" : undefined),
      "Scientific suitability": suitability?.status,
      "Definitive comparison": suitability ? (suitability.comparison_suitable ? "Suitable" : "Unsuitable") : undefined,
      "Definitive breakeven": suitability ? (suitability.breakeven_suitable ? "Suitable" : "Unsuitable") : undefined,
      "Publication eligibility": suitability ? (suitability.publication_eligible ? "Eligible" : "Ineligible") : undefined,
    }} />
    {notes.length > 0 && <ul className="evidence-notes">{notes.map((note) => <li key={note}>{note}</li>)}</ul>}
  </>;
}
