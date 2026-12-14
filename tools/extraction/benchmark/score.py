"""Scores extraction proposals against gold.json (Track 5 benchmark).

Metrics, reported separately for tables / prose / scanned pages:
  exact value match, unit accuracy, boundary classification, locator accuracy (page level),
  false-acceptance rate (wrong proposals that a single reviewer accepted).
A missing proposal counts as a failure and is reported as 'no proposal'.
Small samples: every rate is shown with its n and a 95% Wilson interval. Do not generalise.

Usage:
  python score.py --proposals ../../../data/records/proposed --out report.md
  python score.py --selftest        # tests this scorer only; produces NO accuracy numbers
"""

import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KINDS = ["table", "prose", "scanned"]


def norm_unit(u):
    if u is None:
        return None
    u = str(u).strip().lower()
    if u.startswith("%") or u in ("per cent", "percent", "percentage"):
        return "%"
    if u in ("day", "days"):
        return "days"
    if u in ("year", "years"):
        return "years"
    if u in ("fraction", "ratio"):
        return "fraction"
    return u


def canon(value, unit):
    """Bring (value, unit) to the form the project stores: a percent becomes a fraction.
    8 '%' and 0.08 'fraction' are the same fact; 8 'fraction' is not."""
    u = norm_unit(unit)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and u == "%":
        return value / 100.0, "fraction"
    return value, u


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def load_proposals(folder):
    props = {}
    for f in sorted(Path(folder).glob("*.proposal.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for v in data.get("values", []):
            if "query_id" in v:
                props[v["query_id"]] = v
    return props


def judge(gold_item, p):
    if p is None:
        return None
    pv, pu = canon(p.get("value"), p.get("unit"))
    gv, gu = canon(gold_item["value"], gold_item["unit"])
    ok_value = (
        isinstance(pv, (int, float))
        and not isinstance(pv, bool)
        and abs(pv - gv) < 1e-9
    )
    return {
        "value": ok_value,
        "unit": pu == gu,
        "boundary": p.get("boundary") == gold_item["boundary"],
        "locator": p.get("pdf_page") == gold_item["pdf_page"],
    }


def score(gold, props):
    rows = {
        k: {
            "n": 0,
            "proposed": 0,
            "value": 0,
            "unit": 0,
            "boundary": 0,
            "locator": 0,
            "wrong": 0,
            "wrong_accepted": 0,
            "decided": 0,
        }
        for k in KINDS
    }
    for g in gold["items"]:
        r = rows[g["content_type"]]
        r["n"] += 1
        p = props.get(g["id"])
        j = judge(g, p)
        if j is None:
            continue
        r["proposed"] += 1
        for m in ("value", "unit", "boundary", "locator"):
            r[m] += int(j[m])
        if p.get("reviewer_decision") in ("accept", "reject"):
            r["decided"] += 1
        if not (j["value"] and j["unit"] and j["locator"]):
            r["wrong"] += 1
            if p.get("reviewer_decision") == "accept":
                r["wrong_accepted"] += 1
    return rows


def pct(k, n):
    if n == 0:
        return "n/a"
    lo, hi = wilson(k, n)
    return "%d/%d = %.0f%% (95%% CI %.0f-%.0f%%)" % (
        k,
        n,
        100 * k / n,
        100 * lo,
        100 * hi,
    )


def report(rows):
    out = ["| Metric | Tables | Prose | Scanned pages |", "|---|---|---|---|"]

    def line(label, fn):
        cells = []
        for k in KINDS:
            r = rows[k]
            cells.append("not evaluated (no gold items)" if r["n"] == 0 else fn(r))
        out.append("| %s | %s |" % (label, " | ".join(cells)))

    line("Gold items (n)", lambda r: str(r["n"]))
    line("Proposals returned", lambda r: "%d of %d" % (r["proposed"], r["n"]))
    line("Exact value match", lambda r: pct(r["value"], r["n"]))
    line("Unit accuracy", lambda r: pct(r["unit"], r["n"]))
    line("Boundary classification", lambda r: pct(r["boundary"], r["n"]))
    line("Locator accuracy (page)", lambda r: pct(r["locator"], r["n"]))

    def fa(r):
        if r["decided"] == 0:
            return "not evaluated (no reviewer decisions recorded)"
        if r["wrong"] == 0:
            return "n/a (0 wrong proposals)"
        return pct(r["wrong_accepted"], r["wrong"])

    line("False-acceptance rate", fa)
    out += [
        "",
        "Notes: a missing proposal counts as a failure. Percent and fraction forms of the same value both count as correct. Locator is page-level only. "
        "Boundary has little discriminating power because every gold item is end_of_life. "
        "Samples are tiny; treat these as a smoke test, not as general accuracy.",
    ]
    return "\n".join(out)


def selftest():
    gold = json.loads((HERE / "gold.json").read_text(encoding="utf-8"))
    perfect = {
        g["id"]: {
            "query_id": g["id"],
            "value": g["value"],
            "unit": g["unit"],
            "boundary": g["boundary"],
            "pdf_page": g["pdf_page"],
            "reviewer_decision": "accept",
        }
        for g in gold["items"]
    }
    r = score(gold, perfect)
    assert r["table"]["value"] == r["table"]["n"] == 6 and r["prose"]["value"] == 3
    assert r["table"]["wrong"] == 0 and r["scanned"]["n"] == 0
    bad = dict(perfect)
    bad["elv-deposit-days"] = dict(
        perfect["elv-deposit-days"], value=90
    )  # wrong value, accepted
    bad["elv-transport-2025-26"] = dict(
        perfect["elv-transport-2025-26"], pdf_page=30
    )  # wrong page, accepted
    del bad["bwm-ev-recovery-2026-27"]  # missing proposal
    r = score(gold, bad)
    assert (
        r["prose"]["value"] == 2
        and r["prose"]["wrong"] == 1
        and r["prose"]["wrong_accepted"] == 1
    )
    assert (
        r["table"]["locator"] == 4
        and r["table"]["proposed"] == 5
        and r["table"]["wrong"] == 1
    )
    assert norm_unit("% of battery dry weight") == "%" and norm_unit("Years") == "years"
    # percent vs fraction: the same fact in either form is correct; a wrong scale is not
    g = {"id": "t", "value": 8, "unit": "%", "boundary": "end_of_life", "pdf_page": 30}
    base = {"boundary": "end_of_life", "pdf_page": 30}
    assert (
        judge(g, dict(base, value=8, unit="%"))["value"]
        and judge(g, dict(base, value=8, unit="%"))["unit"]
    )
    assert (
        judge(g, dict(base, value=0.08, unit="fraction"))["value"]
        and judge(g, dict(base, value=0.08, unit="fraction"))["unit"]
    )
    assert not judge(g, dict(base, value=8, unit="fraction"))["value"]  # wrong scale
    assert not judge(g, dict(base, value=0.08, unit="%"))["value"]  # wrong scale
    assert not judge(g, dict(base, value=8, unit="days"))["unit"]
    lo, hi = wilson(3, 6)
    assert 0.18 < lo < 0.2 and 0.8 < hi < 0.82
    print("selftest passed (scorer logic only; no accuracy numbers were produced)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", type=Path, default=HERE / "gold.json")
    ap.add_argument(
        "--proposals",
        type=Path,
        default=HERE.parents[2] / "data" / "records" / "proposed",
    )
    ap.add_argument("--out", type=Path)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return 0
    gold = json.loads(a.gold.read_text(encoding="utf-8"))
    props = load_proposals(a.proposals)
    if not props:
        print("No proposals found in %s. Accuracy: not yet evaluated." % a.proposals)
        return 1
    text = report(score(gold, props))
    print(text)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
