"""Load curated YAML records into a draft dataset version (Track 1).

    uv run python -m app.provenance.loader --version seed-v0.1

Reads data/records/licences.yaml, data/records/sources.yaml and every record
file under data/records/<group>/*.yaml, then writes them into one draft
dataset version in a single transaction.

Rules
-----
* Nothing is invented. A record whose ``value`` is null is SKIPPED and listed
  as "waiting for a value"; it is never loaded with a made-up number.
* A licence permission left null in licences.yaml is loaded as false (fail
  closed), so publish_blockers() reports LICENCE_FORBIDS_STORE until the team
  sets it.
* Any broken record (unknown citation key, unknown enum, unit that cannot be
  read, ...) stops the whole load and nothing is written.
* Re-running replaces the draft version's rows. A published version is never
  touched (V5); load into a new label instead.
* At the end the loader prints publish_blockers() and boundary_violations().
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_RECORDS = REPO_ROOT / "data" / "records"
REGISTRY_FILES = {"sources.yaml", "licences.yaml", "_template.yaml"}

ENUMS: dict[str, set[str]] = {
    "source_type": {"government", "peer_reviewed", "industry", "manufacturer", "team"},
    "verification": {"verified", "unverified"},
    "origin": {"india", "foreign_or_generic"},
    "transformation": {"none", "derived", "adapted"},
    "estimation_basis": {"measured", "estimated"},
    "publication_status": {"draft", "reviewed", "published", "placeholder"},
    "boundary": {
        "combustion_only",
        "well_to_tank",
        "well_to_wheel",
        "cradle_to_gate",
        "gate_to_gate",
        "cradle_to_grave",
        "end_of_life",
    },
    "gas_basis": {"co2", "co2e"},
    "stage": {
        "materials",
        "components",
        "assembly",
        "distribution",
        "use",
        "maintenance",
        "end_of_life",
    },
    "import_basis": {"incl_imports", "excl_imports", "not_applicable"},
}

# Unit families: symbol -> (family, reference unit, factor to reference).
UNITS: dict[str, tuple[str, str, float]] = {
    "kg": ("mass", "kg", 1.0),
    "g": ("mass", "kg", 0.001),
    "mg": ("mass", "kg", 0.000001),
    "t": ("mass", "kg", 1000.0),
    "kWh": ("energy", "kWh", 1.0),
    "MWh": ("energy", "kWh", 1000.0),
    "MJ": ("energy", "kWh", 1.0 / 3.6),
    "GJ": ("energy", "kWh", 1000.0 / 3.6),
    "TJ": ("energy", "kWh", 1000000.0 / 3.6),
    "km": ("distance", "km", 1.0),
    "m2": ("area", "m2", 1.0),
    "L": ("volume", "L", 1.0),
    "m3": ("volume", "L", 1000.0),
    "t*km": ("freight", "t*km", 1.0),
    "item": ("items", "item", 1.0),
}
UNIT_ALIASES = {
    "tonne": "t",
    "tonnes": "t",
    "kwh": "kWh",
    "mwh": "MWh",
    "m²": "m2",
    "l": "L",
    "litre": "L",
    "liter": "L",
    "tonne-km": "t*km",
    "t-km": "t*km",
    "tkm": "t*km",
    "vehicle": "item",
    "unit": "item",
}
ELEMENTARY_FLOW = {"co2": "co2_fossil_air", "co2e": "ghg_co2e_air"}


class LoadError(Exception):
    """A record or registry entry that cannot be loaded as written."""


@dataclass
class Report:
    loaded_processes: list[str] = field(default_factory=list)
    loaded_parameters: list[str] = field(default_factory=list)
    waiting_for_value: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- reading
def _read_yaml(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except yaml.YAMLError as exc:
        raise LoadError(f"{path}: not valid YAML ({exc})") from exc


def read_records(records_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    out = []
    for path in sorted(records_dir.glob("*/*.yaml")):
        if path.name in REGISTRY_FILES:
            continue
        data = _read_yaml(path)
        if not isinstance(data, dict):
            raise LoadError(f"{path}: expected a mapping at the top level")
        out.append((path, data))
    return out


def _norm_unit(symbol: str) -> str:
    s = symbol.strip()
    return UNIT_ALIASES.get(s, UNIT_ALIASES.get(s.lower(), s))


def parse_emission_unit(unit: str) -> tuple[str, str]:
    """'kg CO2e/t' -> ('kg', 't'). Numerator is a mass of gas, denominator the reference unit."""
    m = re.fullmatch(r"\s*([A-Za-z]+)\s*CO2e?(?:q|-eq|-Eq|\s*eq\.?)?\s*/\s*([^\s].*?)\s*", unit)
    if not m:
        raise LoadError(f"unit '{unit}' is not of the form '<mass> CO2[e]/<reference unit>'")
    mass, ref = _norm_unit(m.group(1)), _norm_unit(m.group(2))
    if UNITS.get(mass, ("",))[0] != "mass":
        raise LoadError(f"unit '{unit}': '{m.group(1)}' is not a mass unit")
    if ref not in UNITS:
        raise LoadError(f"unit '{unit}': reference unit '{m.group(2)}' is not known to the loader")
    return mass, ref


def reference_year(rec: dict[str, Any]) -> int | None:
    for key in ("reference_year", "reference_period"):
        v = rec.get(key)
        if v is None:
            continue
        m = re.search(r"(19|20)\d{2}", str(v))
        if m:
            return int(m.group(0))
    return None


def _enum(rec_name: str, key: str, value: Any, enum_name: str | None = None) -> Any:
    if value is None:
        return None
    allowed = ENUMS[enum_name or key]
    if value not in allowed:
        raise LoadError(f"{rec_name}: {key} = '{value}' is not one of {sorted(allowed)}")
    return value


def _number(rec_name: str, key: str, value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise LoadError(f"{rec_name}: {key} must be a number, got {value!r}")
    try:
        result = float(value)
    except OverflowError as exc:
        raise LoadError(f"{rec_name}: {key} is outside finite numeric range") from exc
    if not math.isfinite(result):
        raise LoadError(f"{rec_name}: {key} must be finite")
    return result


def _permission(code: str, key: str, value: Any) -> bool:
    """Null is denied; strings and numeric truthiness are not permission grants."""
    if value is None:
        return False
    if not isinstance(value, bool):
        raise LoadError(f"licence {code}: {key} must be a boolean or null")
    return value


# --------------------------------------------------------------------------- writing
def _one(cur: psycopg.Cursor[Any]) -> tuple[Any, ...]:
    row = cur.fetchone()
    if row is None:
        raise LoadError("the database returned no row where one was expected")
    return tuple(row)


def _connect(url: str) -> psycopg.Connection[Any]:
    return psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://"))


def _prepare_version(
    cur: psycopg.Cursor[Any],
    label: str,
    note: str,
    incoming: dict[tuple[str, str], str],
) -> str:
    cur.execute(
        """SELECT id, status,
                  COALESCE((to_jsonb(d)->>'research_reference_only')::boolean, false)
           FROM dataset_version d WHERE label = %s FOR UPDATE""",
        (label,),
    )
    row = cur.fetchone()
    if row and row[1] != "draft":
        raise LoadError(
            f"dataset version '{label}' is {row[1]}; published versions are never changed (V5)"
        )
    if row:
        vid = row[0]
        if row[2]:
            raise LoadError("Reference-only versions cannot be rebuilt by the scientific loader")
        # Never replace an enriched draft with an older seed. The loader rebuilds rows,
        # so extra integrations and later verification would otherwise be silently lost.
        for table in ("process", "parameter"):
            cur.execute(
                f"SELECT code, verification::text FROM {table} WHERE dataset_version_id = %s",
                (vid,),
            )
            for code, verification in cur.fetchall():
                if (table, code) not in incoming:
                    raise LoadError(
                        f"Draft '{label}' contains an input missing from this seed: {code}; "
                        "use a new version, not a destructive reload"
                    )
                if verification == "verified" and incoming[(table, code)] != "verified":
                    raise LoadError(
                        f"Draft '{label}' has later verification for {code}; "
                        "use a new version, not a verification downgrade"
                    )
        cur.execute(
            """SELECT EXISTS (SELECT 1 FROM vehicle_variant WHERE dataset_version_id = %s)
                   OR EXISTS (SELECT 1 FROM calc_run WHERE dataset_version_id = %s)""",
            (vid, vid),
        )
        if _one(cur)[0]:
            raise LoadError(f"Draft '{label}' has vehicle inventories or runs; use a new version")
        cur.execute(
            "DELETE FROM exchange_source WHERE exchange_id IN (SELECT e.id FROM exchange e "
            "JOIN process p ON p.id = e.process_id WHERE p.dataset_version_id = %s)",
            (vid,),
        )
        cur.execute(
            "DELETE FROM exchange WHERE process_id IN "
            "(SELECT id FROM process WHERE dataset_version_id = %s)",
            (vid,),
        )
        for table in ("process", "parameter", "unit"):
            cur.execute(f"DELETE FROM {table} WHERE dataset_version_id = %s", (vid,))
        cur.execute("DELETE FROM unit_family WHERE dataset_version_id = %s", (vid,))
        cur.execute("UPDATE dataset_version SET change_log = %s WHERE id = %s", (note, vid))
        return str(vid)
    cur.execute(
        "INSERT INTO dataset_version (label, change_log) VALUES (%s, %s) RETURNING id",
        (label, note),
    )
    return str(_one(cur)[0])


def _load_licences(cur: psycopg.Cursor[Any], path: Path, report: Report) -> None:
    for lic in _read_yaml(path) or []:
        code = lic.get("code")
        if not code:
            raise LoadError(f"{path}: licence without a code")
        perms = {}
        for key in (
            "may_store_values",
            "may_transform_values",
            "may_redistribute_values",
            "may_redistribute_documents",
        ):
            v = lic.get(key)
            if v is None:
                report.warnings.append(
                    f"licence {code}: {key} not set -> loaded as false (fail closed)"
                )
            perms[key] = _permission(code, key, v)
        reviewed = lic.get("reviewed_on")
        notes = lic.get("notes") or ""
        if reviewed is None:
            reviewed = dt.date.today()
            notes = (
                notes + " " if notes else ""
            ) + "[loader: reviewed_on not set in licences.yaml; load date used]"
        cur.execute(
            """INSERT INTO licence (code, original_licence, may_store_values, may_transform_values,
                   may_redistribute_values, may_redistribute_documents, attribution,
                     reviewed_on, notes)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (code) DO UPDATE SET original_licence = EXCLUDED.original_licence,
                   may_store_values = EXCLUDED.may_store_values,
                   may_transform_values = EXCLUDED.may_transform_values,
                   may_redistribute_values = EXCLUDED.may_redistribute_values,
                   may_redistribute_documents = EXCLUDED.may_redistribute_documents,
                   attribution = EXCLUDED.attribution, reviewed_on = EXCLUDED.reviewed_on,
                   notes = EXCLUDED.notes""",
            (
                code,
                str(lic.get("original_licence") or "").strip() or code,
                perms["may_store_values"],
                perms["may_transform_values"],
                perms["may_redistribute_values"],
                perms["may_redistribute_documents"],
                lic.get("attribution") or code,
                reviewed,
                notes,
            ),
        )


def _check_unique_document_hashes(sources: list[dict[str, Any]]) -> None:
    """One preserved file belongs to one source: source_document.sha256 is globally unique."""
    owner: dict[str, str] = {}
    for src in sources:
        sha = src.get("sha256")
        if not sha:
            continue
        key = str(src.get("citation_key"))
        if sha in owner and owner[sha] != key:
            raise LoadError(
                f"source {key}: sha256 {sha} is already the document of source {owner[sha]}; "
                "one file belongs to one source (cite that source, or omit sha256)"
            )
        owner[sha] = key


def _load_sources(cur: psycopg.Cursor[Any], path: Path) -> dict[str, tuple[str, str | None]]:
    """Returns citation_key -> (source id, source_document id or None)."""
    out: dict[str, tuple[str, str | None]] = {}
    sources = _read_yaml(path) or []
    _check_unique_document_hashes(sources)
    for src in sources:
        key = src.get("citation_key")
        if not key:
            raise LoadError(f"{path}: source without a citation_key")
        cur.execute("SELECT id FROM licence WHERE code = %s", (src.get("licence"),))
        lic = cur.fetchone()
        if lic is None:
            raise LoadError(
                f"source {key}: licence '{src.get('licence')}' is not in licences.yaml (V12)"
            )
        st = _enum(f"source {key}", "source_type", src.get("source_type"))
        if st is None:
            raise LoadError(f"source {key}: source_type is missing")
        cur.execute(
            """INSERT INTO source (citation_key, title, publisher, source_type, edition, url, doi,
                   licence_id, accessed_on)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (citation_key) DO UPDATE SET title = EXCLUDED.title,
                   publisher = EXCLUDED.publisher, source_type = EXCLUDED.source_type,
                   edition = EXCLUDED.edition, url = EXCLUDED.url, doi = EXCLUDED.doi,
                   licence_id = EXCLUDED.licence_id, accessed_on = EXCLUDED.accessed_on
               RETURNING id""",
            (
                key,
                src.get("title") or key,
                src.get("publisher"),
                st,
                src.get("edition"),
                src.get("url"),
                src.get("doi"),
                lic[0],
                src.get("accessed_on"),
            ),
        )
        sid = str(_one(cur)[0])
        doc_id = None
        sha = src.get("sha256")
        if sha:
            if not re.fullmatch(r"[0-9a-f]{64}", str(sha)):
                raise LoadError(f"source {key}: sha256 '{sha}' is not 64 lowercase hex characters")
            fname = src.get("file") or ""
            media = {
                ".pdf": "application/pdf",
                ".csv": "text/csv",
                ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            }.get(Path(fname).suffix.lower(), "application/octet-stream")
            cur.execute(
                """INSERT INTO source_document (source_id, sha256, storage_path, media_type)
                   VALUES (%s,%s,%s,%s)
                   ON CONFLICT (sha256) DO UPDATE SET storage_path = EXCLUDED.storage_path
                   RETURNING id, source_id""",
                (sid, sha, f"data/sources/{fname}", media),
            )
            row = _one(cur)
            if str(row[1]) != sid:
                raise LoadError(
                    f"source {key}: sha256 {sha} is already owned by another source in this "
                    "database; one file belongs to one source"
                )
            doc_id = str(row[0])
        out[key] = (sid, doc_id)
    return out


def _unit_id(cur: psycopg.Cursor[Any], vid: str, symbol: str, cache: dict[str, str]) -> str:
    if symbol in cache:
        return cache[symbol]
    family, ref, factor = UNITS[symbol]
    cur.execute(
        """INSERT INTO unit_family (dataset_version_id, code, reference_unit) VALUES (%s,%s,%s)
           ON CONFLICT (dataset_version_id,
             code) DO UPDATE SET reference_unit = EXCLUDED.reference_unit
           RETURNING id""",
        (vid, family, ref),
    )
    fid = _one(cur)[0]
    cur.execute(
        """INSERT INTO unit (dataset_version_id, family_id, symbol, factor_to_reference)
           VALUES (%s,%s,%s,%s) RETURNING id""",
        (vid, fid, symbol, factor),
    )
    cache[symbol] = str(_one(cur)[0])
    return cache[symbol]


def _quality(name: str, rec: dict[str, Any]) -> dict[str, Any]:
    q = rec.get("quality") or {}
    out = {
        "source_type": _enum(name, "source_type", q.get("source_type")),
        "verification": _enum(name, "verification", q.get("verification") or "unverified"),
        "origin": _enum(name, "origin", q.get("origin")),
        "origin_geography": q.get("origin_geography"),
        "origin_year": q.get("origin_year"),
        "transformation": _enum(name, "transformation", q.get("transformation") or "none"),
        "transformation_note": q.get("transformation_note"),
        "estimation_basis": _enum(name, "estimation_basis", q.get("estimation_basis")),
        "estimation_method": q.get("estimation_method"),
        "publication_status": _enum(
            name, "publication_status", q.get("publication_status") or "draft"
        ),
    }
    for req in ("source_type", "origin", "estimation_basis"):
        if out[req] is None:
            raise LoadError(f"{name}: quality.{req} is missing")
    return out


def _load_parameter(
    cur: psycopg.Cursor[Any],
    vid: str,
    path: Path,
    rec: dict[str, Any],
    sources: dict[str, tuple[str, str | None]],
    report: Report,
) -> None:
    name = str(path.relative_to(path.parents[1]))
    if "carbon_origin" in rec:
        raise LoadError(f"{name}: carbon_origin is a combustion-process field")
    src = rec.get("source") or {}
    key = src.get("citation_key")
    if key and key not in sources:
        raise LoadError(f"{name}: citation_key '{key}' is not in sources.yaml")
    rng = rec.get("range") or {}
    q = _quality(name, rec)
    note = rec.get("notes") or None
    if not key and not note:
        raise LoadError(f"{name}: a parameter needs a source or an assumption note")
    cur.execute(
        """INSERT INTO parameter (dataset_version_id, code, description, unit_symbol, base_value,
               low_value, high_value, distribution, source_id, locator, assumption_note,
               publication_status, reference_period, verification, curated_by, reviewed_by,
                 reviewed_at, source_type, origin, transformation, estimation_basis)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            vid,
            rec["code"],
            rec.get("name") or rec["code"],
            str(rec.get("unit") or ""),
            _number(name, "value", rec["value"]),
            _number(name, "range.low", rng.get("low")),
            _number(name, "range.high", rng.get("high")),
            rng.get("distribution"),
            sources[key][0] if key else None,
            src.get("locator"),
            None if key else note,
            q["publication_status"],
            rec.get("reference_period"),
            q["verification"],
            rec.get("curated_by"),
            rec.get("reviewed_by"),
            rec.get("reviewed_at"),
            q["source_type"],
            q["origin"],
            q["transformation"],
            q["estimation_basis"],
        ),
    )
    report.loaded_parameters.append(rec["code"])


def _resolve_elementary_flow(name: str, rec: dict[str, Any], gas: str) -> str:
    """Keep combustion CO2 of biogenic origin separate from fossil CO2."""
    origin = rec.get("carbon_origin")
    identified_biogenic = "biogenic" in str(rec.get("code", "")).lower()
    if origin is None:
        if identified_biogenic:
            raise LoadError(f"{name}: biogenic record requires explicit carbon_origin")
        return ELEMENTARY_FLOW[gas]
    if origin not in ("fossil", "biogenic"):
        raise LoadError(f"{name}: unsupported carbon_origin")
    if gas != "co2":
        raise LoadError(f"{name}: carbon_origin requires gas_basis co2")
    if identified_biogenic and origin != "biogenic":
        raise LoadError(f"{name}: biogenic code cannot be mapped to fossil CO2")
    if origin == "biogenic":
        if rec.get("boundary") != "combustion_only":
            raise LoadError(f"{name}: biogenic combustion factor requires combustion_only")
        return "co2_biogenic_air"
    return "co2_fossil_air"


def _load_supporting_sources(
    cur: psycopg.Cursor[Any],
    name: str,
    rec: dict[str, Any],
    primary_key: str,
    exchange_id: Any,
    sources: dict[str, tuple[str, str | None]],
) -> None:
    """Link the other documents a derived value was computed from (role 'supporting').

    Example: an activity amount from one report multiplied by an emission factor from another.
    Each entry needs its own citation_key and locator; the primary source is not repeated.
    """
    entries = rec.get("supporting_sources") or []
    if not isinstance(entries, list):
        raise LoadError(f"{name}: supporting_sources must be a list")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise LoadError(f"{name}: each supporting source must be a mapping")
        skey = entry.get("citation_key")
        locator = entry.get("locator")
        if not skey or not locator:
            raise LoadError(f"{name}: a supporting source needs citation_key and locator")
        if skey not in sources:
            raise LoadError(f"{name}: supporting citation_key '{skey}' is not in sources.yaml")
        if skey == primary_key:
            raise LoadError(f"{name}: supporting source '{skey}' repeats the primary source")
        if skey in seen:
            raise LoadError(f"{name}: supporting source '{skey}' is listed twice")
        seen.add(skey)
        sup_val = _number(name, "supporting_sources.value", entry.get("value"))
        sup_unit = entry.get("unit")
        if (sup_val is None) != (sup_unit is None):
            raise LoadError(
                f"{name}: supporting source '{skey}' must provide both value and unit or neither"
            )
        cur.execute(
            """INSERT INTO exchange_source (exchange_id, source_id, role, locator,
              source_document_id, reported_value, reported_unit)
               VALUES (%s,%s,'supporting',%s,%s,%s,%s)""",
            (
                exchange_id,
                sources[skey][0],
                str(locator),
                sources[skey][1],
                sup_val,
                sup_unit,
            ),
        )


def _load_process(
    cur: psycopg.Cursor[Any],
    vid: str,
    label: str,
    path: Path,
    rec: dict[str, Any],
    sources: dict[str, tuple[str, str | None]],
    units: dict[str, str],
    report: Report,
) -> None:
    name = str(path.relative_to(path.parents[1]))
    src = rec.get("source") or {}
    key = src.get("citation_key")
    if not key:
        raise LoadError(f"{name}: a process record needs source.citation_key")
    if key not in sources:
        raise LoadError(f"{name}: citation_key '{key}' is not in sources.yaml")
    q = _quality(name, rec)
    boundary = _enum(name, "boundary", rec.get("boundary"))
    gas = _enum(name, "gas_basis", rec.get("gas_basis"))
    if boundary is None or gas is None:
        raise LoadError(f"{name}: boundary and gas_basis are required")
    if gas == "co2e" and not rec.get("gwp_set"):
        raise LoadError(f"{name}: gas_basis co2e needs gwp_set")
    mass_unit, ref_unit = parse_emission_unit(str(rec.get("unit") or ""))
    value = _number(name, "value", rec["value"])
    code = rec["code"]
    cur.execute(
        """INSERT INTO process (id, dataset_version_id, code, name, stage, boundary, gas_basis,
          gwp_set,
               geography, reference_year, source_type, verification, origin, origin_geography,
               origin_year, transformation, transformation_note, estimation_basis,
                 estimation_method,
               publication_status, reference_period, import_basis, curated_by, reviewed_by,
                 reviewed_at)
           VALUES (mobius_uuid5(%s),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
             %s,%s,%s,%s,%s)
           RETURNING id""",
        (
            f"process:{label}:{code}",
            vid,
            code,
            rec.get("name") or code,
            _enum(name, "stage", rec.get("stage")),
            boundary,
            gas,
            rec.get("gwp_set"),
            rec.get("geography") or "IN",
            reference_year(rec),
            q["source_type"],
            q["verification"],
            q["origin"],
            q["origin_geography"],
            q["origin_year"],
            q["transformation"],
            q["transformation_note"],
            q["estimation_basis"],
            q["estimation_method"],
            q["publication_status"],
            rec.get("reference_period"),
            _enum(name, "import_basis", rec.get("import_basis") or "not_applicable"),
            rec.get("curated_by"),
            rec.get("reviewed_by"),
            rec.get("reviewed_at"),
        ),
    )
    pid = _one(cur)[0]
    # reference output: 1 reference unit of the product named by the record code
    cur.execute(
        """INSERT INTO exchange (id, process_id, direction, flow_code, is_reference, amount,
          unit_id)
           VALUES (mobius_uuid5(%s), %s, 'output', %s, true, 1, %s)""",
        (f"exchange:{label}:{code}:output:{code}", pid, code, _unit_id(cur, vid, ref_unit, units)),
    )
    flow = _resolve_elementary_flow(name, rec, gas)
    cur.execute(
        """INSERT INTO exchange (id, process_id, direction, flow_code, is_elementary, amount,
          unit_id)
           VALUES (mobius_uuid5(%s), %s, 'output', %s, true, %s, %s) RETURNING id""",
        (
            f"exchange:{label}:{code}:output:{flow}",
            pid,
            flow,
            value,
            _unit_id(cur, vid, mass_unit, units),
        ),
    )
    eid = _one(cur)[0]
    sid, doc_id = sources[key]
    cur.execute(
        """INSERT INTO exchange_source (exchange_id, source_id, role, locator, source_document_id,
               reported_value, reported_unit) VALUES (%s,%s,'primary',%s,%s,%s,%s)""",
        (eid, sid, src.get("locator") or "not given", doc_id, value, rec.get("unit")),
    )
    _load_supporting_sources(cur, name, rec, key, eid, sources)
    for alt in rec.get("alternatives") or []:
        akey = alt.get("citation_key") if isinstance(alt, dict) else None
        if not akey:
            continue  # alternatives without their own source stay as notes in the YAML
        if akey not in sources:
            raise LoadError(f"{name}: alternative citation_key '{akey}' is not in sources.yaml")
        if akey == key:
            continue  # same document: kept in the YAML only (one row per source and role)
        cur.execute(
            """INSERT INTO exchange_source (exchange_id, source_id, role, locator,
              source_document_id,
                   reported_value, reported_unit, rejection_reason)
               VALUES (%s,%s,'rejected_alternative',%s,%s,%s,%s,%s)
               ON CONFLICT DO NOTHING""",
            (
                eid,
                sources[akey][0],
                alt.get("locator") or "not given",
                sources[akey][1],
                alt.get("value"),
                alt.get("unit"),
                alt.get("reason") or alt.get("note") or "alternative",
            ),
        )
    report.loaded_processes.append(code)


def load_into(cur: psycopg.Cursor[Any], records_dir: Path, label: str) -> Report:
    """Write everything into `label` using an open cursor. The caller commits or rolls back."""
    report = Report()
    records = read_records(records_dir)
    cur.execute("SET search_path = mobius, public")
    incoming: dict[tuple[str, str], str] = {}
    for path, rec in records:
        code = rec.get("code")
        if not isinstance(code, str) or rec.get("value") is None:
            continue
        table = (
            "parameter"
            if rec.get("group") == "parameters"
            or path.parent.name == "parameters"
            or rec.get("record_type") == "parameter"
            else "process"
        )
        incoming[(table, code)] = (rec.get("quality") or {}).get("verification") or "unverified"
    vid = _prepare_version(
        cur, label, f"Loaded from {records_dir.name}/ by app.provenance.loader", incoming
    )
    _load_licences(cur, records_dir / "licences.yaml", report)
    sources = _load_sources(cur, records_dir / "sources.yaml")
    units: dict[str, str] = {}
    codes: set[str] = set()
    for path, rec in records:
        name = str(path.relative_to(records_dir))
        try:
            code = rec.get("code")
            if not code:
                raise LoadError(f"{name}: code is missing")
            if code in codes:
                raise LoadError(f"{name}: code '{code}' is used by another record")
            codes.add(code)
            if rec.get("value") is None:
                report.waiting_for_value.append(f"{code} ({name})")
                continue
            # Scalar inputs (no gas basis) load as parameters: the parameters/ folder, or any
            # record that says `record_type: parameter` (e.g. end-of-life policy targets).
            if (
                rec.get("group") == "parameters"
                or path.parent.name == "parameters"
                or rec.get("record_type") == "parameter"
            ):
                _load_parameter(cur, vid, path, rec, sources, report)
            else:
                _load_process(cur, vid, label, path, rec, sources, units, report)
        except LoadError as exc:
            report.errors.append(str(exc))
    return report


def load(url: str, records_dir: Path, label: str) -> Report:
    """Load in one transaction: all records, or (on any error) nothing."""
    with _connect(url) as conn, conn.cursor() as cur:
        try:
            report = load_into(cur, records_dir, label)
        except Exception:
            conn.rollback()
            raise
        if report.errors:
            conn.rollback()
        else:
            conn.commit()
    return report


def print_status(url: str, label: str) -> int:
    with _connect(url) as conn, conn.cursor() as cur:
        cur.execute("SET search_path = mobius, public")
        cur.execute("SELECT id FROM dataset_version WHERE label = %s", (label,))
        vid = _one(cur)[0]
        cur.execute(
            "SELECT rule, item, detail FROM publish_blockers(%s) ORDER BY rule, item", (vid,)
        )
        blockers = cur.fetchall()
        cur.execute("SELECT count(*) FROM boundary_violations(%s)", (vid,))
        bv = _one(cur)[0]
    print(f"\npublish_blockers({label}): {len(blockers)}")
    for rule, item, detail in blockers:
        print(f"  {rule:24s} {item}  {detail or ''}")
    print(f"boundary_violations({label}): {bv}")
    return len(blockers)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version", default="seed-v0.1", help="dataset version label (draft)")
    ap.add_argument("--records", type=Path, default=DEFAULT_RECORDS)
    ap.add_argument(
        "--database-url",
        default=os.environ.get(
            "MOBIUS_DATABASE_URL", "postgresql://mobius:mobius@localhost:5432/mobius"
        ),
    )
    args = ap.parse_args(argv)
    try:
        report = load(args.database_url, args.records, args.version)
    except psycopg.OperationalError as exc:
        print(
            f"CANNOT REACH THE DATABASE: {exc}\nIs it running? Try: docker compose up -d postgres",
            file=sys.stderr,
        )
        return 3
    except LoadError as exc:
        print(f"LOAD STOPPED: {exc}", file=sys.stderr)
        return 2
    if report.errors:
        print("LOAD STOPPED, nothing was written. Fix these records:", file=sys.stderr)
        for e in report.errors:
            print(f"  - {e}", file=sys.stderr)
        return 2
    print(
        f"Loaded into draft '{args.version}': {len(report.loaded_processes)} processes, "
        f"{len(report.loaded_parameters)} parameters"
    )
    for c in report.loaded_processes + report.loaded_parameters:
        print(f"  + {c}")
    if report.waiting_for_value:
        print(f"Waiting for a value (not loaded): {len(report.waiting_for_value)}")
        for w in report.waiting_for_value:
            print(f"  - {w}")
    for w in report.warnings:
        print(f"  ! {w}")
    print_status(args.database_url, args.version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
