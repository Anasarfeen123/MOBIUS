"""Track 1 loader: YAML records -> draft dataset version.

Each test writes a small set of records to a temporary folder, loads them
through `load_into` on a connection that is rolled back at the end, so the
database is left as it was. The real data/records folder is also loaded once
(rolled back) to prove the team's files stay loadable.

Needs MOBIUS_TEST_DATABASE_URL, like test_track1_data_core.py.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
yaml = pytest.importorskip("yaml")

from app.provenance.loader import (  # noqa: E402
    DEFAULT_RECORDS,
    LoadError,
    load_into,
    parse_emission_unit,
)

pytestmark = pytest.mark.db

SHA = "a" * 64


@pytest.fixture()
def cur() -> Iterator["psycopg.Cursor"]:
    url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set MOBIUS_TEST_DATABASE_URL to run database tests")
    with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://")) as conn:
        with conn.cursor() as c:
            yield c
        conn.rollback()


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def make_records(
    tmp: Path,
    records: dict[str, dict],
    may_store: bool = True,
    extra_sources: list[dict] | None = None,
) -> Path:
    _write(
        tmp / "licences.yaml",
        [
            {
                "code": "TEST-LIC",
                "original_licence": "test",
                "may_store_values": may_store,
                "may_transform_values": True,
                "may_redistribute_values": True,
                "may_redistribute_documents": False,
                "attribution": "test",
                "reviewed_on": "2026-12-05",
            }
        ],
    )
    _write(
        tmp / "sources.yaml",
        [
            {
                "citation_key": "test-src",
                "title": "Test source",
                "source_type": "government",
                "file": "T.pdf",
                "sha256": SHA,
                "licence": "TEST-LIC",
            },
            *(extra_sources or []),
        ],
    )
    for rel, rec in records.items():
        _write(tmp / rel, rec)
    return tmp


def grid(value: float | None = 0.5, **over: object) -> dict:
    rec = {
        "code": "test-grid",
        "name": "Test grid",
        "group": "energy",
        "stage": "use",
        "value": value,
        "unit": "kg CO2/kWh",
        "boundary": "combustion_only",
        "gas_basis": "co2",
        "geography": "IN",
        "reference_period": "FY2025-26",
        "import_basis": "incl_imports",
        "source": {"citation_key": "test-src", "locator": "Table 1, p2"},
        "quality": {
            "source_type": "government",
            "verification": "verified",
            "origin": "india",
            "estimation_basis": "measured",
        },
    }
    rec.update(over)
    return rec


def param(value: float | None = 0.2, **over: object) -> dict:
    rec = {
        "code": "test_share",
        "name": "Test share",
        "group": "parameters",
        "value": value,
        "unit": "fraction",
        "source": {"citation_key": "test-src", "locator": "p3"},
        "quality": {
            "source_type": "government",
            "verification": "verified",
            "origin": "india",
            "estimation_basis": "measured",
        },
        "range": {"low": 0.1, "high": 0.3, "distribution": None},
    }
    rec.update(over)
    return rec


def rows(cur, sql: str, *args: object) -> list:
    cur.execute(sql, args)
    return cur.fetchall()


def test_loads_process_with_provenance(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"energy/test-grid.yaml": grid()})
    rep = load_into(cur, d, "test-loader-1")
    assert rep.errors == [] and rep.loaded_processes == ["test-grid"]
    got = rows(
        cur,
        """SELECT e.flow_code, e.amount, u.symbol, es.locator, sd.sha256, p.import_basis
                       FROM process p JOIN exchange e ON e.process_id = p.id
                       JOIN unit u ON u.id = e.unit_id
                       JOIN exchange_source es ON es.exchange_id = e.id
                       JOIN source_document sd ON sd.id = es.source_document_id
                       WHERE p.code = 'test-grid'""",
    )
    assert got == [("co2_fossil_air", 0.5, "kg", "Table 1, p2", SHA, "incl_imports")]
    ref = rows(
        cur,
        "SELECT e.amount, u.symbol FROM exchange e JOIN unit u ON u.id = e.unit_id "
        "JOIN process p ON p.id = e.process_id WHERE p.code = 'test-grid' AND e.is_reference",
    )
    assert ref == [(1.0, "kWh")]


def test_loads_parameter(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"parameters/test_share.yaml": param()})
    rep = load_into(cur, d, "test-loader-2")
    assert rep.loaded_parameters == ["test_share"]
    assert rows(
        cur,
        "SELECT base_value, low_value, high_value, verification FROM parameter "
        "WHERE code = 'test_share'",
    ) == [(0.2, 0.1, 0.3, "verified")]
    # All six quality fields are stored, so the API can report them (migration 0008).
    assert rows(
        cur,
        "SELECT source_type, origin, transformation, estimation_basis, publication_status "
        "FROM parameter WHERE code = 'test_share'",
    ) == [("government", "india", "none", "measured", "draft")]


def test_null_value_is_skipped_never_invented(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"parameters/test_share.yaml": param(value=None)})
    rep = load_into(cur, d, "test-loader-3")
    assert rep.loaded_parameters == [] and rep.waiting_for_value and rep.errors == []
    assert rows(cur, "SELECT count(*) FROM parameter WHERE code = 'test_share'") == [(0,)]


def test_unknown_citation_key_is_an_error(cur, tmp_path: Path) -> None:
    bad = grid(source={"citation_key": "nobody", "locator": "p1"})
    d = make_records(tmp_path, {"energy/test-grid.yaml": bad})
    rep = load_into(cur, d, "test-loader-4")
    assert any("nobody" in e for e in rep.errors)


def test_bad_enum_is_an_error(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"energy/test-grid.yaml": grid(boundary="cradle_to_moon")})
    rep = load_into(cur, d, "test-loader-5")
    assert any("cradle_to_moon" in e for e in rep.errors)


def test_duplicate_code_is_an_error(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"energy/a.yaml": grid(), "energy/b.yaml": grid()})
    rep = load_into(cur, d, "test-loader-6")
    assert any("used by another record" in e for e in rep.errors)


def test_reload_replaces_draft_rows(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"energy/test-grid.yaml": grid(0.5)})
    load_into(cur, d, "test-loader-7")
    _write(d / "energy/test-grid.yaml", grid(0.6))
    load_into(cur, d, "test-loader-7")
    assert rows(
        cur,
        """SELECT e.amount FROM exchange e JOIN process p ON p.id = e.process_id
                        JOIN dataset_version v ON v.id = p.dataset_version_id
                        WHERE v.label = 'test-loader-7' AND e.is_elementary""",
    ) == [(0.6,)]


def test_licence_without_store_permission_blocks_publication(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"energy/test-grid.yaml": grid()}, may_store=False)
    load_into(cur, d, "test-loader-8")
    got = rows(
        cur,
        "SELECT rule FROM publish_blockers((SELECT id FROM dataset_version "
        "WHERE label = 'test-loader-8'))",
    )
    assert ("LICENCE_FORBIDS_STORE",) in got


def test_unit_parsing() -> None:
    assert parse_emission_unit("kg CO2/kWh") == ("kg", "kWh")
    assert parse_emission_unit("kg CO2e/t") == ("kg", "t")
    assert parse_emission_unit("kg CO2e/tonne-km") == ("kg", "t*km")
    assert parse_emission_unit("g CO2e/m2") == ("g", "m2")
    with pytest.raises(LoadError):
        parse_emission_unit("fraction")


def test_team_records_folder_loads_without_errors(cur) -> None:
    rep = load_into(cur, DEFAULT_RECORDS, "test-loader-real")
    assert rep.errors == []
    assert rep.loaded_processes or rep.loaded_parameters


def test_reload_preserves_enriched_draft(cur, tmp_path: Path) -> None:
    d = make_records(
        tmp_path,
        {"energy/test-grid.yaml": grid(), "parameters/test_share.yaml": param()},
    )
    label = "test-loader-enriched"
    load_into(cur, d, label)
    (d / "parameters/test_share.yaml").unlink()
    with pytest.raises(LoadError, match="missing from this seed"):
        load_into(cur, d, label)
    assert rows(
        cur,
        "SELECT count(*) FROM parameter p JOIN dataset_version d "
        "ON d.id = p.dataset_version_id WHERE d.label = %s",
        label,
    ) == [(1,)]


def test_reload_preserves_later_verification(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"energy/test-grid.yaml": grid()})
    label = "test-loader-qualified"
    load_into(cur, d, label)
    stale = grid()
    stale["quality"]["verification"] = "unverified"
    _write(d / "energy/test-grid.yaml", stale)
    with pytest.raises(LoadError, match="verification downgrade"):
        load_into(cur, d, label)
    assert rows(
        cur,
        "SELECT p.verification FROM process p JOIN dataset_version d "
        "ON d.id = p.dataset_version_id WHERE d.label = %s",
        label,
    ) == [("verified",)]


def test_reference_only_version_cannot_be_reloaded(cur, tmp_path: Path) -> None:
    d = make_records(tmp_path, {"energy/test-grid.yaml": grid()})
    cur.execute(
        "INSERT INTO mobius.dataset_version (label, research_reference_only) "
        "VALUES ('test-loader-reference', true)"
    )
    with pytest.raises(LoadError, match="Reference-only"):
        load_into(cur, d, "test-loader-reference")


FACTOR_SRC = {
    "citation_key": "test-factor-src",
    "title": "Test factor source",
    "source_type": "government",
    "file": "F.pdf",
    "sha256": "b" * 64,
    "licence": "TEST-LIC",
}


def derived(**over: object) -> dict:
    """Assembly process: activity amount from test-src, factor from test-factor-src."""
    return grid(
        code="test-assembly",
        stage="assembly",
        value=12.5,
        unit="kg CO2/vehicle",
        boundary="gate_to_gate",
        import_basis="not_applicable",
        supporting_sources=[
            {
                "citation_key": "test-factor-src",
                "locator": "Table 9, p4",
                "value": 0.5,
                "unit": "kg CO2/kWh",
            }
        ],
        **over,
    )


def test_vehicle_is_an_item_reference_unit() -> None:
    assert parse_emission_unit("kg CO2/vehicle") == ("kg", "item")


def test_supporting_source_is_linked_with_its_own_locator(cur, tmp_path: Path) -> None:
    d = make_records(
        tmp_path, {"assembly-logistics/test-assembly.yaml": derived()}, extra_sources=[FACTOR_SRC]
    )
    rep = load_into(cur, d, "test-loader-9")
    assert rep.errors == [] and rep.loaded_processes == ["test-assembly"]
    got = rows(
        cur,
        """SELECT es.role, s.citation_key, es.locator, sd.sha256, es.reported_value
           FROM process p JOIN exchange e ON e.process_id = p.id AND e.is_elementary
           JOIN exchange_source es ON es.exchange_id = e.id
           JOIN source s ON s.id = es.source_id
           JOIN source_document sd ON sd.id = es.source_document_id
           WHERE p.code = 'test-assembly' ORDER BY es.role""",
    )
    assert got == [
        ("primary", "test-src", "Table 1, p2", SHA, 12.5),
        ("supporting", "test-factor-src", "Table 9, p4", "b" * 64, 0.5),
    ]
    ref = rows(
        cur,
        "SELECT e.amount, u.symbol FROM exchange e JOIN unit u ON u.id = e.unit_id "
        "JOIN process p ON p.id = e.process_id WHERE p.code = 'test-assembly' AND e.is_reference",
    )
    assert ref == [(1.0, "item")]


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ([{"citation_key": "nobody", "locator": "p1"}], "not in sources.yaml"),
        ([{"citation_key": "test-factor-src"}], "needs citation_key and locator"),
        ([{"citation_key": "test-src", "locator": "p1"}], "repeats the primary source"),
        (
            [
                {"citation_key": "test-factor-src", "locator": "p1"},
                {"citation_key": "test-factor-src", "locator": "p2"},
            ],
            "listed twice",
        ),
        ("test-factor-src", "must be a list"),
    ],
)
def test_bad_supporting_source_is_an_error(
    cur, tmp_path: Path, entries: object, message: str
) -> None:
    rec = derived()
    rec["supporting_sources"] = entries
    d = make_records(
        tmp_path, {"assembly-logistics/test-assembly.yaml": rec}, extra_sources=[FACTOR_SRC]
    )
    rep = load_into(cur, d, "test-loader-10")
    assert any(message in e for e in rep.errors), rep.errors
