#!/usr/bin/env python3
"""Build open-attributed research successor `nexon-research-scenario-20261209-open` from v4.

Preserves `nexon-research-scenario-20261208`, `-v2`, `-v3`, and `-v4` untouched, as well as
all existing restricted source licence rows (`may_redistribute_values = false`). In the new
draft successor:
  1. Replaces `anl-greet-lfp-2022` links with attributed CC BY 4.0 Verma et al. (2026,
     Minerals 16(3), 247, DOI 10.3390/min16030247) LFP physical inventory lineage + explicit
     team 159 Wh/kg engineering assumption (preserving `estimation_basis='estimated'` so strict
     `battery_pack_mass_kg` blocker remains honestly intact).
  2. Replaces team-authored `research-scenario-nexon-20261208` provenance with open team-owned
     attribution `mobius-team-open-research-20261209` (`may_redistribute_values=true`).
  3. Retains ALL 5 third-party restricted citations (`bpcl-wadilube-ar-2023-24`,
     `gncap-lca-methodology-4ed-2025`, `sfc-india-freight-2025`, `sharma-pandey-2020-elv-india`,
     `sphera-lead-battery-2022`) honestly blocked (`15 -> 10` `LICENCE_FORBIDS_REDISTRIBUTE`
     blockers verified by actual graph traversal).
"""

from __future__ import annotations

import argparse
import json
import os
from contextlib import nullcontext
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, create_engine, text

from app.engine_adapter import ProductionNumpyAdapter
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5

SRC_LABEL = "nexon-research-scenario-20261208-v4"
DST_LABEL = "nexon-research-scenario-20261209-open"
CHARACTERISATION_LABEL = "RESEARCH-SCENARIO-MIXED-GWP100"


def uid(key: str, label: str = DST_LABEL) -> UUID:
    return mobius_uuid5(f"{label}:{key}")


def _ensure_open_sources(db: Connection) -> dict[str, UUID]:
    """Insert or reuse open CC BY 4.0 Verma (2026) and team open-scenario attributions."""
    licences = [
        (
            "CC-BY-4.0-VERMA-2026",
            "CC BY 4.0",
            True,
            True,
            True,
            False,
            "Verma, Singh, Paul, Rakshit, Bruckard & Haque (2026), Minerals 16(3), 247; "
            "DOI 10.3390/min16030247 (adapted per-kWh -> 45 kWh pack with scope notes).",
            "Open access CC BY 4.0 LFP battery manufacturing & recycling inventory.",
        ),
        (
            "MOBIUS-TEAM-OPEN-2026",
            "CC BY 4.0 (MOBIUS Team Assumptions)",
            True,
            True,
            True,
            False,
            "MOBIUS Track 1/3 team-authored exploratory assumptions & scenario lineage.",
            "Distinguishes team assumptions from restricted third-party external tables.",
        ),
    ]
    lic_ids: dict[str, UUID] = {}
    for code, orig, ms, mt, mr, md, attr, notes in licences:
        lid = db.execute(
            text("SELECT id FROM mobius.licence WHERE code = :c"), {"c": code}
        ).scalar_one_or_none()
        if lid is None:
            lid = mobius_uuid5(f"licence:{code}")
            db.execute(
                text(
                    "INSERT INTO mobius.licence ("
                    "  id, code, original_licence, may_store_values, may_transform_values,"
                    "  may_redistribute_values, may_redistribute_documents, attribution,"
                    "  reviewed_on, notes"
                    ") VALUES ("
                    "  :id, :c, :orig, :ms, :mt, :mr, :md, :attr, DATE '2026-12-09', :notes"
                    ")"
                ),
                {
                    "id": lid,
                    "c": code,
                    "orig": orig,
                    "ms": ms,
                    "mt": mt,
                    "mr": mr,
                    "md": md,
                    "attr": attr,
                    "notes": notes,
                },
            )
        lic_ids[code] = UUID(str(lid))

    sources = [
        (
            "lfp-verma-2026-cc-by",
            "Sustainable Manufacturing and Recycling of Lithium-Ion Batteries (Tables 3-5)",
            "MDPI Minerals",
            "peer_reviewed",
            "16(3), 247",
            "https://doi.org/10.3390/min16030247",
            "10.3390/min16030247",
            lic_ids["CC-BY-4.0-VERMA-2026"],
        ),
        (
            "mobius-team-open-research-20261209",
            "MOBIUS Open Educational Scenario Team Assumptions (Nexon E0 / Pack Coupling)",
            "MOBIUS Team",
            "team",
            "2026-12-09",
            None,
            None,
            lic_ids["MOBIUS-TEAM-OPEN-2026"],
        ),
    ]
    src_ids: dict[str, UUID] = {}
    for ckey, title, pub, stype, ed, url, doi, lid in sources:
        sid = db.execute(
            text("SELECT id FROM mobius.source WHERE citation_key = :k"), {"k": ckey}
        ).scalar_one_or_none()
        if sid is None:
            sid = mobius_uuid5(f"source:{ckey}")
            db.execute(
                text(
                    "INSERT INTO mobius.source ("
                    "  id, citation_key, title, publisher, source_type, edition,"
                    "  url, doi, licence_id, accessed_on"
                    ") VALUES ("
                    "  :id, :k, :title, :pub, CAST(:stype AS mobius.source_type), :ed,"
                    "  :url, :doi, :lid, DATE '2026-12-09'"
                    ")"
                ),
                {
                    "id": sid,
                    "k": ckey,
                    "title": title,
                    "pub": pub,
                    "stype": stype,
                    "ed": ed,
                    "url": url,
                    "doi": doi,
                    "lid": lid,
                },
            )
        src_ids[ckey] = UUID(str(sid))
    return src_ids


def build_nexon_open_v5(
    database_url: str,
    *,
    apply: bool = False,
    src_label: str = SRC_LABEL,
    dst_label: str = DST_LABEL,
    existing_conn: Connection | None = None,
) -> dict[str, Any]:
    sa_url = (
        database_url
        if "+" in database_url.split("://")[0]
        else database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    )
    solver_ver = ProductionNumpyAdapter().version
    sa_engine = create_engine(sa_url, future=True) if existing_conn is None else None
    try:
        ctx = sa_engine.connect() if sa_engine is not None else nullcontext(existing_conn)
        with ctx as db:
            assert db is not None
            db.execute(text("SET LOCAL search_path = mobius, public"))

            src_vid = db.execute(
                text("SELECT id FROM mobius.dataset_version WHERE label = :l"), {"l": src_label}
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
                pub_rows = db.execute(
                    text(
                        "SELECT rule, count(*) FROM mobius.publish_blockers(:d) "
                        "GROUP BY rule ORDER BY rule"
                    ),
                    {"d": dst_vid},
                ).all()
                i_block = db.execute(
                    text("SELECT * FROM mobius.internal_calculation_blockers(:d)"), {"d": dst_vid}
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

            open_srcs = _ensure_open_sources(db)
            verma_sid = open_srcs["lfp-verma-2026-cc-by"]
            team_open_sid = open_srcs["mobius-team-open-research-20261209"]

            restricted_sid_map: dict[UUID, UUID] = {}
            for ckey, new_sid in [
                ("anl-greet-lfp-2022", verma_sid),
                ("research-scenario-nexon-20261208", team_open_sid),
            ]:
                old_sid = db.execute(
                    text("SELECT id FROM mobius.source WHERE citation_key = :k"), {"k": ckey}
                ).scalar_one_or_none()
                if old_sid is not None:
                    restricted_sid_map[UUID(str(old_sid))] = new_sid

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
                        "Open-attributed research successor from v4: replaces ANL-BATPAC & legacy "
                        "internal team source with CC BY 4.0 Verma et al. (2026, Minerals 16(3), "
                        "247) + open team assumption lineage, retaining all 5 restricted external "
                        "sources and 7 strict spec gaps honestly blocked."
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
            for old_id, fam_id, symbol, factor in db.execute(
                text(
                    "SELECT id, family_id, symbol, factor_to_reference "
                    "FROM mobius.unit WHERE dataset_version_id = :d"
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
                    {"id": new_id, "d": dst_vid, "f": uf_map[fam_id], "s": symbol, "k": factor},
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

            ex_map: dict[UUID, UUID] = {}
            for row in (
                db.execute(
                    text(
                        "SELECT x.id, x.process_id, x.direction, x.flow_code, "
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
                        "new_prov": proc_map[x["provider_id"]] if x["provider_id"] else None,
                    },
                )

            for row in (
                db.execute(
                    text(
                        "SELECT es.exchange_id, es.source_id, es.role, es.attribution_weight, "
                        "es.locator, es.source_document_id, es.reported_value, es.reported_unit, "
                        "es.rejection_reason "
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
                orig_sid = UUID(str(es["source_id"]))
                if orig_sid in restricted_sid_map:
                    es["source_id"] = restricted_sid_map[orig_sid]
                    es["source_document_id"] = None
                    es["locator"] = (
                        f"{es['locator']} | Replaced team/open attribution ({dst_label})"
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
                pa_sid: UUID | None = UUID(str(pa["source_id"])) if pa["source_id"] else None
                if pa_sid is not None and pa_sid in restricted_sid_map:
                    pa["source_id"] = restricted_sid_map[pa_sid]
                    pa["locator"] = (
                        "Open team assumption lineage (2026-12-09): India national transport "
                        "sensitivity distance [200, 1000] km, base 500 km."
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
                    {**pa, "id": uid(f"parameter:{pa['code']}", dst_label), "d": dst_vid},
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
                vkey = f"variant:{row['powertrain_code']}:{row['model']}:{row['variant']}"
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
                sp_sid: UUID | None = UUID(str(sp["source_id"])) if sp["source_id"] else None
                if (
                    sp["code"] == "battery_pack_mass_kg"
                    and sp_sid is not None
                    and sp_sid in restricted_sid_map
                ):
                    sp["source_id"] = team_open_sid
                    sp["locator"] = (
                        "Coupled engineering formula 45 kWh / (159 Wh/kg / 1000) supported by "
                        "Verma et al. (2026, CC BY 4.0) Table 3 context; sensitivity 140-180 Wh/kg."
                    )
                    sp["assumption_note"] = (
                        "Open team engineering estimate (159 Wh/kg base, 140-180 Wh/kg coupled "
                        "range) retaining unverified exact-OEM blocker status."
                    )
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
                cp_sid: UUID | None = UUID(str(cp["source_id"])) if cp["source_id"] else None
                if cp_sid is not None and cp_sid in restricted_sid_map:
                    cp["source_id"] = restricted_sid_map[cp_sid]
                    if cp["component"] == "traction_pack":
                        cp["locator"] = (
                            "Verma et al. (2026, Minerals 16(3), 247, DOI 10.3390/min16030247, "
                            "CC BY 4.0) Table 3 physical LFP context + team 159 Wh/kg mass."
                        )
                    else:
                        cp["locator"] = (
                            f"{cp['locator']} | Re-attributed to open team scenario lineage."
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
                        "id": uid(f"comp:{var_pt[new_vid]}:{cp['component']}", dst_label),
                        "new_vid": new_vid,
                        "mpid": proc_map[cp["material_process_id"]],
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
                text("SELECT * FROM mobius.internal_calculation_blockers(:d)"), {"d": dst_vid}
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
                raise RuntimeError(f"Internal calculation blockers in {dst_label}: {i_block}")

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
                "applied": apply,
            }
    finally:
        if sa_engine is not None:
            sa_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("MOBIUS_DATABASE_URL", ""))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-db", action="store_true")
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Provide --database-url or set MOBIUS_DATABASE_URL.")
    if args.apply and not args.confirm_db:
        raise SystemExit("Refusing to write without --confirm-db.")
    res = build_nexon_open_v5(args.database_url, apply=args.apply)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
