#!/usr/bin/env python3
"""Multi-dataset canonical consolidation and candidate release construction tool.

Defaults to --dry-run (read-only). Discovers or accepts multiple source datasets,
creates a genuinely new candidate dataset_version, reconciles unit families, units,
processes, exchanges, parameters, vehicle variants, specifications, compositions,
and product systems with recomputed content hashes, and registers a candidate
canonical_release across all six vehicle categories without touching historical runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "api"))

from app.canonical_release import CANONICAL_CATEGORIES  # noqa: E402
from app.production_model import load_product_system, model_content_hash  # noqa: E402
from app.validation_modes import SpecificationResolutionService  # noqa: E402

BLOCKED_HOST_SUBSTRINGS = ("supabase.co", "supabase.com", "pooler.supabase.com")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
OPERATIONAL_LOCAL_PORT = 55441


def validate_target_dsn(
    dsn: str,
    *,
    dry_run: bool,
    confirm_disposable_db: bool,
    allow_authorized_target: bool,
) -> str:
    """Fail closed if targeting live Supabase or unconfirmed operational DB."""
    if not dsn or not dsn.strip():
        raise ValueError("Database URL must not be empty.")
    url = make_url(dsn)
    host = (url.host or "").lower()
    if any(b in host for b in BLOCKED_HOST_SUBSTRINGS):
        raise ValueError(
            f"Refusing live Supabase host {url.host!r}; "
            "use the SQL handoff in docs/canonical/SUPABASE_EXECUTION_HANDOFF.md."
        )
    if dry_run:
        return dsn
    if url.port == OPERATIONAL_LOCAL_PORT and not allow_authorized_target:
        raise ValueError(
            f"Refusing operational port {OPERATIONAL_LOCAL_PORT} without explicit authorization."
        )
    if host not in LOOPBACK_HOSTS and not allow_authorized_target:
        raise ValueError(f"Refusing non-loopback host {url.host!r} without explicit authorization.")
    if not confirm_disposable_db and not allow_authorized_target:
        raise ValueError("Writes require --confirm-disposable-db (or --allow-authorized-target).")
    return dsn


@dataclass(frozen=True)
class VehicleIdentityKey:
    """Normalized vehicle identity preventing unsafe model-name-only merges."""

    make: str
    model: str
    model_year: int | None
    variant: str
    powertrain_code: str
    subcategory_code: str
    sub_type: str | None

    @classmethod
    def from_row(cls, row: Any) -> VehicleIdentityKey:
        return cls(
            make=(row["make"] or "").strip().lower(),
            model=(row["model"] or "").strip().lower(),
            model_year=row["model_year"],
            variant=(row["variant"] or "").strip().lower(),
            powertrain_code=(row["powertrain_code"] or "").strip().upper(),
            subcategory_code=(row["subcategory_code"] or "").strip().upper(),
            sub_type=(row["sub_type"] or "").strip().lower() or None,
        )

    def as_str(self) -> str:
        return (
            f"{self.make}|{self.model}|{self.model_year or ''}|"
            f"{self.variant}|{self.powertrain_code}|{self.subcategory_code}|{self.sub_type or ''}"
        )


def remap_spec_quality(
    quality: Any,
    *,
    spec_id_by_code: dict[str, str],
    param_id_map: dict[str, str],
) -> dict[str, Any]:
    """Remap embedded specification/parameter UUIDs to target canonical IDs."""
    if not isinstance(quality, dict):
        return {}
    out = dict(quality)
    if out.get("capacity_spec_id") and "battery_capacity_kwh" in spec_id_by_code:
        out["capacity_spec_id"] = spec_id_by_code["battery_capacity_kwh"]
    old_den = out.get("density_parameter_id")
    if old_den and str(old_den) in param_id_map:
        out["density_parameter_id"] = param_id_map[str(old_den)]
    return out


def _det_uuid(scope: str, kind: str, key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"mobius:canonical:{scope}:{kind}:{key}"))


def discover_eligible_source_datasets(
    db: Connection,
    *,
    exclude_labels: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Discover non-synthetic, non-reference-only datasets ordered deterministically."""
    excl = [str(lbl) for lbl in (exclude_labels or []) if lbl]
    rows = (
        db.execute(
            text("""
                SELECT dv.id, dv.label, dv.status, dv.created_at
                FROM mobius.dataset_version dv
                WHERE NOT dv.is_synthetic
                  AND NOT dv.research_reference_only
                  AND NOT EXISTS (
                      SELECT 1 FROM mobius.canonical_release cr
                      WHERE cr.dataset_version_id = dv.id
                  )
                  AND (:no_excl OR NOT (dv.label = ANY(CAST(:excl AS text[]))))
                  AND EXISTS (
                      SELECT 1 FROM mobius.vehicle_variant v WHERE v.dataset_version_id = dv.id
                  )
                ORDER BY (dv.status = 'published') DESC, dv.created_at DESC, dv.label ASC
            """),
            {"no_excl": len(excl) == 0, "excl": excl},
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


def _process_scientific_fingerprint(
    proc: Mapping[str, Any],
    exchanges: Sequence[Mapping[str, Any]],
    unit_symbols: Mapping[Any, str],
) -> str:
    """Compute a deterministic scientific fingerprint for a process and its exchanges."""
    norm_ex = sorted(
        [
            (
                str(ex["direction"]),
                str(ex["flow_code"]),
                bool(ex["is_reference"]),
                bool(ex["is_elementary"]),
                round(float(ex["amount"]), 12),
                unit_symbols.get(ex["unit_id"], str(ex["unit_id"])),
                str(ex["required_boundary_tag"] or ""),
                str(ex["credit_kind"] or ""),
            )
            for ex in exchanges
        ]
    )
    payload = {
        "stage": proc["stage"],
        "boundary": proc["boundary"],
        "gas_basis": proc["gas_basis"],
        "gwp_set": proc["gwp_set"],
        "embeds_electricity": bool(proc["embeds_electricity"]),
        "geography": proc["geography"],
        "reference_year": proc["reference_year"],
        "reference_period": proc["reference_period"],
        "source_type": proc["source_type"],
        "verification": proc["verification"],
        "origin": proc["origin"],
        "origin_geography": proc["origin_geography"],
        "origin_year": proc["origin_year"],
        "transformation": proc["transformation"],
        "estimation_basis": proc["estimation_basis"],
        "estimation_method": proc["estimation_method"],
        "allocation": proc["allocation"],
        "import_basis": proc["import_basis"],
        "exchanges": norm_ex,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def consolidate_multi_dataset_release(
    db: Connection,
    *,
    source_dataset_labels: list[str] | None,
    target_dataset_label: str,
    release_key: str,
    release_label: str,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Consolidate multiple source datasets into a genuinely new candidate dataset_version."""
    if source_dataset_labels:
        sources: list[dict[str, Any]] = []
        for lbl in source_dataset_labels:
            row = (
                db.execute(
                    text("""
                        SELECT id, label, status, is_synthetic, research_reference_only
                        FROM mobius.dataset_version WHERE label = :lbl
                    """),
                    {"lbl": lbl},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise ValueError(f"Source dataset {lbl!r} not found.")
            if row["is_synthetic"] or row["research_reference_only"]:
                raise ValueError(
                    f"Source dataset {lbl!r} is synthetic or reference-only and cannot be "
                    "consolidated into an operational canonical release."
                )
            sources.append(dict(row))
    else:
        sources = discover_eligible_source_datasets(db, exclude_labels=[target_dataset_label])

    if not sources:
        raise ValueError("No eligible source datasets discovered for consolidation.")
    if any(s["label"] == target_dataset_label for s in sources):
        raise ValueError(
            f"Target dataset {target_dataset_label!r} must be new, not an existing source."
        )

    source_ids = [s["id"] for s in sources]
    source_rank = {str(s["id"]): idx for idx, s in enumerate(sources)}

    raw_variants = (
        db.execute(
            text("""
                SELECT v.id, v.dataset_version_id, dv.label AS dataset_label,
                       v.subcategory_code, sub.segment_code, v.powertrain_code,
                       v.sub_type, v.make, v.model, v.variant, v.model_year,
                       v.kerb_weight_kg, v.use_profile, v.source_id, v.source_locator,
                       v.draft_data_status
                FROM mobius.vehicle_variant v
                JOIN mobius.dataset_version dv ON dv.id = v.dataset_version_id
                JOIN mobius.subcategory sub ON sub.code = v.subcategory_code
                WHERE v.dataset_version_id = ANY(CAST(:src_ids AS uuid[]))
                ORDER BY sub.segment_code, v.make, v.model, v.variant, v.powertrain_code
            """),
            {"src_ids": source_ids},
        )
        .mappings()
        .all()
    )

    variants_by_key: dict[VehicleIdentityKey, list[dict[str, Any]]] = {}
    for rv in raw_variants:
        variants_by_key.setdefault(VehicleIdentityKey.from_row(rv), []).append(dict(rv))

    target_dv_id = _det_uuid(release_key, "dataset_version", target_dataset_label)
    release_id = _det_uuid(release_key, "release", release_key)

    selected_variants: list[dict[str, Any]] = []
    lineage: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {c: 0 for c in CANONICAL_CATEGORIES}

    # Fetch all specifications for candidate source variants once
    all_var_ids = [rv["id"] for rv in raw_variants]
    spec_rows = (
        db.execute(
            text("""
                SELECT vs.*, s.citation_key, l.may_store_values, l.may_transform_values,
                       l.may_redistribute_values,
                       EXISTS (
                           SELECT 1 FROM mobius.source_document sd WHERE sd.source_id = s.id
                       ) AS has_doc
                FROM mobius.vehicle_specification vs
                LEFT JOIN mobius.source s ON s.id = vs.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE vs.variant_id = ANY(CAST(:vids AS uuid[]))
            """),
            {"vids": all_var_ids},
        )
        .mappings()
        .all()
        if all_var_ids
        else []
    )
    specs_by_vid: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for sr in spec_rows:
        d = dict(sr)
        d["source_document_id"] = "registered" if sr["has_doc"] else None
        specs_by_vid.setdefault(sr["variant_id"], []).append(d)

    reconciled_specs_by_ident: dict[str, list[dict[str, Any]]] = {}

    for ident, group in sorted(variants_by_key.items(), key=lambda item: item[0].as_str()):
        # Deterministic winner for base variant row (most recent/highest-priority source)
        ordered_group = sorted(
            group,
            key=lambda r: (source_rank.get(str(r["dataset_version_id"]), 999), str(r["id"])),
        )
        winner = ordered_group[0]
        new_vid = _det_uuid(release_key, "variant", ident.as_str())
        seg = str(winner["segment_code"])
        if seg in category_counts:
            category_counts[seg] += 1

        # Gather all candidate specs across overlapping source variants for this identity
        combined_specs: list[dict[str, Any]] = []
        for g in ordered_group:
            for sp in specs_by_vid.get(g["id"], []):
                sp_copy = dict(sp)
                sp_copy["dataset_version"] = g["dataset_label"]
                combined_specs.append(sp_copy)

        resolved_rows, spec_conflicts = SpecificationResolutionService.resolve_candidates_with_rows(
            combined_specs, mode="HACKATHON"
        )
        for cf in spec_conflicts:
            conflicts.append(
                {
                    "type": cf.rule_code,
                    "entity_type": "specification",
                    "identity": ident.as_str(),
                    "field": cf.field,
                    "message": cf.message,
                    "is_material": False,
                }
            )

        # Preserve the exact winning raw source row for each resolved spec
        chosen_rows: list[dict[str, Any]] = [
            dict(chosen_raw) for _, (chosen_raw, _) in sorted(resolved_rows.items())
        ]
        reconciled_specs_by_ident[ident.as_str()] = chosen_rows

        selected_variants.append({**winner, "new_variant_id": new_vid, "identity": ident.as_str()})
        lineage.append(
            {
                "identity": ident.as_str(),
                "target_variant_id": new_vid,
                "source_variant_ids": [str(g["id"]) for g in ordered_group],
                "source_datasets": [g["dataset_label"] for g in ordered_group],
            }
        )

    # Pre-scan units, parameters, and processes for scientific conflicts (works in dry-run & apply)
    seen_units_meta: dict[str, tuple[str, float, str]] = {}
    seen_params_meta: dict[str, tuple[str, float, float | None, float | None, str]] = {}
    seen_proc_fp: dict[str, tuple[str, str]] = {}
    unit_sym_by_id: dict[Any, str] = {}
    for src in sources:
        for urow in (
            db.execute(
                text("""
                    SELECT u.id, u.symbol, u.factor_to_reference, uf.code AS family_code
                    FROM mobius.unit u
                    JOIN mobius.unit_family uf ON uf.id = u.family_id
                    WHERE u.dataset_version_id = :dv
                """),
                {"dv": src["id"]},
            )
            .mappings()
            .all()
        ):
            unit_sym_by_id[urow["id"]] = str(urow["symbol"])
            prev_u = seen_units_meta.get(urow["symbol"])
            if prev_u is None:
                seen_units_meta[urow["symbol"]] = (
                    str(urow["family_code"]),
                    float(urow["factor_to_reference"]),
                    str(src["label"]),
                )
            elif (
                prev_u[0] != str(urow["family_code"])
                or abs(prev_u[1] - float(urow["factor_to_reference"])) > 1e-12
            ):
                conflicts.append(
                    {
                        "type": "UNIT_CONFLICT",
                        "entity_type": "unit",
                        "identity": str(urow["symbol"]),
                        "field": "factor_to_reference",
                        "message": (
                            f"Unit {urow['symbol']} differs between {prev_u[2]} "
                            f"({prev_u[0]}, {prev_u[1]}) and {src['label']} "
                            f"({urow['family_code']}, {urow['factor_to_reference']})."
                        ),
                        "is_material": True,
                    }
                )
        for prow in (
            db.execute(
                text("SELECT * FROM mobius.parameter WHERE dataset_version_id = :dv"),
                {"dv": src["id"]},
            )
            .mappings()
            .all()
        ):
            prev_p = seen_params_meta.get(prow["code"])
            cur_tup = (
                str(prow["unit_symbol"]),
                float(prow["base_value"]),
                float(prow["low_value"]) if prow["low_value"] is not None else None,
                float(prow["high_value"]) if prow["high_value"] is not None else None,
                str(src["label"]),
            )
            if prev_p is None:
                seen_params_meta[prow["code"]] = cur_tup
            elif prev_p[:4] != cur_tup[:4]:
                conflicts.append(
                    {
                        "type": "PARAMETER_CONFLICT",
                        "entity_type": "parameter",
                        "identity": str(prow["code"]),
                        "field": "base_value",
                        "message": (
                            f"Parameter {prow['code']} differs between {prev_p[4]} "
                            f"({prev_p[1]} {prev_p[0]}) and {src['label']} "
                            f"({cur_tup[1]} {cur_tup[0]})."
                        ),
                        "is_material": True,
                    }
                )
        src_procs = (
            db.execute(
                text("SELECT * FROM mobius.process WHERE dataset_version_id = :dv ORDER BY code"),
                {"dv": src["id"]},
            )
            .mappings()
            .all()
        )
        for p in src_procs:
            exs = (
                db.execute(
                    text("SELECT * FROM mobius.exchange WHERE process_id = :pid ORDER BY id"),
                    {"pid": p["id"]},
                )
                .mappings()
                .all()
            )
            fp = _process_scientific_fingerprint(p, exs, unit_sym_by_id)
            prev_fp = seen_proc_fp.get(p["code"])
            if prev_fp is None:
                seen_proc_fp[p["code"]] = (fp, str(src["label"]))
            elif prev_fp[0] != fp:
                conflicts.append(
                    {
                        "type": "PROCESS_CONFLICT",
                        "entity_type": "process",
                        "identity": f"{p['code']}:{src['label']}",
                        "field": "scientific_fingerprint",
                        "message": (
                            f"Process {p['code']} in {src['label']} differs scientifically from "
                            f"{prev_fp[1]}; preserved under distinct deterministic code."
                        ),
                        "is_material": True,
                    }
                )

    summary: dict[str, Any] = {
        "dry_run": dry_run,
        "release_key": release_key,
        "release_id": release_id,
        "source_datasets": [s["label"] for s in sources],
        "target_dataset": target_dataset_label,
        "target_dataset_id": target_dv_id,
        "unique_vehicles": len(selected_variants),
        "category_counts": category_counts,
        "conflicts": conflicts,
        "lineage": lineage,
        "pinned_hashes": {},
    }

    if dry_run:
        return summary

    # Refuse overwriting an already-active canonical release
    active_check = db.execute(
        text("SELECT is_active FROM mobius.canonical_release WHERE release_key = :rk"),
        {"rk": release_key},
    ).scalar_one_or_none()
    if active_check is True:
        raise ValueError(
            f"Canonical release {release_key!r} is currently active; create a new release_key."
        )

    # 1. Create new candidate dataset_version
    db.execute(
        text("""
            INSERT INTO mobius.dataset_version (
                id, label, status, is_synthetic, research_reference_only, change_log
            ) VALUES (
                CAST(:id AS uuid), :label, 'draft', false, false, CAST(:changelog AS jsonb)
            )
            ON CONFLICT (id) DO NOTHING
        """),
        {
            "id": target_dv_id,
            "label": target_dataset_label,
            "changelog": json.dumps(
                {"consolidated_from": [s["label"] for s in sources], "release_key": release_key}
            ),
        },
    )

    # 2. Copy unit_families & units by code deterministically across sources
    uf_map: dict[uuid.UUID, str] = {}
    unit_map: dict[uuid.UUID, str] = {}
    for src in sources:
        ufs = (
            db.execute(
                text(
                    "SELECT id, code, reference_unit FROM mobius.unit_family "
                    "WHERE dataset_version_id = :dv"
                ),
                {"dv": src["id"]},
            )
            .mappings()
            .all()
        )
        for uf in ufs:
            new_uf = _det_uuid(target_dataset_label, "uf", uf["code"])
            uf_map[uf["id"]] = new_uf
            db.execute(
                text("""
                    INSERT INTO mobius.unit_family(id, dataset_version_id, code, reference_unit)
                    VALUES (CAST(:id AS uuid), CAST(:dv AS uuid), :code, :ref)
                    ON CONFLICT (dataset_version_id, code) DO NOTHING
                """),
                {"id": new_uf, "dv": target_dv_id, "code": uf["code"], "ref": uf["reference_unit"]},
            )
        units = (
            db.execute(
                text(
                    "SELECT id, family_id, symbol, factor_to_reference FROM mobius.unit "
                    "WHERE dataset_version_id = :dv"
                ),
                {"dv": src["id"]},
            )
            .mappings()
            .all()
        )
        for u in units:
            new_u = _det_uuid(target_dataset_label, "unit", u["symbol"])
            unit_map[u["id"]] = new_u
            db.execute(
                text("""
                    INSERT INTO mobius.unit(
                        id, dataset_version_id, family_id, symbol, factor_to_reference
                    ) VALUES (
                        CAST(:id AS uuid), CAST(:dv AS uuid), CAST(:fid AS uuid),
                        :sym, :fac
                    )
                    ON CONFLICT (dataset_version_id, symbol) DO NOTHING
                """),
                {
                    "id": new_u,
                    "dv": target_dv_id,
                    "fid": uf_map[u["family_id"]],
                    "sym": u["symbol"],
                    "fac": u["factor_to_reference"],
                },
            )

    # 3. Copy processes (reconciled by scientific fingerprint; distinct processes preserved)
    proc_map: dict[uuid.UUID, str] = {}
    proc_code_fp_to_id: dict[tuple[str, str], str] = {}
    proc_code_to_id: dict[str, str] = {}
    proc_src_code_to_target: dict[tuple[str, str], str] = {}
    proc_lineage_rows: list[tuple[str, Any, Any, str, str]] = []
    ex_to_copy: list[tuple[dict[str, Any], str]] = []

    for src in sources:
        procs = (
            db.execute(
                text("SELECT * FROM mobius.process WHERE dataset_version_id = :dv ORDER BY code"),
                {"dv": src["id"]},
            )
            .mappings()
            .all()
        )
        for p in procs:
            code = str(p["code"])
            exs = (
                db.execute(
                    text("SELECT * FROM mobius.exchange WHERE process_id = :pid ORDER BY id"),
                    {"pid": p["id"]},
                )
                .mappings()
                .all()
            )
            fp = _process_scientific_fingerprint(p, exs, unit_sym_by_id)
            if (code, fp) in proc_code_fp_to_id:
                existing_pid = proc_code_fp_to_id[(code, fp)]
                proc_map[p["id"]] = existing_pid
                proc_src_code_to_target[(str(src["id"]), code)] = code
                proc_lineage_rows.append(
                    (existing_pid, p["id"], src["id"], code, "REUSED_IDENTICAL_PROCESS")
                )
                continue
            target_code = (
                code
                if code not in proc_code_to_id
                else f"{code}__src_{str(src['id'])[:8]}_{str(p['id'])[:6]}"
            )
            reason = (
                "PRIMARY_PROCESS"
                if target_code == code
                else "PRESERVED_DISTINCT_SCIENTIFIC_PROCESS"
            )
            new_pid = _det_uuid(target_dataset_label, "process", target_code)
            proc_map[p["id"]] = new_pid
            proc_code_fp_to_id[(code, fp)] = new_pid
            proc_code_to_id.setdefault(code, new_pid)
            proc_src_code_to_target[(str(src["id"]), code)] = target_code
            proc_lineage_rows.append((new_pid, p["id"], src["id"], target_code, reason))
            db.execute(
                text("""
                    INSERT INTO mobius.process (
                        id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set,
                        embeds_electricity, geography, reference_year, source_type, verification,
                        origin, origin_geography, origin_year, transformation, transformation_note,
                        estimation_basis, estimation_method, publication_status, allocation,
                        reference_period, import_basis
                    ) VALUES (
                        CAST(:id AS uuid), CAST(:dv AS uuid), :code, :name, :stage, :boundary,
                        :gas_basis, :gwp_set, :embeds_electricity, :geography, :reference_year,
                        :source_type, :verification, :origin, :origin_geography, :origin_year,
                        :transformation, :transformation_note, :estimation_basis,
                        :estimation_method, 'draft', :allocation, :reference_period, :import_basis
                    )
                    ON CONFLICT (dataset_version_id, code) DO NOTHING
                """),
                {
                    "id": new_pid,
                    "dv": target_dv_id,
                    "code": target_code,
                    "name": p["name"],
                    "stage": p["stage"],
                    "boundary": p["boundary"],
                    "gas_basis": p["gas_basis"],
                    "gwp_set": p["gwp_set"],
                    "embeds_electricity": p["embeds_electricity"],
                    "geography": p["geography"],
                    "reference_year": p["reference_year"],
                    "source_type": p["source_type"],
                    "verification": p["verification"],
                    "origin": p["origin"],
                    "origin_geography": p["origin_geography"],
                    "origin_year": p["origin_year"],
                    "transformation": p["transformation"],
                    "transformation_note": p["transformation_note"],
                    "estimation_basis": p["estimation_basis"],
                    "estimation_method": p["estimation_method"],
                    "allocation": p["allocation"],
                    "reference_period": p["reference_period"],
                    "import_basis": p["import_basis"],
                },
            )
            for ex in exs:
                ex_to_copy.append((dict(ex), new_pid))

    # 4. Copy exchanges with remapped provider_id and unit_id
    for ex, new_pid in ex_to_copy:
        new_eid = _det_uuid(target_dataset_label, "exchange", str(ex["id"]))
        new_prov = proc_map.get(ex["provider_id"]) if ex["provider_id"] else None
        db.execute(
            text("""
                INSERT INTO mobius.exchange (
                    id, process_id, direction, flow_code, is_reference, is_elementary,
                    amount, unit_id, provider_id, is_cutoff, cutoff_reason,
                    required_boundary_tag, credit_kind, credit_evidence
                ) VALUES (
                    CAST(:id AS uuid), CAST(:pid AS uuid), :dir, :fc, :is_ref, :is_elem,
                    :amt, CAST(:uid AS uuid), CAST(:prov AS uuid), :is_cut, :cut_reason,
                    :btag, :ckind, :cev
                )
                ON CONFLICT (id) DO NOTHING
            """),
            {
                "id": new_eid,
                "pid": new_pid,
                "dir": ex["direction"],
                "fc": ex["flow_code"],
                "is_ref": ex["is_reference"],
                "is_elem": ex["is_elementary"],
                "amt": ex["amount"],
                "uid": unit_map[ex["unit_id"]],
                "prov": new_prov,
                "is_cut": ex["is_cutoff"],
                "cut_reason": ex["cutoff_reason"],
                "btag": ex["required_boundary_tag"],
                "ckind": ex["credit_kind"],
                "cev": ex["credit_evidence"],
            },
        )
        db.execute(
            text("""
                INSERT INTO mobius.exchange_source (
                    exchange_id, source_id, role, attribution_weight, locator,
                    source_document_id, reported_value, reported_unit, rejection_reason
                )
                SELECT CAST(:new_eid AS uuid), source_id, role, attribution_weight, locator,
                       source_document_id, reported_value, reported_unit, rejection_reason
                FROM mobius.exchange_source WHERE exchange_id = :old_eid
                ON CONFLICT DO NOTHING
            """),
            {"new_eid": new_eid, "old_eid": ex["id"]},
        )

    # 5. Copy parameters
    param_id_map: dict[str, str] = {}
    for src in sources:
        prms = (
            db.execute(
                text("SELECT * FROM mobius.parameter WHERE dataset_version_id = :dv"),
                {"dv": src["id"]},
            )
            .mappings()
            .all()
        )
        for prm in prms:
            new_prm = _det_uuid(target_dataset_label, "param", prm["code"])
            param_id_map[str(prm["id"])] = new_prm
            db.execute(
                text("""
                    INSERT INTO mobius.parameter (
                        id, dataset_version_id, code, description, unit_symbol, base_value,
                        low_value, high_value, distribution, source_id, locator, assumption_note,
                        publication_status, reference_period, verification, source_type, origin,
                        transformation, estimation_basis
                    ) VALUES (
                        CAST(:id AS uuid), CAST(:dv AS uuid), :code, :desc, :usym, :base,
                        :low, :high, :dist, :sid, :loc, :note, 'draft', :refp, :ver,
                        :stype, :orig, :trans, :estb
                    )
                    ON CONFLICT (dataset_version_id, code) DO NOTHING
                """),
                {
                    "id": new_prm,
                    "dv": target_dv_id,
                    "code": prm["code"],
                    "desc": prm["description"],
                    "usym": prm["unit_symbol"],
                    "base": prm["base_value"],
                    "low": prm["low_value"],
                    "high": prm["high_value"],
                    "dist": prm["distribution"],
                    "sid": prm["source_id"],
                    "loc": prm["locator"],
                    "note": prm["assumption_note"],
                    "refp": prm["reference_period"],
                    "ver": prm["verification"],
                    "stype": prm["source_type"],
                    "orig": prm["origin"],
                    "trans": prm["transformation"],
                    "estb": prm["estimation_basis"],
                },
            )

    # 6. Copy reconciled vehicles, specs, compositions, and recomputed product systems
    for sv in selected_variants:
        new_vid = sv["new_variant_id"]
        db.execute(
            text("""
                INSERT INTO mobius.vehicle_variant (
                    id, dataset_version_id, subcategory_code, powertrain_code, sub_type,
                    make, model, variant, model_year, kerb_weight_kg, use_profile,
                    source_id, source_locator, draft_data_status
                ) VALUES (
                    CAST(:id AS uuid), CAST(:dv AS uuid), :sub, :pt, :st, :make, :model,
                    :var, :yr, :kerb, :usep, :sid, :sloc, :dds
                )
                ON CONFLICT (id) DO NOTHING
            """),
            {
                "id": new_vid,
                "dv": target_dv_id,
                "sub": sv["subcategory_code"],
                "pt": sv["powertrain_code"],
                "st": sv["sub_type"],
                "make": sv["make"],
                "model": sv["model"],
                "var": sv["variant"],
                "yr": sv["model_year"],
                "kerb": sv["kerb_weight_kg"],
                "usep": sv["use_profile"],
                "sid": sv["source_id"],
                "sloc": sv["source_locator"],
                "dds": sv["draft_data_status"],
            },
        )
        specs_for_variant = reconciled_specs_by_ident.get(sv["identity"], [])
        spec_id_by_code = {
            sp["code"]: _det_uuid(target_dataset_label, "spec", f"{sv['identity']}:{sp['code']}")
            for sp in specs_for_variant
        }
        for sp in specs_for_variant:
            new_sid = spec_id_by_code[sp["code"]]
            remapped_qual = remap_spec_quality(
                sp["quality"], spec_id_by_code=spec_id_by_code, param_id_map=param_id_map
            )
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_specification (
                        id, variant_id, code, value, unit_symbol, source_id, locator,
                        assumption_note, quality, evidence_class, source_observation_status,
                        derivation_status, evidence_grade, legacy_classification_exempt
                    ) VALUES (
                        CAST(:id AS uuid), CAST(:vid AS uuid), :code, :val, :usym, :sid, :loc,
                        :note, CAST(:qual AS jsonb), :evc, :sos, :ds, :evg, :lce
                    )
                    ON CONFLICT (variant_id, code) DO NOTHING
                """),
                {
                    "id": new_sid,
                    "vid": new_vid,
                    "code": sp["code"],
                    "val": sp["value"],
                    "usym": sp["unit_symbol"],
                    "sid": sp["source_id"],
                    "loc": sp["locator"],
                    "note": sp["assumption_note"],
                    "qual": json.dumps(remapped_qual),
                    "evc": sp["evidence_class"],
                    "sos": sp["source_observation_status"],
                    "ds": sp["derivation_status"],
                    "evg": sp["evidence_grade"],
                    "lce": sp["legacy_classification_exempt"],
                },
            )
        comps = (
            db.execute(
                text("""
                    SELECT vc.*, p.code AS material_code
                    FROM mobius.vehicle_composition vc
                    JOIN mobius.process p ON p.id = vc.material_process_id
                    WHERE vc.variant_id = :old_vid
                """),
                {"old_vid": sv["id"]},
            )
            .mappings()
            .all()
        )
        for cmp_row in comps:
            new_cid = _det_uuid(target_dataset_label, "comp", f"{sv['identity']}:{cmp_row['id']}")
            mapped_mat_id = proc_code_to_id.get(cmp_row["material_code"]) or proc_map.get(
                cmp_row["material_process_id"]
            )
            if mapped_mat_id is None:
                continue
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_composition (
                        id, variant_id, component, material_process_id, mass_kg,
                        mass_low_kg, mass_high_kg, basis, origin, method_note,
                        source_id, locator
                    ) VALUES (
                        CAST(:id AS uuid), CAST(:vid AS uuid), :comp, CAST(:mpid AS uuid),
                        :mass, :mlow, :mhigh, :basis, :origin, :mnote, :sid, :loc
                    )
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": new_cid,
                    "vid": new_vid,
                    "comp": cmp_row["component"],
                    "mpid": mapped_mat_id,
                    "mass": cmp_row["mass_kg"],
                    "mlow": cmp_row["mass_low_kg"],
                    "mhigh": cmp_row["mass_high_kg"],
                    "basis": cmp_row["basis"],
                    "origin": cmp_row["origin"],
                    "mnote": cmp_row["method_note"],
                    "sid": cmp_row["source_id"],
                    "loc": cmp_row["locator"],
                },
            )

        ps = (
            db.execute(
                text("SELECT * FROM mobius.vehicle_product_system WHERE variant_id = :old_vid"),
                {"old_vid": sv["id"]},
            )
            .mappings()
            .first()
        )
        if ps is not None:
            resolved_mref = (
                proc_src_code_to_target.get(
                    (str(sv["dataset_version_id"]), str(ps["model_ref"])), ps["model_ref"]
                )
                if ps["model_ref"]
                else None
            )
            computed_hash = ps["model_content_sha256"]
            if str(ps["engine"]) in {"numpy-fallback", "hybrid"} and resolved_mref:
                ps_obj = load_product_system(db, uuid.UUID(target_dv_id), resolved_mref)
                computed_hash = model_content_hash(ps_obj)
            summary["pinned_hashes"][new_vid] = {
                "model_ref": resolved_mref,
                "computed": computed_hash,
            }
            db.execute(
                text("""
                    INSERT INTO mobius.vehicle_product_system (
                        variant_id, engine, engine_version, model_ref,
                        boundary, characterisation, synthetic, model_content_sha256
                    ) VALUES (
                        CAST(:vid AS uuid), :eng, :engv, :mref, :bnd, :chr, :syn, :mhash
                    )
                    ON CONFLICT (variant_id) DO NOTHING
                """),
                {
                    "vid": new_vid,
                    "eng": ps["engine"],
                    "engv": ps["engine_version"],
                    "mref": resolved_mref,
                    "bnd": ps["boundary"],
                    "chr": ps["characterisation"],
                    "syn": ps["synthetic"],
                    "mhash": computed_hash,
                },
            )

    # 7. Register candidate canonical_release + all 6 category mappings (clearing stale approval)
    db.execute(
        text("""
            INSERT INTO mobius.canonical_release (
                id, release_key, label, release_role, dataset_version_id, is_active, description
            ) VALUES (
                CAST(:id AS uuid), :key, :label, 'candidate', CAST(:dv_id AS uuid), false,
                'Consolidated candidate via scripts/consolidate_canonical_release.py'
            )
            ON CONFLICT (release_key) DO UPDATE
               SET label = EXCLUDED.label,
                   dataset_version_id = EXCLUDED.dataset_version_id,
                   approved_at = NULL,
                   approved_by = NULL,
                   approved_content_sha256 = NULL
        """),
        {"id": release_id, "key": release_key, "label": release_label, "dv_id": target_dv_id},
    )
    for seg in CANONICAL_CATEGORIES:
        db.execute(
            text("""
                INSERT INTO mobius.canonical_release_category (
                    release_id, segment_code, dataset_version_id, notes
                ) VALUES (
                    CAST(:rid AS uuid), :seg, CAST(:dv_id AS uuid), :notes
                )
                ON CONFLICT (release_id, segment_code) DO UPDATE
                   SET dataset_version_id = EXCLUDED.dataset_version_id,
                       notes = EXCLUDED.notes
            """),
            {
                "rid": release_id,
                "seg": seg,
                "dv_id": target_dv_id,
                "notes": f"Category {seg} mapped to consolidated candidate {target_dataset_label}",
            },
        )

    # 8. Persist source-to-target lineage and conflict ledger in the database
    for target_pid, src_pid, src_dv_id, tgt_code, reason in proc_lineage_rows:
        db.execute(
            text("""
                INSERT INTO mobius.canonical_lineage (
                    id, release_id, entity_type, target_id, source_id, source_dataset_id,
                    identity_key, resolution_reason
                ) VALUES (
                    CAST(:id AS uuid), CAST(:rid AS uuid), 'process', CAST(:tid AS uuid),
                    CAST(:sid AS uuid), CAST(:sdv AS uuid), :ikey, :reason
                )
                ON CONFLICT (release_id, entity_type, target_id, source_id) DO NOTHING
            """),
            {
                "id": _det_uuid(release_key, "lin-proc", f"{target_pid}:{src_pid}"),
                "rid": release_id,
                "tid": target_pid,
                "sid": src_pid,
                "sdv": src_dv_id,
                "ikey": tgt_code,
                "reason": reason,
            },
        )

    for ident_key, grp in sorted(variants_by_key.items(), key=lambda item: item[0].as_str()):
        tgt_vid = _det_uuid(release_key, "variant", ident_key.as_str())
        for g in grp:
            db.execute(
                text("""
                    INSERT INTO mobius.canonical_lineage (
                        id, release_id, entity_type, target_id, source_id, source_dataset_id,
                        identity_key, resolution_reason
                    ) VALUES (
                        CAST(:id AS uuid), CAST(:rid AS uuid), 'variant', CAST(:tid AS uuid),
                        CAST(:sid AS uuid), CAST(:sdv AS uuid), :ikey, :reason
                    )
                    ON CONFLICT (release_id, entity_type, target_id, source_id) DO NOTHING
                """),
                {
                    "id": _det_uuid(release_key, "lin-var", f"{tgt_vid}:{g['id']}"),
                    "rid": release_id,
                    "tid": tgt_vid,
                    "sid": g["id"],
                    "sdv": g["dataset_version_id"],
                    "ikey": ident_key.as_str(),
                    "reason": "RECONCILED_VARIANT_IDENTITY",
                },
            )

    for cf in conflicts:
        cf_key = (
            f"{cf.get('type')}:{cf.get('entity_type')}:{cf.get('identity')}:{cf.get('field') or ''}"
        )
        db.execute(
            text("""
                INSERT INTO mobius.canonical_consolidation_conflict (
                    id, release_id, conflict_type, entity_type, identity_key,
                    field_name, message, is_material, is_resolved
                ) VALUES (
                    CAST(:id AS uuid), CAST(:rid AS uuid), :ctype, :etype, :ikey,
                    :fname, :msg, :mat, false
                )
                ON CONFLICT (release_id, conflict_type, entity_type, identity_key, field_name)
                DO UPDATE SET message = EXCLUDED.message, is_material = EXCLUDED.is_material
            """),
            {
                "id": _det_uuid(release_key, "conflict", cf_key),
                "rid": release_id,
                "ctype": str(cf.get("type") or "UNKNOWN"),
                "etype": str(cf.get("entity_type") or "unknown"),
                "ikey": str(cf.get("identity") or ""),
                "fname": str(cf.get("field") or ""),
                "msg": str(cf.get("message") or ""),
                "mat": bool(cf.get("is_material", False)),
            },
        )

    return summary


# Backward-compatible alias for single-source callers
def consolidate_release(
    db: Connection,
    *,
    source_dataset_label: str,
    target_dataset_label: str,
    release_key: str,
    release_label: str,
    dry_run: bool = True,
) -> dict[str, Any]:
    return consolidate_multi_dataset_release(
        db,
        source_dataset_labels=[source_dataset_label],
        target_dataset_label=target_dataset_label,
        release_key=release_key,
        release_label=release_label,
        dry_run=dry_run,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("MOBIUS_TEST_DATABASE_URL", ""))
    parser.add_argument("--source-dataset", action="append", dest="source_datasets")
    parser.add_argument("--target-dataset", required=True)
    parser.add_argument("--release-key", required=True)
    parser.add_argument("--release-label", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-disposable-db", action="store_true")
    parser.add_argument("--allow-authorized-target", action="store_true")
    args = parser.parse_args()

    dry_run = not args.apply
    dsn = validate_target_dsn(
        args.database_url,
        dry_run=dry_run,
        confirm_disposable_db=args.confirm_disposable_db,
        allow_authorized_target=args.allow_authorized_target,
    )
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    try:
        with engine.begin() as conn:
            result = consolidate_multi_dataset_release(
                conn,
                source_dataset_labels=args.source_datasets,
                target_dataset_label=args.target_dataset,
                release_key=args.release_key,
                release_label=args.release_label,
                dry_run=dry_run,
            )
            print(json.dumps(result, indent=2))
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
