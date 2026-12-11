"""Recalculate source-scoped non-car research scenarios from the pinned ITF workbook.

Runs locally with no database writes. ITF's fluid estimate represents only the
documented maintenance contribution. Infrastructure is recorded separately.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any
from xml.etree import ElementTree
from zipfile import ZipFile

WORKBOOK_SHA256 = "ef957906a47c107353d6c5a21c4217f19f042e0c6965338bf632861589ee8120"
CASES = {
    "C": "private-scooter-petrol",
    "D": "private-scooter-bev",
    "E": "private-motorcycle-petrol",
    "F": "private-motorcycle-bev",
    "K": "passenger-three-wheeler-cng",
    "L": "passenger-three-wheeler-bev",
    "M": "city-bus-9m-ac-ice",
    "Q": "city-bus-9m-ac-bev",
    "N": "city-bus-12m-ac-ice",
    "R": "city-bus-12m-ac-bev",
}
EXPANSION_CASES = {
    "G": "shared-scooter-petrol",
    "H": "shared-scooter-bev",
    "I": "shared-motorcycle-petrol",
    "J": "shared-motorcycle-bev",
    "O": "city-bus-9m-non-ac-ice",
    "P": "city-bus-12m-non-ac-ice",
    "S": "city-bus-9m-non-ac-bev",
    "T": "city-bus-12m-non-ac-bev",
    "U": "coach-bus-12m-ac-ice",
    "V": "coach-bus-12m-ac-bev",
}

SHEETS = {
    "Vehicle manufacturing": 6,
    "Transport": 7,
    "Use": 8,
    "Operational services": 9,
    "Summary": 12,
    "Base variables computation": 17,
}
D = Decimal


def digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def load_cells(path: Path) -> dict[str, dict[str, Decimal | str]]:
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != WORKBOOK_SHA256:
            raise ValueError("Workbook bytes differ from the reviewed ITF edition")
    tables = {}
    with ZipFile(path) as archive:
        strings = [
            "".join(item.itertext())
            for item in ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
        ]
        for sheet, number in SHEETS.items():
            table: dict[str, Decimal | str] = {}
            xml = ElementTree.fromstring(
                archive.read(f"xl/worksheets/sheet{number}.xml")
            )
            for cell in xml.findall(".//{*}c"):
                value = cell.findtext("{*}v")
                if value is None:
                    continue
                kind = cell.get("t", "n")
                table[cell.attrib["r"]] = (
                    strings[int(value)]
                    if kind == "s"
                    else D(value)
                    if kind == "n"
                    else value
                )
            tables[sheet] = table
    return tables


def evaluate(cells: dict, col: str) -> dict:
    inputs = {}

    def read(sheet: str, row: int, *, blank_zero: bool = False) -> Decimal:
        address = f"{col}{row}"
        value = cells[sheet].get(address)
        inputs[f"{sheet}!{address}"] = value
        if value is None and blank_zero:
            return D(0)
        if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
            raise ValueError(
                f"Expected a finite nonnegative quantity at {sheet}!{address}"
            )
        return value

    m, u, t, b = (
        "Vehicle manufacturing",
        "Use",
        "Transport",
        "Base variables computation",
    )
    body = read(m, 5)
    fractions = [read(m, row) for row in range(10, 21)]
    if abs(sum(fractions) - 1) > D("1e-10"):
        raise ValueError(f"Body composition does not reconcile in {col}")
    material_mass = {
        str(cells[m][f"A{row}"]).strip(): body * fraction
        for row, fraction in enumerate(fractions, 10)
    }
    recycled = {0: (88, 89, 24), 3: (92, 93, 25), 4: (94, 95, 26)}
    singles = {1: 90, 2: 91, 5: 96, 6: 97, 7: 98, 8: 99, 9: 100, 10: 101}
    material_emissions = D(0)
    for i, fraction in enumerate(fractions):
        if i in recycled:
            virgin, secondary, share_row = recycled[i]
            share = read(m, share_row)
            if share > 1:
                raise ValueError("Recycled share exceeds unity")
            ef = (1 - share) * read(m, virgin) + share * read(m, secondary)
        else:
            ef = read(m, singles[i])
        material_emissions += body * fraction * ef

    capacity = read(m, 6, blank_zero=True)
    battery_mass = capacity / read(m, 31) if capacity else D(0)
    replacements = read(m, 36) if capacity else D(0)
    lifetime_capacity = capacity * (1 + replacements)
    shipping_mass = read(t, 5)
    if abs(body + battery_mass - shipping_mass) > D("1e-8"):
        raise ValueError(f"Vehicle mass does not match transport basis in {col}")
    lifetime = read(u, 15)
    electric_share = read(u, 9)
    if electric_share > 1 or lifetime <= 0:
        raise ValueError(f"Invalid use-phase boundary in {col}")
    fuel_mj, electric_mj, hydrogen_mj = (read(u, row) for row in (42, 43, 44))
    if hydrogen_mj:
        raise ValueError("Hydrogen scenarios require a separate pathway")
    use_rate = fuel_mj * (1 - electric_share) * read(u, 47) if fuel_mj else D(0)
    use_rate += electric_mj * electric_share * read(u, 48) if electric_mj else D(0)
    use_grams = use_rate * lifetime * (1 - read(b, 24, blank_zero=True))

    shipping = sum(
        shipping_mass
        / 1000
        * distance
        * read(t, 31 + i)
        / read(t, 43 + i)
        * read(t, 79 + i)
        for i in range(9)
        if (distance := read(t, 9 + i))
    )
    stages = {
        "materials": material_emissions,
        "components": lifetime_capacity * read(m, 111),
        "assembly": body * read(m, 105) + lifetime_capacity * read(m, 112),
        "distribution": shipping,
        "use": use_grams,
        "maintenance": body * read(m, 138) * read(b, 8),
        "end_of_life": body * read(m, 106) + lifetime_capacity * read(m, 113),
    }
    stage_controls = {
        "materials": read(m, 117),
        "components": read(m, 123),
        "assembly": read(m, 130),
        "distribution": read(t, 100),
        "use": read("Summary", 44),
        "maintenance": read(m, 139),
        "end_of_life": read(m, 131),
    }
    residuals = {
        stage: abs(value - stage_controls[stage]) for stage, value in stages.items()
    }
    if max(residuals.values()) > D("0.002"):
        raise ValueError(
            f"Recalculated ITF stage differs from workbook in {col}: {residuals}"
        )
    service = read("Operational services", 19)
    infrastructure = read("Summary", 46)
    derived_total = sum(stages.values()) + service + infrastructure
    observed_total = read("Summary", 41)
    error = abs(derived_total - observed_total)
    if error > D("0.002"):
        raise ValueError(
            f"Recalculated ITF total differs from workbook in {col}: {error} g"
        )
    case = (CASES | EXPANSION_CASES)[col]
    reporting_vkm = read(b, 23)
    occupancy = read(b, 21)
    graph = {
        "schema": "itf-india-recomputation-v1",
        "source_sha256": WORKBOOK_SHA256,
        "case": case,
        "source_column": col,
        "nodes_g_co2e": stages,
        "inputs": inputs,
        "boundary": "ITF aggregate factors, active travel, fluid-only maintenance",
    }
    return {
        "id": f"itf-india-v1-{case}",
        "label": cells[u][f"{col}2"],
        "powertrain_source_fuel": cells[u].get(f"{col}5", "electric"),
        "research_only": True,
        "publication_eligible": False,
        "body_material_mass_kg": material_mass,
        "initial_battery_mass_kg": battery_mass,
        "as_shipped_mass_kg": shipping_mass,
        "battery_replacements": replacements,
        "lifetime_active_km": lifetime,
        "lifetime_reporting_vkm": reporting_vkm,
        "average_occupancy": occupancy,
        "graph_sha256": digest(graph),
        "graph": graph,
        "stages_kg_co2e": {name: value / 1000 for name, value in stages.items()},
        "modelled_vehicle_subtotal_kg_co2e": sum(stages.values()) / 1000,
        "operational_services_kg_co2e": service / 1000,
        "infrastructure_kg_co2e": infrastructure / 1000,
        "workbook_total_kg_co2e": observed_total / 1000,
        "stage_reconciliation_error_g_co2e": residuals,
        "reconciliation_error_g_co2e": error,
        "limitations": [
            "Representative class, with no OEM identity binding.",
            "Maintenance is the workbook fluid proxy. Other parts, labour, and waste are unmodelled.",
            "Aggregate workbook factors retain their source method and embedded system boundaries.",
            "No promotion or public redistribution rights asserted.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expansion", action="store_true")
    args = parser.parse_args()
    with localcontext() as context:
        context.prec = 45
        cells = load_cells(args.workbook)
        report = {
            "models": [
                evaluate(cells, col)
                for col in (EXPANSION_CASES if args.expansion else CASES)
            ]
        }
    args.output.write_text(
        json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
