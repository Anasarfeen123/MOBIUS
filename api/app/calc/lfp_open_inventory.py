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


# Open background factors already present in canonical MOBIUS (`may_redistribute_values=true`).
# Missing background providers (e.g. LFP cathode powder, graphite, LiPF6, EC, DMC, PVDF,
# separators, BMS electronics, coolant, H2SO4, N2, lime, process water, hazardous waste LCI)
# intentionally map to None -> explicit cutoff rather than arbitrary EFs.
OPEN_LFP_BACKGROUND_PROVIDERS: Final[dict[str, dict[str, object]]] = {
    "aluminium": {
        "provider_code": "aluminium-primary-india",
        "source_key": "niti-aluminium-roadmap",
        "unit": "kg",
        "ef_kg_co2e_per_unit": Decimal("20.5"),
        "boundary": "cradle_to_gate",
    },
    "copper": {
        "provider_code": "copper-cathode-global",
        "source_key": "ica-copper-2023",
        "unit": "kg",
        "ef_kg_co2e_per_unit": Decimal("3.965"),
        "boundary": "cradle_to_gate",
    },
    "steel": {
        "provider_code": "steel-crca-tata",
        "source_key": "epd-tata-steel-crca",
        "unit": "kg",
        "ef_kg_co2e_per_unit": Decimal("3.25"),
        "boundary": "cradle_to_gate",
    },
    "carbon black": {
        "provider_code": "ghgpi-ippu-carbon-black-process-co2",
        "source_key": "ghgpi-ippu-2016",
        "unit": "kg",
        "ef_kg_co2e_per_unit": Decimal("2.62"),
        "boundary": "gate_to_gate",
    },
    "soda ash": {
        "provider_code": "ghgpi-ippu-soda-ash-process-co2",
        "source_key": "ghgpi-ippu-2016",
        "unit": "kg",
        "ef_kg_co2e_per_unit": Decimal("0.138"),
        "boundary": "gate_to_gate",
    },
    "electricity": {
        "provider_code": "cea-co2-v22-fy2025-26-incl-imports",
        "source_key": "cea-co2-v22",
        "unit": "MJ",
        "ef_kg_co2e_per_unit": Decimal("0.675") / Decimal("3.6"),
        "boundary": "combustion_only",
    },
    "diesel": {
        "provider_code": "ipcc-2006-diesel-combustion+abdul-manan-wtt",
        "source_key": "ipcc-2006-v2-ch1;abdul-manan-natcomm-2022",
        "unit": "MJ",
        "ef_kg_co2e_per_unit": Decimal("0.0741") + Decimal("0.0164"),
        "boundary": "well_to_tank+combustion",
    },
    "natural gas": {
        "provider_code": "ghgpi-transport-2016-cng",
        "source_key": "ghgpi-transport-2016",
        "unit": "MJ",
        "ef_kg_co2e_per_unit": Decimal("0.0561"),
        "boundary": "combustion_only",
    },
}

VERMA_INTERMEDIATE_BLACK_MASS_KG_PER_KWH: Final[Decimal] = Decimal("3.5129")

LFP_RECOVERED_PRODUCT_FLOWS: Final[frozenset[str]] = frozenset(
    {"aluminium", "copper", "steel", "lithium carbonate crude", "graphite"}
)
LFP_RESIDUE_FLOWS: Final[frozenset[str]] = frozenset(
    {"flue dust", "solid waste", "waste water", "wastewater"}
)


@dataclass(frozen=True)
class OpenLfpExchangeCoverage:
    code: str
    chain_process: str
    direction: str
    flow: str
    amount_per_kwh: Decimal
    scaled_amount: Decimal
    unit: str
    provider_code: str | None
    provider_source: str | None
    coverage_status: str
    emission_factor_kg_per_unit: Decimal | None
    impact_kg_co2e: Decimal
    note: str


@dataclass(frozen=True)
class OpenLfpProductSystemEvaluation:
    capacity_kwh: Decimal
    processes: tuple[str, ...]
    exchanges: tuple[OpenLfpExchangeCoverage, ...]
    connected_inputs_count: int
    cutoff_inputs_count: int
    black_mass_intermediate_kg: Decimal
    recovered_materials_kg: dict[str, Decimal]
    unrecovered_residues_kg: dict[str, Decimal]
    manufacturing_partial_kg_co2e: Decimal
    recycling_connected_kg_co2e: Decimal
    recycling_partial_energy_only_kg_co2: Decimal
    process_contributions_kg_co2e: dict[str, Decimal]
    is_complete_lca: bool
    completeness_note: str


def build_open_lfp_product_system(
    capacity_kwh: Decimal = Decimal("45"),
) -> OpenLfpProductSystemEvaluation:
    """Build and solve the 8-process open-access Verma et al. (2026) LFP physical product system.

    Connects Cell -> Module -> Pack manufacturing and Pretreatment -> Black-mass generation ->
    Hydrometallurgical processing -> Recovered materials & Unrecovered residues strictly to
    available verified open providers. Unprovided battery chemicals/wastes stay explicit cutoffs
    (`emission_factor=None`) so incomplete coverage is never masked by arbitrary factors.
    """
    if capacity_kwh <= 0:
        raise ValueError("capacity_kwh must be positive")

    chain_map = {
        "cell": "lfp-cell-mfg-verma-2026",
        "module": "lfp-module-mfg-verma-2026",
        "pack": "lfp-pack-assembly-verma-2026",
        "pretreatment": "lfp-eol-pretreatment-verma-2026",
        "hydrometallurgy": "lfp-eol-hydrometallurgy-verma-2026",
    }
    ordered_chains = (
        "lfp-cell-mfg-verma-2026",
        "lfp-module-mfg-verma-2026",
        "lfp-pack-assembly-verma-2026",
        "lfp-eol-pretreatment-verma-2026",
        "lfp-black-mass-generation-verma-2026",
        "lfp-eol-hydrometallurgy-verma-2026",
        "lfp-eol-recovered-materials-verma-2026",
        "lfp-eol-unrecovered-residues-verma-2026",
    )

    records: list[OpenLfpExchangeCoverage] = []
    proc_totals: dict[str, Decimal] = {p: Decimal(0) for p in ordered_chains}
    recovered: dict[str, Decimal] = {}
    residues: dict[str, Decimal] = {}
    connected_inputs = 0
    cutoff_inputs = 0

    for item in (*LFP_MANUFACTURING_TABLE3_PER_KWH, *LFP_RECYCLING_TABLE4_5_PER_KWH):
        scaled = item.amount_per_kwh * capacity_kwh
        if item.direction == "output":
            if item.flow == "black mass":
                target_proc = "lfp-black-mass-generation-verma-2026"
                cov_status = "INTERMEDIATE_PRODUCT_LINK"
                note = "Coupled intermediate Table 4 -> Table 5 (excluded from direct impact sum)."
            elif item.flow in LFP_RECOVERED_PRODUCT_FLOWS:
                target_proc = "lfp-eol-recovered-materials-verma-2026"
                cov_status = "RECOVERED_COPRODUCT_OUTPUT"
                note = (
                    "Tracked recovered output mass; avoided-primary credit excluded unless "
                    "net-scrap purity & open secondary/virgin LCA factors are validated."
                )
                recovered[item.flow] = recovered.get(item.flow, Decimal(0)) + scaled
            else:
                target_proc = "lfp-eol-unrecovered-residues-verma-2026"
                cov_status = "MISSING_PROVIDER_CUTOFF"
                note = (
                    f"Unrecovered {item.flow} residue; no India hazardous LFP waste treatment "
                    "provider LCI exists in open database."
                )
                residues[item.flow] = residues.get(item.flow, Decimal(0)) + scaled
                cutoff_inputs += 1
            records.append(
                OpenLfpExchangeCoverage(
                    code=item.code,
                    chain_process=target_proc,
                    direction=item.direction,
                    flow=item.flow,
                    amount_per_kwh=item.amount_per_kwh,
                    scaled_amount=scaled,
                    unit=item.unit,
                    provider_code=None,
                    provider_source=None,
                    coverage_status=cov_status,
                    emission_factor_kg_per_unit=None,
                    impact_kg_co2e=Decimal(0),
                    note=note,
                )
            )
            continue

        # Physical input
        chain_proc = chain_map[item.stage]
        provider = OPEN_LFP_BACKGROUND_PROVIDERS.get(item.flow)
        if provider is None:
            cutoff_inputs += 1
            records.append(
                OpenLfpExchangeCoverage(
                    code=item.code,
                    chain_process=chain_proc,
                    direction="input",
                    flow=item.flow,
                    amount_per_kwh=item.amount_per_kwh,
                    scaled_amount=scaled,
                    unit=item.unit,
                    provider_code=None,
                    provider_source=None,
                    coverage_status="MISSING_PROVIDER_CUTOFF",
                    emission_factor_kg_per_unit=None,
                    impact_kg_co2e=Decimal(0),
                    note=(
                        f"No open verified provider for {item.flow} ({item.unit}) in DB; "
                        "kept cutoff."
                    ),
                )
            )
            continue

        ef = provider["ef_kg_co2e_per_unit"]
        assert isinstance(ef, Decimal)
        impact = scaled * ef
        connected_inputs += 1
        proc_totals[chain_proc] += impact
        records.append(
            OpenLfpExchangeCoverage(
                code=item.code,
                chain_process=chain_proc,
                direction="input",
                flow=item.flow,
                amount_per_kwh=item.amount_per_kwh,
                scaled_amount=scaled,
                unit=item.unit,
                provider_code=str(provider["provider_code"]),
                provider_source=str(provider["source_key"]),
                coverage_status="CONNECTED_OPEN_PROVIDER",
                emission_factor_kg_per_unit=ef,
                impact_kg_co2e=impact,
                note=f"Connected to {provider['provider_code']} ({provider['boundary']}).",
            )
        )

    # Execute actual 8-process physical supply graph via NumpyEngine to ensure matrix parity.
    idx = {code: i for i, code in enumerate(ordered_chains)}
    n = len(ordered_chains)
    tech = np.eye(n, dtype=float)
    # Physical pack chain: pack <- 1 module <- 1 cell (all normalized per 1 kWh pack * capacity)
    tech[idx["lfp-cell-mfg-verma-2026"], idx["lfp-module-mfg-verma-2026"]] = -1.0
    tech[idx["lfp-module-mfg-verma-2026"], idx["lfp-pack-assembly-verma-2026"]] = -1.0
    # Physical recycling chain: hydro <- black_mass <- pretreatment -> recovered / residues
    tech[idx["lfp-eol-pretreatment-verma-2026"], idx["lfp-black-mass-generation-verma-2026"]] = -1.0
    tech[
        idx["lfp-black-mass-generation-verma-2026"], idx["lfp-eol-hydrometallurgy-verma-2026"]
    ] = -1.0
    tech[
        idx["lfp-eol-hydrometallurgy-verma-2026"], idx["lfp-eol-recovered-materials-verma-2026"]
    ] = -1.0
    tech[
        idx["lfp-eol-hydrometallurgy-verma-2026"],
        idx["lfp-eol-unrecovered-residues-verma-2026"],
    ] = -1.0

    interventions = np.array([[float(proc_totals[code]) for code in ordered_chains]], dtype=float)
    mfg_stages = ("components", "components", "components")
    eol_stages = ("end_of_life", "end_of_life", "end_of_life", "end_of_life", "end_of_life")
    model = MatrixModel(
        technology=tech,
        interventions=interventions,
        characterisation=np.array([1.0], dtype=float),
        process_ids=list(ordered_chains),
        elementary_flow_ids=("ghg_co2e_air",),
        process_stages=mfg_stages + eol_stages,
        impact_method="OPEN-LFP-PHYSICAL-SCREEN",
        impact_method_version="verma-2026-ccby",
    )
    demand = np.zeros(n, dtype=float)
    demand[idx["lfp-pack-assembly-verma-2026"]] = 1.0
    demand[idx["lfp-eol-hydrometallurgy-verma-2026"]] = 1.0
    res = NumpyEngine().calculate(model, demand)

    mfg_total = sum(
        (
            proc_totals[c]
            for c in (
                "lfp-cell-mfg-verma-2026",
                "lfp-module-mfg-verma-2026",
                "lfp-pack-assembly-verma-2026",
            )
        ),
        Decimal(0),
    )
    eol_total = sum(
        (
            proc_totals[c]
            for c in ("lfp-eol-pretreatment-verma-2026", "lfp-eol-hydrometallurgy-verma-2026")
        ),
        Decimal(0),
    )
    assert abs(res.total_kg_co2e - float(mfg_total + eol_total)) < 1e-6

    partial_screen = compute_lfp_recycling_partial_energy_screen(capacity_kwh=capacity_kwh)
    return OpenLfpProductSystemEvaluation(
        capacity_kwh=capacity_kwh,
        processes=ordered_chains,
        exchanges=tuple(records),
        connected_inputs_count=connected_inputs,
        cutoff_inputs_count=cutoff_inputs,
        black_mass_intermediate_kg=VERMA_INTERMEDIATE_BLACK_MASS_KG_PER_KWH * capacity_kwh,
        recovered_materials_kg=recovered,
        unrecovered_residues_kg=residues,
        manufacturing_partial_kg_co2e=mfg_total,
        recycling_connected_kg_co2e=eol_total,
        recycling_partial_energy_only_kg_co2=partial_screen.partial_energy_only_co2_kg,
        process_contributions_kg_co2e=proc_totals,
        is_complete_lca=False,
        completeness_note=(
            "Partial physical Verma (2026, CC BY 4.0) product system: connects open Al, Cu, steel, "
            "carbon black, soda ash, CEA electricity, diesel TTW+WTT, and natural gas heat; "
            f"{cutoff_inputs} inputs/residues lack verified open background LCI (cathode, "
            "graphite, PVDF, LiPF6, EC, DMC, PP/PE/PET, electronics, H2SO4, N2, lime, water, "
            "waste treatment) and remain explicit cutoffs. Not equivalent to complete v4 Hao 2017."
        ),
    )


@dataclass(frozen=True)
class FuelBasedFreightResult:
    payload_tonnes: Decimal
    mileage_km_per_litre: Decimal
    fuel_l_per_tkm: Decimal
    ttw_kg_co2_per_tkm: Decimal
    wtt_kg_co2e_per_tkm: Decimal
    wtw_kg_co2e_per_tkm: Decimal
    is_production_eligible: bool
    limitation: str


def compute_fuel_based_road_freight(
    *,
    payload_tonnes: Decimal = Decimal("10"),
    mileage_km_per_litre: Decimal = Decimal("5.10"),
    diesel_ttw_kg_co2_per_litre: Decimal = Decimal("2.6444"),
    diesel_wtt_kg_co2e_per_mj: Decimal = Decimal("0.0164"),
    diesel_density_kg_per_litre: Decimal = Decimal("0.8325"),
    diesel_ncv_mj_per_kg: Decimal = Decimal("43.0"),
) -> FuelBasedFreightResult:
    """Independent fuel-based Indian 12-16 t HDV freight calculation replacing restricted SFC.

    Physical truck inputs (10 t avg payload, 5.10 km/L) follow GIZ/TERI & Invest India GHG
    Calculator (2022, PDF p. 26 Table 4); diesel WTT (16.4 g CO2e/MJ) follows Abdul-Manan et al.
    (2022, Nature CC BY 4.0); NCV (43 MJ/kg) follows GHGPI Transport (2016).
    """
    for val in (
        payload_tonnes,
        mileage_km_per_litre,
        diesel_ttw_kg_co2_per_litre,
        diesel_wtt_kg_co2e_per_mj,
        diesel_density_kg_per_litre,
        diesel_ncv_mj_per_kg,
    ):
        if val <= 0:
            raise ValueError("All physical freight parameters must be positive")
    l_per_tkm = Decimal(1) / (payload_tonnes * mileage_km_per_litre)
    ttw = l_per_tkm * diesel_ttw_kg_co2_per_litre
    wtt_per_l = diesel_density_kg_per_litre * diesel_ncv_mj_per_kg * diesel_wtt_kg_co2e_per_mj
    wtt = l_per_tkm * wtt_per_l
    return FuelBasedFreightResult(
        payload_tonnes=payload_tonnes,
        mileage_km_per_litre=mileage_km_per_litre,
        fuel_l_per_tkm=l_per_tkm,
        ttw_kg_co2_per_tkm=ttw,
        wtt_kg_co2e_per_tkm=wtt,
        wtw_kg_co2e_per_tkm=ttw + wtt,
        is_production_eligible=False,
        limitation=(
            "Fuel-based WTW engineering reconstruction combining GIZ/TERI 12-16t diesel HDV (10t "
            "payload, 5.10 km/L, TTW CO2 only) with Abdul-Manan 2022 India AR5 diesel WTT; "
            "excludes non-CO2 tailpipe CH4/N2O and car-carrier empty-return load adjustments."
        ),
    )
