r"""Secure, read-only audit runner for the MOBIUS PostgreSQL exporter fixture.

Run from the repository root with:
    api/.venv/Scripts/python.exe api/readonly_numpy_fixture.py

The password is prompted locally and is never printed, persisted, or placed in
process arguments or environment variables. This runner never contacts IPC.
"""

from __future__ import annotations

import getpass
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import URL, create_engine, text

API_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(API_DIR))

from app.engine.exporter import ExportError  # noqa: E402
from app.engine.numpy_solver import NumpyEngine, build_inventory_model  # noqa: E402
from app.engine.postgres_export_repository import build_export_from_database  # noqa: E402

_TEST_MAPPING_NAMESPACE = UUID("2efc58e8-8cb5-5db5-b12d-c4fb59a5919b")


def _test_only_mappings(exchanges: list[Any]) -> dict[str, dict[str, Any]]:
    """Build deterministic identity mappings from observed fixture units only."""
    by_code: dict[str, list[Any]] = {}
    for row in exchanges:
        by_code.setdefault(str(row["flow_code"]), []).append(row)

    mappings: dict[str, dict[str, Any]] = {}
    for flow_code, rows in sorted(by_code.items()):
        first = rows[0]
        if any(
            row["unit_family"] != first["unit_family"]
            or row["reference_unit"] != first["reference_unit"]
            or row["is_elementary"] != first["is_elementary"]
            for row in rows
        ):
            raise ExportError(f"Fixture flow {flow_code} has inconsistent unit/type metadata.")
        reference_units = [row for row in rows if row["unit"] == row["reference_unit"]]
        if not reference_units:
            raise ExportError(f"Fixture flow {flow_code} has no observed reference unit.")
        unit = sorted(reference_units, key=lambda row: str(row["unit_id"]))[0]
        flow_type = "elementary" if first["is_elementary"] else "product"

        def synthetic_id(kind: str, code: str = flow_code) -> str:
            return str(uuid5(_TEST_MAPPING_NAMESPACE, f"test-only:{kind}:{code}"))

        mapping: dict[str, Any] = {
            "flow_id": synthetic_id("flow"),
            "flow_name": f"TEST ONLY {flow_code}",
            "flow_category": (
                "Elementary flows/Emission to air/unspecified"
                if first["is_elementary"]
                else "TEST ONLY"
            ),
            "flow_type": flow_type,
            "flow_property_id": synthetic_id("property"),
            "flow_property_name": f"TEST ONLY {first['unit_family']}",
            "unit_id": synthetic_id("unit"),
            "unit_name": str(unit["unit"]),
            "unit_family_code": str(first["unit_family"]),
            "mobius_reference_unit": str(first["reference_unit"]),
            "openlca_reference_unit": str(first["reference_unit"]),
            # The diagnostic maps the same observed reference unit to itself.
            "mobius_reference_to_openlca_reference_factor": 1.0,
            "openlca_unit_factor": float(unit["factor_to_reference"]),
            "mapping_evidence": "TEST ONLY diagnostic identity mapping; not production validated",
            "mapping_scope": "test_only",
        }
        if first["is_elementary"]:
            mapping["flow_compartment"] = "Emission to air"
            mapping["flow_subcompartment"] = "unspecified"
        mappings[flow_code] = mapping
    return mappings


def _json_row(row: Any) -> dict[str, Any]:
    return {key: str(value) if value is not None else None for key, value in row.items()}


def main() -> int:
    password: str | None = getpass.getpass("PostgreSQL password for mobius@localhost:5432: ")
    url = URL.create(
        drivername="postgresql+psycopg",
        username="mobius",
        password=password,
        host="localhost",
        port=5432,
        database="mobius",
    )
    password = None
    engine = create_engine(url, connect_args={"connect_timeout": 5}, pool_pre_ping=True)
    del url

    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                identity = (
                    connection.execute(
                        text("""
                        SELECT current_database() AS database_name,
                               current_user AS database_user,
                               inet_server_addr()::text AS server_address,
                               inet_server_port() AS server_port,
                               version() AS server_version,
                               current_setting('transaction_read_only') AS read_only
                    """)
                    )
                    .mappings()
                    .one()
                )
                print("CONNECTION", json.dumps(_json_row(identity), ensure_ascii=False))

                if (
                    identity["database_name"] != "mobius"
                    or identity["database_user"] != "mobius"
                    or identity["server_port"] != 5432
                    or identity["read_only"] != "on"
                    or identity["server_address"]
                    not in {
                        "127.0.0.1",
                        "127.0.0.1/32",
                        "::1",
                        "::1/128",
                    }
                ):
                    print(
                        "STOP: Connected server identity did not match "
                        "localhost mobius read-only target."
                    )
                    transaction.rollback()
                    return 2

                versions = list(
                    connection.execute(
                        text("""
                            SELECT id::text AS id, label, status::text AS status
                            FROM mobius.dataset_version
                            WHERE label = :label
                        """),
                        {"label": "fixture-exporter-v0"},
                    ).mappings()
                )
                print(
                    "DATASET", json.dumps([_json_row(row) for row in versions], ensure_ascii=False)
                )
                if len(versions) != 1:
                    print("STOP: Expected exactly one fixture-exporter-v0 dataset version.")
                    transaction.rollback()
                    return 2

                version_id = versions[0]["id"]
                processes = list(
                    connection.execute(
                        text("""
                            SELECT id::text AS id, code, name, stage::text AS stage,
                                   boundary::text AS boundary, geography,
                                   reference_period::text AS reference_period
                            FROM mobius.process
                            WHERE dataset_version_id = :version_id
                            ORDER BY code
                        """),
                        {"version_id": version_id},
                    ).mappings()
                )
                exchanges = list(
                    connection.execute(
                        text("""
                            SELECT e.id::text AS id, e.unit_id::text AS unit_id,
                                   u.factor_to_reference, u.symbol AS unit,
                                   uf.reference_unit, p.code AS process_code,
                                   e.direction::text AS direction, e.flow_code,
                                   e.amount, uf.code AS unit_family,
                                   e.is_reference, e.is_elementary,
                                   e.provider_id::text AS provider_id,
                                   provider.code AS provider_code, e.is_cutoff,
                                   e.cutoff_reason,
                                   e.required_boundary_tag::text AS required_boundary_tag
                            FROM mobius.exchange e
                            JOIN mobius.process p ON p.id = e.process_id
                            JOIN mobius.unit u ON u.id = e.unit_id
                            JOIN mobius.unit_family uf ON uf.id = u.family_id
                            LEFT JOIN mobius.process provider ON provider.id = e.provider_id
                            WHERE p.dataset_version_id = :version_id
                            ORDER BY p.code, e.direction DESC, e.is_reference DESC,
                                     e.flow_code, e.id
                        """),
                        {"version_id": version_id},
                    ).mappings()
                )
                provenance = list(
                    connection.execute(
                        text("""
                            SELECT p.code AS process_code, e.flow_code,
                                   xs.role::text AS role, xs.locator,
                                   xs.reported_value, xs.reported_unit,
                                   s.citation_key, s.title AS source_title,
                                   l.code AS licence_code, l.may_store_values,
                                   l.may_transform_values, l.may_redistribute_values
                            FROM mobius.exchange_source xs
                            JOIN mobius.exchange e ON e.id = xs.exchange_id
                            JOIN mobius.process p ON p.id = e.process_id
                            JOIN mobius.source s ON s.id = xs.source_id
                            LEFT JOIN mobius.licence l ON l.id = s.licence_id
                            WHERE p.dataset_version_id = :version_id
                            ORDER BY p.code, e.flow_code, xs.role, s.citation_key
                        """),
                        {"version_id": version_id},
                    ).mappings()
                )
                print(
                    f"ACTUAL_COUNTS processes={len(processes)} "
                    f"exchanges={len(exchanges)} provenance_rows={len(provenance)}"
                )
                print(
                    "PROCESSES",
                    json.dumps([_json_row(row) for row in processes], ensure_ascii=False),
                )
                print(
                    "EXCHANGES",
                    json.dumps([_json_row(row) for row in exchanges], ensure_ascii=False),
                )
                print(
                    "PROVENANCE",
                    json.dumps([_json_row(row) for row in provenance], ensure_ascii=False),
                )

                if len(processes) != 3 or len(exchanges) != 9:
                    print(
                        "STOP: Live fixture differs from the documented "
                        "3-process/9-exchange fixture."
                    )
                    transaction.rollback()
                    return 2

                mappings = _test_only_mappings(exchanges)
                print("TEST_ONLY_FLOW_MAPPING_CODES", json.dumps(sorted(mappings)))
                try:
                    bundle = build_export_from_database(
                        connection,
                        "fixture-exporter-v0",
                        mappings,
                        allow_test_mappings=True,
                    )
                except ExportError as exc:
                    print(f"EXPORT_BLOCKED {type(exc).__name__}: {exc}")
                    print(
                        "NUMPY_BLOCKED: no canonical export bundle; "
                        "no inventory or LCIA was calculated."
                    )
                else:
                    print(
                        "EXPORT_SUMMARY",
                        json.dumps(
                            {
                                "dataset_label": versions[0]["label"],
                                "dataset_status": versions[0]["status"],
                                "processes": len(bundle.processes),
                                "exchanges": bundle.manifest.get("exchange_count"),
                                "provenance": len(bundle.manifest.get("exchange_sources", [])),
                                "manifest_sha256": bundle.manifest.get("sha256"),
                                "jsonld_characters": len(bundle.jsonld_text()),
                            }
                        ),
                    )
                    print("NUMPY_EXPORT_READY: true; IPC calls: 0")
                    root_process = next(
                        process
                        for process in bundle.processes
                        if any(
                            item.get("process_id") == process.id
                            and item.get("code") == "fixture-steel-part"
                            for item in bundle.manifest.get("processes", [])
                        )
                    )
                    root_reference = next(
                        exchange
                        for exchange in root_process.exchanges or []
                        if exchange.is_quantitative_reference is True
                    )
                    demand = 1.0
                    functional_unit = f"1 kg {root_reference.flow.name or 'steel part'}"
                    model, demand_vector, _plan = build_inventory_model(
                        bundle,
                        str(root_reference.flow.id),
                        demand,
                        functional_unit=functional_unit,
                    )
                    numpy_engine = NumpyEngine()
                    first_result = numpy_engine.calculate_inventory(model, demand_vector)
                    repeated_result = numpy_engine.calculate_inventory(model, demand_vector)
                    assert first_result.snapshot_sha256 == repeated_result.snapshot_sha256
                    assert first_result.inventory == repeated_result.inventory
                    assert (
                        first_result.process_contributions
                        == repeated_result.process_contributions
                    )
                    assert first_result.stage_contributions == repeated_result.stage_contributions
                    process_names = {
                        str(item["process_id"]): str(item["code"])
                        for item in bundle.manifest.get("processes", [])
                    }
                    print(
                        "INVENTORY_RESULT",
                        json.dumps(
                            {
                                "engine": first_result.engine,
                                "engine_version": first_result.engine_version,
                                "functional_unit": first_result.functional_unit,
                                "inventory": [
                                    {
                                        "flow_id": flow_id,
                                        "value": value,
                                        "unit_id": first_result.inventory_unit_ids[flow_id],
                                        "unit": next(
                                            mapping["unit_name"]
                                            for mapping in mappings.values()
                                            if mapping["unit_id"]
                                            == first_result.inventory_unit_ids[flow_id]
                                        ),
                                    }
                                    for flow_id, value in sorted(first_result.inventory.items())
                                ],
                                "process_contributions": {
                                    process_names.get(process_id, process_id): dict(values)
                                        for process_id, values in (
                                            first_result.process_contributions.items()
                                        )
                                },
                                "stage_contributions": {
                                    stage: dict(values)
                                    for stage, values in first_result.stage_contributions.items()
                                },
                                "snapshot_sha256": first_result.snapshot_sha256,
                                "reproducibility": "passed",
                                "lcia_calculated": False,
                                "characterization_factors_used": False,
                            },
                            sort_keys=True,
                        ),
                    )
                    print("LCIA: not calculated; no characterization factors were used.")

                transaction.rollback()
                print(
                    "TRANSACTION: rolled back read-only transaction; "
                    "no database writes were possible."
                )
                return 0
            except Exception as exc:
                if transaction.is_active:
                    transaction.rollback()
                # Do not print driver exception text: it may contain connection details.
                print(
                    f"CONNECTION_OR_AUDIT_ERROR: {type(exc).__name__}; "
                    "details suppressed for credential safety."
                )
                return 1
    finally:
        engine.dispose()
        password = None


if __name__ == "__main__":
    raise SystemExit(main())
