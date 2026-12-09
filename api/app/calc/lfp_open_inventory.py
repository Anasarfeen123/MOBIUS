"""Open-access CC BY 4.0 LFP physical inventory, generic India BOM proxy, and V6 elementary oracle.

Contains ONLY openly licensed (CC BY 4.0) or public-fact reference values with explicit scope
boundaries. Never equates modeled per-kWh inventory totals with measured Nexon OEM mass, and
never substitutes synthetic elementary calculations for actual openLCA Desktop/IPC parity (V6).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

import numpy as np

from app.engine.numpy_solver import MatrixModel, NumpyEngine

VERMA_2026_CITATION: Final[str] = (
    "Verma, Singh, Paul, Rakshit, Bruckard & Haque (2026), Sustainable Manufacturing and "
    "Recycling of Lithium-Ion Batteries: Circular Economy Pathways for Critical Minerals, "
    "Minerals 16(3), 247"
)
VERMA_2026_DOI: Final[str] = "10.3390/min16030247"
VERMA_2026_LICENCE: Final[str] = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"

GIZ_PASSENGER_CAR_BOM_CITATION: Final[str] = (
    "GIZ / SIAM market evaluation automotive India (2015), PDF p. 16 generic passenger car shares"
)

CANONICAL_STAGE_MAP_V6: Final[dict[str, str]] = {
    "raw_materials": "materials",
    "battery": "components",
    "manufacturing": "components",
    "assembly": "assembly",
    "logistics": "distribution",
    "use": "use",
    "end_of_life": "end_of_life",
}


@dataclass(frozen=True)
class LfpInventoryRow:
    code: str
    stage: str
    direction: str
    flow: str
    amount_per_kwh: Decimal
    unit: str
    locator: str


LFP_MANUFACTURING_TABLE3_PER_KWH: Final[tuple[LfpInventoryRow, ...]] = (
    LfpInventoryRow(
        "lfp-mfg-cell-cathode", "cell", "input", "cathode", Decimal("2.0649"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-cell-graphite", "cell", "input", "graphite", Decimal("1.0544"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-cell-carbon-black",
        "cell",
        "input",
        "carbon black",
        Decimal("0.0431"),
        "kg",
        "Table 3",
    ),
    LfpInventoryRow(
        "lfp-mfg-cell-pvdf", "cell", "input", "PVDF", Decimal("0.0646"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-cell-copper", "cell", "input", "copper", Decimal("0.4660"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-cell-aluminium", "cell", "input", "aluminium", Decimal("0.2620"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-cell-lipf6", "cell", "input", "LiPF6", Decimal("0.1024"), "kg", "Table 3"
    ),
    LfpInventoryRow("lfp-mfg-cell-ec", "cell", "input", "EC", Decimal("0.2860"), "kg", "Table 3"),
    LfpInventoryRow("lfp-mfg-cell-dmc", "cell", "input", "DMC", Decimal("0.2860"), "kg", "Table 3"),
    LfpInventoryRow("lfp-mfg-cell-pp", "cell", "input", "PP", Decimal("0.0458"), "kg", "Table 3"),
    LfpInventoryRow("lfp-mfg-cell-pe", "cell", "input", "PE", Decimal("0.0102"), "kg", "Table 3"),
    LfpInventoryRow("lfp-mfg-cell-pet", "cell", "input", "PET", Decimal("0.0116"), "kg", "Table 3"),
    LfpInventoryRow(
        "lfp-mfg-mod-copper", "module", "input", "copper", Decimal("0.0068"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-mod-aluminium", "module", "input", "aluminium", Decimal("0.2285"), "kg", "Table 3"
    ),
    LfpInventoryRow("lfp-mfg-mod-pe", "module", "input", "PE", Decimal("0.0018"), "kg", "Table 3"),
    LfpInventoryRow(
        "lfp-mfg-mod-insulation",
        "module",
        "input",
        "insulation",
        Decimal("0.0017"),
        "kg",
        "Table 3",
    ),
    LfpInventoryRow(
        "lfp-mfg-mod-electronics",
        "module",
        "input",
        "electronics",
        Decimal("0.0159"),
        "kg",
        "Table 3",
    ),
    LfpInventoryRow(
        "lfp-mfg-pack-copper", "pack", "input", "copper", Decimal("0.0014"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-pack-aluminium", "pack", "input", "aluminium", Decimal("0.5152"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-pack-steel", "pack", "input", "steel", Decimal("0.0384"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-pack-insulation", "pack", "input", "insulation", Decimal("0.0164"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-pack-coolant", "pack", "input", "coolant", Decimal("0.1550"), "kg", "Table 3"
    ),
    LfpInventoryRow(
        "lfp-mfg-pack-electronics",
        "pack",
        "input",
        "electronics",
        Decimal("0.0637"),
        "kg",
        "Table 3",
    ),
)

LFP_RECYCLING_TABLE4_5_PER_KWH: Final[tuple[LfpInventoryRow, ...]] = (
    # Table 4 — Pretreatment (per kWh battery pack; produces black mass for Table 5)
    LfpInventoryRow(
        "lfp-pretreatment-input-nitrogen",
        "pretreatment",
        "input",
        "nitrogen",
        Decimal("0.2872"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-input-lime",
        "pretreatment",
        "input",
        "lime",
        Decimal("0.2009"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-input-diesel",
        "pretreatment",
        "input",
        "diesel",
        Decimal("3.4440"),
        "MJ",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-input-natural-gas",
        "pretreatment",
        "input",
        "natural gas",
        Decimal("11.4800"),
        "MJ",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-input-electricity",
        "pretreatment",
        "input",
        "electricity",
        Decimal("1.1480"),
        "MJ",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-input-process-water",
        "pretreatment",
        "input",
        "process water",
        Decimal("2.1726"),
        "L",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-output-black-mass",
        "pretreatment",
        "output",
        "black mass",
        Decimal("3.5129"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-output-aluminium",
        "pretreatment",
        "output",
        "aluminium",
        Decimal("0.4305"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-output-copper",
        "pretreatment",
        "output",
        "copper",
        Decimal("0.5740"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-output-steel",
        "pretreatment",
        "output",
        "steel",
        Decimal("0.2066"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-output-flue-dust",
        "pretreatment",
        "output",
        "flue dust",
        Decimal("0.0057"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-output-solid-waste",
        "pretreatment",
        "output",
        "solid waste",
        Decimal("0.9012"),
        "kg",
        "Table 4",
    ),
    LfpInventoryRow(
        "lfp-pretreatment-output-waste-water",
        "pretreatment",
        "output",
        "waste water",
        Decimal("2.1755"),
        "kg",
        "Table 4",
    ),
    # Table 5 — Hydrometallurgy (per kWh battery pack; intermediate black mass excluded from sum)
    LfpInventoryRow(
        "lfp-hydrometallurgy-input-sulfuric-acid",
        "hydrometallurgy",
        "input",
        "sulfuric acid",
        Decimal("0.70258"),
        "kg",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-input-soda-ash",
        "hydrometallurgy",
        "input",
        "soda ash",
        Decimal("0.7588"),
        "kg",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-input-lime",
        "hydrometallurgy",
        "input",
        "lime",
        Decimal("0.0021"),
        "kg",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-input-water",
        "hydrometallurgy",
        "input",
        "water",
        Decimal("26.5955"),
        "L",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-input-diesel",
        "hydrometallurgy",
        "input",
        "diesel",
        Decimal("2.1077"),
        "MJ",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-input-natural-gas",
        "hydrometallurgy",
        "input",
        "natural gas",
        Decimal("5.6347"),
        "MJ",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-input-electricity",
        "hydrometallurgy",
        "input",
        "electricity",
        Decimal("3.1616"),
        "MJ",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-output-lithium-carbonate-crude",
        "hydrometallurgy",
        "output",
        "lithium carbonate crude",
        Decimal("0.5199"),
        "kg",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-output-graphite",
        "hydrometallurgy",
        "output",
        "graphite",
        Decimal("1.0152"),
        "kg",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-output-solid-waste",
        "hydrometallurgy",
        "output",
        "solid waste",
        Decimal("2.0515"),
        "kg",
        "Table 5",
    ),
    LfpInventoryRow(
        "lfp-hydrometallurgy-output-wastewater",
        "hydrometallurgy",
        "output",
        "wastewater",
        Decimal("27.9135"),
        "kg",
        "Table 5",
    ),
)


@dataclass(frozen=True)
class PartialLfpEnergyScreen:
    capacity_kwh: Decimal
    electricity_kwh: Decimal
    diesel_mj: Decimal
    natural_gas_mj: Decimal
    electricity_co2_kg: Decimal
    diesel_combustion_co2_kg: Decimal
    natural_gas_combustion_co2_kg: Decimal
    partial_energy_only_co2_kg: Decimal
    is_complete_lca: bool
    limitation: str


def compute_lfp_recycling_partial_energy_screen(
    capacity_kwh: Decimal = Decimal("45"),
    grid_co2_kg_per_kwh: Decimal = Decimal("0.675"),
    diesel_co2_kg_per_mj: Decimal = Decimal("0.0741"),
    natural_gas_co2_kg_per_mj: Decimal = Decimal("0.0561"),
) -> PartialLfpEnergyScreen:
    """Evaluate the partial energy-only CO2 screen for Verma et al. (2026) pretreatment + hydro.

    Explicitly NOT a full LCA: excludes reagents, fuel upstream, transport, water,
    solid/liquid waste treatment, non-CO2 GHGs, and avoided-product credits.
    """
    if capacity_kwh <= 0:
        raise ValueError("capacity_kwh must be positive")
    elec_mj = (
        sum(
            (r.amount_per_kwh for r in LFP_RECYCLING_TABLE4_5_PER_KWH if r.flow == "electricity"),
            Decimal(0),
        )
        * capacity_kwh
    )
    elec_kwh = elec_mj / Decimal("3.6")
    diesel_mj = (
        sum(
            (r.amount_per_kwh for r in LFP_RECYCLING_TABLE4_5_PER_KWH if r.flow == "diesel"),
            Decimal(0),
        )
        * capacity_kwh
    )
    gas_mj = (
        sum(
            (r.amount_per_kwh for r in LFP_RECYCLING_TABLE4_5_PER_KWH if r.flow == "natural gas"),
            Decimal(0),
        )
        * capacity_kwh
    )

    elec_co2 = elec_kwh * grid_co2_kg_per_kwh
    diesel_co2 = diesel_mj * diesel_co2_kg_per_mj
    gas_co2 = gas_mj * natural_gas_co2_kg_per_mj
    return PartialLfpEnergyScreen(
        capacity_kwh=capacity_kwh,
        electricity_kwh=elec_kwh,
        diesel_mj=diesel_mj,
        natural_gas_mj=gas_mj,
        electricity_co2_kg=elec_co2,
        diesel_combustion_co2_kg=diesel_co2,
        natural_gas_combustion_co2_kg=gas_co2,
        partial_energy_only_co2_kg=elec_co2 + diesel_co2 + gas_co2,
        is_complete_lca=False,
        limitation=(
            "Partial energy-only CO2 screen: excludes fuel upstream, reagents, transport, water, "
            "waste treatment, non-CO2 gases, and recovery credits; not a total recycling factor."
        ),
    )


def scale_verma_lfp_inventory(capacity_kwh: Decimal = Decimal("45")) -> list[dict[str, object]]:
    """Scale Verma et al. (2026) 47 CC BY rows transparently without asserting OEM pack mass."""
    if capacity_kwh <= 0:
        raise ValueError("capacity_kwh must be positive")
    rows: list[dict[str, object]] = []
    for item in (*LFP_MANUFACTURING_TABLE3_PER_KWH, *LFP_RECYCLING_TABLE4_5_PER_KWH):
        rows.append(
            {
                "code": item.code,
                "stage": item.stage,
                "direction": item.direction,
                "flow": item.flow,
                "amount_per_kwh": item.amount_per_kwh,
                "scaled_amount": item.amount_per_kwh * capacity_kwh,
                "capacity_kwh": capacity_kwh,
                "unit": item.unit,
                "locator": item.locator,
                "citation": VERMA_2026_CITATION,
                "doi": VERMA_2026_DOI,
                "licence": VERMA_2026_LICENCE,
                "is_intermediate_link_only": item.flow == "black mass",
            }
        )
    return rows


def compute_generic_india_ice_bom_sensitivity(
    kerb_weight_kg: Decimal = Decimal("1229"),
) -> dict[str, Decimal]:
    """Generic Indian ICE BOM proxy shares (BOM-GIZ2); keeps residual 20% explicitly unknown."""
    if kerb_weight_kg <= 0:
        raise ValueError("kerb_weight_kg must be positive")
    shares = {
        "steel": Decimal("0.57"),
        "iron": Decimal("0.07"),
        "aluminium": Decimal("0.08"),
        "plastic": Decimal("0.08"),
        "other_unspecified": Decimal("0.20"),
    }
    masses = {k: kerb_weight_kg * v for k, v in shares.items()}
    assert sum(masses.values()) == kerb_weight_kg
    return masses


def evaluate_v6_elementary_oracle() -> dict[str, object]:
    """Run synthetic V6 elementary AR6 GWP100 oracle via NumpyEngine.

    Strictly an independent arithmetic/LCIA wiring sanity check (`546.8424 kg CO2e`),
    NOT proof of actual openLCA Desktop vs IPC production parity (`V6` remains external).
    """
    illustrative_rows = (
        ("raw_materials", 100.0, 0.1, 0.02, 0.003),
        ("battery", 50.0, 0.05, 0.01, 0.001),
        ("manufacturing", 35.0, 0.02, 0.0, 0.002),
        ("assembly", 20.0, 0.01, 0.002, 0.0005),
        ("logistics", 10.0, 0.01, 0.0, 0.0001),
        ("use", 300.0, 0.2, 0.03, 0.005),
        ("end_of_life", 15.0, 0.01, 0.001, 0.0002),
    )
    interventions = np.array([[r[1], r[2], r[3], r[4]] for r in illustrative_rows], dtype=float).T
    n = len(illustrative_rows)
    model = MatrixModel(
        technology=np.eye(n, dtype=float),
        interventions=interventions,
        characterisation=np.array([1.0, 29.8, 27.0, 273.0], dtype=float),
        process_ids=[r[0] for r in illustrative_rows],
        elementary_flow_ids=("co2_fossil_air", "ch4_fossil_air", "ch4_nonfossil_air", "n2o_air"),
        process_stages=tuple(CANONICAL_STAGE_MAP_V6[r[0]] for r in illustrative_rows),
        impact_method="IPCC-AR6-GWP100-core-subset",
        impact_method_version="AR6-Table-7.15-fixture",
    )
    res = NumpyEngine().calculate(model, np.ones(n, dtype=float))
    return {
        "total_kg_co2e": res.total_kg_co2e,
        "canonical_stages": dict(res.stage_contributions_kg_co2e),
        "process_contributions": {
            row[0]: float(res.process_contributions_kg_co2e[row[0]]) for row in illustrative_rows
        },
        "formal_v6_parity_satisfied": False,
        "scope_note": (
            "Synthetic 7-process elementary AR6 oracle only; openLCA Desktop/IPC runtime and "
            "256 verified Commons mappings remain unapproved externally."
        ),
    }
