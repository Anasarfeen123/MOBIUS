#!/usr/bin/env python3
"""Build immutable successor draft `nexon-research-scenario-20261208-v4` from v3.

Never modifies `nexon-research-scenario-20261208`, `-v2`, or `-v3`, nor any historical
calculation snapshots. Clones v3 into v4 (`status='draft'`) inside a single atomic
transaction with:
  1. Explicit `estimation_basis='declared'` on the 53 verified Tata OEM declarations
     (preserving the 4 model-family range specs and 3 mandatory non-exact gaps).
  2. KPMG-assured TMPVL BRSR FY26 assembly energy intensity (1.76 GJ/vehicle produced
     split 547,202 GJ electricity / 304,855 GJ fuel = 313.970709 kWh + 629.705947 MJ),
     labeled explicitly as company-wide proxy rather than Nexon-plant metered.
  3. Avoided-primary substitution credits from the private audited EOL inputs.
     Secondary cast aluminium is excluded from the credit.
  4. Verified `IPCC-AR6-GWP100` classification on SFC India freight factors per primary
     `sfc-india-may2025.pdf` pp. 2-6 (retaining non-redistributable licence flags).
"""

from __future__ import annotations

import argparse
import json
import math
import os
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from uuid import UUID

from app.engine_adapter import ProductionNumpyAdapter
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5
from sqlalchemy import Connection, create_engine, text

SRC_LABEL = "nexon-research-scenario-20261208-v3"
DST_LABEL = "nexon-research-scenario-20261208-v4"
CHARACTERISATION_LABEL = "RESEARCH-SCENARIO-MIXED-GWP100"

# TMPVL 81st Integrated Annual Report FY 2025-26 BRSR Principle 6 (pp. 231-232 PDF):
# Electricity = 454,760 GJ (RE) + 92,442 GJ (Non-RE) = 547,202 GJ; fuel = 304,855 GJ;
# total energy = 852,057 GJ; KPMG-assured intensity = 1.76 GJ / vehicle produced.
BRSR_ELEC_GJ = 547202.0
BRSR_FUEL_GJ = 304855.0
BRSR_TOTAL_GJ = 852057.0
BRSR_INTENSITY_GJ_PER_VEH = 1.76
BRSR_ELEC_KWH_PER_VEH = (
    BRSR_INTENSITY_GJ_PER_VEH * (BRSR_ELEC_GJ / BRSR_TOTAL_GJ)
) / 0.0036
BRSR_THERMAL_MJ_PER_VEH = (
    BRSR_INTENSITY_GJ_PER_VEH * (BRSR_FUEL_GJ / BRSR_TOTAL_GJ) * 1000.0
)
BRSR_THERMAL_TJ_PER_VEH = BRSR_THERMAL_MJ_PER_VEH / 1_000_000.0

EOL_CREDIT_PROCESSES = (
    "nexon-ev-eol-recycling-credit",
    "nexon-petrol-eol-recycling-credit",
)


def load_eol_credits(path: Path) -> dict[str, tuple[float, str]]:
    """Read approved primary-only credit magnitudes and their private audit evidence."""
    data = json.loads(path.read_text(encoding="utf-8"))
    credits = {}
    for process in EOL_CREDIT_PROCESSES:
        entry = data[process]
        amount = float(entry["avoided_primary_kg_co2e"])
        evidence = entry["evidence"].strip()
        if not math.isfinite(amount) or amount < 0 or not evidence:
            raise ValueError("Invalid private Nexon end-of-life credit")
        credits[process] = (-amount, evidence)
    return credits


def uid(key: str, label: str = DST_LABEL) -> UUID:
    return mobius_uuid5(f"{label}:{key}")


def build_nexon_v4(
    database_url: str,
    *,
    apply: bool = False,
    eol_credit_path: Path | None = None,
    src_label: str = SRC_LABEL,
    dst_label: str = DST_LABEL,
    existing_conn: Connection | None = None,
) -> dict[str, Any]:
    sa_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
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
                if len(ps_rows) != 2:
                    raise RuntimeError(
                        f"Partial target dataset {dst_label} has {len(ps_rows)} product systems"
                    )
                b_viol = db.execute(
                    text("SELECT * FROM mobius.boundary_violations(:d)"),
                    {"d": dst_vid},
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
                if existing_conn is None:
                    db.rollback()
                return {
                    "action": "already_exists_idempotent",
                    "dataset_version": dst_label,
                    "version_id": str(dst_vid),
                    "hashes": {r: h for r, h in ps_rows},
                    "boundary_violations": len(b_viol),
                    "internal_blockers": len(i_block),
                    "publish_blockers": {r: c for r, c in pub_rows},
                    "applied": False,
                }

            if eol_credit_path is None:
                raise ValueError(
                    "Provide the private audited Nexon end-of-life credits"
                )
            eol_credits = load_eol_credits(eol_credit_path)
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
                    "pid": src_vid,
                    "log": (
                        "Track 3 successor v4: explicit estimation_basis='declared' on 53 audited "
                        "OEM specs (0022), KPMG-assured TMPVL BRSR FY26 assembly energy proxy "
                        "(1.76 GJ/veh), EOL avoided-primary credit restricted to primary Al only "
                        "(no double-credit on secondary cast Al), and verified SFC AR6 GWP100 tag."
                    ),
                },
            )

            uf_map: dict[UUID, UUID] = {}
            for old_id, code, ref_unit in db.execute(
                text(
                    "SELECT id, code, reference_unit FROM mobius.unit_family "
                    "WHERE dataset_version_id = :d"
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
            for old_id, fam_id, symbol, factor in db.execute(
                text(
                    "SELECT id, family_id, symbol, factor_to_reference FROM mobius.unit "
                    "WHERE dataset_version_id = :d"
                ),
                {"d": src_vid},
            ).all():
                new_id = uid(f"unit:{symbol}", dst_label)
                unit_map[old_id] = new_id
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
                new_pid = uid(f"process:{row['code']}", dst_label)
                proc_map[row["id"]] = new_pid
                p = dict(row)
                if p["code"] in (
                    "logistics-road-freight-factor",
                    "logistics-rail-freight-factor",
                ):
                    p["gwp_set"] = "IPCC-AR6-GWP100"
                    prev = p["estimation_method"] or ""
                    p["estimation_method"] = (
                        f"{prev}; Primary SFC India May 2025 PDF pp.2-3 confirms IPCC AR6 GWP100 "
                        "(CO2+27.9*CH4+273*N2O) with European GLEC v3.1 WTT uplift ratios."
                    ).strip("; ")
                elif p["code"] == "nexon-assembly-tata-pv-fy26":
                    p["name"] = (
                        "Vehicle assembly plant energy (TMPVL BRSR FY26 KPMG-assured avg "
                        f"{BRSR_ELEC_KWH_PER_VEH:.3f} kWh + "
                        f"{BRSR_THERMAL_MJ_PER_VEH:.3f} MJ = 1.76 GJ/veh)"
                    )
                    p["transformation"] = "derived"
                    p["transformation_note"] = (
                        "Derived from TMPVL FY26 BRSR company-wide total intensity (1.76 GJ/veh) "
                        "split by company electricity (547,202 GJ) and fuel (304,855 GJ) shares "
                        "over 852,057 GJ total; non-plant-specific."
                    )
                    p["estimation_method"] = (
                        "TMPVL 81st AR FY26 BRSR Principle 6 (pp.226-227 printed / 231-232 PDF): "
                        "1.76 GJ/veh allocated 547,202 GJ electricity / 304,855 GJ fuel = "
                        "852,057 GJ total; company-wide PV proxy (not Nexon-specific)."
                    )
                elif p["code"] in EOL_CREDIT_PROCESSES:
                    p["estimation_method"] = (
                        "Avoided-primary substitution credit applied strictly to primary wrought "
                        "steel/Al/Cu inputs; secondary cast Al excluded to "
                        "prevent recycled-content + EOL double-crediting."
                    )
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
                        "alloc_json": (
                            json.dumps(p["allocation"])
                            if p["allocation"] is not None
                            else None
                        ),
                    },
                )

            ex_map: dict[UUID, UUID] = {}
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
                new_xid = uid(f"exchange:{row['id']}", dst_label)
                ex_map[row["id"]] = new_xid
                x = dict(row)
                if (
                    x["pcode"] == "nexon-assembly-tata-pv-fy26"
                    and x["flow_code"] == "assembly-electricity-nexon-plant"
                ):
                    x["amount"] = BRSR_ELEC_KWH_PER_VEH
                elif (
                    x["pcode"] == "nexon-assembly-tata-pv-fy26"
                    and x["flow_code"] == "assembly-thermal-nexon-plant"
                ):
                    x["amount"] = BRSR_THERMAL_TJ_PER_VEH
                elif x["pcode"] in eol_credits and x["is_elementary"]:
                    x["amount"], x["credit_evidence"] = eol_credits[x["pcode"]]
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
                        **x,
                        "new_xid": new_xid,
                        "new_pid": proc_map[x["process_id"]],
                        "new_uid": unit_map[x["unit_id"]],
                        "new_prov": proc_map[x["provider_id"]]
                        if x["provider_id"]
                        else None,
                    },
                )

            for row in (
                db.execute(
                    text(
                        "SELECT es.exchange_id, p.code AS pcode, x.flow_code, es.source_id, "
                        "es.role, es.attribution_weight, es.locator, es.source_document_id, "
                        "es.reported_value, es.reported_unit, es.rejection_reason "
                        "FROM mobius.exchange_source es "
                        "JOIN mobius.exchange x ON x.id = es.exchange_id "
                        "JOIN mobius.process p ON p.id = x.process_id "
                        "WHERE p.dataset_version_id = :d"
                    ),
                    {"d": src_vid},
                )
                .mappings()
                .all()
            ):
                es = dict(row)
                if (
                    es["pcode"] == "nexon-assembly-tata-pv-fy26"
                    and es["flow_code"] == "assembly-electricity-nexon-plant"
                ):
                    es["locator"] = (
                        "TMPVL AR FY26 BRSR Principle 6 PDF pp.231-232 (printed pp.226-227): "
                        "company-wide 1.76 GJ/veh * 547202/852057 [derived 313.970709 kWh/veh]; "
                        "non-plant-specific"
                    )
                    es["reported_value"] = None
                    es["reported_unit"] = None
                elif (
                    es["pcode"] == "nexon-assembly-tata-pv-fy26"
                    and es["flow_code"] == "assembly-thermal-nexon-plant"
                ):
                    es["locator"] = (
                        "TMPVL AR FY26 BRSR Principle 6 PDF pp.231-232 (printed pp.226-227): "
                        "company-wide 1.76 GJ/veh * 304855/852057 [derived 0.000629706 TJ/veh]; "
                        "non-plant-specific"
                    )
                    es["reported_value"] = None
                    es["reported_unit"] = None
                elif es["pcode"] in (
                    "logistics-road-freight-factor",
                    "logistics-rail-freight-factor",
                ):
                    loc0 = es["locator"] or ""
                    es["locator"] = (
                        f"{loc0} | SFC India May 2025 PDF pp.2-6 IPCC AR6 GWP100"
                    ).strip(" |")

                if es["source_document_id"] is not None:
                    doc_meta = (
                        db.execute(
                            text(
                                "SELECT sd.source_id, sd.sha256, s.citation_key "
                                "FROM mobius.source_document sd "
                                "JOIN mobius.source s ON s.id = sd.source_id "
                                "WHERE sd.id = :d"
                            ),
                            {"d": es["source_document_id"]},
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if (
                        doc_meta is not None
                        and doc_meta["source_id"] != es["source_id"]
                    ):
                        loc_base = es["locator"] or ""
                        es["locator"] = (
                            f"{loc_base} | [archived_doc_sha256={doc_meta['sha256']} "
                            f"owned_by={doc_meta['citation_key']}]"
                        ).strip(" |")
                        es["source_document_id"] = None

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
                    {**es, "new_xid": ex_map[es["exchange_id"]]},
                )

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
                if pa["code"] == "assembly-electricity-nexon-plant":
                    pa["base_value"] = BRSR_ELEC_KWH_PER_VEH
                    pa["locator"] = (
                        "TMPVL AR FY26 BRSR Principle 6 PDF pp.231-232 (printed pp.226-227): "
                        "1.76 GJ/veh * 547202/852057 elec share (KPMG assured)"
                    )
                    pa["assumption_note"] = (
                        "Company-wide TMPVL BRSR FY26 proxy (313.97 kWh/veh); p.77 361.11 kWh "
                        "retained as a sensitivity reference; non-plant-specific."
                    )
                elif pa["code"] == "assembly-thermal-nexon-plant":
                    pa["base_value"] = BRSR_THERMAL_MJ_PER_VEH
                    pa["locator"] = (
                        "TMPVL AR FY26 BRSR Principle 6 PDF pp.231-232 (printed pp.226-227): "
                        "1.76 GJ/veh * 304855/852057 fuel share (KPMG assured)"
                    )
                    pa["assumption_note"] = (
                        "Company-wide TMPVL BRSR FY26 thermal proxy (629.71 MJ/veh); p.77 740 MJ "
                        "retained as a sensitivity reference; non-plant-specific."
                    )
                elif pa["code"] in (
                    "logistics-road-freight-factor",
                    "logistics-rail-freight-factor",
                ):
                    loc0 = pa["locator"] or ""
                    pa["locator"] = (
                        f"{loc0} | SFC India May 2025 PDF pp.2-6 (IPCC AR6 GWP100)"
                    ).strip(" |")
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

            declared_upgraded = 0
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
                qdict = dict(sp["quality"])
                if (
                    sp["evidence_class"] == "manufacturer_declared"
                    and sp["evidence_grade"] == "exact_oem_declared"
                    and sp["source_observation_status"] == "source_observation_verified"
                    and sp["derivation_status"] == "not_derived"
                    and qdict.get("verification") == "verified"
                    and qdict.get("transformation") == "none"
                    and qdict.get("source_type") in ("manufacturer", "government")
                    and qdict.get("is_exact_oem_spec") is True
                ):
                    qdict["estimation_basis"] = "declared"
                    sp["legacy_classification_exempt"] = False
                    declared_upgraded += 1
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
                        "qjson": json.dumps(qdict),
                    },
                )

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
                        **dict(row),
                        "id": uid(
                            f"comp:{var_pt[new_vid]}:{row['component']}", dst_label
                        ),
                        "new_vid": new_vid,
                        "mpid": proc_map[row["material_process_id"]],
                    },
                )

            vid_by_pt = {pt: vid for vid, pt in var_pt.items()}
            hashes: dict[str, str] = {}
            ps_pairs = [
                ("nexon-petrol-vehicle", "ICE_PETROL"),
                ("nexon-ev-vehicle", "BEV"),
            ]
            for root_code, pt in ps_pairs:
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
                text("SELECT * FROM mobius.boundary_violations(:d)"),
                {"d": dst_vid},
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
                "declared_specs_upgraded": declared_upgraded,
                "hashes": hashes,
                "boundary_violations": len(b_viol),
                "internal_blockers": len(i_block),
                "publish_blockers": {r: c for r, c in pub_rows},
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
    parser.add_argument(
        "--eol-credits", type=Path, help="Private audited EOL credit JSON"
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-db", action="store_true")
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if args.apply and not args.confirm_db:
        raise SystemExit("Refusing to write without --confirm-db.")
    res = build_nexon_v4(
        args.database_url, apply=args.apply, eol_credit_path=args.eol_credits
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
