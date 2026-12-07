"""Independent Track 3 arithmetic acceptance checker. No MOBIUS imports.

Accept a manually curated reference inventory and engine-result export.
This tool checks arithmetic and pinning; it does not certify scientific sources.
Use string decimals in JSON to preserve independent reference precision.
"""

import argparse
import hashlib
import json
import re
from decimal import Decimal, localcontext
from pathlib import Path

STAGES = (
    "materials",
    "components",
    "assembly",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
)
D = Decimal


def number(value, positive=False):
    if isinstance(value, bool) or value is None:
        raise ValueError("missing/non-numeric input")
    n = D(str(value))
    if not n.is_finite() or n < 0 or (positive and n == 0):
        raise ValueError("invalid numeric input")
    return n


def digest(obj):
    return hashlib.sha256(
        json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
    ).hexdigest()


def sha(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
        raise ValueError("missing or invalid SHA-256")
    return value


def independent_reference(ref):
    if ref["mode"] not in ("synthetic", "production_candidate"):
        raise ValueError("unknown mode")
    if ref["gwp_set"] != "IPCC-AR6-GWP100":
        raise ValueError("method mismatch")
    sha(ref["snapshot_sha256"])
    sha(ref["product_system_sha256"])
    if ref["mode"] == "production_candidate" and not ref.get("dataset_version"):
        raise ValueError("dataset version required")
    stages = {s: D(0) for s in STAGES}
    seen = set()
    present = set()
    for row in ref["inventory"]:
        key = row["id"]
        if not key or key in seen:
            raise ValueError("duplicate or empty inventory ID")
        seen.add(key)
        stage = row["stage"]
        if stage not in stages or stage == "use":
            raise ValueError("unexpected stage")
        if row["gwp_set"] != ref["gwp_set"]:
            raise ValueError("mixed characterization")
        if row["status"] != "resolved":
            raise ValueError("unresolved inventory")
        if row["activity_unit"] != row["factor_denominator_unit"]:
            raise ValueError("unit mismatch; normalize outside checker")
        if ref["mode"] == "production_candidate":
            sha(row.get("source_sha256"))
            if not row.get("locator") or not row.get("provider_id"):
                raise ValueError("missing source locator/provider")
        stages[stage] += number(row["quantity"]) * number(row["factor"])
        present.add(stage)
    if present != set(STAGES) - {"use"}:
        raise ValueError("missing stage")
    use = ref["use"]
    total_distance = number(ref["lifetime_km"], True)
    if ref["mode"] == "production_candidate":
        sha(use.get("source_manifest_sha256"))
    if use["kind"] == "BEV":
        eff = number(use["efficiency_km_per_kwh"], True)
        krw = number(use["real_world_efficiency_ratio"], True)
        if krw > 1 or (use["efficiency_basis"] == "measured_real_world" and krw != 1):
            raise ValueError("invalid/double real-world adjustment")
        if use["efficiency_basis"] not in ("measured_real_world", "test_cycle"):
            raise ValueError("unknown efficiency basis")
        eta = number(use["charging_efficiency"], True)
        if eta > 1:
            raise ValueError("charging efficiency > 1")
        if use["electricity_measurement"] not in ("battery", "wall"):
            raise ValueError("unknown electricity measurement")
        if use["electricity_measurement"] == "wall" and eta != 1:
            raise ValueError("double charging loss")
        distance_sum = D(0)
        years = set()
        for year in use["years"]:
            if year["year"] in years:
                raise ValueError("duplicate year")
            years.add(year["year"])
            distance = number(year["distance_km"])
            loss = number(year["td_loss"])
            if loss >= 1:
                raise ValueError("invalid transmission loss")
            if year["grid_basis"] not in ("generation", "delivered"):
                raise ValueError("invalid grid basis")
            if year["grid_basis"] == "delivered" and loss != 0:
                raise ValueError("double transmission loss")
            distance_sum += distance
            stages["use"] += (
                distance
                / (eff * krw * eta * (1 - loss))
                * number(year["grid_factor_kg_per_kwh"])
            )
        if distance_sum != total_distance:
            raise ValueError("yearly distance mismatch")
    elif use["kind"] == "ICE_PETROL":
        eff = number(use["fuel_economy_km_per_litre"], True)
        krw = number(use["real_world_efficiency_ratio"], True)
        if krw > 1 or (use["efficiency_basis"] == "measured_real_world" and krw != 1):
            raise ValueError("invalid/double real-world adjustment")
        if use["efficiency_basis"] not in ("measured_real_world", "test_cycle"):
            raise ValueError("unknown efficiency basis")
        share = number(use["fossil_petrol_volume_share"])
        if share > 1:
            raise ValueError("invalid fossil share")
        tailpipe = (
            number(use["petrol_density_kg_per_litre"], True)
            * number(use["ncv_mj_per_kg"], True)
            * number(use["ef_kg_co2_per_gj"], True)
            * share
            / 1000
        )
        stages["use"] = (
            total_distance
            / (eff * krw)
            * (
                tailpipe
                + number(use["wtt_kg_co2e_per_litre"])
                + number(use["other_tailpipe_kg_co2e_per_litre"])
            )
        )
    else:
        raise ValueError("unsupported powertrain")
    return stages


def compare(ref, result):
    with localcontext() as c:
        c.prec = 45
        expected = independent_reference(ref)
        if (
            result["snapshot_sha256"] != ref["snapshot_sha256"]
            or result["product_system_sha256"] != ref["product_system_sha256"]
        ):
            raise ValueError("engine result does not match pinned inputs")
        if result["gwp_set"] != ref["gwp_set"] or result["mode"] != ref["mode"]:
            raise ValueError("result mode or characterization mismatch")
        if set(result["stages"]) != set(STAGES):
            raise ValueError("result stage mismatch")
        engine = {s: number(result["stages"][s]) for s in STAGES}
        total = sum(expected.values(), D(0))
        reported = number(result["total_kg_co2e"])
        stage_checks = {}
        for s in STAGES:
            tolerance = D("0.1") if expected[s] < 10 else expected[s] * D(".01")
            stage_checks[s] = {
                "reference": str(expected[s]),
                "engine": str(engine[s]),
                "absolute_error": str(abs(engine[s] - expected[s])),
                "tolerance": str(tolerance),
                "pass": abs(engine[s] - expected[s]) <= tolerance,
            }
        v10 = abs(engine["use"] - expected["use"]) <= expected["use"] * D(".001")
        v14 = all(x["pass"] for x in stage_checks.values()) and abs(
            reported - total
        ) <= total * D(".005")
        closure = abs(reported - sum(engine.values(), D(0))) <= reported * D(".000001")
        credit = D(str(result["eol_credit_kg_co2e"]))
        expected_credit = D(str(ref["eol_credit_kg_co2e"]))
        if (
            not credit.is_finite()
            or not expected_credit.is_finite()
            or credit > 0
            or expected_credit > 0
        ):
            raise ValueError("invalid EOL credit")
        v14 = v14 and credit == expected_credit
        return {
            "mode": ref["mode"],
            "reference_manifest_sha256": digest(ref),
            "V10_arithmetic": v10,
            "V14_arithmetic": v14,
            "stage_closure": closure,
            "stages": stage_checks,
            "reference_total": str(total),
            "engine_total": str(reported),
            "warning": "Arithmetic checks only; scientific, permission, and official engine acceptance remain separate.",
        }


def compare_rerun(first, second):
    fields = (
        "snapshot_sha256",
        "product_system_sha256",
        "gwp_set",
        "mode",
        "engine_version",
        "stages",
        "total_kg_co2e",
        "eol_credit_kg_co2e",
    )
    for item in (first, second):
        sha(item["snapshot_sha256"])
        sha(item["product_system_sha256"])
        if any(k not in item for k in fields) or not item["engine_version"]:
            raise ValueError("missing pinned output field")
    return all(first[k] == second[k] for k in fields)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path)
    parser.add_argument("engine_result", type=Path)
    parser.add_argument("--rerun", type=Path)
    args = parser.parse_args()
    ref = json.loads(args.reference.read_text())
    result = json.loads(args.engine_result.read_text())
    report = compare(ref, result)
    if args.rerun:
        report["V18_exact_output_regression"] = compare_rerun(
            result, json.loads(args.rerun.read_text())
        )
    print(json.dumps(report, indent=2))
    return (
        0
        if all(report[k] for k in ("V10_arithmetic", "V14_arithmetic", "stage_closure"))
        and report.get("V18_exact_output_regression", True)
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
