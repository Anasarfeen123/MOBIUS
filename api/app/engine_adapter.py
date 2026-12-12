"""Track 3 calculation boundary. Production remains fail-closed until Track 2 supplies a model."""

from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from app.aggregate_research import validate_model
from app.calc.fuel_boundary import compute_annual_use_phase_with_contract
from app.engine.base import STAGES, EngineResult
from app.engine.numpy_solver import (
    CharacterisationFactor,
    InventoryModel,
    MatrixModel,
    MatrixModelError,
    NumpyEngine,
    characterize_inventory,
)
from app.production_model import (
    BOUND_PARAMETERS,
    FULL_CHAIN_BOUND_PARAMETERS,
    apply_cast_al_recycled_share,
    factor_sets_match,
    model_content_hash,
)
from app.provenance.snapshot import snapshot_hash

SYNTHETIC_MODEL_SHA256 = snapshot_hash(
    {
        "technology": "identity_7",
        "characterisation": "ones_7",
        "process_ids": [f"synthetic:{stage}" for stage in STAGES],
    }
)


class CalculationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Calculated:
    engine_result: EngineResult
    fixed_kg_co2e: float
    per_km_kg_co2e: float
    inputs: list[dict[str, Any]]
    annual_use_kg_co2e: list[float]

    fuel_boundary: dict[str, Any] | None = None
    hybrid_detail: dict[str, Any] | None = None


def annual_use_phase(snapshot: dict[str, Any]) -> list[float]:
    """Use-phase emissions per year, honoring pinned fuel-boundary contracts or legacy TTW."""
    scenario = snapshot["scenario"]
    powertrain = snapshot["variant"]["powertrain_code"]
    if powertrain == "BEV" and scenario["grid_scenario"] not in {"constant", "user_defined"}:
        raise CalculationError("SOURCE_REQUIRED", "Annual grid trajectory is unavailable")
    try:
        annual, _detail = compute_annual_use_phase_with_contract(snapshot)
        return annual
    except ValueError as exc:
        msg = str(exc)
        if "BEV and petrol" in msg:
            raise CalculationError("UNSUPPORTED_POWERTRAIN", msg) from exc
        raise CalculationError("VALIDATION_ERROR", msg) from exc


@dataclass(frozen=True)
class EngineReadiness:
    transport_reachable: bool
    adapter_available: bool
    version_compatible: bool
    product_system_available: bool
    production_executable: bool
    synthetic_executable: bool
    blockers: tuple[str, ...] = ()


class CalculationAdapter(Protocol):
    @property
    def kind(self) -> str: ...

    @property
    def version(self) -> str: ...

    @property
    def synthetic(self) -> bool: ...

    def calculate(self, snapshot: dict[str, Any]) -> Calculated: ...

    def readiness(self) -> EngineReadiness: ...


@dataclass(frozen=True)
class ProductionAdapter:
    """Explicit integration boundary for the unavailable Track 2 product system."""

    kind: str = "openlca-ipc"
    version: str = "unconfigured"
    synthetic: bool = False

    def readiness(self) -> EngineReadiness:
        return EngineReadiness(
            False,
            False,
            False,
            False,
            False,
            False,
            (
                "openLCA IPC is not connected to the run queue; "
                "MOBIUS_ENGINE=numpy runs the NumPy path",
            ),
        )

    def calculate(self, snapshot: dict[str, Any]) -> Calculated:
        raise CalculationError(
            "ENGINE_UNAVAILABLE", "No validated production product-system adapter is installed"
        )


@dataclass(frozen=True)
class SyntheticMatrixAdapter:
    """Deterministic seven-process identity-matrix fixture; available only by injection."""

    kind: str = "numpy-fallback"
    version: str = "synthetic-matrix-v1"
    synthetic: bool = True

    def readiness(self) -> EngineReadiness:
        return EngineReadiness(True, True, True, True, False, True)

    def calculate(self, snapshot: dict[str, Any]) -> Calculated:
        if snapshot.get("model_ref") != "synthetic-seven-stage-v1":
            raise CalculationError("VERSION_MISMATCH", "Synthetic model reference changed")
        if snapshot.get("model_content_sha256") != SYNTHETIC_MODEL_SHA256:
            raise CalculationError("VERSION_MISMATCH", "Synthetic model content hash changed")
        scenario = snapshot["scenario"]
        params: dict[str, float] = snapshot["parameters"]
        specs: dict[str, float] = snapshot["specifications"]
        powertrain = snapshot["variant"]["powertrain_code"]
        distance = float(scenario["lifetime_km"])
        annual_use = annual_use_phase(snapshot)
        fixed = {
            "materials": specs["materials_kg_co2e"],
            "components": specs["components_kg_co2e"],
            "assembly": specs["assembly_kg_co2e"],
            "distribution": specs["distribution_kg_co2e"],
            "end_of_life": specs["eol_kg_co2e"],
        }
        if powertrain == "BEV":
            fixed["components"] += specs["battery_kwh"] * params["battery_ef"]
        maintenance = specs["maintenance_kg_per_km"] * distance
        stages = {**fixed, "use": sum(annual_use), "maintenance": maintenance}
        # The seven stage contributions are solved through the existing NumPy
        # matrix engine, rather than returned as a hard-coded result.
        direct = np.array([stages[stage] for stage in STAGES], dtype=np.float64)
        model = MatrixModel(
            technology=np.eye(7, dtype=np.float64),
            interventions=np.diag(direct),
            characterisation=np.ones(7, dtype=np.float64),
            process_ids=[f"synthetic:{stage}" for stage in STAGES],
        )
        total, contributions = NumpyEngine.solve(model, np.ones(7, dtype=np.float64))
        stage_totals = dict(zip(STAGES, [float(x) for x in contributions], strict=True))
        fixed_total = sum(fixed.values())
        quality = snapshot["quality"]
        quality_by_stage = snapshot.get("quality_by_stage", {})
        spec_code_by_stage = {
            "materials": "materials_kg_co2e",
            "components": "components_kg_co2e",
            "assembly": "assembly_kg_co2e",
            "distribution": "distribution_kg_co2e",
            "maintenance": "maintenance_kg_per_km",
            "end_of_life": "eol_kg_co2e",
        }
        source_by_stage = {
            stage: snapshot.get("spec_sources", {}).get(code)
            for stage, code in spec_code_by_stage.items()
        }
        source_by_stage["use"] = snapshot.get("source_refs", {}).get(
            "grid_ef" if powertrain == "BEV" else "ef_fuel"
        )
        use_parameters = (
            {"grid_ef", "eta_batt", "eta_chg", "lambda_td"}
            if powertrain == "BEV"
            else {"fe_test", "k_rw", "ef_fuel", "ncv", "density"}
        )
        assumption_codes = set(scenario["user_assumptions"])
        inputs = [
            {
                "code": f"synthetic_{stage}",
                "label": f"Synthetic {stage}",
                "stage": stage,
                "value": stage_totals[stage],
                "unit": "kg CO2e",
                "source": source_by_stage.get(stage),
                "quality": quality_by_stage.get(stage, quality),
                "assumption_codes": sorted(
                    assumption_codes
                    & (
                        use_parameters
                        if stage == "use"
                        else {"battery_ef"}
                        if stage == "components"
                        else set()
                    )
                ),
            }
            for stage in STAGES
        ]
        return Calculated(
            engine_result=EngineResult(
                "numpy-fallback",
                total,
                stage_totals,
                specs["eol_credit_kg_co2e"],
                dict(zip(model.process_ids, stage_totals.values(), strict=True)),
            ),
            fixed_kg_co2e=fixed_total,
            per_km_kg_co2e=(total - fixed_total) / distance,
            inputs=inputs,
            annual_use_kg_co2e=annual_use,
        )


@dataclass(frozen=True)
class ProductionNumpyAdapter:
    """Solves a vehicle's pinned product system with the Track 2 NumPy engine.

    The snapshot carries the product system and the approved characterisation set (see
    app/production_model.py). Six stages come from the matrix solution; use comes from
    equations (2)-(3) with the run's sourced parameters. End-of-life credits are reported
    separately below zero and are not part of the total (cut-off, methodology 2.1).
    """

    approved_methods: tuple[str, ...] = ()
    approved_factor_sets: dict[str, dict[str, Any]] | None = None
    research_factor_sets: dict[str, dict[str, Any]] | None = None
    kind: str = "numpy-fallback"
    version: str = NumpyEngine().version
    synthetic: bool = False

    def readiness(self) -> EngineReadiness:
        ready = bool(self.approved_methods) or bool(self.approved_factor_sets)
        blockers = (
            ()
            if ready
            else ("No characterisation method is approved in api/app/engine/characterisation.toml",)
        )
        return EngineReadiness(True, True, True, ready, ready, False, blockers)

    def calculate(self, snapshot: dict[str, Any]) -> Calculated:
        if aggregate := snapshot.get("aggregate_product_system"):
            if (
                snapshot.get("disclosure_scope") != "internal_educational"
                or snapshot.get("scenario") != aggregate.get("scenario")
                or snapshot.get("versions", {}).get("engine") != self.version
                or snapshot.get("variant_id") != aggregate.get("variant_id")
            ):
                raise CalculationError(
                    "VERSION_MISMATCH", "ITF aggregate snapshot differs from its binding"
                )
            try:
                stages = validate_model(aggregate, snapshot["model_content_sha256"])
            except (KeyError, TypeError, ValueError) as exc:
                raise CalculationError("VERSION_MISMATCH", "ITF aggregate model changed") from exc
            scenario = snapshot["scenario"]
            total = sum(stages.values())
            variable = stages["use"] + stages["maintenance"]
            quality = {
                "source_type": "government",
                "verification": "unverified",
                "origin": "foreign_or_generic",
                "transformation": "derived",
                "estimation_basis": "estimated",
                "publication_status": "draft",
            }
            return Calculated(
                EngineResult("numpy-fallback", total, stages),
                total - variable,
                variable / scenario["lifetime_km"],
                [
                    {
                        "code": f"itf:{stage}",
                        "label": f"ITF aggregate {stage}",
                        "stage": stage,
                        "value": amount,
                        "unit": "kg CO2e",
                        "quality": quality,
                        "source": {
                            "citation_key": "itf-lca-tool-india-v1-xlsx",
                            "title": "ITF India transport life-cycle assessment tool",
                            "locator": aggregate["providers"][stage]["locator"],
                        },
                    }
                    for stage, amount in stages.items()
                ],
                [stages["use"] / scenario["years"]] * scenario["years"],
            )
        product_system = snapshot.get("product_system")
        factor_set = snapshot.get("characterisation_set")
        if product_system is None or factor_set is None:
            raise CalculationError("SOURCE_REQUIRED", "Snapshot has no pinned product system")

        pinned_hash = product_system.get("model_content_sha256")
        snapshot_pin = snapshot.get("model_content_sha256")
        factor_pin = snapshot.get("characterisation_sha256")
        dataset_version_id = snapshot.get("dataset_version_id")
        dataset_version = snapshot.get("dataset_version")
        snapshot_engine_version = (snapshot.get("versions") or {}).get("engine")
        snapshot_method = snapshot.get("characterisation")
        method_name = factor_set.get("method")
        method_version = factor_set.get("version")

        if not all(
            isinstance(v, str) and v.strip()
            for v in (
                pinned_hash,
                snapshot_pin,
                factor_pin,
                dataset_version_id,
                dataset_version,
                snapshot_engine_version,
                snapshot_method,
                method_name,
                method_version,
            )
        ):
            raise CalculationError(
                "VERSION_MISMATCH",
                "Snapshot is missing mandatory model, factor, dataset, or engine integrity fields",
            )
        if snapshot_engine_version != self.version:
            raise CalculationError("VERSION_MISMATCH", "Pinned engine version unavailable")
        if snapshot_method != method_name:
            raise CalculationError("VERSION_MISMATCH", "Snapshot characterisation method mismatch")

        computed = model_content_hash(product_system)
        if snapshot_pin != pinned_hash or computed != pinned_hash:
            raise CalculationError("VERSION_MISMATCH", "Pinned product system content hash differs")
        if snapshot_hash(factor_set) != factor_pin:
            raise CalculationError(
                "VERSION_MISMATCH", "Pinned characterisation factors differ from snapshot hash"
            )

        approved = set(self.approved_methods) | set(self.approved_factor_sets or {})
        research_sets = self.research_factor_sets or {}

        if method_name in approved:
            if self.approved_factor_sets is not None:
                current = self.approved_factor_sets.get(method_name)
                if not factor_sets_match(current, factor_set):
                    raise CalculationError(
                        "VERSION_MISMATCH", "Characterisation method version or factors changed"
                    )
        elif method_name in research_sets:
            if snapshot.get("disclosure_scope") != "internal_educational":
                raise CalculationError(
                    "SOURCE_REQUIRED",
                    "Research characterisation requires internal educational disclosure scope",
                )
            current_research = research_sets.get(method_name)
            if not factor_sets_match(current_research, factor_set):
                raise CalculationError(
                    "VERSION_MISMATCH",
                    "Research characterisation method version or factors changed",
                )
        else:
            raise CalculationError(
                "VERSION_MISMATCH", "Characterisation method is no longer approved"
            )
        distance = float(snapshot["scenario"]["lifetime_km"])
        solved_product_system = product_system
        params = snapshot.get("parameters") or {}
        if "cast_al_recycled_share" in params:
            comp_sum = snapshot.get("material_composition_summary") or {}
            wrought_kg = float(comp_sum.get("wrought_aluminium_kg", 0.0))
            cast_kg = float(comp_sum.get("cast_aluminium_kg", 0.0))
            if cast_kg <= 0:
                for comp_row in snapshot.get("composition") or ():
                    if comp_row.get("component") == "wrought_aluminium":
                        wrought_kg += float(comp_row.get("mass_kg") or 0.0)
                    elif comp_row.get("component") == "cast_aluminium":
                        cast_kg += float(comp_row.get("mass_kg") or 0.0)
            try:
                solved_product_system = apply_cast_al_recycled_share(
                    product_system,
                    float(params["cast_al_recycled_share"]),
                    wrought_al_tonnes=wrought_kg / 1000.0,
                    cast_al_tonnes=cast_kg / 1000.0,
                )
            except ValueError as exc:
                raise CalculationError("ENGINE_ERROR", str(exc)) from exc
        model, demand = _inventory_model(solved_product_system, distance)
        try:
            inventory = NumpyEngine().calculate_inventory(model, demand)
            factors = {
                flow: CharacterisationFactor(
                    flow_id=flow,
                    value=factor_set["factors"][flow]["value"],
                    unit_id=factor_set["factors"][flow]["unit"],
                    method=factor_set["method"],
                    method_version=factor_set["version"],
                    impact_unit="kg CO2e",
                )
                for flow in inventory.inventory
            }
            impact = characterize_inventory(
                inventory,
                factors,
                requested_method=factor_set["method"],
                requested_version=factor_set["version"],
                available_method=(factor_set["method"], factor_set["version"]),
            )
        except (MatrixModelError, KeyError) as exc:
            raise CalculationError("ENGINE_ERROR", f"Product system did not solve: {exc}") from exc

        by_code = {process["code"]: process for process in solved_product_system["processes"]}
        stages = {stage: 0.0 for stage in STAGES}
        credit = 0.0
        model_inputs: list[dict[str, Any]] = []
        for code, value in sorted(impact.process_contributions_kg_co2e.items()):
            process = by_code[code]
            stage = process["stage"]
            scale = float(inventory.process_scaling[code])
            positive_process = 0.0
            negative_by_kind: dict[str, float] = {}
            credit_process = 0.0
            for item in process["elementary"]:
                sign = 1.0 if item["direction"] == "output" else -1.0
                cf = float(factor_set["factors"][item["flow"]]["value"])
                contrib = scale * sign * float(item["amount"]) * cf
                if contrib < 0:
                    kind = item.get("credit_kind")
                    if kind == "avoided_product":
                        if (
                            stage != "end_of_life"
                            or not (item.get("credit_evidence") or "").strip()
                        ):
                            raise CalculationError(
                                "BOUNDARY_MISMATCH",
                                "Avoided-product credit requires end_of_life stage and "
                                f"evidence: {code}",
                            )
                        credit_process += contrib
                    elif kind in {"biogenic_removal", "negative_elementary_flow"}:
                        if stage is None:
                            raise CalculationError(
                                "BOUNDARY_MISMATCH", f"Root process {code} emits directly"
                            )
                        negative_by_kind[kind] = negative_by_kind.get(kind, 0.0) + contrib
                    else:
                        raise CalculationError(
                            "BOUNDARY_MISMATCH",
                            f"Unclassified negative contribution in {code} ({stage or 'root'})",
                        )
                else:
                    positive_process += contrib
            gross_process = positive_process + sum(negative_by_kind.values())
            if abs((gross_process + credit_process) - value) > 1e-6 * max(1.0, abs(value)):
                raise CalculationError(
                    "ENGINE_ERROR", f"Exchange contributions do not reconcile for {code}"
                )
            credit += credit_process
            if gross_process != 0 or positive_process != 0 or negative_by_kind:
                if stage is None:
                    raise CalculationError(
                        "BOUNDARY_MISMATCH", f"Root process {code} emits directly"
                    )
                stages[stage] += gross_process
                if positive_process > 0:
                    model_inputs.append(
                        {
                            "code": code,
                            "label": process["name"],
                            "stage": stage,
                            "value": positive_process,
                            "contribution_kind": "positive",
                            "unit": "kg CO2e",
                            "source": process["source"],
                            "quality": process["quality"],
                            "assumption_codes": [],
                        }
                    )
                for neg_kind, neg_val in sorted(negative_by_kind.items()):
                    if neg_val == 0:
                        continue
                    item_code = (
                        f"{code}:{neg_kind}"
                        if positive_process > 0 or len(negative_by_kind) > 1
                        else code
                    )
                    model_inputs.append(
                        {
                            "code": item_code,
                            "label": f"{process['name']} ({neg_kind.replace('_', ' ')})",
                            "stage": stage,
                            "value": neg_val,
                            "contribution_kind": neg_kind,
                            "unit": "kg CO2e",
                            "source": process["source"],
                            "quality": process["quality"],
                            "assumption_codes": [],
                        }
                    )
        # Signed matrix total = gross modeled impact + separate validated credits.
        gross = sum(stages.values())
        if abs((gross + credit) - impact.total_kg_co2e) > 1e-6 * max(1.0, abs(gross)):
            raise CalculationError("ENGINE_ERROR", "Stage contributions do not reconcile to total")

        scenario = snapshot["scenario"]
        try:
            annual_use, boundary_detail = compute_annual_use_phase_with_contract(snapshot)
        except ValueError as exc:
            raise CalculationError("VALIDATION_ERROR", str(exc)) from exc
        stages["use"] = sum(annual_use)
        powertrain = snapshot["variant"]["powertrain_code"]
        contract_mode = (snapshot.get("fuel_boundary_contract") or {}).get("mode", "legacy_ttw")
        use_codes = set(snapshot.get("applicable_parameter_codes") or ())
        if not use_codes:
            bound_map = (
                FULL_CHAIN_BOUND_PARAMETERS if contract_mode != "legacy_ttw" else BOUND_PARAMETERS
            )
            use_codes = set(bound_map.get(powertrain, ()))
        use_label = (
            "Use phase, equations (2)-(3)"
            if contract_mode == "legacy_ttw"
            else f"Use phase ({contract_mode})"
        )
        use_input = {
            "code": "use_phase",
            "label": use_label,
            "stage": "use",
            "value": stages["use"],
            "unit": "kg CO2e",
            "source": snapshot.get("source_refs", {}).get(
                "grid_ef"
                if powertrain == "BEV"
                else "h2_wtt_kg_co2e_per_kg"
                if powertrain == "FCEV"
                else "ef_fuel"
            ),
            "quality": snapshot.get("quality_by_stage", {}).get("use", snapshot["quality"]),
            "assumption_codes": sorted(use_codes & set(scenario["user_assumptions"])),
        }
        total = sum(stages.values())
        # Distance-dependent emissions are use and maintenance (methodology 2.3).
        running = stages["use"] + stages["maintenance"]
        return Calculated(
            engine_result=EngineResult(
                "numpy-fallback",
                total,
                stages,
                credit,
                dict(impact.process_contributions_kg_co2e),
            ),
            fixed_kg_co2e=total - running,
            per_km_kg_co2e=running / distance,
            inputs=[*model_inputs, use_input],
            annual_use_kg_co2e=annual_use,
            fuel_boundary=boundary_detail,
        )


def _inventory_model(
    product_system: dict[str, Any], lifetime_km: float
) -> tuple[InventoryModel, Any]:
    """Technosphere A (products x processes) and interventions B from explicit links only.

    The root's km inputs (maintenance, see production_model) scale with the lifetime distance.
    """
    processes = product_system["processes"]
    codes = [process["code"] for process in processes]
    column = {code: index for index, code in enumerate(codes)}
    product_ids = [f"{process['code']}:{process['reference']['flow']}" for process in processes]
    elementary = sorted(
        {(item["flow"], item["unit"]) for process in processes for item in process["elementary"]}
    )
    if len({flow for flow, _ in elementary}) != len(elementary):
        raise CalculationError("ENGINE_ERROR", "An elementary flow appears in two units")
    row = {flow: index for index, (flow, _) in enumerate(elementary)}
    technology = np.zeros((len(processes), len(processes)), dtype=np.float64)
    interventions = np.zeros((len(elementary), len(processes)), dtype=np.float64)
    for j, process in enumerate(processes):
        technology[j, j] = process["reference"]["amount"]
        for item in process["inputs"]:
            if item["cutoff"]:
                continue
            provider = processes[column[item["provider"]]]
            if provider["reference"]["unit"] != item["unit"]:
                raise CalculationError(
                    "ENGINE_ERROR",
                    f"{process['code']} buys {item['flow']} in {item['unit']}, but "
                    f"{provider['code']} supplies it per {provider['reference']['unit']}",
                )
            per_km = process["code"] == product_system["root"] and item["unit"] == "km"
            technology[column[item["provider"]], j] -= item["amount"] * (
                lifetime_km if per_km else 1.0
            )
        for item in process["elementary"]:
            sign = 1.0 if item["direction"] == "output" else -1.0
            interventions[row[item["flow"]], j] += sign * item["amount"]
    root = column[product_system["root"]]
    demand = np.zeros(len(processes), dtype=np.float64)
    demand[root] = processes[root]["reference"]["amount"]
    model = InventoryModel(
        technology=technology,
        interventions=interventions,
        process_ids=tuple(codes),
        product_flow_ids=tuple(product_ids),
        elementary_flow_ids=tuple(flow for flow, _ in elementary),
        elementary_unit_ids=tuple(unit for _, unit in elementary),
        process_stages=tuple(process["stage"] for process in processes),
        export_manifest_sha256=str(product_system.get("model_content_sha256", "")),
        demand_flow_id=product_ids[root],
        demand_amount=float(demand[root]),
        functional_unit="one vehicle (product system root)",
    )
    return model, demand
