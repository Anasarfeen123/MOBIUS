// /api/v1 contract types. Mirrors docs/api-contract.md.
// Taxonomy + health are implemented by the API; run/result/comparison types are the
// Track 4 proposal pending Track 3 sign-off (see "Proposed resources" in the contract).

export type Tier = "A" | "B" | "C";
export type FunctionalUnit = "vehicle_km" | "passenger_km" | "tonne_km";
export type DataMode = "live" | "cached" | "illustrative";
export type EngineKind = "openlca-ipc" | "numpy-fallback" | "hybrid" | "illustrative-model";

export const STAGES = [
  "materials",
  "components",
  "assembly",
  "distribution",
  "use",
  "maintenance",
  "end_of_life",
] as const;
export type Stage = (typeof STAGES)[number];

export interface Health {
  status: "ok" | "degraded";
  version: string;
  database: boolean;
  engine: EngineKind;
  engine_reachable: boolean;
  /** True when this API can run synthetic (demo) data; a demo API sets only this one. */
  synthetic_executable?: boolean;
  /** True when this API can run real, published data. */
  production_executable?: boolean;
  method_approved?: boolean;
  research_characterisation_enabled?: boolean;
  internal_calculation_configured?: boolean;
  internal_access_authorized?: boolean;
  internal_calculation_executable?: boolean;
  /** Why a real run cannot run yet, in plain words; empty when it can. */
  production_blockers?: string[];
  internal_blockers?: string[];
}

export interface DatasetVersion {
  id: string;
  label: string;
  status: "draft" | "published" | "retired";
  created_at: string;
  published_at: string | null;
  is_synthetic?: boolean;
  research_reference_only?: boolean;
  variant_count?: number;
  pinned_count?: number;
  production_eligible?: boolean;
  research_eligible?: boolean;
  /** Label of the version this one derives from; null when none is recorded (architecture contract, d67fb6a). */
  parent_label?: string | null;
  /** Whether the version may be read publicly (architecture contract, d67fb6a). */
  public_disclosure_allowed?: boolean;
  /** Unresolved cut-off flows across the version's pinned product systems. */
  cutoff_count?: number;
  /** Version-level inventory summary from GET /dataset-versions. */
  inventory_completeness?: {
    status: InventoryCompletenessStatus;
    cutoff_flows: number;
    breakeven_suitable: boolean;
    comparison_suitable: boolean;
    executable_vehicle_count?: number;
    vehicle_count?: number;
    catalogue_available?: boolean;
    product_systems_available?: boolean;
    reasons?: string[];
  } | null;
}

// ---------------------------------------------------------------- composition, lineage, corrections
// Additive reads from docs/integration/database-frontend-contract.md (t4/database-architecture-integration, d67fb6a).
// An API without them answers 404; the UI then says the API does not provide them.
export interface CompositionLine {
  id: string;
  component: string;
  material_id: string;
  material_code: string;
  material_name: string;
  /** Null when the mass is withheld or not recorded. */
  mass_kg: number | null;
  mass_low_kg: number | null;
  mass_high_kg: number | null;
  basis: string;
  origin: string;
  source_id: string | null;
  locator: string | null;
  withheld: boolean;
}

export interface CompositionPage {
  variant_id: string;
  dataset_version: string;
  kerb_weight_kg: number | null;
  /** Null when any component mass is withheld or missing. */
  composition_kg: number | null;
  /** Fraction, not percent. */
  relative_error: number | null;
  /** The 3% mass-balance check; null when it cannot be evaluated. */
  within_tolerance: boolean | null;
  /** Null is unknown; false does not certify completeness elsewhere in the graph. */
  unresolved_material_cutoff: boolean | null;
  unresolved_material_kg: number | null;
  items: CompositionLine[];
  total: number;
  next_cursor: string | null;
}

export interface RecordCounts {
  added: number;
  removed: number;
  changed: number;
  unchanged: number;
}

export interface DatasetDifference {
  dataset_version: string;
  base_dataset_version: string;
  processes: RecordCounts;
  parameters: RecordCounts;
}

export interface CorrectionSummary {
  id: string;
  code: string;
  found_on: string;
  old_dataset_version: string | null;
  new_dataset_version: string | null;
  has_resolution: boolean;
  source_comparison?: "paired" | "not_applicable" | "unavailable";
}

export interface CorrectionPage {
  items: CorrectionSummary[];
  next_cursor: string | null;
}

/** One side of a stored record compared across a correction's version pair (#103 contract). */
export interface SourceDifferenceSide {
  record_id: string;
  /** Value, range and unit are null when the current licence withholds them. */
  value: number | null;
  low: number | null;
  high: number | null;
  unit: string | null;
  verification: string;
  withheld: boolean;
  citation: { id: string; citation_key: string; title: string; edition: string | null; locator: string | null } | null;
  licence: { code: string; may_store_values: boolean; may_transform_values: boolean; may_redistribute_values: boolean };
}

export interface SourceDifference {
  kind: "parameter" | "exchange";
  /** Parameter: [code]. Exchange: [process, direction, flow, is_reference, is_elementary, provider]. */
  identity: string[];
  previous: SourceDifferenceSide;
  successor: SourceDifferenceSide;
}

export interface SourceDifferencePage {
  correction_id: string;
  old_dataset_version: string;
  new_dataset_version: string;
  items: SourceDifference[];
  next_cursor: string | null;
}

// ---------------------------------------------------------------- taxonomy
export interface Subcategory {
  code: string;
  name: string;
  functional_unit: FunctionalUnit;
}

export interface Segment {
  code: string;
  name: string;
  regulatory_codes: string[];
  tier: Tier;
  subcategories: Subcategory[];
}

export interface Powertrain {
  code: string;
  name: string;
}

export type PairStatus = "planned_mvp" | "stretch_goal" | "data_pending";

export interface Pair {
  subcategory_code: string;
  powertrain_code: string;
  tier: Tier;
  status: PairStatus;
  /** category_profile.required_parameters: what a Tier B/C pair still needs before it can run. */
  required_inputs?: string[];
}

// ---------------------------------------------------------------- provenance
/** The six independent quality fields (docs/data-quality.md). */
export interface QualityFields {
  source_type: "government" | "peer_reviewed" | "industry" | "manufacturer" | "team";
  verification: "verified" | "unverified";
  origin: "india" | "foreign_or_generic";
  transformation: "none" | "derived" | "adapted";
  estimation_basis: "measured" | "declared" | "estimated";
  publication_status: "draft" | "reviewed" | "published" | "placeholder";
}

export interface SourceRef {
  id: string;
  citation_key: string;
  title: string;
  publisher?: string;
  edition?: string | null;
  published_on?: string | null;
  may_redistribute_documents?: boolean;
  locator: string;
  licence_code?: string;
  licence_attribution?: string | null;
  may_redistribute_values?: boolean;
  may_store_values?: boolean;
  may_transform_values?: boolean;
  document_sha256?: string | null;
  document_available?: boolean;
  history?: { version: string; date?: string | null; note?: string }[];
  /** Where the source document can be opened; null until the curator records it. */
  url?: string | null;
}

// ---------------------------------------------------------------- variants & parameters
export interface Variant {
  id: string;
  vehicle_identity_id?: string;
  subcategory_code: string;
  powertrain_code: string;
  sub_type: string | null;
  make: string;
  model: string;
  variant: string;
  model_year: number | null;
  kerb_weight_kg: number | null;
  functional_unit: FunctionalUnit;
  dataset_version: string;
  dataset_status?: DatasetVersion["status"];
  has_specifications?: boolean;
  has_product_system?: boolean;
  has_compatible_product_system?: boolean;
  coverage_reasons?: string[];
}

export interface CatalogPage<T> {
  items: T[];
  next_cursor: string | null;
  total: number;
}

export interface CatalogProcess {
  id: string;
  code: string;
  name: string;
  stage: Stage | null;
  dataset_version: string;
  verification: QualityFields["verification"];
  gwp_set: string | null;
  boundary: string;
}

export interface CatalogObservation {
  id: string;
  process_id: string;
  process_code: string;
  code: string;
  label: string;
  unit: string;
  value: number | null;
  withheld: string | null;
  may_redistribute_values?: boolean;
  quality: QualityFields;
  source: SourceRef | null;
  derivation_status: string;
  dataset_version: string;
  /** #103 additions; absent on APIs before it. */
  is_reference?: boolean;
  observation_kind?: "reference_flow" | "inventory_observation";
  citation_status?: "available" | "missing" | "withheld";
}

export type ParameterStatus = "sourced" | "assumption" | "source_required";

export interface ParameterDef {
  code: string;
  label: string;
  unit: string;
  /** Base value; null when the source is still required. */
  base: number | null;
  low: number | null;
  high: number | null;
  step: number;
  applies_to: string[]; // powertrain codes; empty = all
  status: ParameterStatus;
  why: string;
  source: SourceRef | null;
  quality: QualityFields | null;
  dataset_version?: string;
  note?: string;
  /** Set when the source's licence forbids redistributing values: base, range and locator are omitted. */
  withheld?: string | null;
}

export interface CoverageGap {
  code: string;
  label: string;
  stage: Stage | "parameter" | "scenario";
  reason: string;
  /** Whether an exploratory run may fill this gap with an explicit user assumption. */
  assumable: boolean;
  unit?: string;
  hint?: string;
  /** Exact rejected override keys, when the API can identify them. */
  override_codes?: string[] | null;
}

export interface EffectiveParameterRange {
  code: string;
  unit: string;
  base: number | null;
  low: number | null;
  high: number | null;
  source_id: string | null;
}

export interface Coverage {
  effective_override_ranges?: EffectiveParameterRange[] | null;
  applicable_override_codes?: string[] | null;
  variant_id: string;
  dataset_version?: string;
  complete: boolean;
  gaps: CoverageGap[];
  specifications?: {
    code: string;
    value: number | null;
    unit: string | null;
    evidence_class: string | null;
    /** Raw grade recorded at the source; the gate's verdict is evidence_disposition / effective_disposition. */
    evidence_grade: string | null;
    evidence_disposition?: "verified" | "internal_research_permitted" | "unverified" | "unsourced" | "licence_restricted";
    effective_disposition?: string;
    verification_passed?: boolean;
    disposition_reason?: string | null;
    source_id: string | null;
    locator: string | null;
    withheld: boolean;
  }[];
  product_system?: {
    engine: "openlca-ipc" | "numpy-fallback" | "hybrid";
    engine_version: string;
    synthetic: boolean;
    boundary: string;
    characterisation: string;
    model_content_sha256: string | null;
  } | null;
}

// ---------------------------------------------------------------- scenario & runs
export type GridScenario = "constant" | "switch_to_renewables" | "high_ambition" | "user_defined";
export type Blend = "E0" | "E10" | "E20";
export type Ar6Edition = "2021" | "errata_2025";
export type HydrogenPathway = "grey" | "blue" | "green";
export type FuelBoundaryMode = "legacy_ttw" | "e0_full_chain_research" | "e20_full_chain_research";

export interface Scenario {
  dataset_version: string;
  lifetime_km: number;
  years: number;
  grid_scenario: GridScenario;
  blend: Blend;
  full_chain: boolean;
  fuel_boundary_mode?: FuelBoundaryMode;
  ar6_edition?: Ar6Edition;
  validation_mode?: ValidationMode | null;
  /** Explicit modeled hydrogen supply scenario; never inferred by the frontend. */
  hydrogen_pathway?: HydrogenPathway | null;
  occupancy: number;
  battery_replacement: 0 | 1;
  cell_country: "IN" | "CN";
  /** Adjusted values for sourced parameters, and values for gaps the user chose to assume. */
  overrides: Record<string, number>;
  /** Codes in `overrides` that are user assumptions filling a SOURCE_REQUIRED gap. */
  user_assumptions: string[];
}

export interface RunCreate {
  variant_id: string;
  scenario: Scenario;
}

export type RunStatus = "queued" | "running" | "succeeded" | "failed";

export interface Run {
  id: string;
  variant_id: string;
  status: RunStatus;
  snapshot_hash: string;
  dataset_version: string;
  engine: EngineKind;
  mode: DataMode;
  created_at: string;
  finished_at: string | null;
  error: { code: string; message: string } | null;
}

export interface StageResult {
  stage: Stage;
  kg_co2e: number;
}

export interface InputUse {
  code: string;
  label: string;
  stage: Stage;
  value: number;
  unit: string;
  share_of_total: number;
  contribution_kind?: "positive" | "biogenic_removal" | "negative_elementary_flow";
  share_of_positive?: number | null;
  source: SourceRef | null;
  quality: QualityFields;
}

export interface QualityShares {
  /** Per field: value → share of total (each field sums to 1). */
  by_field: Record<keyof QualityFields, Record<string, number>>;
  /** Overlapping flags, reported separately. */
  proxy: number;
  adapted: number;
  estimated: number;
  /** Share resting on values the user typed to fill a gap. */
  user_assumption: number;
  attribution_basis?: "positive_contributions" | "absolute_negative_contributions";
  positive_total_kg_co2e?: number | null;
  negative_total_kg_co2e?: number;
  negative_by_kind?: Record<string, number>;
  negative_by_field?: Record<keyof QualityFields, Record<string, number>>;
}

export type ScenarioClassification =
  | "illustrative_synthetic"
  | "internal_research_scenario"
  | "validated_production";

export type InventoryCompletenessStatus =
  | "COMPLETE"
  | "PARTIAL"
  | "RESEARCH_PROXY"
  | "NOT_APPLICABLE"
  | "NOT_ASSESSED"
  | "BLOCKED";

export interface InventoryCompleteness {
  status: InventoryCompletenessStatus;
  connected_flows: number;
  cutoff_flows: number;
  recovered_coproduct_flows: number;
  total_flows: number;
  cutoff_codes: string[];
  stage_coverage: Record<string, { connected: number; cutoff: number; recovered_coproduct: number }>;
  breakeven_suitable: boolean;
  comparison_suitable: boolean;
  warning?: string | null;
}

export interface ScientificSuitability {
  mathematical_comparable: boolean;
  comparison_suitable: boolean;
  breakeven_suitable: boolean;
  publication_eligible: boolean;
  status: "SUITABLE" | "LIMITED_PARTIAL" | "RESEARCH_ONLY" | "BLOCKED" | "INCOMPATIBLE";
  reasons: string[];
}

export interface HybridDetail {
  hybrid_engine_version?: string;
  component_versions?: Record<string, string>;
  numpy_kg_co2e?: number | null;
  openlca_kg_co2e?: number | null;
  characterisation_method?: string;
  characterisation_method_version?: string;
  impact_category_id?: string;
  stage_contributions?: Partial<Record<Stage, number>>;
  unharmonized_exchanges?: string[];
  missing_stages?: string[];
  covered_stages?: string[];
  execution_plan_sha256?: string;
  characterisation_sha256?: string;
  method_equivalence_sha256?: string;
  export_hashes?: Record<string, string>;
}

export interface PublicSnapshot {
  run_id: string;
  snapshot_hash: string;
  snapshot: {
    disclosure_scope?: "public" | "internal_educational";
    dataset_version: string;
    variant_id: string;
    variant?: Pick<Variant, "make" | "model" | "variant" | "model_year" | "powertrain_code" | "kerb_weight_kg">;
    specifications?: Record<string, number | string | null>;
    specification_units?: Record<string, string>;
    specification_metadata?: Record<string, {
      verification?: string;
      evidence_grade?: string;
      derivation_status?: string;
      source_observation_status?: string;
    }>;
    spec_sources?: Record<string, SourceRef>;
    parameters?: Record<string, number | null>;
    applicable_parameter_codes?: string[];
    parameter_defs?: Record<string, { label?: string; unit?: string; verification?: string; source_permissions?: { display?: boolean } }>;
    source_refs?: Record<string, SourceRef>;
    source_documents?: { source_id: string; sha256: string }[];
  };
}

export interface RunResult {
  run_id: string;
  variant_id: string;
  snapshot_hash: string;
  dataset_version: string;
  engine: EngineKind;
  mode: DataMode;
  illustrative: boolean;
  disclosure_scope?: "public" | "internal_educational";
  research_scenario?: boolean;
  scenario_classification?: ScenarioClassification;
  limitations?: string[];
  limitation_codes?: string[];
  validation_mode?: ValidationMode | null;
  validation_warnings?: ValidationFinding[];
  inventory_completeness?: InventoryCompleteness | null;
  scientific_suitability?: ScientificSuitability | null;
  hybrid_detail?: HybridDetail | null;
  characterisation?: {
    method_id: string | null;
    edition: Ar6Edition | null;
    version: string | null;
    approval_status: "approved" | "proposed" | "research" | "illustrative" | "unknown";
    status: "pinned" | "illustrative" | "unavailable";
  } | null;
  functional_unit: FunctionalUnit;
  lifetime_km: number;
  total_kg_co2e: number;
  stages: StageResult[];
  /** Substitution credits, reported separately, always <= 0, never netted. */
  eol_credit_kg_co2e: number;
  /** F: fixed lifecycle emissions counted at purchase. */
  fixed_kg_co2e: number;
  /** v: distance-dependent emissions per km (use + maintenance). */
  per_km_kg_co2e: number;
  quality_shares: QualityShares;
  inputs: InputUse[];
  scenario: Scenario;
  versions: Record<string, string>;
  annual_use_kg_co2e?: number[];
  fuel_boundary?: {
    mode?: FuelBoundaryMode;
    ar6_edition?: Ar6Edition;
    mixed_gwp_disclosed?: boolean;
  } | null;
}

// ---------------------------------------------------------------- comparison & sensitivity
export type BreakevenOutcome =
  | "ev_lower_beyond_d"
  | "ev_lower_from_first_km"
  | "ev_lower_only_up_to_d"
  | "ev_never_lower"
  | "no_crossover"
  | "multiple_crossovers"
  | "endpoint_equality"
  /** API: arithmetic compares, but break-even is not scientifically suitable; no distance reported. */
  | "unavailable";

export interface Comparison {
  run_ids: [string, string];
  comparable: boolean;
  reasons: string[];
  difference_kg_co2e: number; // run_ids[0] minus run_ids[1]
  breakeven: { outcome: BreakevenOutcome; d_star_km: number | null; within_lifetime: boolean | null; crossovers_km?: number[] };
  cumulative: { variant_id: string; points: [number, number][] }[];
  illustrative: boolean;
  disclosure_scope?: "public" | "internal_educational";
  research_scenario?: boolean;
  scenario_classification?: ScenarioClassification;
  limitations?: string[];
  limitation_codes?: string[];
  validation_mode?: ValidationMode | null;
  validation_warnings?: ValidationFinding[];
  inventory_completeness?: InventoryCompleteness | null;
  scientific_suitability?: ScientificSuitability | null;
  breakeven_definitive?: boolean;
  breakeven_available?: boolean;
  breakeven_unavailable_reason?: string | null;
}

export interface TornadoBar {
  code: string;
  label: string;
  unit: string;
  low_value: number;
  high_value: number;
  low_difference: number;
  high_difference: number;
}

export interface Tornado {
  baseline_difference: number;
  bars: TornadoBar[];
  illustrative: boolean;
  disclosure_scope?: "public" | "internal_educational";
  research_scenario?: boolean;
  scenario_classification?: ScenarioClassification;
  limitations?: string[];
  limitation_codes?: string[];
  validation_mode?: ValidationMode | null;
  validation_warnings?: ValidationFinding[];
  inventory_completeness?: InventoryCompleteness | null;
  scientific_suitability?: ScientificSuitability | null;
  excluded?: { code: string; reason: string }[];
}

export interface ApiErrorBody {
  error: { code: string; message: string; details: Record<string, unknown> };
}

export type ValidationMode = "HACKATHON" | "RESEARCH" | "PUBLICATION";
export type ValidationSeverity = "ERROR" | "WARNING" | "INFO";

export interface ValidationFinding {
  rule_code: string;
  severity: ValidationSeverity;
  dataset_version: string;
  variant_id: string | null;
  field: string | null;
  mode: ValidationMode;
  message: string;
  remediation?: string | null;
  evidence_ref?: string | null;
}

export interface CanonicalCategorySummary {
  code: string;
  name: string;
  regulatory_codes: string[];
  tier: Tier;
  subcategory_count: number;
  variant_count: number;
  dataset_version: string | null;
  dataset_status: string | null;
}

export interface CanonicalReleaseStatus {
  canonical_release_enabled: boolean;
  active_release: {
    release_key: string;
    label: string;
    release_role: string;
    is_active?: boolean;
    dataset_version: string;
    categories: Record<string, {
      segment_code: string;
      segment_name: string;
      dataset_version: string;
      dataset_status: string;
    }>;
  } | null;
  categories: CanonicalCategorySummary[];
}
