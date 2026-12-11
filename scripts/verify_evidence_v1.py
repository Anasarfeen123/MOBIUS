#!/usr/bin/env python3
"""Offline independent arithmetic check of captured E0 full-chain, constant-grid,
zero-recycled-cast-Al, no-replacement Nexon evidence-v1 and evidence-v2 API receipts.
Uses only Python stdlib; no MOBIUS imports, DB, network, or production solver.
Not a source validation, general LCA solver, or release authorization.
"""

import argparse
import hashlib
import json
from collections import defaultdict
from decimal import Decimal as D
from decimal import localcontext
from pathlib import Path

LABEL = "nexon-research-scenario-20261211-evidence-v1"
SUCCESSOR = LABEL.removesuffix("v1") + "v2"
PINS = {
    LABEL: {
        "BEV": "3c62996fc77ea45ddc62703ce9634cbf2945d3bc0269cbeaca64d065bf19a366",
        "ICE_PETROL": "4c4d358809379a696a6e7dd1f9d880c42cfb262c6d6676eb450b9cd109a71980",
    },
    SUCCESSOR: {
        "BEV": "818b693f58b78e4bd1fea4b3628e4168698fd3a73c828883b383b5ea0da9788b",
        "ICE_PETROL": "d80d706b8690b4d3d0235c554ac04f83d10c425834d0bca4489a20b348a53143",
    },
}
STAGES = (
    "materials",
    "components",
    "assembly",
    "distribution",
    "use",
    "maintenance",
    "end_of_life",
)
TOL = D("0.000001")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def dec(x):
    v = D(str(x))
    require(v.is_finite(), "Nonfinite number")
    return v


def digest(x):
    return hashlib.sha256(
        json.dumps(
            x, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


def near(a, b, message):
    delta = abs(dec(a) - dec(b))
    require(delta <= TOL, f"{message}: difference {delta}")
    return delta


def graph_digest(product_system):
    """Rebuild the published model-pin projection without engine imports."""
    input_keys = (
        "flow",
        "amount",
        "unit",
        "provider",
        "cutoff",
        "required_boundary_tag",
    )
    elementary_keys = (
        "flow",
        "direction",
        "amount",
        "unit",
        "credit_kind",
        "credit_evidence",
    )
    process_keys = ("code", "stage", "gas_basis", "gwp_set", "reference")

    def project(row, keys):
        return {key: row[key] for key in keys if key in row}

    return digest(
        {
            "root": product_system["root"],
            "processes": [
                {
                    **project(process, process_keys),
                    "inputs": [project(item, input_keys) for item in process["inputs"]],
                    "elementary": [
                        project(item, elementary_keys) for item in process["elementary"]
                    ],
                }
                for process in product_system["processes"]
            ],
        }
    )


def solve(receipt, pt, label=LABEL):
    result = receipt["result"]
    wrapper = receipt["snapshot"]
    s = wrapper["snapshot"]
    sc = s["scenario"]
    p = {k: dec(v) for k, v in s["parameters"].items()}
    require(
        receipt["run_id"] == result["run_id"] == wrapper["run_id"], "Run ID mismatch"
    )
    require(
        digest(s) == wrapper["snapshot_hash"] == result["snapshot_hash"],
        "Snapshot hash mismatch",
    )
    require(
        s["dataset_version"] == result["dataset_version"] == label,
        "Unsupported dataset",
    )
    require(s["variant"]["powertrain_code"] == pt, "Powertrain mismatch")
    if label == SUCCESSOR and pt == "ICE_PETROL":
        require(p["fe_test"] == D("17.44"), "Expected explicit 17.44 km/L branch")
    require(
        s["disclosure_scope"] == result["disclosure_scope"] == "internal_educational",
        "Unexpected scope",
    )
    require(
        sc["blend"] == "E0"
        and sc["full_chain"] is True
        and sc["grid_scenario"] == "constant"
        and sc["battery_replacement"] == 0
        and p["cast_al_recycled_share"] == 0,
        "Unsupported scenario",
    )
    require(
        sc["years"] == 15
        and sc["lifetime_km"] == 150000
        and sc["occupancy"] == 1
        and sc["cell_country"] == "IN",
        "Unsupported scenario dimensions",
    )
    require(
        s["fuel_boundary_contract"]["mode"] == "e0_full_chain_research"
        and s["fuel_boundary_contract"]["ar6_edition"] == "2021"
        and s["fuel_boundary_contract"]["grid_ch4_boundary_mode"]
        == "full_overlap_disclosed",
        "Unsupported fuel contract",
    )
    require(
        s["characterisation"] == "RESEARCH-SCENARIO-MIXED-GWP100",
        "Unsupported characterization",
    )
    require(
        digest(s["characterisation_set"]) == s["characterisation_sha256"],
        "Characterization hash mismatch",
    )
    ps = s["product_system"]
    root = ps["root"]
    rows = ps["processes"]
    procs = {x["code"]: x for x in rows}
    require(len(procs) == len(rows), "Duplicate process")
    require(
        ps["model_content_sha256"]
        == s["model_content_sha256"]
        == graph_digest(ps)
        == PINS[label][pt],
        "Recomputed model pin mismatch",
    )
    scale = defaultdict(D)
    contributions = defaultdict(D)
    stages = {k: D(0) for k in STAGES}
    factors = s["characterisation_set"]["factors"]
    visits = 0

    def visit(code, quantity, path):
        nonlocal visits
        require(code not in path, "Cyclic graph unsupported")
        x = procs[code]
        ref = x["reference"]
        n = dec(ref["amount"])
        require(n > 0, "Nonpositive reference amount")
        a = quantity / n
        scale[code] += a
        visits += 1
        for e in x["elementary"]:
            require(
                e["direction"] == "output" and dec(e["amount"]) >= 0,
                "Negative/credit flow unsupported",
            )
            f = factors[e["flow"]]
            require(f["unit"] == e["unit"], "Factor unit mismatch")
            v = a * dec(e["amount"]) * dec(f["value"])
            require(x["stage"] in STAGES, "Invalid emitting stage")
            require(
                x["stage"] != "use", "Graph contains direct use emissions; unsupported"
            )
            stages[x["stage"]] += v
            contributions[code] += v
        for i in x["inputs"]:
            if i["cutoff"]:
                require(i["provider"] is None, "Cutoff with provider")
                continue
            q = procs[i["provider"]]["reference"]
            require(
                q["unit"] == i["unit"] and q["flow"] == i["flow"],
                "Provider reference mismatch",
            )
            require(dec(i["amount"]) >= 0, "Negative input unsupported")
            visit(
                i["provider"],
                a
                * dec(i["amount"])
                * (
                    dec(sc["lifetime_km"])
                    if code == root and i["unit"] == "km"
                    else D(1)
                ),
                path + (code,),
            )

    visit(root, dec(procs[root]["reference"]["amount"]), ())
    distance = dec(sc["lifetime_km"])
    extras = {}
    if pt == "BEV":
        generation = distance / p["eta_batt"] / p["eta_chg"] / (1 - p["lambda_td"])
        stack = (
            p["grid_ef"]
            + p["grid_ch4_per_kwh"] / 1000 * D("29.8")
            + p["grid_n2o_per_kwh"] / 1000000 * 273
        )
        upstream = (
            p["grid_coal_share"]
            * (p["coal_transport_per_mwh"] + p["coal_mining_ch4_per_mwh"])
            / 1000
        )
        stages["use"] = generation * (stack + upstream)
        overlap = generation * p["grid_ch4_per_kwh"] / 1000 * D("29.8")
        extras = {
            "provisional_ch4_overlap_kg_co2e": float(overlap),
            "ev_excluding_grid_ch4_sensitivity_kg_co2e": float(
                sum(stages.values()) - overlap
            ),
        }
    else:
        litres = distance / (p["fe_test"] * p["k_rw"])
        tail = p["ef_fuel"] * p["ncv"] * p["density"] / 1000
        wtt = p["gasoline_wtt_g_co2e_per_mj"] * p["ncv"] * p["density"] / 1000
        # Derive the already-counted factory-fill burden directly from the root provider input.
        factory = [
            i
            for i in procs[root]["inputs"]
            if not i["cutoff"] and i["provider"] == "abdul-manan-india-gasoline-wtt"
        ]
        require(
            len(factory) == 1 and factory[0]["unit"] == "TJ",
            "Missing factory-fill input",
        )
        fill = dec(factory[0]["amount"]) * 1000000 / (p["ncv"] * p["density"])
        stages["use"] = litres * tail + (litres - fill) * wtt
        near(
            contributions["abdul-manan-india-gasoline-wtt"],
            fill * wtt,
            "Factory fill accounted in graph",
        )
        if label == LABEL:
            candidate = distance / (D("17.44") * p["k_rw"])
            delta = (candidate - litres) * (tail + wtt)
            extras = {
                "conditional_17_44_km_per_l_additional_litres": float(
                    candidate - litres
                ),
                "conditional_17_44_kg_co2e_increase": float(delta),
                "conditional_17_44_lifecycle_kg_co2e": float(
                    sum(stages.values()) + delta
                ),
            }
        else:
            extras = {"executed_fuel_economy_km_per_l": float(p["fe_test"])}
    actual = {i["stage"]: i["kg_co2e"] for i in result["stages"]}
    require(
        len(result["stages"]) == 7 and set(actual) == set(STAGES), "Invalid stage list"
    )
    diffs = {k: near(stages[k], actual[k], f"{pt} {k}") for k in STAGES}
    total = sum(stages.values())
    near(total, result["total_kg_co2e"], "Total")
    near(0, result["eol_credit_kg_co2e"], "Credit")
    fixed = total - stages["use"] - stages["maintenance"]
    rate = (stages["use"] + stages["maintenance"]) / distance
    near(fixed, result["fixed_kg_co2e"], "Fixed")
    near(rate, result["per_km_kg_co2e"], "Per-km")
    return {
        "status": "PASS",
        "run_id": receipt["run_id"],
        "snapshot_sha256_verified": True,
        "factor_sha256_verified": True,
        "model_pin_rehashed": True,
        "graph_processes": len(procs),
        "visited_processes": len(scale),
        "path_visits": visits,
        "stages_kg_co2e": {k: float(v) for k, v in stages.items()},
        "max_stage_difference_kg_co2e": float(max(diffs.values())),
        "total_kg_co2e": float(total),
        "total_difference_kg_co2e": float(abs(total - dec(result["total_kg_co2e"]))),
        "fixed_kg_co2e": float(fixed),
        "per_km_kg_co2e": float(rate),
        "conditional_sensitivities": extras,
    }


def verify(data):
    with localcontext() as ctx:
        ctx.prec = 50
        label = data["dataset"]
        require(label in {LABEL, SUCCESSOR}, "Unexpected dataset")
        require(set(data["runs"]) == {"BEV", "ICE_PETROL"}, "Expected one pair")
        reports = {pt: solve(r, pt, label) for pt, r in data["runs"].items()}
        ev = reports["BEV"]
        ice = reports["ICE_PETROL"]
        delta = dec(ev["total_kg_co2e"]) - dec(ice["total_kg_co2e"])
        d = (dec(ev["fixed_kg_co2e"]) - dec(ice["fixed_kg_co2e"])) / (
            dec(ice["per_km_kg_co2e"]) - dec(ev["per_km_kg_co2e"])
        )
        comp = data["comparison"]
        require(comp["status_code"] == 200, "Comparison did not succeed")
        near(delta, comp["payload"]["difference_kg_co2e"], "Comparison")
        near(d, comp["payload"]["breakeven"]["d_star_km"], "Breakeven")
        require(
            comp["payload"]["breakeven_definitive"] is False, "Research guard missing"
        )
        require(
            comp["payload"]["scientific_suitability"]["publication_eligible"] is False,
            "Publication guard missing",
        )
        return {
            "status": "PASS",
            "scope": "Independent arithmetic of supplied pinned research snapshots only; source validity, graph completeness, live DB state, authorization and openLCA parity not certified.",
            "dataset": label,
            "models": reports,
            "comparison_difference_kg_co2e": float(delta),
            "research_breakeven_km": float(d),
            "comparison_guard_preserved": True,
        }


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("receipt", type=Path)
    a.add_argument("--output", type=Path)
    args = a.parse_args()
    raw = args.receipt.read_bytes()
    report = verify(json.loads(raw))
    report["input_sha256"] = hashlib.sha256(raw).hexdigest()
    out = json.dumps(report, indent=2)
    print(out)
    if args.output:
        args.output.write_text(out + "\n")


if __name__ == "__main__":
    main()
