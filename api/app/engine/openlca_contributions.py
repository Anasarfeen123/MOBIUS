from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from app.engine.base import PROCESS_STAGES
from app.engine.product_system import ProductSystemPlan


class ContributionError(RuntimeError):
    """openLCA contributions cannot be reconciled to the MOBIUS process graph."""


@dataclass(frozen=True)
class ContributionSummary:
    process_contributions: dict[str, float]
    stage_contributions: dict[str, float]
    eol_credit_kg_co2e: float
    total_kg_co2e: float


def _process_id(item: Any) -> str:
    tech_flow = getattr(item, "tech_flow", None)
    if tech_flow is None:
        raise ContributionError("An impact contribution has no tech_flow.")

    provider = getattr(tech_flow, "provider", None)
    provider_id = getattr(provider, "id", None)
    if not provider_id:
        raise ContributionError(
            "An impact contribution has no provider process ID; "
            "process attribution is impossible."
        )
    return str(provider_id)


def reconcile_process_contributions(
    contributions: Iterable[Any],
    plan: ProductSystemPlan,
    total_kg_co2e: float,
    *,
    relative_tolerance: float = 1e-6,
) -> ContributionSummary:
    if not math.isfinite(total_kg_co2e):
        raise ContributionError("openLCA returned a non-finite total.")

    if relative_tolerance < 0 or not math.isfinite(relative_tolerance):
        raise ValueError("relative_tolerance must be finite and non-negative.")

    stage_by_process = dict(plan.stage_by_process)
    if set(stage_by_process) != set(plan.process_ids):
        raise ContributionError(
            "The product-system plan has incomplete process-stage metadata."
        )

    if set(stage_by_process.values()) - set(PROCESS_STAGES) - {None}:
        raise ContributionError("The product-system plan contains an unsupported stage.")

    process_totals: dict[str, float] = {}
    seen = 0

    for item in contributions:
        amount = getattr(item, "amount", None)
        if amount is None:
            raise ContributionError("An impact contribution has no amount.")

        amount = float(amount)
        if not math.isfinite(amount):
            raise ContributionError("An impact contribution is not finite.")

        process_id = _process_id(item)
        if process_id not in stage_by_process:
            raise ContributionError(
                f"openLCA returned contribution from process {process_id}, "
                "which is outside the validated MOBIUS provider closure."
            )

        process_totals[process_id] = process_totals.get(process_id, 0.0) + amount
        seen += 1

    if seen == 0:
        raise ContributionError("openLCA returned no process-level impact contributions.")

    stages = {stage: 0.0 for stage in PROCESS_STAGES}
    eol_credit = 0.0

    for process_id, amount in process_totals.items():
        stage = stage_by_process[process_id]

        if stage is None:
            if abs(amount) > relative_tolerance:
                raise ContributionError(
                    f"Root process {process_id} has a direct impact contribution."
                )
            continue

        if amount < 0:
            if stage != "end_of_life":
                raise ContributionError(
                    f"Negative contribution outside end of life: {process_id} ({stage})."
                )
            eol_credit += amount
            continue

        stages[stage] += amount

    reconciled = sum(stages.values()) + eol_credit
    tolerance = relative_tolerance * max(1.0, abs(total_kg_co2e))

    if abs(reconciled - total_kg_co2e) > tolerance:
        raise ContributionError(
            "Process contributions do not reconcile to the openLCA total: "
            f"processes={reconciled:.12g}, total={total_kg_co2e:.12g}, "
            f"tolerance={tolerance:.12g}."
        )

    return ContributionSummary(
        process_contributions=dict(sorted(process_totals.items())),
        stage_contributions=stages,
        eol_credit_kg_co2e=eol_credit,
        total_kg_co2e=float(total_kg_co2e),
    )
