from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

from app.engine.exporter import ExportBundle, ExportError, build_export
from app.engine.flow_mapping_config import load_verified_flow_mappings


def build_export_from_database(
    connection: Connection,
    dataset_version_label: str,
    flow_mappings: dict[str, dict[str, Any]],
    *,
    allow_test_mappings: bool = False,
    allow_research_mappings: bool = False,
    required_status: str = "draft",
) -> ExportBundle:
    """Read one exact draft or explicitly requested published version.

    The caller owns the connection and transaction. This function performs
    SELECT queries only and never modifies database records.
    """
    if not dataset_version_label:
        raise ExportError("dataset_version_label is required.")

    version = (
        connection.execute(
            text("""
            SELECT id, label, status, is_synthetic
            FROM mobius.dataset_version
            WHERE label = :label
        """),
            {"label": dataset_version_label},
        )
        .mappings()
        .one_or_none()
    )

    if version is None:
        raise ExportError(f"Dataset version '{dataset_version_label}' was not found.")

    if required_status not in {"draft", "published"}:
        raise ExportError("Export status must be explicitly draft or published.")
    if str(version["status"]).lower() != required_status:
        raise ExportError(f"Dataset version '{dataset_version_label}' must be {required_status}.")
    if required_status == "published" and version["is_synthetic"]:
        raise ExportError("Synthetic datasets cannot be exported as production models.")
    if required_status == "published" and allow_research_mappings:
        raise ExportError("Research flow mappings cannot be used for production exports.")
    if required_status == "published" and allow_test_mappings:
        raise ExportError("Test flow mappings cannot be used for production exports.")

    version_id = version["id"]

    processes = [
        dict(row)
        for row in connection.execute(
            text("""
                SELECT p.*
                FROM mobius.process p
                WHERE p.dataset_version_id = :version_id
                ORDER BY id
            """),
            {"version_id": version_id},
        ).mappings()
    ]

    if not processes:
        raise ExportError(f"Dataset version '{dataset_version_label}' has no processes.")

    exchanges = [
        dict(row)
        for row in connection.execute(
            text("""
                SELECT e.*
                FROM mobius.exchange e
                JOIN mobius.process p ON p.id = e.process_id
                WHERE p.dataset_version_id = :version_id
                ORDER BY e.process_id, e.id
            """),
            {"version_id": version_id},
        ).mappings()
    ]

    units = [
        dict(row)
        for row in connection.execute(
            text("""
                SELECT u.*, uf.code AS family_code, uf.reference_unit
                FROM mobius.unit u
                JOIN mobius.unit_family uf ON uf.id = u.family_id
                WHERE u.dataset_version_id = :version_id
                ORDER BY id
            """),
            {"version_id": version_id},
        ).mappings()
    ]

    exchange_sources = [
        dict(row)
        for row in connection.execute(
            text("""
                SELECT
                    xs.exchange_id,
                    xs.source_id,
                    xs.role,
                    xs.attribution_weight,
                    xs.locator,
                    xs.source_document_id,
                    xs.reported_value,
                    xs.reported_unit,
                    xs.rejection_reason,
                    s.citation_key,
                    s.title AS source_title,
                    s.publisher AS source_publisher,
                    s.edition AS source_edition,
                    s.url AS source_url,
                    l.code AS licence_code,
                    l.may_store_values,
                    l.may_transform_values,
                    l.may_redistribute_values,
                    l.may_redistribute_documents,
                    l.attribution AS licence_attribution
                FROM mobius.exchange_source xs
                JOIN mobius.exchange e ON e.id = xs.exchange_id
                JOIN mobius.process p ON p.id = e.process_id
                JOIN mobius.source s ON s.id = xs.source_id
                LEFT JOIN mobius.licence l ON l.id = s.licence_id
                WHERE p.dataset_version_id = :version_id
                ORDER BY xs.exchange_id, xs.source_id, xs.role
            """),
            {"version_id": version_id},
        ).mappings()
    ]

    return build_export(
        dataset_version=str(version["label"]),
        processes=processes,
        exchanges=exchanges,
        units=units,
        flow_mappings=flow_mappings,
        exchange_sources=exchange_sources,
        allow_test_mappings=allow_test_mappings,
        allow_research_mappings=allow_research_mappings,
    )


def build_export_from_database_with_config(
    connection: Connection,
    dataset_version_label: str,
    *,
    active_database_name: str | None = None,
    active_desktop_version: str | None = None,
    allow_research_mappings: bool = False,
    required_status: str = "draft",
) -> ExportBundle:
    """Build an export using only verified configured flow mappings."""
    flow_mappings = load_verified_flow_mappings(
        active_database_name=active_database_name,
        active_desktop_version=active_desktop_version,
        allow_research=allow_research_mappings,
    )
    return build_export_from_database(
        connection=connection,
        dataset_version_label=dataset_version_label,
        flow_mappings=flow_mappings,
        allow_research_mappings=allow_research_mappings,
        required_status=required_status,
    )
