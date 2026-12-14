import { LINEAGE_LABEL, datasetLineage, orderByLineage } from "../../lib/datasetLineage";
import type { DatasetVersion } from "../../api/types";
import "./dataset-inventory.css";

export type DatasetKind = "published" | "draft" | "retired" | "synthetic" | "reference";

/** One label per version. Demo and reference-only flags outrank the stored status. */
export function datasetKind(v: DatasetVersion): DatasetKind {
  if (v.is_synthetic) return "synthetic";
  if (v.research_reference_only) return "reference";
  return v.status;
}

export const KIND_LABEL: Record<DatasetKind, string> = {
  published: "Published",
  draft: "Draft",
  retired: "Retired",
  synthetic: "Synthetic demo",
  reference: "Reference only",
};

const INVENTORY: Record<string, string> = {
  COMPLETE: "Complete",
  PARTIAL: "Partial",
  RESEARCH_PROXY: "Research proxy",
  BLOCKED: "Blocked",
  NOT_APPLICABLE: "No product systems",
  NOT_ASSESSED: "Not assessed: no vehicles or pinned models",
};

function use(v: DatasetVersion): string {
  if (v.research_reference_only) return "Reference only";
  if (v.production_eligible) return "Production runs";
  if (v.research_eligible) return "Research runs only";
  return "Not calculation-ready";
}

/** Plain account of what this session's catalogue includes and leaves out. */
export function accessNote(internalAuthorized: boolean, internalConfigured: boolean): string {
  const quarantine = "The API doesn't report quarantine.";
  if (internalAuthorized) return `Includes the draft and research versions your internal session may read. ${quarantine}`;
  return `Only public-catalogue versions are listed; draft and research versions are hidden, and the API doesn't say how many${
    internalConfigured ? ". Sign in for internal research under Simulation › Vehicles to see them" : ""
  }. ${quarantine}`;
}

interface Props {
  versions: DatasetVersion[];
  selected: string | null | undefined;
  onSelect: (label: string) => void;
  internalAuthorized: boolean;
  internalConfigured: boolean;
}

/** Every dataset version this session can read: status, coverage and use side by side. */
export function DatasetInventory({ versions, selected, onSelect, internalAuthorized, internalConfigured }: Props) {
  const lineage = datasetLineage(versions);
  const counts = new Map<DatasetKind, number>();
  for (const v of versions) counts.set(datasetKind(v), (counts.get(datasetKind(v)) ?? 0) + 1);
  const summary = (Object.keys(KIND_LABEL) as DatasetKind[])
    .filter((k) => counts.get(k))
    .map((k) => `${counts.get(k)} ${KIND_LABEL[k].toLowerCase()}`)
    .join(" · ");
  return (
    <div className="dataset-inventory">
      <div className="dataset-inventory-head">
        <p className="dataset-inventory-summary">
          <strong>{versions.length} {versions.length === 1 ? "version" : "versions"} visible</strong> <span>{summary}</span>
        </p>
        <p className="dataset-inventory-access">{accessNote(internalAuthorized, internalConfigured)}</p>
      </div>
      {versions.length > 1 && <div className="table-wrap dataset-inventory-scroll" role="region" aria-label="Dataset versions table" tabIndex={0}>
        <table className="table dataset-inventory-table">
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Status</th>
              <th scope="col">Vehicles</th>
              <th scope="col">Inventory</th>
              <th scope="col">Use</th>
              <th scope="col">Public catalogue</th>
              <th scope="col"><span className="sr-only">Select</span></th>
            </tr>
          </thead>
          <tbody>
            {orderByLineage(versions, lineage).map((v) => {
              const kind = datasetKind(v);
              const role = lineage.get(v.label);
              const current = v.label === selected;
              const inv = v.inventory_completeness;
              return (
                <tr key={v.id} aria-current={current ? "true" : undefined} data-current={current || undefined} data-lineage={role}>
                  <th scope="row">
                    {v.label}
                    {role && <span className="dataset-lineage" data-role={role}>{LINEAGE_LABEL[role]}</span>}
                    <span className="small ink-3">
                      {v.published_at ? `published ${v.published_at.slice(0, 10)}` : `created ${v.created_at.slice(0, 10)}`}
                      {v.parent_label ? ` · from ${v.parent_label}` : ""}
                    </span>
                  </th>
                  <td><span className="dataset-kind" data-kind={kind}>{KIND_LABEL[kind]}</span></td>
                  <td>
                    {v.variant_count ?? "—"}
                    {v.pinned_count != null && <span className="small ink-3">{v.pinned_count} pinned</span>}
                  </td>
                  <td>
                    {inv ? INVENTORY[inv.status] ?? inv.status : "—"}
                    {inv && inv.cutoff_flows > 0 && <span className="small ink-3">{inv.cutoff_flows} cut-off flows</span>}
                  </td>
                  <td>{use(v)}</td>
                  <td>{v.public_disclosure_allowed === undefined ? "—" : v.public_disclosure_allowed ? "Allowed" : "Authorized only"}</td>
                  <td>
                    {current ? <span className="small ink-3">Selected</span>
                      : <button type="button" className="link-btn" aria-label={`Open ${v.label}`} onClick={() => onSelect(v.label)}>Open</button>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>}
    </div>
  );
}
