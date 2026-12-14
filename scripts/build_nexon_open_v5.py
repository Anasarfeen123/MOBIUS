#!/usr/bin/env python3
"""Build record-level corrected open successor `nexon-research-scenario-20261209-open-v2` from v4.

Preserves `nexon-research-scenario-20261208`, `-v2`, `-v3`, `-v4`, and historical
`nexon-research-scenario-20261209-open` strictly immutable.

Fixes the provenance defect in the earlier `-open` draft:
  1. REVERSES all 9 citation-only source-ID swaps from `-open` and restores restricted
     provenance from the protected source database without serializing its values here.
     - Restores `research-scenario-nexon-20261208` on `parameter:distribution_distance_km`
       and `research-other-materials-proxy` (`3.0 kg CO2e/kg`, 1% residual proxy).
  2. BUILDS genuine executable Verma et al. (2026, Minerals 16(3), 247, CC BY 4.0) LFP
     physical manufacturing (`cell -> module -> pack`) and EOL recycling
     (`pretreatment -> black mass -> hydrometallurgy -> recovered_materials /
     unrecovered_residues`) chains linked to verified open DB providers with explicit
     cutoffs for missing battery chemicals/wastes (no arbitrary EFs). Wires `nexon-ev-vehicle`
     and `nexon-ev-eol-treatment` to these real chains, updating component & EOL impacts.
  3. REPLACES `sfc-india-freight-2025` road freight on `nexon-ev-vehicle` and
     `nexon-petrol-vehicle` via an independent fuel-based 12-16 t diesel HDV model
     (`GIZ/TERI 2022` 10 t payload @ 5.10 km/L, `2.6444 kg CO2/L` TTW + `Abdul-Manan 2022`
     Nature CC BY 4.0 India diesel WTT = `0.063362 kg CO2e/t-km`).
  4. RETAINS all genuinely unreplaced third-party restricted sources (`bpcl`, `gncap`,
     `sfc` rail, `sharma-pandey`, `sphera`) + restored (`anl`, legacy `research-scenario`).
"""

from __future__ import annotations

import argparse
import json
import os
from contextlib import nullcontext
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.calc.lfp_open_inventory import (
    DESNZ_2025_OPEN_MATERIAL_REPLACEMENTS,
    EXTENDED_OPEN_LFP_BACKGROUND_PROVIDERS,
    LFP_MANUFACTURING_TABLE3_PER_KWH,
    LFP_RECOVERED_PRODUCT_FLOWS,
    LFP_RECYCLING_TABLE4_5_PER_KWH,
    compute_fuel_based_road_freight,
    compute_open_rail_freight_replacement,
)
from app.engine_adapter import ProductionNumpyAdapter
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5
from app.provenance.replacement import (
    apply_exchange_source_replacement,
    apply_parameter_replacement,
)
from sqlalchemy import Connection, create_engine, text

SRC_LABEL = "nexon-research-scenario-20261208-v4"
PRIOR_OPEN_LABEL = "nexon-research-scenario-20261209-open"
DST_LABEL = "nexon-research-scenario-20261209-open-v2"
V3_DST_LABEL = "nexon-research-scenario-20261209-open-v3"
V4_DST_LABEL = "nexon-research-scenario-20261209-open-v4"
CHARACTERISATION_LABEL = "RESEARCH-SCENARIO-MIXED-GWP100"

# Record-level audit manifest covering all prior -open citation swaps AND true replacements.
RECORD_REPLACEMENT_LEDGER: tuple[dict[str, Any], ...] = (
    {
        "record_type": "vehicle_specification",
        "record_key": "BEV:battery_pack_mass_kg",
        "original_source": "anl-greet-lfp-2022",
        "original_unit": "kg",
        "replacement_source": "anl-greet-lfp-2022",
        "replacement_unit": "kg",
        "action": "REVERSED_CITATION_ONLY_SWAP",
        "locator": "ANL GPRA2026 / ANL-22/27 Rev.1",
        "value_detail": "withheld_non_redistributable",
        "functional_unit": "1 BEV battery pack",
        "geography": "US/Reference",
        "system_boundary": "cradle_to_gate_spec",
        "gwp_method": "N/A (mass)",
        "licence": "ANL-BATPAC-PRIVATE-REFERENCE (may_redistribute_values=false)",
        "verification_status": "unverified",
        "production_eligible": False,
        "value_changed": False,
    },
    {
        "record_type": "vehicle_composition",
        "record_key": "BEV:traction_pack",
        "original_source": "anl-greet-lfp-2022",
        "original_unit": "kg",
        "replacement_source": "anl-greet-lfp-2022",
        "replacement_unit": "kg",
        "action": "REVERSED_CITATION_ONLY_SWAP",
        "locator": "BEV traction pack specification",
        "value_detail": "withheld_non_redistributable",
        "functional_unit": "1 BEV traction pack",
        "geography": "IN",
        "system_boundary": "cradle_to_gate",
        "gwp_method": "N/A (mass)",
        "licence": "ANL-BATPAC-PRIVATE-REFERENCE (may_redistribute_values=false)",
        "verification_status": "estimated",
        "production_eligible": False,
        "value_changed": False,
    },
    {
        "record_type": "parameter",
        "record_key": "distribution_distance_km",
        "original_source": "research-scenario-nexon-20261208",
        "original_unit": "km",
        "replacement_source": "research-scenario-nexon-20261208",
        "replacement_unit": "km",
        "action": "REVERSED_CITATION_ONLY_SWAP",
        "locator": "Track 3 internal screening design",
        "value_detail": "withheld_non_redistributable",
        "functional_unit": "1 vehicle shipment",
        "geography": "IN",
        "system_boundary": "well_to_wheel",
        "gwp_method": "N/A (distance)",
        "licence": "RESEARCH-SCENARIO-INTERNAL (may_redistribute_values=false)",
        "verification_status": "verified_scenario_assumption",
        "production_eligible": False,
        "value_changed": False,
    },
    {
        "record_type": "process_and_exchanges",
        "record_key": "research-other-materials-proxy (proc + EV/ICE root + comp:other)",
        "original_source": "research-scenario-nexon-20261208",
        "original_unit": "kg CO2e/kg; kg",
        "replacement_source": "research-scenario-nexon-20261208",
        "replacement_unit": "kg CO2e/kg; kg",
        "action": "REVERSED_CITATION_ONLY_SWAP",
        "locator": "Internal residual material proxy",
        "value_detail": "withheld_non_redistributable",
        "functional_unit": "1 kg residual material",
        "geography": "IN",
        "system_boundary": "cradle_to_gate",
        "gwp_method": "study-reported-GWP100-method-unconfirmed",
        "licence": "RESEARCH-SCENARIO-INTERNAL (may_redistribute_values=false)",
        "verification_status": "unverified",
        "production_eligible": False,
        "value_changed": False,
    },
    {
        "record_type": "process_chain",
        "record_key": "nexon-ev-vehicle <- traction pack manufacturing (45 kWh)",
        "original_source": "hao-lfp-pack-china-2017",
        "original_value": "109.3 (4918.50 kg CO2e / 45 kWh)",
        "original_unit": "kg CO2e/kWh",
        "replacement_source": "verma-india-battery-manufacturing-2026 (+ open DB Al/Cu/steel/CB)",
        "replacement_value": "22.734775 (1023.064875 kg CO2e partial connected materials)",
        "replacement_unit": "kg CO2e/kWh",
        "action": "REPLACED_WITH_RECONSTRUCTED_PHYSICAL_CHAIN",
        "locator": (
            "Verma et al. (2026) Minerals 16(3), 247 Table 3 (Cell->Module->Pack) + DB providers"
        ),
        "equation": (
            "sum(Verma_Table3_connected_mass * open_provider_EF) per kWh * 45 kWh; "
            "unprovided flows cut off"
        ),
        "functional_unit": "45 kWh LFP pack (partial covered materials)",
        "geography": "IN/GLO",
        "system_boundary": "gate_to_gate (with cradle_to_gate Al/Cu/steel inputs; incomplete LCI)",
        "gwp_method": "RESEARCH-SCENARIO-MIXED-GWP100",
        "licence": "CC-BY-4.0 / EPD / GOI / ICA / GHGPI (may_redistribute_values=true)",
        "verification_status": "verified_partial_inventory",
        "production_eligible": False,
        "value_changed": True,
    },
    {
        "record_type": "process_chain",
        "record_key": "nexon-ev-eol-treatment <- lfp-pack-eol-cutoff (45 kWh)",
        "original_source": "moefcc-bwm-rules-2022 (cutoff=0 kg)",
        "original_value": "0.0",
        "original_unit": "kg CO2e",
        "replacement_source": "verma-india-battery-manufacturing-2026 (+ CEA/GHGPI/Abdul-Manan)",
        "replacement_value": "114.230037272 (45 kWh LFP pretreatment + black mass + hydro)",
        "replacement_unit": "kg CO2e",
        "action": "REPLACED_CUTOFF_WITH_PHYSICAL_CHAIN",
        "locator": (
            "Verma et al. (2026) Tables 4-5; CEA v22; IPCC diesel + Abdul-Manan WTT; GHGPI soda-ash"
        ),
        "equation": (
            "53.870 kWh*0.675 + 249.8265 MJ*(0.0741+0.0164) + 770.1615 MJ*0.0561 + 34.146 kg*0.138"
        ),
        "functional_unit": "45 kWh LFP pack EOL",
        "geography": "IN",
        "system_boundary": (
            "end_of_life (connected energy & soda ash; H2SO4/N2/lime/wastes cut off)"
        ),
        "gwp_method": "RESEARCH-SCENARIO-MIXED-GWP100",
        "licence": "CC-BY-4.0 / GOI / GHGPI (may_redistribute_values=true)",
        "verification_status": "verified_partial_inventory",
        "production_eligible": False,
        "value_changed": True,
    },
    {
        "record_type": "process_chain",
        "record_key": "nexon-ev-vehicle & nexon-petrol-vehicle <- road freight",
        "original_source": "sfc-india-freight-2025",
        "original_value": "0.0902",
        "original_unit": "kg CO2e/t*km",
        "replacement_source": "giz-teri-freight-calculator-2022;abdul-manan-natcomm-2022",
        "replacement_value": "0.06336233333333333",
        "replacement_unit": "kg CO2e/t*km",
        "action": "REPLACED_WITH_FUEL_BASED_RECONSTRUCTION",
        "locator": (
            "Invest India/GIZ-TERI 2022 p.26 Table 4 (10 t payload, 5.10 km/L) + "
            "Abdul-Manan 2022 p.10"
        ),
        "equation": "(1/(10*5.10))*(2.6444 + 0.8325*43*0.0164) kg CO2e/t*km",
        "functional_unit": "1 t*km road freight",
        "geography": "IN",
        "system_boundary": "well_to_wheel (TTW CO2 + WTT CO2e; non-CO2 tailpipe excluded)",
        "gwp_method": "RESEARCH-SCENARIO-MIXED-GWP100",
        "licence": (
            "MOBIUS-SCOPED-GIZ-TERI-FREIGHT-CALCULATOR-2022 + NATURE-CC-BY-4.0 "
            "(may_redistribute_values=true)"
        ),
        "verification_status": "verified_reconstructed_proxy",
        "production_eligible": False,
        "value_changed": True,
    },
)


def uid(key: str, label: str = DST_LABEL) -> UUID:
    return mobius_uuid5(f"{label}:{key}")


def _ensure_source(db: Connection, citation_key: str) -> UUID:
    sid = db.execute(
        text("SELECT id FROM mobius.source WHERE citation_key = :k"),
        {"k": citation_key},
    ).scalar_one_or_none()
    if sid is None:
        raise RuntimeError(f"Expected open source {citation_key} not found in database")
    return UUID(str(sid))


def _resolve_primary_doc_id(db: Connection, source_id: UUID) -> UUID | None:
    doc_id = db.execute(
        text(
            "SELECT id FROM mobius.source_document "
            "WHERE source_id = :sid "
            "ORDER BY preserved_on DESC NULLS LAST, id "
            "LIMIT 1"
        ),
        {"sid": source_id},
    ).scalar_one_or_none()
    return UUID(str(doc_id)) if doc_id is not None else None


def _insert_process(
    db: Connection,
    *,
    dst_vid: UUID,
    dst_label: str,
    code: str,
    name: str,
    stage: str,
    boundary: str,
    gas_basis: str,
    gwp_set: str | None,
    est_method: str,
    verification: str = "verified",
    origin: str = "india",
    estimation_basis: str = "estimated",
) -> UUID:
    pid = uid(f"process:{code}", dst_label)
    db.execute(
        text(
            "INSERT INTO mobius.process ("
            "  id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,"
            "  embeds_electricity, geography, reference_year, source_type, verification,"
            "  origin, origin_geography, origin_year, transformation, transformation_note,"
            "  estimation_basis, estimation_method, publication_status, reference_period,"
            "  import_basis, curated_by"
            ") VALUES ("
            "  :id, :d, :code, :name, CAST(:stage AS mobius.lca_stage),"
            "  CAST(:boundary AS mobius.boundary_tag), CAST(:gas AS mobius.gas_basis),"
            "  :gwp_set, false, 'IN', 2026, 'peer_reviewed',"
            "  CAST(:ver AS mobius.verification), CAST(:orig AS mobius.origin),"
            "  'IN', 2026, 'adapted', :note,"
            "  CAST(:eb AS mobius.estimation_basis), :method, 'draft', '2026',"
            "  'incl_imports', 'Track 3 Open LFP/Freight'"
            ")"
        ),
        {
            "id": pid,
            "d": dst_vid,
            "code": code,
            "name": name,
            "stage": stage,
            "boundary": boundary,
            "gas": gas_basis,
            "gwp_set": gwp_set,
            "ver": verification,
            "orig": origin,
            "note": est_method,
            "eb": estimation_basis,
            "method": est_method,
        },
    )
    return pid


def _insert_exchange(
    db: Connection,
    *,
    dst_label: str,
    key_suffix: str,
    process_id: UUID,
    direction: str,
    flow_code: str,
    is_reference: bool,
    is_elementary: bool,
    amount: float,
    unit_id: UUID,
    provider_id: UUID | None = None,
    is_cutoff: bool = False,
    cutoff_reason: str | None = None,
    required_boundary_tag: str | None = None,
    source_id: UUID | None = None,
    locator: str = "",
    source_document_id: UUID | None = None,
    reported_value: float | None = None,
    reported_unit: str | None = None,
) -> UUID:
    if (reported_value is None) != (reported_unit is None):
        raise ValueError(
            "reported_value and reported_unit must both be provided or both be None "
            f"(got {reported_value!r}, {reported_unit!r})"
        )
    xid = uid(f"exchange:{key_suffix}", dst_label)
    db.execute(
        text(
            "INSERT INTO mobius.exchange ("
            "  id, process_id, direction, flow_code, is_reference, is_elementary, amount,"
            "  unit_id, provider_id, is_cutoff, cutoff_reason, required_boundary_tag"
            ") VALUES ("
            "  :xid, :pid, CAST(:dir AS mobius.exchange_direction), :flow, :is_ref, :is_elem,"
            "  :amt, :uid, :prov, :cut, :cut_reason, CAST(:req_tag AS mobius.boundary_tag)"
            ")"
        ),
        {
            "xid": xid,
            "pid": process_id,
            "dir": direction,
            "flow": flow_code,
            "is_ref": is_reference,
            "is_elem": is_elementary,
            "amt": amount,
            "uid": unit_id,
            "prov": provider_id,
            "cut": is_cutoff,
            "cut_reason": cutoff_reason,
            "req_tag": required_boundary_tag,
        },
    )
    if source_id is not None:
        doc_id = (
            source_document_id
            if source_document_id is not None
            else _resolve_primary_doc_id(db, source_id)
        )
        db.execute(
            text(
                "INSERT INTO mobius.exchange_source ("
                "  exchange_id, source_id, role, locator, source_document_id, "
                "  reported_value, reported_unit"
                ") VALUES (:xid, :sid, 'primary', :loc, :doc_id, :rep_val, :rep_unit)"
            ),
            {
                "xid": xid,
                "sid": source_id,
                "loc": locator or "CC BY 4.0",
                "doc_id": doc_id,
                "rep_val": reported_value,
                "rep_unit": reported_unit,
            },
        )
    return xid


def _ensure_open_extended_sources(db: Connection) -> dict[str, UUID]:
    """Ensure open-licence sources + documents for extended LFP & rail providers exist."""
    lic_defs = {
        "UK-OGL-V3": (
            "Open Government Licence v3.0 (UK DESNZ)",
            "UK Department for Energy Security and Net Zero (2025), OGL v3.0",
        ),
        "CC-BY-4.0": (
            "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "Author attribution per CC BY 4.0",
        ),
        "EIGA-REPRODUCTION-PERMITTED": (
            "EIGA Copyright with explicit reproduction permission (EIGA PP 33/19)",
            "EIGA 2019 — reproduction permitted provided the Association is acknowledged",
        ),
    }
    lic_ids: dict[str, UUID] = {}
    for lcode, (orig_lic, attrib) in lic_defs.items():
        lid = db.execute(
            text("SELECT id FROM mobius.licence WHERE code = :c"),
            {"c": lcode},
        ).scalar_one_or_none()
        if lid is None:
            lid = mobius_uuid5(f"licence:{lcode}")
            db.execute(
                text(
                    "INSERT INTO mobius.licence ("
                    "  id, code, original_licence, may_store_values, may_transform_values, "
                    "  may_redistribute_values, may_redistribute_documents, attribution, "
                    "  reviewed_on, notes"
                    ") VALUES ("
                    "  :id, :code, :orig, true, true, true, true, :attr, "
                    "  '2026-12-09', 'Verified open-access / statutory open licence'"
                    ")"
                ),
                {"id": lid, "code": lcode, "orig": orig_lic, "attr": attrib},
            )
        lic_ids[lcode] = UUID(str(lid))

    src_defs = [
        (
            "desnz-ghg-conversion-factors-2025",
            "UK Government GHG Conversion Factors for Company Reporting 2025 (Flat format)",
            "UK DESNZ",
            "government",
            "https://www.gov.uk/government/publications/greenhouse-gas-reporting-conversion-factors-2025",
            None,
            "UK-OGL-V3",
            "8bfdb45b81ec4a88e3bdf4584637330f62e6bd09ce1940e654c5d7b7f736de94",
            "open_lfp_closure/ghg-conversion-factors-2025-flat-format.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        (
            "dai-2019-batteries-ccby",
            "Life Cycle Analysis of LIBs for Automotive Applications (Batteries 5(2), 48)",
            "MDPI",
            "peer_reviewed",
            "https://www.mdpi.com/2313-0105/5/2/48",
            "10.3390/batteries5020048",
            "CC-BY-4.0",
            "f5546c8baaa05ce53df1e5bd49c39dcd803fbf42ae9ae79f68bd7ee92b6055cd",
            "open_lfp_closure/mdpi_batteries_2019_5_2_48.html",
            "text/html",
        ),
        (
            "falcone-2022-batteries-ccby",
            "Life Cycle Assessment of a Lithium-Ion Battery Pack (Batteries 8(8), 76)",
            "MDPI",
            "peer_reviewed",
            "https://www.mdpi.com/2313-0105/8/8/76",
            "10.3390/batteries8080076",
            "CC-BY-4.0",
            "ece92bdf781ae998c70c8ccd29a0cdd8172f0da02bed7ae8d1d25f5aacc3ca8d",
            "open_lfp_closure/falcone_2022_batteries_8_8_76.html",
            "text/html",
        ),
        (
            "schowanek-2018-erasm-ccby",
            "New and updated life cycle inventories for surfactants used in European detergents",
            "Springer Nature",
            "peer_reviewed",
            "https://link.springer.com/article/10.1007/s11367-017-1384-x",
            "10.1007/s11367-017-1384-x",
            "CC-BY-4.0",
            "d97d299f4d556bc6e6426690602730ccb22214420125c8aee50c25a7d7fb49a0",
            "open_lfp_closure/springer_meg_table3.html",
            "text/html",
        ),
        (
            "eiga-pp33-nitrogen-2019",
            "EIGA PP 33/19 Indirect CO2 Emissions Compensation: Oxygen & Nitrogen Production",
            "European Industrial Gases Association",
            "industry",
            "https://www.eiga.eu/uploads/documents/PP033.pdf",
            None,
            "EIGA-REPRODUCTION-PERMITTED",
            "71f132abfcb3b204351e7d0490ee25fb652c22470ab7bc22f24dfe414311cb1d",
            "open_lfp_closure/eiga_indirect_co2_sec.pdf",
            "application/pdf",
        ),
        (
            "mdpi-quicklime-lca-2023",
            "Life Cycle Carbon Emissions of Quicklime Production (Sustainability 15(13), 10185)",
            "MDPI",
            "peer_reviewed",
            "https://www.mdpi.com/2071-1050/15/13/10185",
            "10.3390/su151310185",
            "CC-BY-4.0",
            "6241a96e35d3660d049e029ae869901af3be332ac4930d4b6edb9b79eb8500a9",
            "open_lfp_closure/mdpi_quicklime_lca.html",
            "text/html",
        ),
    ]
    out: dict[str, UUID] = {}
    for ckey, title, pub, stype, url, doi, lcode, sha, path, mtype in src_defs:
        sid = db.execute(
            text("SELECT id FROM mobius.source WHERE citation_key = :k"),
            {"k": ckey},
        ).scalar_one_or_none()
        if sid is None:
            sid = mobius_uuid5(f"source:{ckey}")
            db.execute(
                text(
                    "INSERT INTO mobius.source ("
                    "  id, citation_key, title, publisher, source_type, url, doi, "
                    "  licence_id, accessed_on"
                    ") VALUES ("
                    "  :id, :k, :title, :pub, CAST(:stype AS mobius.source_type), :url, :doi, "
                    "  :lid, '2026-12-09'"
                    ")"
                ),
                {
                    "id": sid,
                    "k": ckey,
                    "title": title,
                    "pub": pub,
                    "stype": stype,
                    "url": url,
                    "doi": doi,
                    "lid": lic_ids[lcode],
                },
            )
            doc_id = mobius_uuid5(f"source_document:{ckey}")
            db.execute(
                text(
                    "INSERT INTO mobius.source_document ("
                    "  id, source_id, sha256, storage_path, media_type, preserved_on"
                    ") VALUES (:did, :sid, :sha, :path, :mtype, '2026-12-09') "
                    "ON CONFLICT DO NOTHING"
                ),
                {"did": doc_id, "sid": sid, "sha": sha, "path": path, "mtype": mtype},
            )
        else:
            existing_doc = db.execute(
                text(
                    "SELECT id FROM mobius.source_document WHERE source_id = :sid LIMIT 1"
                ),
                {"sid": sid},
            ).scalar_one_or_none()
            if existing_doc is None:
                doc_id = mobius_uuid5(f"source_document:{ckey}")
                db.execute(
                    text(
                        "INSERT INTO mobius.source_document ("
                        "  id, source_id, sha256, storage_path, media_type, preserved_on"
                        ") VALUES (:did, :sid, :sha, :path, :mtype, '2026-12-09') "
                        "ON CONFLICT DO NOTHING"
                    ),
                    {
                        "did": doc_id,
                        "sid": sid,
                        "sha": sha,
                        "path": path,
                        "mtype": mtype,
                    },
                )
        out[ckey] = UUID(str(sid))
    return out


def build_nexon_open_v5(
    database_url: str,
    *,
    apply: bool = False,
    src_label: str = SRC_LABEL,
    dst_label: str = DST_LABEL,
    existing_conn: Connection | None = None,
    extended_open_providers: bool | None = None,
    replace_desnz_bom_and_fluids: bool | None = None,
) -> dict[str, Any]:
    """Build immutable corrected open successor (-open-v2, -open-v3, or -open-v4) from v4."""
    use_desnz_bom = (
        bool(replace_desnz_bom_and_fluids)
        if replace_desnz_bom_and_fluids is not None
        else dst_label.endswith("-open-v4")
    )
    use_extended = (
        bool(extended_open_providers)
        if extended_open_providers is not None
        else (dst_label.endswith("-open-v3") or use_desnz_bom)
    )
    sa_url = (
        database_url
        if "+" in database_url.split("://")[0]
        else database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    )
    solver_ver = ProductionNumpyAdapter().version
    sa_engine = create_engine(sa_url, future=True) if existing_conn is None else None
    try:
        ctx = (
            sa_engine.connect() if sa_engine is not None else nullcontext(existing_conn)
        )
        with ctx as db:
            assert db is not None
            db.execute(text("SET LOCAL search_path = mobius, public"))

            src_vid = db.execute(
                text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
                {"l": src_label},
            ).scalar_one_or_none()
            if src_vid is None:
                raise RuntimeError(f"Source dataset {src_label} not found")

            prior_open_vid = db.execute(
                text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
                {"l": PRIOR_OPEN_LABEL},
            ).scalar_one_or_none()
            open_v2_vid = (
                db.execute(
                    text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
                    {"l": DST_LABEL},
                ).scalar_one_or_none()
                if use_extended
                else None
            )
            open_v3_vid = (
                db.execute(
                    text("SELECT id FROM mobius.dataset_version WHERE label = :l"),
                    {"l": V3_DST_LABEL},
                ).scalar_one_or_none()
                if use_desnz_bom
                else None
            )

            existing = db.execute(
                text("SELECT id, status FROM mobius.dataset_version WHERE label = :l"),
                {"l": dst_label},
            ).first()
            if existing is not None:
                dst_vid = existing[0]
                ps_rows = db.execute(
                    text(
                        "SELECT ps.model_ref, ps.model_content_sha256 "
                        "FROM mobius.vehicle_product_system ps "
                        "JOIN mobius.vehicle_variant v ON v.id = ps.variant_id "
                        "WHERE v.dataset_version_id = :d ORDER BY ps.model_ref"
                    ),
                    {"d": dst_vid},
                ).all()
                pub_rows = db.execute(
                    text(
                        "SELECT rule, count(*) FROM mobius.publish_blockers(:d) "
                        "GROUP BY rule ORDER BY rule"
                    ),
                    {"d": dst_vid},
                ).all()
                i_block = db.execute(
                    text("SELECT * FROM mobius.internal_calculation_blockers(:d)"),
                    {"d": dst_vid},
                ).all()
                if existing_conn is None:
                    db.rollback()
                return {
                    "action": "already_exists_idempotent",
                    "dataset_version": dst_label,
                    "version_id": str(dst_vid),
                    "hashes": {r: h for r, h in ps_rows},
                    "internal_blockers": len(i_block),
                    "publish_blockers": {r: c for r, c in pub_rows},
                    "applied": False,
                }

            verma_sid = _ensure_source(db, "verma-india-battery-manufacturing-2026")
            verma_doc_id = _resolve_primary_doc_id(db, verma_sid)
            cea_sid = _ensure_source(db, "cea-co2-v22")
            ipcc_sid = _ensure_source(db, "ipcc-2006-v2-ch1")
            ghgpi_tr_sid = _ensure_source(db, "ghgpi-transport-2016")
            ghgpi_ippu_sid = _ensure_source(db, "ghgpi-ippu-2016")
            abdul_sid = _ensure_source(db, "abdul-manan-natcomm-2022")
            giz_freight_sid = _ensure_source(db, "giz-teri-freight-calculator-2022")
            giz_freight_doc_id = _resolve_primary_doc_id(db, giz_freight_sid)
            ica_sid = _ensure_source(db, "ica-copper-2023")
            niti_al_sid = _ensure_source(db, "niti-aluminium-roadmap")
            tata_steel_sid = _ensure_source(db, "epd-tata-steel-crca")
            ext_sources = _ensure_open_extended_sources(db) if use_extended else {}

            parent_vid = (
                open_v3_vid
                if open_v3_vid is not None
                else (
                    open_v2_vid
                    if open_v2_vid is not None
                    else (prior_open_vid if prior_open_vid is not None else src_vid)
                )
            )
            dst_vid = uid("dataset_version", dst_label)
            db.execute(
                text(
                    "INSERT INTO mobius.dataset_version ("
                    "  id, label, status, parent_id, change_log,"
                    "  is_synthetic, research_reference_only"
                    ") VALUES (:id, :label, 'draft', :pid, :log, false, false)"
                ),
                {
                    "id": dst_vid,
                    "label": dst_label,
                    "pid": parent_vid,
                    "log": (
                        "Corrected record-level open research successor from v4: reverses all "
                        "citation-only ANL/team swaps, builds executable CC BY 4.0 Verma (2026) "
                        "LFP physical manufacturing (cell->module->pack) and EOL recycling "
                        "(pretreatment->black_mass->hydro->recovered/residues) chains with "
                        "explicit cutoffs, replaces SFC road freight with independent fuel-based "
                        "12-16t diesel HDV + Abdul-Manan WTT, and preserves all genuine gaps "
                        "and third-party restrictions honestly."
                    ),
                },
            )

            uf_map: dict[UUID, UUID] = {}
            for old_id, code, ref_unit in db.execute(
                text(
                    "SELECT id, code, reference_unit "
                    "FROM mobius.unit_family WHERE dataset_version_id = :d"
                ),
                {"d": src_vid},
            ).all():
                new_id = uid(f"unit_family:{code}", dst_label)
                uf_map[old_id] = new_id
                db.execute(
                    text(
                        "INSERT INTO mobius.unit_family "
                        "(id, dataset_version_id, code, reference_unit) "
                        "VALUES (:id, :d, :c, :r)"
                    ),
                    {"id": new_id, "d": dst_vid, "c": code, "r": ref_unit},
                )

            unit_map: dict[UUID, UUID] = {}
            unit_by_symbol: dict[str, UUID] = {}
            for old_id, fam_id, symbol, factor in db.execute(
                text(
                    "SELECT id, family_id, symbol, factor_to_reference "
                    "FROM mobius.unit WHERE dataset_version_id = :d"
                ),
                {"d": src_vid},
            ).all():
                new_id = uid(f"unit:{symbol}", dst_label)
                unit_map[old_id] = new_id
                unit_by_symbol[str(symbol)] = new_id
                db.execute(
                    text(
                        "INSERT INTO mobius.unit "
                        "(id, dataset_version_id, family_id, symbol, factor_to_reference) "
                        "VALUES (:id, :d, :f, :s, :k)"
                    ),
                    {
                        "id": new_id,
                        "d": dst_vid,
                        "f": uf_map[fam_id],
                        "s": symbol,
                        "k": factor,
                    },
                )

            proc_map: dict[UUID, UUID] = {}
            proc_by_code: dict[str, UUID] = {}
            for row in (
                db.execute(
                    text(
                        "SELECT id, code, name, stage, boundary, gas_basis, gwp_set, "
                        "embeds_electricity, geography, reference_year, source_type, "
                        "verification, origin, origin_geography, origin_year, "
                        "transformation, transformation_note, estimation_basis, "
                        "estimation_method, publication_status, allocation, "
                        "reference_period, import_basis, curated_by, reviewed_by, reviewed_at "
                        "FROM mobius.process WHERE dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                if row["code"] == "logistics-road-freight-factor":
                    # Replaced by road-freight-diesel-fuel-based-2026 (GIZ/TERI + Abdul-Manan).
                    continue
                if use_extended and row["code"] == "logistics-rail-freight-factor":
                    # Replaced by rail-freight-desnz-2025 (UK DESNZ OGL v3.0 proxy).
                    continue
                if (
                    use_desnz_bom
                    and row["code"] in DESNZ_2025_OPEN_MATERIAL_REPLACEMENTS
                ):
                    # Replaced by UK DESNZ 2025 OGL v3.0 open-licence material/fluid factors.
                    continue
                new_pid = uid(f"process:{row['code']}", dst_label)
                proc_map[row["id"]] = new_pid
                proc_by_code[str(row["code"])] = new_pid
                p = dict(row)
                db.execute(
                    text(
                        "INSERT INTO mobius.process ("
                        "  id, dataset_version_id, code, name, stage, boundary, gas_basis, "
                        "  gwp_set, embeds_electricity, geography, reference_year, source_type, "
                        "  verification, origin, origin_geography, origin_year, transformation, "
                        "  transformation_note, estimation_basis, estimation_method, "
                        "  publication_status, allocation, reference_period, import_basis, "
                        "  curated_by, reviewed_by, reviewed_at"
                        ") VALUES ("
                        "  :new_pid, :dst_vid, :code, :name, :stage, :boundary, :gas_basis, "
                        "  :gwp_set, :embeds_electricity, :geography, :reference_year, "
                        "  :source_type, :verification, :origin, :origin_geography, "
                        "  :origin_year, :transformation, :transformation_note, "
                        "  :estimation_basis, :estimation_method, :publication_status, "
                        "  CAST(:alloc_json AS jsonb), :reference_period, :import_basis, "
                        "  :curated_by, :reviewed_by, :reviewed_at"
                        ")"
                    ),
                    {
                        **p,
                        "new_pid": new_pid,
                        "dst_vid": dst_vid,
                        "alloc_json": json.dumps(p["allocation"])
                        if p["allocation"] is not None
                        else None,
                    },
                )

            # Build open Verma (2026) 8-process LFP manufacturing + recycling chains in DB
            u_kwh = unit_by_symbol["kWh"]
            u_tj = unit_by_symbol["TJ"]
            u_kg = unit_by_symbol["kg"]
            u_t = unit_by_symbol["t"]
            u_l = unit_by_symbol["L"]
            u_tkm = unit_by_symbol["t*km"]

            # 1) Manufacturing chain: cell -> module -> pack
            p_cell = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-cell-mfg-verma-2026",
                name="LFP cell material inputs (Verma et al. 2026 CC BY 4.0 Table 3; partial)",
                stage="components",
                boundary="gate_to_gate",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method=(
                    "Verma 2026 Table 3 per-kWh cell inputs; open Al/Cu/CB providers; "
                    "missing cathode/graphite/electrolyte/binders/separators cut off"
                ),
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="lfp-cell:ref",
                process_id=p_cell,
                direction="output",
                flow_code="lfp-cell-mfg-verma-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                source_id=verma_sid,
                locator="Verma et al. (2026) Minerals 16(3), 247 Table 3 (1 kWh LFP cell)",
            )

            p_module = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-module-mfg-verma-2026",
                name="LFP module assembly inputs (Verma et al. 2026 CC BY 4.0 Table 3; partial)",
                stage="components",
                boundary="gate_to_gate",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method="Verma 2026 Table 3 module inputs + 1 kWh cell provider",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="lfp-mod:ref",
                process_id=p_module,
                direction="output",
                flow_code="lfp-module-mfg-verma-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                source_id=verma_sid,
                locator="Verma et al. (2026) Table 3 (1 kWh LFP module)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="lfp-mod:cell-link",
                process_id=p_module,
                direction="input",
                flow_code="lfp-cell-mfg-verma-2026",
                is_reference=False,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                provider_id=p_cell,
                required_boundary_tag="gate_to_gate",
                source_id=verma_sid,
                locator="Verma et al. (2026) Table 3 cell -> module physical chain",
            )

            p_pack = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-pack-assembly-verma-2026",
                name="LFP pack assembly (Verma et al. 2026 CC BY 4.0 Table 3; partial)",
                stage="components",
                boundary="gate_to_gate",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method="Verma 2026 Table 3 pack assembly inputs + 1 kWh module provider",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="lfp-pack:ref",
                process_id=p_pack,
                direction="output",
                flow_code="lfp-pack-assembly-verma-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                source_id=verma_sid,
                locator="Verma et al. (2026) Table 3 (1 kWh LFP pack)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="lfp-pack:mod-link",
                process_id=p_pack,
                direction="input",
                flow_code="lfp-module-mfg-verma-2026",
                is_reference=False,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                provider_id=p_module,
                required_boundary_tag="gate_to_gate",
                source_id=verma_sid,
                locator="Verma et al. (2026) Table 3 module -> pack physical chain",
            )

            mfg_proc_map = {"cell": p_cell, "module": p_module, "pack": p_pack}
            mfg_provider_map: dict[str, tuple[str, UUID, str, float, UUID, UUID]] = {
                "aluminium": (
                    "aluminium-primary-india",
                    proc_by_code["aluminium-primary-india"],
                    "cradle_to_gate",
                    0.001,
                    u_t,
                    niti_al_sid,
                ),
                "copper": (
                    "copper-cathode-global",
                    proc_by_code["copper-cathode-global"],
                    "cradle_to_gate",
                    0.001,
                    u_t,
                    ica_sid,
                ),
                "steel": (
                    "steel-crca-tata",
                    proc_by_code["steel-crca-tata"],
                    "cradle_to_gate",
                    0.001,
                    u_t,
                    tata_steel_sid,
                ),
                "carbon black": (
                    "ghgpi-ippu-carbon-black-process-co2",
                    proc_by_code["ghgpi-ippu-carbon-black-process-co2"],
                    "gate_to_gate",
                    0.001,
                    u_t,
                    ghgpi_ippu_sid,
                ),
            }
            ext_eol_map: dict[str, tuple[str, UUID, UUID]] = {}
            if use_extended:
                ext_source_lookup = {
                    "verma-india-battery-manufacturing-2026": verma_sid,
                    "cea-co2-v22": cea_sid,
                    **ext_sources,
                }
                created_ext_procs: dict[str, tuple[UUID, UUID]] = {}
                for (
                    flow_name,
                    spec_ext,
                ) in EXTENDED_OPEN_LFP_BACKGROUND_PROVIDERS.items():
                    pcode = str(spec_ext["provider_code"])
                    unit_sym = str(spec_ext["unit"])
                    u_prov = u_l if unit_sym == "L" else u_kg
                    s_keys = [
                        k.strip()
                        for k in str(spec_ext["source_key"]).split(";")
                        if k.strip()
                    ]
                    primary_sid = ext_source_lookup[s_keys[0]]
                    if pcode not in created_ext_procs:
                        is_co2_only = str(spec_ext["gwp_method"]).endswith(
                            "CO2-ONLY-GWP100"
                        ) or (str(spec_ext["gwp_method"]) == "CEA-V22-CO2")
                        ef_flow = "co2_fossil_air" if is_co2_only else "ghg_co2e_air"
                        p_ext = _insert_process(
                            db,
                            dst_vid=dst_vid,
                            dst_label=dst_label,
                            code=pcode,
                            name=f"Open LFP provider: {flow_name} ({spec_ext['source_key']})",
                            stage=(
                                "end_of_life"
                                if flow_name
                                in ("nitrogen", "lime", "process water", "water")
                                else "materials"
                            ),
                            boundary=str(spec_ext["boundary"]),
                            gas_basis="co2" if is_co2_only else "co2e",
                            gwp_set=None if is_co2_only else CHARACTERISATION_LABEL,
                            est_method=str(spec_ext["locator"]),
                            verification="verified",
                            origin=(
                                "india"
                                if str(spec_ext["geography"]).startswith("IN")
                                else "foreign_or_generic"
                            ),
                            estimation_basis=(
                                "estimated"
                                if str(spec_ext["classification"])
                                != "VERIFIED_COMPATIBLE"
                                else "measured"
                            ),
                        )
                        _insert_exchange(
                            db,
                            dst_label=dst_label,
                            key_suffix=f"ext:{pcode}:ref",
                            process_id=p_ext,
                            direction="output",
                            flow_code=pcode,
                            is_reference=True,
                            is_elementary=False,
                            amount=1.0,
                            unit_id=u_prov,
                            source_id=primary_sid,
                            locator=str(spec_ext["locator"]),
                        )
                        _insert_exchange(
                            db,
                            dst_label=dst_label,
                            key_suffix=f"ext:{pcode}:ef",
                            process_id=p_ext,
                            direction="output",
                            flow_code=ef_flow,
                            is_reference=False,
                            is_elementary=True,
                            amount=float(spec_ext["ef_kg_co2e_per_unit"]),  # type: ignore[arg-type]
                            unit_id=u_kg,
                            source_id=primary_sid,
                            locator=str(spec_ext["locator"]),
                            reported_value=float(spec_ext["ef_kg_co2e_per_unit"]),  # type: ignore[arg-type]
                            reported_unit=f"kg/{unit_sym}",
                        )
                        created_ext_procs[pcode] = (p_ext, primary_sid)
                    p_ext_id, p_ext_sid = created_ext_procs[pcode]
                    if flow_name in ("nitrogen", "lime", "process water", "water"):
                        ext_eol_map[flow_name] = (pcode, p_ext_id, p_ext_sid)
                    else:
                        mfg_provider_map[flow_name] = (
                            pcode,
                            p_ext_id,
                            str(spec_ext["boundary"]),
                            1.0,
                            u_prov,
                            p_ext_sid,
                        )
            for item in LFP_MANUFACTURING_TABLE3_PER_KWH:
                target_p = mfg_proc_map[item.stage]
                spec = mfg_provider_map.get(item.flow)
                if spec is None:
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=item.code,
                        process_id=target_p,
                        direction="input",
                        flow_code=item.code,
                        is_reference=False,
                        is_elementary=False,
                        amount=float(item.amount_per_kwh),
                        unit_id=u_kg,
                        is_cutoff=True,
                        cutoff_reason=(
                            f"Missing open verified DB provider for LFP {item.flow}; explicitly "
                            f"retained as cutoff (Verma et al. 2026 Table 3)."
                        ),
                        source_id=verma_sid,
                        locator=f"Verma et al. (2026) {item.locator}: {item.flow}",
                    )
                else:
                    flow_c, prov_id, req_tag, mult, unit_id, prov_sid = spec
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=item.code,
                        process_id=target_p,
                        direction="input",
                        flow_code=flow_c,
                        is_reference=False,
                        is_elementary=False,
                        amount=float(item.amount_per_kwh) * mult,
                        unit_id=unit_id,
                        provider_id=prov_id,
                        required_boundary_tag=req_tag,
                        source_id=verma_sid,
                        locator=f"Verma et al. (2026) {item.locator} ({item.flow} -> {flow_c})",
                    )
                    _ = prov_sid

            # 2) Recycling chain: pretreatment -> black mass -> hydro -> recovered & residues
            p_eol_elec = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-eol-electricity-cea-v22-2026",
                name="Indian grid electricity for LFP EOL treatment (CEA v22 FY26)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2",
                gwp_set=None,
                est_method="CEA v22 FY25-26 incl. imports = 0.675 kg CO2/kWh at EOL boundary",
                estimation_basis="measured",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-elec:ref",
                process_id=p_eol_elec,
                direction="output",
                flow_code="lfp-eol-electricity-cea-v22-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                source_id=cea_sid,
                locator="CEA CO2 Baseline v22 FY2025-26",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-elec:co2",
                process_id=p_eol_elec,
                direction="output",
                flow_code="co2_fossil_air",
                is_reference=False,
                is_elementary=True,
                amount=0.675,
                unit_id=u_kg,
                source_id=cea_sid,
                locator="CEA v22 FY2025-26 incl. imports (0.675 kg CO2/kWh)",
            )

            p_eol_diesel = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-eol-diesel-combustion-2026",
                name="Industrial diesel combustion for LFP EOL (IPCC 2006 0.0741 kg CO2/MJ)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2",
                gwp_set=None,
                est_method=(
                    "IPCC 2006 Vol.2 Ch.1 Table 1.4 diesel CO2 combustion = 74,100 kg CO2/TJ"
                ),
                estimation_basis="measured",
                origin="foreign_or_generic",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-diesel:ref",
                process_id=p_eol_diesel,
                direction="output",
                flow_code="lfp-eol-diesel-combustion-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_tj,
                source_id=ipcc_sid,
                locator="IPCC 2006 V2 Ch.1 Table 1.4 Gas/Diesel Oil",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-diesel:co2",
                process_id=p_eol_diesel,
                direction="output",
                flow_code="co2_fossil_air",
                is_reference=False,
                is_elementary=True,
                amount=74100.0,
                unit_id=u_kg,
                source_id=ipcc_sid,
                locator="IPCC 2006 V2 Ch.1 Table 1.4: 74,100 kg CO2/TJ",
            )

            p_eol_ng = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-eol-natural-gas-heat-2026",
                name="Natural gas thermal energy for LFP EOL (GHGPI 2016 56,100 kg CO2/TJ)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2",
                gwp_set=None,
                est_method="GHGPI 2016 natural gas/CNG CO2 combustion EF = 56,100 kg CO2/TJ",
                estimation_basis="measured",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-ng:ref",
                process_id=p_eol_ng,
                direction="output",
                flow_code="lfp-eol-natural-gas-heat-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_tj,
                source_id=ghgpi_tr_sid,
                locator="GHGPI 2016 Natural Gas CO2 EF = 56,100 kg CO2/TJ",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-ng:co2",
                process_id=p_eol_ng,
                direction="output",
                flow_code="co2_fossil_air",
                is_reference=False,
                is_elementary=True,
                amount=56100.0,
                unit_id=u_kg,
                source_id=ghgpi_tr_sid,
                locator="GHGPI 2016: 56,100 kg CO2/TJ",
            )

            p_eol_recov = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-eol-recovered-materials-verma-2026",
                name=(
                    "LFP EOL recovered materials tracking (Verma 2026; Al/Cu/steel/Li2CO3/C)"
                ),
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method=(
                    "Tracks recovered outputs (Tables 4-5) with 0 unverified India credit"
                ),
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-recov:ref",
                process_id=p_eol_recov,
                direction="output",
                flow_code="lfp-eol-recovered-materials-verma-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                source_id=verma_sid,
                locator="Verma et al. (2026) Tables 4-5 recovered materials output per 1 kWh pack",
            )
            for item in LFP_RECYCLING_TABLE4_5_PER_KWH:
                if (
                    item.direction == "output"
                    and item.flow in LFP_RECOVERED_PRODUCT_FLOWS
                ):
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=f"recov:{item.code}",
                        process_id=p_eol_recov,
                        direction="input",
                        flow_code=item.code,
                        is_reference=False,
                        is_elementary=False,
                        amount=float(item.amount_per_kwh),
                        unit_id=u_kg,
                        is_cutoff=True,
                        cutoff_reason=(
                            f"Recovered output ({item.flow}: {item.amount_per_kwh} kg/kWh); "
                            "substitution credit withheld pending V17 India quality/market LCI."
                        ),
                        source_id=verma_sid,
                        locator=f"Verma et al. (2026) {item.locator} ({item.flow})",
                    )

            p_eol_res = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-eol-unrecovered-residues-verma-2026",
                name="LFP EOL unrecovered residues & effluent tracking (Verma 2026 Tables 4-5)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method=(
                    "Explicit cutoff tracking for unrecovered solid waste, flue dust & wastewater"
                ),
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="eol-res:ref",
                process_id=p_eol_res,
                direction="output",
                flow_code="lfp-eol-unrecovered-residues-verma-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                source_id=verma_sid,
                locator="Verma et al. (2026) Tables 4-5 unrecovered residues per 1 kWh pack",
            )
            for item in LFP_RECYCLING_TABLE4_5_PER_KWH:
                if (
                    item.direction == "output"
                    and item.flow != "black mass"
                    and item.flow not in LFP_RECOVERED_PRODUCT_FLOWS
                ):
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=f"res:{item.code}",
                        process_id=p_eol_res,
                        direction="input",
                        flow_code=item.code,
                        is_reference=False,
                        is_elementary=False,
                        amount=float(item.amount_per_kwh),
                        unit_id=u_kg,
                        is_cutoff=True,
                        cutoff_reason=(
                            f"Unrecovered {item.flow} residue ({item.amount_per_kwh} kg/kWh); no "
                            "open verified India LFP hazardous waste/effluent treatment LCI in DB."
                        ),
                        source_id=verma_sid,
                        locator=f"Verma et al. (2026) {item.locator} ({item.flow})",
                    )

            p_pretreat = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-eol-pretreatment-verma-2026",
                name="LFP battery pretreatment & black-mass generation (Verma 2026 Table 4)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method="Verma 2026 Table 4 pretreatment producing 3.5129 kg black mass/kWh",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="pretreat:black-mass-ref",
                process_id=p_pretreat,
                direction="output",
                flow_code="lfp-black-mass-verma-2026",
                is_reference=True,
                is_elementary=False,
                amount=3.5129,
                unit_id=u_kg,
                source_id=verma_sid,
                locator="Verma et al. (2026) Table 4 black-mass intermediate (3.5129 kg/kWh pack)",
            )

            p_hydro = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="lfp-eol-hydrometallurgy-verma-2026",
                name="LFP hydrometallurgy (Verma 2026 Table 5; black mass + open utilities)",
                stage="end_of_life",
                boundary="end_of_life",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method=(
                    "Verma 2026 Table 5 per kWh pack linked to black mass + CEA/diesel/CNG/soda-ash"
                ),
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="hydro:ref",
                process_id=p_hydro,
                direction="output",
                flow_code="lfp-eol-hydrometallurgy-verma-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                source_id=verma_sid,
                locator="Verma et al. (2026) Table 5 per 1 kWh LFP pack",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="hydro:black-mass-in",
                process_id=p_hydro,
                direction="input",
                flow_code="lfp-black-mass-verma-2026",
                is_reference=False,
                is_elementary=False,
                amount=3.5129,
                unit_id=u_kg,
                provider_id=p_pretreat,
                required_boundary_tag="end_of_life",
                source_id=verma_sid,
                locator="Coupled intermediate Table 4 -> Table 5 (3.5129 kg black mass/kWh)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="hydro:recov-link",
                process_id=p_hydro,
                direction="input",
                flow_code="lfp-eol-recovered-materials-verma-2026",
                is_reference=False,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                provider_id=p_eol_recov,
                required_boundary_tag="end_of_life",
                source_id=verma_sid,
                locator="Verma et al. (2026) Tables 4-5 recovered materials tracking link",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="hydro:res-link",
                process_id=p_hydro,
                direction="input",
                flow_code="lfp-eol-unrecovered-residues-verma-2026",
                is_reference=False,
                is_elementary=False,
                amount=1.0,
                unit_id=u_kwh,
                provider_id=p_eol_res,
                required_boundary_tag="end_of_life",
                source_id=verma_sid,
                locator="Verma et al. (2026) Tables 4-5 unrecovered residues tracking link",
            )

            eol_proc_map = {"pretreatment": p_pretreat, "hydrometallurgy": p_hydro}
            for item in LFP_RECYCLING_TABLE4_5_PER_KWH:
                if item.direction != "input":
                    continue
                tp = eol_proc_map[item.stage]
                amt = float(item.amount_per_kwh)
                if item.flow == "electricity":
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=item.code,
                        process_id=tp,
                        direction="input",
                        flow_code="lfp-eol-electricity-cea-v22-2026",
                        is_reference=False,
                        is_elementary=False,
                        amount=amt / 3.6,
                        unit_id=u_kwh,
                        provider_id=p_eol_elec,
                        required_boundary_tag="end_of_life",
                        source_id=cea_sid,
                        locator=(
                            f"Verma {item.locator} ({amt} MJ -> {amt / 3.6:.6f} kWh) via CEA v22"
                        ),
                    )
                elif item.flow == "diesel":
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=f"{item.code}:ttw",
                        process_id=tp,
                        direction="input",
                        flow_code="lfp-eol-diesel-combustion-2026",
                        is_reference=False,
                        is_elementary=False,
                        amount=amt / 1_000_000.0,
                        unit_id=u_tj,
                        provider_id=p_eol_diesel,
                        required_boundary_tag="end_of_life",
                        source_id=ipcc_sid,
                        locator=f"Verma {item.locator} diesel combustion ({amt} MJ)",
                    )
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=f"{item.code}:wtt",
                        process_id=tp,
                        direction="input",
                        flow_code="abdul-manan-india-diesel-wtt",
                        is_reference=False,
                        is_elementary=False,
                        amount=amt / 1_000_000.0,
                        unit_id=u_tj,
                        provider_id=proc_by_code["abdul-manan-india-diesel-wtt"],
                        required_boundary_tag="well_to_tank",
                        source_id=abdul_sid,
                        locator=f"Verma {item.locator} diesel WTT (Abdul-Manan 2022 16.4 g/MJ)",
                    )
                elif item.flow == "natural gas":
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=item.code,
                        process_id=tp,
                        direction="input",
                        flow_code="lfp-eol-natural-gas-heat-2026",
                        is_reference=False,
                        is_elementary=False,
                        amount=amt / 1_000_000.0,
                        unit_id=u_tj,
                        provider_id=p_eol_ng,
                        required_boundary_tag="end_of_life",
                        source_id=ghgpi_tr_sid,
                        locator=f"Verma {item.locator} natural gas heat ({amt} MJ)",
                    )
                elif item.flow == "soda ash":
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=item.code,
                        process_id=tp,
                        direction="input",
                        flow_code="ghgpi-ippu-soda-ash-process-co2",
                        is_reference=False,
                        is_elementary=False,
                        amount=amt * 0.001,
                        unit_id=u_t,
                        provider_id=proc_by_code["ghgpi-ippu-soda-ash-process-co2"],
                        required_boundary_tag="gate_to_gate",
                        source_id=ghgpi_ippu_sid,
                        locator=f"Verma {item.locator} soda ash ({amt} kg) -> GHGPI 138 kg CO2/t",
                    )
                elif item.flow in ext_eol_map:
                    flow_c, prov_id, prov_sid = ext_eol_map[item.flow]
                    u_item = u_l if item.unit == "L" else u_kg
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=item.code,
                        process_id=tp,
                        direction="input",
                        flow_code=flow_c,
                        is_reference=False,
                        is_elementary=False,
                        amount=amt,
                        unit_id=u_item,
                        provider_id=prov_id,
                        required_boundary_tag="cradle_to_gate",
                        source_id=prov_sid,
                        locator=f"Verma {item.locator} ({item.flow}) -> {flow_c}",
                    )
                else:
                    u_item = u_l if item.unit == "L" else u_kg
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=item.code,
                        process_id=tp,
                        direction="input",
                        flow_code=item.code,
                        is_reference=False,
                        is_elementary=False,
                        amount=amt,
                        unit_id=u_item,
                        is_cutoff=True,
                        cutoff_reason=(
                            f"Missing open DB provider for {item.flow} ({item.unit}); kept cutoff "
                            f"(Verma et al. 2026 {item.locator})."
                        ),
                        source_id=verma_sid,
                        locator=f"Verma et al. (2026) {item.locator}: {item.flow}",
                    )

            # 3) Fuel-based road freight replacing SFC India freight on vehicle roots (0.8325 kg/L)
            freight_res = compute_fuel_based_road_freight(
                diesel_density_kg_per_litre=Decimal("0.8325")
            )
            p_freight_comb = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="freight-diesel-combustion-giz-2026",
                name="Indian diesel combustion per litre (GIZ/TERI & FREIGHT-GOV 2.6444 kg CO2/L)",
                stage="distribution",
                boundary="combustion_only",
                gas_basis="co2",
                gwp_set=None,
                est_method="2.6444 kg CO2/L diesel TTW (GHG Programme India / GIZ-TERI 2022)",
                estimation_basis="measured",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="fr-comb:ref",
                process_id=p_freight_comb,
                direction="output",
                flow_code="freight-diesel-combustion-giz-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_l,
                source_id=giz_freight_sid,
                locator="GIZ/TERI 2022 & FREIGHT-GOV Table 3: 2.6444 kg CO2/L diesel",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="fr-comb:co2",
                process_id=p_freight_comb,
                direction="output",
                flow_code="co2_fossil_air",
                is_reference=False,
                is_elementary=True,
                amount=2.6444,
                unit_id=u_kg,
                source_id=giz_freight_sid,
                locator="GIZ/TERI 2022 PDF p.26 Table 3: 2.6444 kg CO2/L",
            )

            p_freight_wtw = _insert_process(
                db,
                dst_vid=dst_vid,
                dst_label=dst_label,
                code="road-freight-diesel-fuel-based-2026",
                name="Indian 12-16t diesel HDV fuel-based WTW freight (GIZ/TERI + Abdul-Manan)",
                stage="distribution",
                boundary="well_to_wheel",
                gas_basis="co2e",
                gwp_set="RESEARCH-SCENARIO-MIXED-GWP100",
                est_method=(
                    "1/(10 t * 5.10 km/L) = 0.019607843 L/t-km * (2.6444 TTW + 0.587079 WTT) "
                    f"= {float(freight_res.wtw_kg_co2e_per_tkm):.6f} kg CO2e/t-km"
                ),
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="fr-wtw:ref",
                process_id=p_freight_wtw,
                direction="output",
                flow_code="road-freight-diesel-fuel-based-2026",
                is_reference=True,
                is_elementary=False,
                amount=1.0,
                unit_id=u_tkm,
                source_id=giz_freight_sid,
                locator="Fuel-based 12-16t diesel HDV (10t payload, 5.10 km/L)",
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="fr-wtw:ttw",
                process_id=p_freight_wtw,
                direction="input",
                flow_code="freight-diesel-combustion-giz-2026",
                is_reference=False,
                is_elementary=False,
                amount=float(freight_res.fuel_l_per_tkm),
                unit_id=u_l,
                provider_id=p_freight_comb,
                required_boundary_tag="combustion_only",
                source_id=giz_freight_sid,
                locator="1 / (10 t * 5.10 km/L) = 0.019607843 L/t-km",
            )
            diesel_wtt_tj = float(
                freight_res.fuel_l_per_tkm
                * Decimal("0.8325")
                * Decimal("43.0")
                / Decimal(1000000)
            )
            _insert_exchange(
                db,
                dst_label=dst_label,
                key_suffix="fr-wtw:wtt",
                process_id=p_freight_wtw,
                direction="input",
                flow_code="abdul-manan-india-diesel-wtt",
                is_reference=False,
                is_elementary=False,
                amount=diesel_wtt_tj,
                unit_id=u_tj,
                provider_id=proc_by_code["abdul-manan-india-diesel-wtt"],
                required_boundary_tag="well_to_tank",
                source_id=abdul_sid,
                locator="0.019607843 L/t-km * 0.8325 kg/L * 43 MJ/kg -> Abdul-Manan diesel WTT",
            )

            desnz_bom_procs: dict[str, tuple[str, UUID, UUID]] = {}
            if use_desnz_bom:
                desnz_sid = ext_sources["desnz-ghg-conversion-factors-2025"]
                for old_code, spec_d in DESNZ_2025_OPEN_MATERIAL_REPLACEMENTS.items():
                    pcode = str(spec_d["provider_code"])
                    u_sym = str(spec_d["unit"])
                    u_prov = u_l if u_sym == "L" else u_kg
                    stage_d = (
                        "maintenance"
                        if old_code == "maintenance-fluids"
                        else "materials"
                    )
                    p_desnz = _insert_process(
                        db,
                        dst_vid=dst_vid,
                        dst_label=dst_label,
                        code=pcode,
                        name=f"Open DESNZ 2025 provider: {old_code} -> {pcode}",
                        stage=stage_d,
                        boundary=str(spec_d["boundary"]),
                        gas_basis="co2e",
                        gwp_set=CHARACTERISATION_LABEL,
                        est_method=str(spec_d["locator"]),
                        verification="verified",
                        origin="foreign_or_generic",
                        estimation_basis="estimated",
                    )
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=f"desnz:{pcode}:ref",
                        process_id=p_desnz,
                        direction="output",
                        flow_code=pcode,
                        is_reference=True,
                        is_elementary=False,
                        amount=1.0,
                        unit_id=u_prov,
                        source_id=desnz_sid,
                        locator=str(spec_d["locator"]),
                    )
                    _insert_exchange(
                        db,
                        dst_label=dst_label,
                        key_suffix=f"desnz:{pcode}:ef",
                        process_id=p_desnz,
                        direction="output",
                        flow_code="ghg_co2e_air",
                        is_reference=False,
                        is_elementary=True,
                        amount=float(spec_d["ef_kg_co2e_per_unit"]),  # type: ignore[arg-type]
                        unit_id=u_kg,
                        source_id=desnz_sid,
                        locator=str(spec_d["locator"]),
                        reported_value=float(spec_d["ef_kg_co2e_per_unit"]),  # type: ignore[arg-type]
                        reported_unit=f"kg/{u_sym}",
                    )
                    desnz_bom_procs[old_code] = (pcode, p_desnz, desnz_sid)

            # Copy & rewire exchanges from v4 (leaving all restricted sources intact EXCEPT
            # genuine physical/reconstructed replacements on BEV pack, LFP EOL, and road freight)
            ex_map: dict[UUID, UUID] = {}
            replaced_exchanges: set[UUID] = set()
            for row in (
                db.execute(
                    text(
                        "SELECT x.id, x.process_id, p.code AS pcode, x.direction, x.flow_code, "
                        "x.is_reference, x.is_elementary, x.amount, x.unit_id, x.provider_id, "
                        "x.is_cutoff, x.cutoff_reason, x.required_boundary_tag, "
                        "x.credit_kind, x.credit_evidence "
                        "FROM mobius.exchange x "
                        "JOIN mobius.process p ON p.id = x.process_id "
                        "WHERE p.dataset_version_id = :d ORDER BY x.id"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                if row["process_id"] not in proc_map:
                    continue
                new_xid = uid(f"exchange:{row['id']}", dst_label)
                ex_map[row["id"]] = new_xid
                x = dict(row)
                new_prov = proc_map.get(x["provider_id"]) if x["provider_id"] else None
                new_flow = x["flow_code"]
                new_amt = float(x["amount"])
                new_uid = unit_map[x["unit_id"]]
                new_cut = bool(x["is_cutoff"])
                new_cut_reason = x["cutoff_reason"]
                new_req_tag = x["required_boundary_tag"]

                # Rewire BEV traction pack mfg -> Verma CC BY LFP pack assembly chain (45 kWh)
                if (
                    x["pcode"] == "nexon-ev-vehicle"
                    and x["flow_code"] == "battery-pack-lfp-hao-china-2017"
                ):
                    new_flow = "lfp-pack-assembly-verma-2026"
                    new_prov = p_pack
                    new_req_tag = "gate_to_gate"
                    replaced_exchanges.add(row["id"])
                # Rewire BEV EOL LFP cutoff -> Verma CC BY pretreatment+hydro chain (45 kWh)
                elif (
                    x["pcode"] == "nexon-ev-eol-treatment"
                    and x["flow_code"] == "lfp-pack-eol-cutoff"
                ):
                    new_flow = "lfp-eol-hydrometallurgy-verma-2026"
                    new_amt = 45.0
                    new_uid = u_kwh
                    new_prov = p_hydro
                    new_cut = False
                    new_cut_reason = None
                    new_req_tag = "end_of_life"
                    replaced_exchanges.add(row["id"])
                # Rewire road freight on EV & ICE roots -> fuel-based GIZ/TERI + Abdul-Manan WTW
                elif (
                    x["pcode"] in ("nexon-ev-vehicle", "nexon-petrol-vehicle")
                    and x["flow_code"] == "logistics-road-freight-factor"
                ):
                    new_flow = "road-freight-diesel-fuel-based-2026"
                    new_prov = p_freight_wtw
                    new_req_tag = "well_to_wheel"
                    replaced_exchanges.add(row["id"])
                elif use_desnz_bom and x["flow_code"] in desnz_bom_procs:
                    new_flow, new_prov, _ = desnz_bom_procs[x["flow_code"]]
                    new_req_tag = "cradle_to_gate"
                    replaced_exchanges.add(row["id"])

                db.execute(
                    text(
                        "INSERT INTO mobius.exchange ("
                        "  id, process_id, direction, flow_code, is_reference, is_elementary, "
                        "  amount, unit_id, provider_id, is_cutoff, cutoff_reason, "
                        "  required_boundary_tag, credit_kind, credit_evidence"
                        ") VALUES ("
                        "  :new_xid, :new_pid, :direction, :flow_code, :is_reference, "
                        "  :is_elementary, :amount, :new_uid, :new_prov, :is_cutoff, "
                        "  :cutoff_reason, :required_boundary_tag, :credit_kind, :credit_evidence"
                        ")"
                    ),
                    {
                        "new_xid": new_xid,
                        "new_pid": proc_map[x["process_id"]],
                        "direction": x["direction"],
                        "flow_code": new_flow,
                        "is_reference": x["is_reference"],
                        "is_elementary": x["is_elementary"],
                        "amount": new_amt,
                        "new_uid": new_uid,
                        "new_prov": new_prov,
                        "is_cutoff": new_cut,
                        "cutoff_reason": new_cut_reason,
                        "required_boundary_tag": new_req_tag,
                        "credit_kind": x["credit_kind"],
                        "credit_evidence": x["credit_evidence"],
                    },
                )

            seen_replaced_es: set[UUID] = set()
            for row in (
                db.execute(
                    text(
                        "SELECT es.exchange_id, p.code AS pcode, x.flow_code, es.source_id, "
                        "es.role, es.attribution_weight, es.locator, es.source_document_id, "
                        "es.reported_value, es.reported_unit, es.rejection_reason "
                        "FROM mobius.exchange_source es "
                        "JOIN mobius.exchange x ON x.id = es.exchange_id "
                        "JOIN mobius.process p ON p.id = x.process_id "
                        "WHERE p.dataset_version_id = :d "
                        "ORDER BY CASE es.role WHEN 'primary' THEN 0 ELSE 1 END, es.source_id"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                if row["exchange_id"] not in ex_map:
                    continue
                es = dict(row)
                if es["exchange_id"] in replaced_exchanges:
                    if es["exchange_id"] in seen_replaced_es:
                        continue
                    seen_replaced_es.add(es["exchange_id"])
                    if es["flow_code"] == "battery-pack-lfp-hao-china-2017":
                        es = apply_exchange_source_replacement(
                            es,
                            new_source_id=verma_sid,
                            new_source_document_id=verma_doc_id,
                            new_locator=(
                                "45 kWh Verma et al. (2026) CC BY 4.0 LFP physical manufacturing "
                                "chain (reconstructed partial open coverage)"
                            ),
                            new_reported_value=None,
                            new_reported_unit=None,
                            expected_document_source_id=verma_sid,
                        )
                    elif es["flow_code"] == "lfp-pack-eol-cutoff":
                        es = apply_exchange_source_replacement(
                            es,
                            new_source_id=verma_sid,
                            new_source_document_id=verma_doc_id,
                            new_locator=(
                                "45 kWh Verma et al. (2026) CC BY 4.0 Tables 4-5 pretreatment + "
                                "black mass + hydrometallurgy EOL chain"
                            ),
                            new_reported_value=None,
                            new_reported_unit=None,
                            expected_document_source_id=verma_sid,
                        )
                    elif es["flow_code"] == "logistics-road-freight-factor":
                        es = apply_exchange_source_replacement(
                            es,
                            new_source_id=giz_freight_sid,
                            new_source_document_id=giz_freight_doc_id,
                            new_locator=(
                                "Fuel-based Indian 12-16 t HDV freight WTW (GIZ/TERI 2022 TTW + "
                                "Abdul-Manan 2022 diesel WTT) replacing restricted SFC factor"
                            ),
                            new_reported_value=None,
                            new_reported_unit=None,
                            expected_document_source_id=giz_freight_sid,
                        )
                    elif use_desnz_bom and es["flow_code"] in desnz_bom_procs:
                        _d_pcode, _d_pid, desnz_sid = desnz_bom_procs[es["flow_code"]]
                        desnz_doc_id = _resolve_primary_doc_id(db, desnz_sid)
                        es = apply_exchange_source_replacement(
                            es,
                            new_source_id=desnz_sid,
                            new_source_document_id=desnz_doc_id,
                            new_locator=str(
                                DESNZ_2025_OPEN_MATERIAL_REPLACEMENTS[es["flow_code"]][
                                    "locator"
                                ]
                            ),
                            new_reported_value=None,
                            new_reported_unit=None,
                            expected_document_source_id=desnz_sid,
                        )
                db.execute(
                    text(
                        "INSERT INTO mobius.exchange_source ("
                        "  exchange_id, source_id, role, attribution_weight, locator, "
                        "  source_document_id, reported_value, reported_unit, rejection_reason"
                        ") VALUES ("
                        "  :new_xid, :source_id, :role, :attribution_weight, :locator, "
                        "  :source_document_id, :reported_value, :reported_unit, :rejection_reason"
                        ")"
                    ),
                    {
                        "new_xid": ex_map[es["exchange_id"]],
                        "source_id": es["source_id"],
                        "role": es["role"],
                        "attribution_weight": es["attribution_weight"],
                        "locator": es["locator"],
                        "source_document_id": es["source_document_id"],
                        "reported_value": es["reported_value"],
                        "reported_unit": es["reported_unit"],
                        "rejection_reason": es["rejection_reason"],
                    },
                )

            # Parameters: replace ONLY road freight value cleanly if replaced, preserve all others
            for row in (
                db.execute(
                    text(
                        "SELECT code, description, unit_symbol, base_value, low_value, "
                        "high_value, distribution, source_id, locator, assumption_note, "
                        "publication_status, reference_period, verification, curated_by, "
                        "reviewed_by, reviewed_at, source_type, origin, transformation, "
                        "estimation_basis FROM mobius.parameter WHERE dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                pa = dict(row)
                if pa["code"] == "logistics-road-freight-factor":
                    pa["base_value"] = float(freight_res.wtw_kg_co2e_per_tkm)
                    pa["low_value"] = float(freight_res.ttw_kg_co2_per_tkm)
                    pa["high_value"] = 0.0902
                    pa["source_id"] = giz_freight_sid
                    pa["source_type"] = "government"
                    pa["origin"] = "india"
                    pa["transformation"] = "derived"
                    pa["estimation_basis"] = "estimated"
                    pa["locator"] = (
                        "GIZ/TERI 2022 / FREIGHT-GOV p.26 Table 4 (10t payload, 5.10 km/L diesel "
                        "TTW) + Abdul-Manan 2022 Nature CC BY 4.0 India diesel WTT (16.4 g/MJ)"
                    )
                    pa["assumption_note"] = (
                        "Reconstructed fuel-based road freight WTW CO2e/t-km replacing "
                        "non-redistributable SFC India factor."
                    )
                if pa["code"] == "logistics-rail-freight-factor" and use_extended:
                    rail_res = compute_open_rail_freight_replacement()
                    desnz_sid = ext_sources["desnz-ghg-conversion-factors-2025"]
                    pa = apply_parameter_replacement(
                        pa,
                        base_value=float(rail_res.wtw_kg_co2e_per_tkm),
                        low_value=float(rail_res.ttw_kg_co2e_per_tkm),
                        high_value=float(rail_res.wtw_kg_co2e_per_tkm),
                        source_id=desnz_sid,
                        source_type="government",
                        origin="foreign_or_generic",
                        transformation="adapted",
                        estimation_basis="estimated",
                        locator=(
                            "UK DESNZ 2025 OGL v3.0 ID 27_315_3151_14_1 + 28_911_3151_14_1 "
                            "(0.02779 TTW + 0.00691 WTT kg CO2e/t-km)"
                        ),
                        assumption_note=rail_res.limitation,
                    )
                db.execute(
                    text(
                        "INSERT INTO mobius.parameter ("
                        "  id, dataset_version_id, code, description, unit_symbol, base_value, "
                        "  low_value, high_value, distribution, source_id, locator, "
                        "  assumption_note, publication_status, reference_period, verification, "
                        "  curated_by, reviewed_by, reviewed_at, source_type, origin, "
                        "  transformation, estimation_basis"
                        ") VALUES ("
                        "  :id, :d, :code, :description, :unit_symbol, :base_value, "
                        "  :low_value, :high_value, :distribution, :source_id, :locator, "
                        "  :assumption_note, :publication_status, :reference_period, "
                        "  :verification, :curated_by, :reviewed_by, :reviewed_at, "
                        "  :source_type, :origin, :transformation, :estimation_basis"
                        ")"
                    ),
                    {
                        **pa,
                        "id": uid(f"parameter:{pa['code']}", dst_label),
                        "d": dst_vid,
                    },
                )

            var_map: dict[UUID, UUID] = {}
            var_pt: dict[UUID, str] = {}
            for row in (
                db.execute(
                    text(
                        "SELECT id, subcategory_code, powertrain_code, sub_type, model, variant, "
                        "model_year, kerb_weight_kg, use_profile, make, source_id, "
                        "source_locator, draft_data_status "
                        "FROM mobius.vehicle_variant WHERE dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                vkey = (
                    f"variant:{row['powertrain_code']}:{row['model']}:{row['variant']}"
                )
                new_vid = uid(vkey, dst_label)
                var_map[row["id"]] = new_vid
                var_pt[new_vid] = row["powertrain_code"]
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_variant ("
                        "  id, dataset_version_id, subcategory_code, powertrain_code, sub_type, "
                        "  model, variant, model_year, kerb_weight_kg, use_profile, make, "
                        "  source_id, source_locator, draft_data_status"
                        ") VALUES ("
                        "  :new_vid, :dst_vid, :subcategory_code, :powertrain_code, :sub_type, "
                        "  :model, :variant, :model_year, :kerb_weight_kg, :use_profile, :make, "
                        "  :source_id, :source_locator, :draft_data_status"
                        ")"
                    ),
                    {**dict(row), "new_vid": new_vid, "dst_vid": dst_vid},
                )

            # Preserve v4 specification rows and their original source attribution.
            for row in (
                db.execute(
                    text(
                        "SELECT s.variant_id, s.code, s.value, s.unit_symbol, s.source_id, "
                        "s.locator, s.assumption_note, s.quality, s.evidence_class, "
                        "s.source_observation_status, s.derivation_status, s.evidence_grade, "
                        "s.legacy_classification_exempt "
                        "FROM mobius.vehicle_specification s "
                        "JOIN mobius.vehicle_variant v ON v.id = s.variant_id "
                        "WHERE v.dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                new_vid = var_map[row["variant_id"]]
                sp = dict(row)
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_specification ("
                        "  id, variant_id, code, value, unit_symbol, source_id, locator, "
                        "  assumption_note, quality, evidence_class, source_observation_status, "
                        "  derivation_status, evidence_grade, legacy_classification_exempt"
                        ") VALUES ("
                        "  :id, :new_vid, :code, :value, :unit_symbol, :source_id, :locator, "
                        "  :assumption_note, CAST(:qjson AS jsonb), :evidence_class, "
                        "  :source_observation_status, :derivation_status, :evidence_grade, "
                        "  :legacy_classification_exempt"
                        ")"
                    ),
                    {
                        **sp,
                        "id": uid(f"spec:{var_pt[new_vid]}:{sp['code']}", dst_label),
                        "new_vid": new_vid,
                        "qjson": json.dumps(sp["quality"]),
                    },
                )

            # Copy composition verbatim from v4, rewiring plastic/rubber/fluids
            # material_process_id in open-v4.
            desnz_comp_map = {
                "average_plastic": "gncap-2025-plastic-screening",
                "rubber": "gncap-2025-rubber-screening",
                "unresolved_initial_fluids": "research-initial-fluids-proxy",
            }
            for row in (
                db.execute(
                    text(
                        "SELECT c.variant_id, c.material_process_id, c.component, c.mass_kg, "
                        "c.mass_low_kg, c.mass_high_kg, c.basis, c.origin, c.method_note, "
                        "c.source_id, c.locator "
                        "FROM mobius.vehicle_composition c "
                        "JOIN mobius.vehicle_variant v ON v.id = c.variant_id "
                        "WHERE v.dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                new_vid = var_map[row["variant_id"]]
                cp = dict(row)
                mpid = (
                    desnz_bom_procs[desnz_comp_map[cp["component"]]][1]
                    if (use_desnz_bom and cp["component"] in desnz_comp_map)
                    else proc_map[cp["material_process_id"]]
                )
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_composition ("
                        "  id, variant_id, material_process_id, component, mass_kg, "
                        "  mass_low_kg, mass_high_kg, basis, origin, method_note, "
                        "  source_id, locator"
                        ") VALUES ("
                        "  :id, :new_vid, :mpid, :component, :mass_kg, :mass_low_kg, "
                        "  :mass_high_kg, :basis, :origin, :method_note, :source_id, :locator"
                        ")"
                    ),
                    {
                        **cp,
                        "id": uid(
                            f"comp:{var_pt[new_vid]}:{cp['component']}", dst_label
                        ),
                        "new_vid": new_vid,
                        "mpid": mpid,
                    },
                )

            vid_by_pt = {pt: vid for vid, pt in var_pt.items()}
            hashes: dict[str, str] = {}
            for root_code, pt in [
                ("nexon-petrol-vehicle", "ICE_PETROL"),
                ("nexon-ev-vehicle", "BEV"),
            ]:
                ps = load_product_system(db, dst_vid, root_code)
                h = model_content_hash(ps)
                hashes[root_code] = h
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_product_system ("
                        "  variant_id, engine, engine_version, model_ref, boundary, "
                        "  characterisation, synthetic, model_content_sha256"
                        ") VALUES ("
                        "  :vid, 'numpy-fallback', :ev, :mref, 'cradle_to_grave', "
                        "  :char, false, :h"
                        ")"
                    ),
                    {
                        "vid": vid_by_pt[pt],
                        "ev": solver_ver,
                        "mref": root_code,
                        "char": CHARACTERISATION_LABEL,
                        "h": h,
                    },
                )

            b_viol = db.execute(
                text("SELECT * FROM mobius.boundary_violations(:d)"), {"d": dst_vid}
            ).all()
            i_block = db.execute(
                text("SELECT * FROM mobius.internal_calculation_blockers(:d)"),
                {"d": dst_vid},
            ).all()
            pub_rows = db.execute(
                text(
                    "SELECT rule, count(*) FROM mobius.publish_blockers(:d) "
                    "GROUP BY rule ORDER BY rule"
                ),
                {"d": dst_vid},
            ).all()
            if b_viol:
                raise RuntimeError(f"Boundary violations in {dst_label}: {b_viol}")
            if i_block:
                raise RuntimeError(
                    f"Internal calculation blockers in {dst_label}: {i_block}"
                )

            if existing_conn is None:
                if apply:
                    db.commit()
                else:
                    db.rollback()

            return {
                "action": "built" if apply else "dry_run",
                "dataset_version": dst_label,
                "version_id": str(dst_vid),
                "hashes": hashes,
                "boundary_violations": len(b_viol),
                "internal_blockers": len(i_block),
                "publish_blockers": {r: c for r, c in pub_rows},
                "replacement_ledger": list(RECORD_REPLACEMENT_LEDGER),
                "applied": apply,
            }
    finally:
        if sa_engine is not None:
            sa_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", "")
    )
    parser.add_argument("--src-label", default=SRC_LABEL)
    parser.add_argument("--dst-label", default=DST_LABEL)
    parser.add_argument("--open-v3", action="store_true")
    parser.add_argument("--open-v4", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-db", action="store_true")
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if args.apply and not args.confirm_db:
        raise SystemExit("Refusing to write without --confirm-db.")
    dst_label = (
        V4_DST_LABEL
        if args.open_v4 and args.dst_label == DST_LABEL
        else (
            V3_DST_LABEL
            if args.open_v3 and args.dst_label == DST_LABEL
            else args.dst_label
        )
    )
    res = build_nexon_open_v5(
        args.database_url,
        apply=args.apply,
        src_label=args.src_label,
        dst_label=dst_label,
        extended_open_providers=True if (args.open_v3 or args.open_v4) else None,
        replace_desnz_bom_and_fluids=True if args.open_v4 else None,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
