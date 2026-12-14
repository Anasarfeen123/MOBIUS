"""Validated public Track 3 request contracts."""

from datetime import datetime
from enum import StrEnum
from math import isfinite
from typing import Any, Literal, get_args
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.calc.breakeven import Outcome
from app.vehicle_ingest import Quality


class GridScenario(StrEnum):
    CONSTANT = "constant"
    SWITCH_TO_RENEWABLES = "switch_to_renewables"
    HIGH_AMBITION = "high_ambition"
    USER_DEFINED = "user_defined"


class Blend(StrEnum):
    E0 = "E0"
    E10 = "E10"
    E20 = "E20"


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(min_length=1)
    lifetime_km: float = Field(gt=0, allow_inf_nan=False)
    years: int = Field(ge=1, le=100)
    grid_scenario: GridScenario
    blend: Blend
    full_chain: bool
    occupancy: float = Field(gt=0, allow_inf_nan=False)
    battery_replacement: int = Field(ge=0, le=1)
    cell_country: str = Field(pattern=r"^(IN|CN)$")
    fuel_boundary_mode: (
        Literal["legacy_ttw", "e0_full_chain_research", "e20_full_chain_research"] | None
    ) = None
    ethanol_pathway: str | None = None
    iluc_kg_co2e_per_l_ethanol: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    ar6_edition: Literal["2021", "errata_2025"] | None = None
    grid_ch4_boundary_mode: (
        Literal["full_overlap_disclosed", "exclude_unverified_grid_ch4"] | None
    ) = None
    e20_fe_penalty_basis: Literal["e20_calibrated", "e10_uncalibrated"] | None = None
    hydrogen_pathway: Literal["grey", "blue", "green"] | None = None
    overrides: dict[str, float] = Field(default_factory=dict)
    user_assumptions: list[str] = Field(default_factory=list)
    validation_mode: Literal["HACKATHON", "RESEARCH", "PUBLICATION"] | None = None

    @model_validator(mode="after")
    def validate_assumptions(self) -> "Scenario":
        if any(not isfinite(value) for value in self.overrides.values()):
            raise ValueError("overrides must contain finite values")
        if len(self.user_assumptions) != len(set(self.user_assumptions)):
            raise ValueError("user_assumptions contains duplicate codes")
        if set(self.user_assumptions) - self.overrides.keys():
            raise ValueError("each user_assumption needs an override")
        if self.hydrogen_pathway is not None and "h2_wtt_kg_co2e_per_kg" in self.user_assumptions:
            raise ValueError(
                "hydrogen_pathway cannot be combined with h2_wtt_kg_co2e_per_kg user_assumption"
            )
        if self.grid_scenario == GridScenario.USER_DEFINED and "grid_ef" not in self.overrides:
            raise ValueError("user_defined grid scenario requires grid_ef override")
        for code, value in self.overrides.items():
            if code in {"eta_chg", "k_rw"} and not 0 < value <= 1:
                raise ValueError(f"{code} must be within (0, 1]")
            if code == "lambda_td" and not 0 <= value < 1:
                raise ValueError("lambda_td must be within [0, 1)")
            if (
                code
                in {
                    "grid_ef",
                    "battery_ef",
                    "battery_kwh",
                    "gasoline_wtt_g_co2e_per_mj",
                    "ethanol_wtt_g_co2e_per_mj",
                    "ethanol_iluc_kg_co2e_per_l",
                    "coal_mining_ch4_per_mwh",
                    "coal_transport_per_mwh",
                    "grid_ch4_per_kwh",
                    "grid_n2o_per_kwh",
                    "h2_wtt_kg_co2e_per_kg",
                }
                and value < 0
            ):
                raise ValueError(f"{code} cannot be negative")
            if (
                code
                in {
                    "eta_batt",
                    "fe_test",
                    "ncv",
                    "density",
                    "ethanol_lhv_mj_per_l",
                    "ethanol_density_kg_per_l",
                }
                and value <= 0
            ):
                raise ValueError(f"{code} must be positive")
            if (
                code in {"grid_coal_share", "e20_ethanol_share", "cast_al_recycled_share", "uf_ev"}
                and not 0 <= value <= 1
            ):
                raise ValueError(f"{code} must be within [0, 1]")
            if (
                code in {"e20_fe_penalty_e20_tuned", "e20_fe_penalty_e10_tuned"}
                and not 0 <= value < 1
            ):
                raise ValueError(f"{code} must be within [0, 1)")
        return self


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variant_id: UUID
    scenario: Scenario


class PairOfRuns(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_ids: tuple[UUID, UUID]

    @model_validator(mode="after")
    def distinct(self) -> "PairOfRuns":
        if self.run_ids[0] == self.run_ids[1]:
            raise ValueError("run_ids must be distinct")
        return self


class Run(BaseModel):
    id: UUID
    variant_id: UUID
    status: Literal["queued", "running", "succeeded", "failed"]
    snapshot_hash: str
    dataset_version: str
    engine: Literal["openlca-ipc", "numpy-fallback", "hybrid"]
    mode: Literal["live"] = "live"
    created_at: datetime
    finished_at: datetime | None
    error: dict[str, str] | None


StageCode = Literal[
    "materials",
    "components",
    "assembly",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
]


class StageResult(BaseModel):
    stage: StageCode
    kg_co2e: float = Field(allow_inf_nan=False)


class CatalogObservation(BaseModel):
    id: UUID
    process_id: UUID
    process_code: str
    code: str
    label: str
    unit: str
    value: float | None
    withheld: str | None
    may_redistribute_values: bool
    quality: Quality
    source: dict[str, str | None] | None
    is_reference: bool
    observation_kind: Literal["reference_flow", "inventory_observation"]
    citation_status: Literal["available", "missing", "withheld"]
    derivation_status: str
    dataset_version: str


class CatalogObservationPage(BaseModel):
    items: list[CatalogObservation]
    next_cursor: str | None
    total: int


class QualityShares(BaseModel):
    by_field: dict[str, dict[str, float]]
    proxy: float = Field(ge=0, le=1.000001, allow_inf_nan=False)
    adapted: float = Field(ge=0, le=1.000001, allow_inf_nan=False)
    estimated: float = Field(ge=0, le=1.000001, allow_inf_nan=False)
    user_assumption: float = Field(ge=0, le=1.000001, allow_inf_nan=False)
    attribution_basis: Literal[
        "positive_contributions",
        "absolute_negative_contributions",
    ] = "positive_contributions"
    positive_total_kg_co2e: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    negative_total_kg_co2e: float = Field(default=0.0, le=0, allow_inf_nan=False)
    negative_by_kind: dict[str, float] = Field(default_factory=dict)
    negative_by_field: dict[str, dict[str, float]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def complete_fields(self) -> "QualityShares":
        from app.calc.quality import FIELDS

        if set(self.by_field) != set(FIELDS):
            raise ValueError("quality shares require all six fields")
        for field, shares in self.by_field.items():
            allowed = set(get_args(Quality.model_fields[field].annotation))
            if set(shares) - allowed:
                raise ValueError(f"unknown {field} quality category")
            if not all(isfinite(value) and 0 <= value <= 1.000001 for value in shares.values()):
                raise ValueError("quality shares must be finite fractions")
            if abs(sum(shares.values()) - 1) > 1e-6:
                raise ValueError("quality shares must sum to one")
        if self.negative_by_field:
            if set(self.negative_by_field) != set(FIELDS):
                raise ValueError("negative quality shares require all six fields")
            for field, shares in self.negative_by_field.items():
                allowed = set(get_args(Quality.model_fields[field].annotation))
                if set(shares) - allowed:
                    raise ValueError(f"unknown {field} quality category")
                if not all(isfinite(value) and 0 <= value <= 1.000001 for value in shares.values()):
                    raise ValueError("negative quality shares must be finite fractions")
                if abs(sum(shares.values()) - 1) > 1e-6:
                    raise ValueError("negative quality shares must sum to one")
        return self


InventoryCompletenessStatus = Literal["COMPLETE", "PARTIAL", "RESEARCH_PROXY", "BLOCKED"]


class InventoryCompleteness(BaseModel):
    status: InventoryCompletenessStatus
    connected_flows: int = Field(ge=0)
    cutoff_flows: int = Field(ge=0)
    recovered_coproduct_flows: int = Field(ge=0)
    total_flows: int = Field(ge=0)
    cutoff_codes: list[str] = Field(default_factory=list)
    stage_coverage: dict[str, dict[str, int]] = Field(default_factory=dict)
    breakeven_suitable: bool = True
    comparison_suitable: bool = True
    warning: str | None = None


class ScientificSuitability(BaseModel):
    mathematical_comparable: bool
    comparison_suitable: bool
    breakeven_suitable: bool
    publication_eligible: bool
    status: Literal[
        "SUITABLE",
        "LIMITED_PARTIAL",
        "RESEARCH_ONLY",
        "BLOCKED",
        "INCOMPATIBLE",
    ]
    reasons: list[str] = Field(default_factory=list)


class InputUse(BaseModel):
    code: str
    label: str
    stage: StageCode
    value: float = Field(allow_inf_nan=False)
    unit: str
    share_of_total: float = Field(allow_inf_nan=False)
    contribution_kind: Literal["positive", "biogenic_removal", "negative_elementary_flow"] = (
        "positive"
    )
    share_of_positive: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    source: dict[str, Any] | None
    quality: Quality
    assumption_codes: list[str] = Field(default_factory=list)


class CharacterisationMetadata(BaseModel):
    method_id: str | None
    edition: Literal["2021", "errata_2025"] | None
    version: str | None
    approval_status: Literal["approved", "proposed", "research", "illustrative", "unknown"]
    status: Literal["pinned", "illustrative", "unavailable"]


class HistoricalRun(BaseModel):
    id: UUID
    variant_id: UUID
    dataset_version: str
    engine: Literal["openlca-ipc", "numpy-fallback", "hybrid"]
    status: Literal["succeeded"]
    created_at: datetime
    finished_at: datetime | None
    snapshot_hash: str


class HistoricalRunPage(BaseModel):
    items: list[HistoricalRun]
    next_cursor: str | None


class GraphSource(BaseModel):
    id: UUID
    citation_key: str
    title: str
    publisher: str | None = None
    edition: str | None = None
    locator: str
    licence_code: str
    role: Literal["primary", "supporting"]


class GraphFlow(BaseModel):
    flow: str
    amount: float = Field(allow_inf_nan=False)
    unit: str


class GraphInput(GraphFlow):
    provider: str | None
    cutoff: bool
    required_boundary_tag: str | None = None


class GraphElementaryFlow(GraphFlow):
    direction: Literal["input", "output"]
    credit_kind: str | None = None


class GraphProcess(BaseModel):
    code: str
    name: str
    stage: StageCode | None
    boundary: str
    gas_basis: str
    gwp_set: str | None
    quality: dict[str, str | None]
    reference: GraphFlow
    inputs: list[GraphInput]
    elementary: list[GraphElementaryFlow]
    exchange_sources: list[GraphSource]


class HistoricalRunGraph(BaseModel):
    schema_version: Literal["1"] = "1"
    run_id: UUID
    variant_id: UUID
    dataset_version: str
    snapshot_hash: str
    model_content_sha256: str
    graph_content_sha256: str
    root_process: str
    boundary: str
    functional_unit: Literal["vehicle_km", "passenger_km", "tonne_km"]
    historical_archive: bool
    characterisation: CharacterisationMetadata
    inventory_completeness: InventoryCompleteness
    use_boundary: Literal["foreground_scenario", "graph", "unavailable"]
    scenario_assumption_codes: list[str]
    processes: list[GraphProcess]


class RunResult(BaseModel):
    run_id: UUID
    variant_id: UUID
    snapshot_hash: str
    dataset_version: str
    engine: Literal["openlca-ipc", "numpy-fallback", "hybrid"]
    mode: Literal["live"] = "live"
    illustrative: bool = False
    disclosure_scope: Literal["public", "internal_educational"] = "public"
    research_scenario: bool = False
    scenario_classification: Literal[
        "illustrative_synthetic",
        "internal_research_scenario",
        "validated_production",
    ] = "validated_production"
    limitations: list[str] = Field(default_factory=list)
    limitation_codes: list[str] = Field(default_factory=list)
    validation_mode: Literal["HACKATHON", "RESEARCH", "PUBLICATION"] | None = None
    validation_warnings: list[dict[str, Any]] = Field(default_factory=list)
    inventory_completeness: InventoryCompleteness | None = None
    scientific_suitability: ScientificSuitability | None = None
    hybrid_detail: dict[str, Any] | None = None
    characterisation: CharacterisationMetadata | None = None
    functional_unit: Literal["vehicle_km", "passenger_km", "tonne_km"]
    lifetime_km: float = Field(gt=0, allow_inf_nan=False)
    total_kg_co2e: float = Field(allow_inf_nan=False)
    stages: list[StageResult]
    eol_credit_kg_co2e: float = Field(le=0, allow_inf_nan=False)
    fixed_kg_co2e: float = Field(allow_inf_nan=False)
    per_km_kg_co2e: float = Field(allow_inf_nan=False)
    quality_shares: QualityShares
    inputs: list[InputUse]
    annual_use_kg_co2e: list[float]
    scenario: Scenario
    versions: dict[str, str]
    fuel_boundary: dict[str, Any] | None = None

    @model_validator(mode="after")
    def check_totals(self) -> "RunResult":
        if len(self.stages) != 7 or len({stage.stage for stage in self.stages}) != 7:
            raise ValueError("result requires exactly seven stages")
        if abs(sum(stage.kg_co2e for stage in self.stages) - self.total_kg_co2e) > max(
            1e-6, abs(self.total_kg_co2e) * 1e-6
        ):
            raise ValueError("stage total differs from result total")
        if len(self.annual_use_kg_co2e) != self.scenario.years or not all(
            isfinite(value) for value in self.annual_use_kg_co2e
        ):
            raise ValueError("annual use series must be finite and match scenario years")
        return self


class BreakevenResult(BaseModel):
    # "unavailable": the pair is arithmetically comparable but break-even is not scientifically
    # suitable, so no crossover distance is reported.
    outcome: Outcome | Literal["unavailable"]
    d_star_km: float | None = Field(default=None, allow_inf_nan=False)
    within_lifetime: bool | None
    crossovers_km: list[float] = Field(default_factory=list)

    @model_validator(mode="after")
    def finite_crossovers(self) -> "BreakevenResult":
        if not all(isfinite(value) and value >= 0 for value in self.crossovers_km):
            raise ValueError("crossovers must be finite distances")
        return self


class CumulativeSeries(BaseModel):
    variant_id: UUID
    points: list[tuple[float, float]]

    @model_validator(mode="after")
    def finite_points(self) -> "CumulativeSeries":
        if not all(isfinite(x) and isfinite(y) for x, y in self.points):
            raise ValueError("cumulative points must be finite")
        return self


class Comparison(BaseModel):
    run_ids: tuple[UUID, UUID]
    comparable: bool
    reasons: list[str]
    difference_kg_co2e: float = Field(allow_inf_nan=False)
    breakeven: BreakevenResult
    cumulative: list[CumulativeSeries]
    illustrative: bool
    research_scenario: bool = False
    scenario_classification: Literal[
        "illustrative_synthetic",
        "internal_research_scenario",
        "validated_production",
    ] = "validated_production"
    limitations: list[str] = Field(default_factory=list)
    limitation_codes: list[str] = Field(default_factory=list)
    validation_mode: Literal["HACKATHON", "RESEARCH", "PUBLICATION"] | None = None
    validation_warnings: list[dict[str, Any]] = Field(default_factory=list)
    inventory_completeness: InventoryCompleteness | None = None
    scientific_suitability: ScientificSuitability | None = None
    breakeven_definitive: bool = True
    breakeven_available: bool = True
    breakeven_unavailable_reason: str | None = None

    @model_validator(mode="after")
    def suppress_ineligible_breakeven(self) -> "Comparison":
        suitability_allows = (
            self.scientific_suitability.breakeven_suitable
            if self.scientific_suitability is not None
            else True
        )
        if (not self.breakeven_definitive or not suitability_allows) and (
            self.breakeven.d_star_km is not None
            or self.breakeven.within_lifetime is not None
            or self.breakeven.crossovers_km
            or self.breakeven.outcome != Outcome.UNAVAILABLE
        ):
            raise ValueError(
                "Ineligible comparison cannot expose definitive breakeven "
                "outcomes or crossover distances"
            )
        return self


class TornadoBarResult(BaseModel):
    code: str
    label: str
    unit: str
    low_value: float = Field(allow_inf_nan=False)
    high_value: float = Field(allow_inf_nan=False)
    low_difference: float = Field(allow_inf_nan=False)
    high_difference: float = Field(allow_inf_nan=False)


class Tornado(BaseModel):
    baseline_difference: float = Field(allow_inf_nan=False)
    bars: list[TornadoBarResult]
    illustrative: bool
    research_scenario: bool = False
    scenario_classification: Literal[
        "illustrative_synthetic",
        "internal_research_scenario",
        "validated_production",
    ] = "validated_production"
    limitations: list[str] = Field(default_factory=list)
    limitation_codes: list[str] = Field(default_factory=list)
    validation_mode: Literal["HACKATHON", "RESEARCH", "PUBLICATION"] | None = None
    validation_warnings: list[dict[str, Any]] = Field(default_factory=list)
    inventory_completeness: InventoryCompleteness | None = None
    scientific_suitability: ScientificSuitability | None = None
    excluded: list[dict[str, str]] = Field(default_factory=list)
