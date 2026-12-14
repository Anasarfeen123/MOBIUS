"""Three-mode validation (HACKATHON, RESEARCH, PUBLICATION) and spec resolution."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

ValidationMode = Literal["HACKATHON", "RESEARCH", "PUBLICATION"]
Severity = Literal["ERROR", "WARNING", "INFO"]

VALID_MODES: tuple[ValidationMode, ...] = ("HACKATHON", "RESEARCH", "PUBLICATION")

ESSENTIAL_CALC_SPECS_COMMON: tuple[str, ...] = ("kerb_weight_kg",)
ESSENTIAL_CALC_SPECS_BY_POWERTRAIN: dict[str, tuple[str, ...]] = {
    "BEV": ("battery_capacity_kwh", "energy_consumption_wh_per_km"),
    "PHEV": ("battery_capacity_kwh", "energy_consumption_wh_per_km", "arai_fuel_efficiency_kmpl"),
    "ICE_PETROL": ("arai_fuel_efficiency_kmpl",),
    "ICE_DIESEL": ("arai_fuel_efficiency_kmpl",),
    "CNG": ("arai_fuel_efficiency_kmpl",),
    "LPG": ("arai_fuel_efficiency_kmpl",),
    "FFV": ("arai_fuel_efficiency_kmpl",),
    "HEV": ("arai_fuel_efficiency_kmpl",),
    "FCEV": ("arai_fuel_efficiency_kmpl",),
}

# Alternative energy/fuel spec aliases accepted for heavy vehicles, CNG, and FCEV.
ESSENTIAL_SPEC_ALIASES: dict[str, tuple[str, ...]] = {
    "arai_fuel_efficiency_kmpl": (
        "arai_fuel_efficiency_kmpl",
        "arai_fuel_efficiency_km_per_kg",
        "fuel_efficiency_kmpl",
        "cng_fuel_economy_km_per_kg",
        "h2_fuel_economy_km_per_kg",
        "fuel_consumption_l_per_100km",
    ),
    "energy_consumption_wh_per_km": (
        "energy_consumption_wh_per_km",
        "energy_consumption_kwh_per_km",
        "energy_consumption_kwh_per_100km",
    ),
}


@dataclass(frozen=True)
class ValidationFinding:
    """Structured validation finding with stable rule code and severity."""

    rule_code: str
    severity: Severity
    dataset_version: str
    variant_id: str | None
    field: str | None
    mode: ValidationMode
    message: str
    remediation: str | None = None
    evidence_ref: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_code": self.rule_code,
            "severity": self.severity,
            "dataset_version": self.dataset_version,
            "variant_id": self.variant_id,
            "field": self.field,
            "mode": self.mode,
            "message": self.message,
            "remediation": self.remediation,
            "evidence_ref": self.evidence_ref,
        }


@dataclass(frozen=True)
class SeparatedSpecQualification:
    """Separates the 7 specification qualification dimensions explicitly."""

    code: str
    value: float | None
    unit_symbol: str | None
    value_exists: bool
    source_observation_verified: bool
    derivation_kind: Literal["measured", "declared", "estimated", "calculated", "unknown"]
    exact_variant_applicable: bool
    calculation_eligible: dict[ValidationMode, bool]
    redistribution_eligible: bool
    publication_eligible: bool
    effective_disposition: str
    rationale: str
    source_citation: str | None = None
    has_registered_document: bool = False
    has_uncertainty_or_method: bool = False


def _derive_kind(
    spec: Mapping[str, Any],
) -> Literal["measured", "declared", "estimated", "calculated", "unknown"]:
    ev_class = str(spec.get("evidence_class") or "").strip().lower()
    deriv = str(spec.get("derivation_status") or "").strip().lower()
    grade = str(spec.get("evidence_grade") or "").strip().lower()
    raw_quality = spec.get("quality")
    quality: Mapping[str, Any] = raw_quality if isinstance(raw_quality, Mapping) else {}
    est_basis = str(quality.get("estimation_basis") or "").strip().lower()

    if ev_class in {"measured", "oem_tested", "homologation_test"} or est_basis == "measured":
        return "measured"
    if ev_class in {"manufacturer_declared", "oem_declared", "exact_oem_declared"} or (
        est_basis == "declared" and deriv == "not_derived"
    ):
        return "declared"
    if deriv in {"derived", "interpolated", "scaled", "converted"} or ev_class == "calculated":
        return "calculated"
    if (
        ev_class
        in {
            "engineering_estimate",
            "model_family_range",
            "proxy",
            "research_proxy",
            "estimated",
        }
        or grade in {"model_family_range", "historical_literature_proxy", "engineering_estimate"}
        or est_basis in {"estimated", "proxy", "midpoint"}
    ):
        return "estimated"
    return "unknown"


class SpecificationResolutionService:
    """Evaluates candidate vehicle specifications deterministically across the 7 dimensions."""

    @staticmethod
    def qualify_spec(spec: Mapping[str, Any]) -> SeparatedSpecQualification:
        code = str(spec.get("code") or "")
        raw_val = spec.get("value")
        value = float(raw_val) if raw_val is not None and math.isfinite(float(raw_val)) else None
        value_exists = value is not None

        obs_status = str(spec.get("source_observation_status") or "").strip().lower()
        source_id = spec.get("source_id")
        locator = str(spec.get("locator") or "").strip()
        source_citation = (
            str(spec.get("source_citation") or spec.get("citation_key") or "").strip() or None
        )
        has_doc = bool(spec.get("source_document_id") or spec.get("document_sha256"))

        source_observation_verified = (
            bool(
                source_id is not None
                and locator
                and obs_status in {"source_observation_verified", "verified", ""}
            )
            and obs_status != "unverified"
        )

        derivation_kind = _derive_kind(spec)
        ev_class = str(spec.get("evidence_class") or "").strip().lower()
        ev_grade = str(spec.get("evidence_grade") or "").strip().lower()
        deriv_status = str(spec.get("derivation_status") or "").strip().lower()
        legacy_exempt = bool(spec.get("legacy_classification_exempt"))

        raw_quality = spec.get("quality")
        quality: Mapping[str, Any] = raw_quality if isinstance(raw_quality, Mapping) else {}
        has_uncertainty_or_method = bool(
            spec.get("assumption_note")
            or quality.get("estimation_basis")
            or quality.get("uncertainty")
            or ev_grade
        )

        exact_variant_applicable = bool(
            source_observation_verified
            and derivation_kind in {"measured", "declared"}
            and ev_class
            in {
                "manufacturer_declared",
                "oem_declared",
                "exact_oem_declared",
                "measured",
                "homologation_test",
            }
            and ev_grade
            in {
                "exact_oem_declared",
                "exact_oem_declaration",
                "oem_brochure_exact",
                "homologation_exact",
            }
            and deriv_status in {"not_derived", ""}
        ) or (legacy_exempt and bool(spec.get("is_exact_oem_verified")))

        # Missing licence metadata MUST fail closed unless explicitly synthetic.
        is_synth = bool(spec.get("is_synthetic"))
        may_store = True if is_synth else (spec.get("may_store_values") is True)
        may_transform = True if is_synth else (spec.get("may_transform_values") is True)
        may_redistribute = True if is_synth else (spec.get("may_redistribute_values") is True)

        has_citation_or_source = bool(source_id is not None and locator) or bool(
            source_citation and locator
        )
        hack_ok = value_exists and has_citation_or_source and may_store and may_transform
        # RESEARCH mode requires DB-linked source, locator, verified observation or
        # documented estimate/uncertainty metadata.
        research_ok = (
            value_exists
            and source_id is not None
            and bool(locator)
            and may_store
            and may_transform
            and (source_observation_verified or has_uncertainty_or_method)
        )
        pub_ok = (
            value_exists
            and exact_variant_applicable
            and has_doc
            and may_store
            and may_transform
            and may_redistribute
        )

        if not value_exists:
            disposition = "missing_mandatory_evidence"
            rationale = "No finite numerical value present"
        elif pub_ok:
            disposition = "legacy_exemption" if legacy_exempt else "verified_exact_declaration"
            rationale = (
                "Exact OEM/measured specification verified with registered document "
                "and redistribution rights"
            )
        elif exact_variant_applicable and not may_redistribute:
            disposition = "restricted_evidence"
            rationale = (
                "Exact variant specification verified, but source licence restricts redistribution"
            )
        elif exact_variant_applicable and not has_doc:
            disposition = "verified_exact_no_document"
            rationale = (
                "Exact variant specification cited, but lacks a formally registered source_document"
            )
        elif research_ok and derivation_kind in {"estimated", "calculated"}:
            disposition = (
                "verified_estimate" if ev_class != "model_family_range" else "research_proxy"
            )
            rationale = (
                f"Sourced {derivation_kind} specification "
                f"({ev_grade or ev_class or 'estimate'}); not exact OEM"
            )
        elif hack_ok:
            disposition = "provisional_cited"
            rationale = "Cited specification eligible for HACKATHON screening with disclosure"
        else:
            disposition = "rejected_unsuitable"
            rationale = "Missing source citation, locator, or required processing rights"

        return SeparatedSpecQualification(
            code=code,
            value=value,
            unit_symbol=spec.get("unit_symbol"),
            value_exists=value_exists,
            source_observation_verified=source_observation_verified,
            derivation_kind=derivation_kind,
            exact_variant_applicable=exact_variant_applicable,
            calculation_eligible={
                "HACKATHON": hack_ok,
                "RESEARCH": research_ok,
                "PUBLICATION": pub_ok,
            },
            redistribution_eligible=may_redistribute,
            publication_eligible=pub_ok,
            effective_disposition=disposition,
            rationale=rationale,
            source_citation=source_citation,
            has_registered_document=has_doc,
            has_uncertainty_or_method=has_uncertainty_or_method,
        )

    @classmethod
    def resolve_candidates_with_rows(
        cls,
        candidates: Sequence[Mapping[str, Any]],
        *,
        mode: ValidationMode = "HACKATHON",
        redact_restricted: bool = False,
    ) -> tuple[
        dict[str, tuple[Mapping[str, Any], SeparatedSpecQualification]], list[ValidationFinding]
    ]:
        """Deterministically resolve candidate specs per code, returning winning raw rows."""
        grouped: dict[str, list[tuple[Mapping[str, Any], SeparatedSpecQualification]]] = {}
        for row in candidates:
            q = cls.qualify_spec(row)
            grouped.setdefault(q.code, []).append((row, q))

        selected: dict[str, tuple[Mapping[str, Any], SeparatedSpecQualification]] = {}
        findings: list[ValidationFinding] = []
        tier_rank = {
            "verified_exact_declaration": 0,
            "legacy_exemption": 1,
            "verified_exact_no_document": 2,
            "restricted_evidence": 3,
            "verified_estimate": 4,
            "research_proxy": 5,
            "provisional_cited": 6,
            "rejected_unsuitable": 7,
            "missing_mandatory_evidence": 8,
        }

        for code, items in sorted(grouped.items()):
            ordered = sorted(
                items,
                key=lambda pair: (
                    0 if pair[1].calculation_eligible[mode] else 1,
                    tier_rank.get(pair[1].effective_disposition, 9),
                    str(pair[1].source_citation or ""),
                    float(pair[1].value if pair[1].value is not None else float("inf")),
                ),
            )
            chosen_raw, chosen_q = ordered[0]
            selected[code] = (chosen_raw, chosen_q)

            distinct_vals = {round(q.value, 6) for _, q in items if q.value is not None}
            if len(distinct_vals) > 1:
                any_restricted = any(not q.redistribution_eligible for _, q in items)
                if redact_restricted and any_restricted:
                    msg = (
                        f"Multiple conflicting values for {code} "
                        "(restricted values withheld; authorized review required)."
                    )
                    ev_ref = None
                else:
                    msg = (
                        f"Multiple conflicting values for {code} "
                        f"({sorted(distinct_vals)}); "
                        f"selected {chosen_q.value} ({chosen_q.effective_disposition})."
                    )
                    ev_ref = chosen_q.source_citation
                findings.append(
                    ValidationFinding(
                        rule_code="CONFLICTING_SPEC_EVIDENCE",
                        severity="WARNING",
                        dataset_version=str(chosen_raw.get("dataset_version") or ""),
                        variant_id=(
                            str(chosen_raw.get("variant_id"))
                            if chosen_raw.get("variant_id")
                            else None
                        ),
                        field=code,
                        mode=mode,
                        message=msg,
                        remediation=(
                            "Reconcile conflicting specification records in a candidate review."
                        ),
                        evidence_ref=ev_ref,
                    )
                )
        return selected, findings

    @classmethod
    def resolve_candidates(
        cls,
        candidates: Sequence[Mapping[str, Any]],
        *,
        mode: ValidationMode = "HACKATHON",
        redact_restricted: bool = False,
    ) -> tuple[dict[str, SeparatedSpecQualification], list[ValidationFinding]]:
        """Deterministically resolve candidate specs per code and flag conflicts."""
        with_rows, findings = cls.resolve_candidates_with_rows(
            candidates, mode=mode, redact_restricted=redact_restricted
        )
        return {code: pair[1] for code, pair in with_rows.items()}, findings


def _find_with_alias(
    resolved: Mapping[str, SeparatedSpecQualification], code: str
) -> tuple[str, SeparatedSpecQualification | None]:
    if code in resolved:
        return code, resolved[code]
    for alias in ESSENTIAL_SPEC_ALIASES.get(code, ()):
        if alias in resolved:
            return alias, resolved[alias]
    return code, None


def _sanitize_restricted_text(text_val: str) -> str:
    return re.sub(r"-?\d+(?:\.\d+)?", "[REDACTED]", text_val)


def validate_variant_for_mode(
    *,
    dataset_version: str,
    variant_id: str,
    powertrain_code: str,
    specs: Sequence[Mapping[str, Any]],
    has_product_system: bool,
    has_compatible_product_system: bool,
    unresolved_composition: bool,
    mass_balance_ok: bool,
    boundary_ok: bool,
    mandatory_codes: Sequence[str] = (),
    mode: ValidationMode = "HACKATHON",
    is_synthetic: bool = False,
    redact_restricted: bool = False,
    require_battery_capacity_as_essential: bool = True,
) -> tuple[bool, list[ValidationFinding]]:
    """Evaluate a vehicle variant under HACKATHON, RESEARCH, or PUBLICATION mode."""
    findings: list[ValidationFinding] = []

    if not has_product_system:
        findings.append(
            ValidationFinding(
                rule_code="MISSING_PRODUCT_SYSTEM",
                severity="ERROR",
                dataset_version=dataset_version,
                variant_id=variant_id,
                field="vehicle_product_system",
                mode=mode,
                message="No linked product system exists for this vehicle.",
                remediation="Register and pin a compatible vehicle_product_system.",
            )
        )
    elif not has_compatible_product_system:
        findings.append(
            ValidationFinding(
                rule_code="INCOMPATIBLE_PRODUCT_SYSTEM",
                severity="ERROR",
                dataset_version=dataset_version,
                variant_id=variant_id,
                field="vehicle_product_system",
                mode=mode,
                message="Pinned product system engine/version does not match active runtime.",
                remediation="Pin a compatible product system for the active engine.",
            )
        )

    if unresolved_composition:
        findings.append(
            ValidationFinding(
                rule_code="CROSS_VERSION_COMPOSITION",
                severity="ERROR",
                dataset_version=dataset_version,
                variant_id=variant_id,
                field="vehicle_composition",
                mode=mode,
                message="Composition references a material process outside this dataset version.",
                remediation="Clone or reconcile material processes into this dataset version.",
            )
        )

    if not mass_balance_ok:
        findings.append(
            ValidationFinding(
                rule_code="MASS_BALANCE",
                severity="ERROR",
                dataset_version=dataset_version,
                variant_id=variant_id,
                field="vehicle_composition",
                mode=mode,
                message="Material composition is missing or outside 3% kerb-mass tolerance.",
                remediation="Reconcile material masses against vehicle kerb mass.",
            )
        )

    if not boundary_ok:
        findings.append(
            ValidationFinding(
                rule_code="BOUNDARY_MISMATCH",
                severity="ERROR",
                dataset_version=dataset_version,
                variant_id=variant_id,
                field="process.boundary",
                mode=mode,
                message="Lifecycle graph contains incompatible process boundaries.",
                remediation="Align process boundaries or use an explicit boundary tag.",
            )
        )

    if is_synthetic:
        return not any(f.severity == "ERROR" for f in findings), findings

    resolved, conflict_findings = SpecificationResolutionService.resolve_candidates(
        specs,
        mode=mode,
        redact_restricted=redact_restricted,
    )
    findings.extend(conflict_findings)

    essential_base = set(ESSENTIAL_CALC_SPECS_COMMON) | set(
        ESSENTIAL_CALC_SPECS_BY_POWERTRAIN.get(powertrain_code, ())
    )
    if not require_battery_capacity_as_essential:
        essential_base.discard("battery_capacity_kwh")
    required_all = essential_base | set(mandatory_codes) if mandatory_codes else essential_base

    for req_code in sorted(required_all):
        resolved_code, q = _find_with_alias(resolved, req_code)
        is_essential = req_code in essential_base
        if q is None or not q.value_exists:
            if is_essential or mode == "PUBLICATION":
                findings.append(
                    ValidationFinding(
                        rule_code=(
                            "MISSING_ESSENTIAL_SPEC" if is_essential else "MISSING_MANDATORY_SPEC"
                        ),
                        severity="ERROR",
                        dataset_version=dataset_version,
                        variant_id=variant_id,
                        field=req_code,
                        mode=mode,
                        message=f"Required specification {req_code} is missing.",
                        remediation=f"Provide a sourced value for {req_code}.",
                    )
                )
            else:
                findings.append(
                    ValidationFinding(
                        rule_code="MISSING_OPTIONAL_SPEC",
                        severity="INFO" if mode == "HACKATHON" else "WARNING",
                        dataset_version=dataset_version,
                        variant_id=variant_id,
                        field=req_code,
                        mode=mode,
                        message=f"Secondary specification {req_code} is not populated.",
                        remediation=f"Add sourced {req_code} for higher completeness.",
                    )
                )
            continue

        restricted = redact_restricted and not q.redistribution_eligible
        ev_ref = None if restricted else q.source_citation

        if q.value is not None and q.value < 0:
            val_txt = "[REDACTED]" if restricted else str(q.value)
            findings.append(
                ValidationFinding(
                    rule_code="NEGATIVE_SPEC_VALUE",
                    severity="ERROR",
                    dataset_version=dataset_version,
                    variant_id=variant_id,
                    field=resolved_code,
                    mode=mode,
                    message=(
                        f"Specification {resolved_code} has physically invalid negative "
                        f"value {val_txt}."
                    ),
                    evidence_ref=ev_ref,
                )
            )
            continue

        if not q.calculation_eligible[mode]:
            rationale = _sanitize_restricted_text(q.rationale) if restricted else q.rationale
            if is_essential or mode == "PUBLICATION":
                findings.append(
                    ValidationFinding(
                        rule_code="SPEC_INELIGIBLE_FOR_MODE",
                        severity="ERROR",
                        dataset_version=dataset_version,
                        variant_id=variant_id,
                        field=resolved_code,
                        mode=mode,
                        message=f"Specification {resolved_code} failed {mode} gate: {rationale}",
                        remediation="Supply verified source provenance and required rights.",
                        evidence_ref=ev_ref,
                    )
                )
            else:
                findings.append(
                    ValidationFinding(
                        rule_code="MANDATORY_METADATA_INELIGIBLE",
                        severity="WARNING",
                        dataset_version=dataset_version,
                        variant_id=variant_id,
                        field=resolved_code,
                        mode=mode,
                        message=(
                            f"Non-consumed metadata specification {resolved_code} failed "
                            f"{mode} gate: {rationale}"
                        ),
                        remediation="Supply verified source provenance before PUBLICATION.",
                        evidence_ref=ev_ref,
                    )
                )
        elif not q.exact_variant_applicable or not q.has_registered_document:
            findings.append(
                ValidationFinding(
                    rule_code=(
                        "UNREGISTERED_SOURCE_DOCUMENT"
                        if q.exact_variant_applicable and not q.has_registered_document
                        else "ESTIMATED_OR_PROXY_SPEC"
                    ),
                    severity="WARNING",
                    dataset_version=dataset_version,
                    variant_id=variant_id,
                    field=resolved_code,
                    mode=mode,
                    message=(
                        f"Specification {resolved_code} uses {q.effective_disposition}"
                        if restricted
                        else (
                            f"Specification {resolved_code} uses "
                            f"{q.effective_disposition}: {q.rationale}"
                        )
                    ),
                    remediation=(
                        "Verify exact OEM document and register source_document before PUBLICATION."
                    ),
                    evidence_ref=ev_ref,
                )
            )

    eligible = not any(f.severity == "ERROR" for f in findings)
    return eligible, findings
