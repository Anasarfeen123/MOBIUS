"""Track 1 (Data Core & Provenance) acceptance checks: V2, V5, V12, V13, V15.

Owner: Susnata (Track 1). Team decisions of 3 Dec 2026 are in migration 0003:
required_boundary_tag (V2), SQLSTATEs MB001-MB004, empty versions blocked, and
comparisons limited to the same segment, subcategory and functional unit.

Every test runs inside one transaction that is rolled back at the end, so the
database is left exactly as it was. Expected failures run inside a SAVEPOINT
(`expect_error`) so the outer transaction stays usable.

Needs a database with db/migrations/*.sql and db/seeds/*.sql applied:
    MOBIUS_TEST_DATABASE_URL=postgresql+psycopg://mobius:mobius@localhost:5432/mobius
"""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

sa = pytest.importorskip("sqlalchemy")

pytestmark = pytest.mark.db


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------
@pytest.fixture()
def conn() -> Iterator["sa.Connection"]:
    engine = sa.create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    with engine.connect() as c:
        tx = c.begin()
        c.execute(sa.text("SET LOCAL search_path = mobius, public"))
        try:
            yield c
        finally:
            tx.rollback()
    engine.dispose()


@contextmanager
def expect_error(conn: "sa.Connection", match: str, sqlstate: str | None = None) -> Iterator[None]:
    """Run a statement that must fail with `match` in its message (and `sqlstate`, if given)."""
    sp = conn.begin_nested()
    try:
        with pytest.raises(sa.exc.DBAPIError, match=match) as err:
            yield
        if sqlstate is not None:
            assert err.value.orig.sqlstate == sqlstate
    finally:
        sp.rollback()


def q(conn: "sa.Connection", sql: str, **params: object) -> "sa.CursorResult":
    return conn.execute(sa.text(sql), params)


def make_licence(conn: "sa.Connection", code: str, may_store: bool = True) -> str:
    return str(
        q(
            conn,
            """INSERT INTO licence (code, original_licence, may_store_values,
                   may_transform_values, may_redistribute_values,
                   may_redistribute_documents, attribution, reviewed_on)
               VALUES (:code, 'TEST licence', :store, true, true, false, 'TEST', current_date)
               RETURNING id""",
            code=code,
            store=may_store,
        ).scalar_one()
    )


def make_source(conn: "sa.Connection", key: str, licence_id: str) -> str:
    return str(
        q(
            conn,
            """INSERT INTO source (citation_key, title, source_type, licence_id)
               VALUES (:key, 'TEST source', 'government', :lic) RETURNING id""",
            key=key,
            lic=licence_id,
        ).scalar_one()
    )


def make_version(conn: "sa.Connection", label: str) -> str:
    return str(
        q(
            conn, "INSERT INTO dataset_version (label) VALUES (:l) RETURNING id", l=label
        ).scalar_one()
    )


def make_unit(conn: "sa.Connection", version_id: str) -> str:
    fam = q(
        conn,
        """INSERT INTO unit_family (dataset_version_id, code, reference_unit)
           VALUES (:v, 'energy', 'kWh') RETURNING id""",
        v=version_id,
    ).scalar_one()
    return str(
        q(
            conn,
            """INSERT INTO unit (dataset_version_id, family_id, symbol, factor_to_reference)
               VALUES (:v, :f, 'kWh', 1) RETURNING id""",
            v=version_id,
            f=fam,
        ).scalar_one()
    )


def make_reviewed_process(
    conn: "sa.Connection",
    version_label: str,
    version_id: str,
    unit_id: str,
    source_id: str,
    code: str = "grid-test",
    verified: bool = True,
    reviewed: bool = True,
) -> tuple[str, str]:
    """Insert a process with one reference output and one primary source link.

    The values are TEST DATA: they only exercise database rules and are not
    emission factors.
    """
    pid = str(
        q(
            conn,
            "SELECT mobius_uuid5('process:' || :lbl || ':' || :code)",
            lbl=version_label,
            code=code,
        ).scalar_one()
    )
    q(
        conn,
        """INSERT INTO process (id, dataset_version_id, code, name, stage, boundary,
               gas_basis, geography, reference_period, import_basis, source_type,
               verification, origin, estimation_basis, publication_status,
               curated_by, reviewed_by, reviewed_at)
           VALUES (:id, :v, :code, 'TEST process', 'use', 'combustion_only', 'co2', 'IN',
               'FY2025-26', 'incl_imports', 'government', :verif, 'india', 'measured',
               :status, :cur, :rev, :rev_at)""",
        id=pid,
        v=version_id,
        code=code,
        verif="verified" if verified else "unverified",
        status="reviewed" if reviewed else "draft",
        cur="Track 1",
        rev="Track 5" if reviewed else None,
        rev_at="2026-12-02" if reviewed else None,
    )
    xid = str(uuid.uuid4())
    q(
        conn,
        """INSERT INTO exchange (id, process_id, direction, flow_code, is_reference,
               amount, unit_id)
           VALUES (:x, :p, 'output', 'electricity', true, 1, :u)""",
        x=xid,
        p=pid,
        u=unit_id,
    )
    q(
        conn,
        """INSERT INTO exchange_source (exchange_id, source_id, role, locator)
           VALUES (:x, :s, 'primary', 'TEST locator')""",
        x=xid,
        s=source_id,
    )
    return pid, xid


def publish(conn: "sa.Connection", version_id: str) -> None:
    q(conn, "UPDATE dataset_version SET status = 'published' WHERE id = :v", v=version_id)


def blockers(conn: "sa.Connection", version_id: str) -> set[str]:
    return {r.rule for r in q(conn, "SELECT * FROM publish_blockers(:v)", v=version_id)}


@pytest.fixture()
def ready_version(conn: "sa.Connection") -> dict[str, str]:
    """A draft version with one reviewed, verified, licensed process: publishable."""
    lic = make_licence(conn, "TEST-OK")
    src = make_source(conn, "test-src", lic)
    q(
        conn,
        "INSERT INTO source_document (source_id, sha256, storage_path, media_type) "
        "VALUES (:source, :sha, 'test-source.pdf', 'application/pdf')",
        source=src,
        sha=uuid.uuid4().hex * 2,
    )
    ver = make_version(conn, "test-v1")
    unit = make_unit(conn, ver)
    pid, xid = make_reviewed_process(conn, "test-v1", ver, unit, src)
    return {
        "licence": lic,
        "source": src,
        "version": ver,
        "unit": unit,
        "process": pid,
        "exchange": xid,
    }


def make_variant(
    conn: "sa.Connection", version_id: str, subcategory: str, powertrain: str, kerb_kg: float | None
) -> str:
    vid = str(uuid.uuid4())
    q(
        conn,
        """INSERT INTO vehicle_variant (id, dataset_version_id, subcategory_code, powertrain_code,
               model, variant, kerb_weight_kg)
           VALUES (:id, :v, :s, :p, 'TEST model', :var, :kerb)""",
        id=vid,
        v=version_id,
        s=subcategory,
        p=powertrain,
        var=f"{subcategory}/{powertrain}",
        kerb=kerb_kg,
    )
    return vid


def test_published_track3_children_cannot_move_to_draft(conn, ready_version) -> None:
    """A child UPDATE must validate its original as well as destination owner."""
    published_variant = make_variant(conn, ready_version["version"], "CAR_COMPACT_SUV", "BEV", 1000)
    draft_version = make_version(conn, "track3-guard-target")
    draft_variant = make_variant(conn, draft_version, "CAR_COMPACT_SUV", "BEV", 1000)
    spec = q(
        conn,
        """INSERT INTO vehicle_specification
             (variant_id, code, value, unit_symbol, source_id, locator, quality)
           VALUES (:variant, 'test_spec', 1, 'kg', :source, 'test locator',
                   '{"verification":"verified"}'::jsonb) RETURNING id""",
        variant=published_variant,
        source=ready_version["source"],
    ).scalar_one()
    _add_composition(
        conn, published_variant, ready_version["process"], [1000], ready_version["source"]
    )
    _add_required_bev_specs(conn, published_variant, ready_version["source"])
    q(
        conn,
        """INSERT INTO category_profile
             (subcategory_code, powertrain_code, required_parameters)
           VALUES ('CAR_COMPACT_SUV', 'BEV', '{}'::text[]) ON CONFLICT DO NOTHING""",
    )
    q(
        conn,
        """INSERT INTO vehicle_product_system
             (variant_id, engine, engine_version, model_ref, boundary,
              characterisation, synthetic, model_content_sha256)
           VALUES (:variant, 'openlca-ipc', 'test', 'test-model',
                   'combustion_only', 'test', false, repeat('a', 64))""",
        variant=published_variant,
    )
    publish(conn, ready_version["version"])
    with expect_error(conn, "PUBLISHED_IMMUTABLE", "MB001"):
        q(
            conn,
            "UPDATE vehicle_specification SET variant_id = :target WHERE id = :id",
            target=draft_variant,
            id=spec,
        )
    with expect_error(conn, "PUBLISHED_IMMUTABLE", "MB001"):
        q(
            conn,
            "UPDATE vehicle_product_system SET variant_id = :target WHERE variant_id = :source",
            target=draft_variant,
            source=published_variant,
        )


# ---------------------------------------------------------------------------
# V5 · Published rows are immutable
# ---------------------------------------------------------------------------
@pytest.mark.check("V5")
def test_v05_published_version_row_is_immutable(conn, ready_version) -> None:
    publish(conn, ready_version["version"])
    with expect_error(conn, "PUBLISHED_IMMUTABLE"):
        q(
            conn,
            "UPDATE dataset_version SET change_log = 'x' WHERE id = :v",
            v=ready_version["version"],
        )
    with expect_error(conn, "PUBLISHED_IMMUTABLE"):
        q(conn, "DELETE FROM dataset_version WHERE id = :v", v=ready_version["version"])


@pytest.mark.check("V5")
def test_v05_published_child_rows_are_immutable(conn, ready_version) -> None:
    publish(conn, ready_version["version"])
    status = q(
        conn, "SELECT publication_status FROM process WHERE id = :p", p=ready_version["process"]
    )
    assert status.scalar_one() == "published"
    with expect_error(conn, "PUBLISHED_IMMUTABLE"):
        q(conn, "UPDATE process SET name = 'changed' WHERE id = :p", p=ready_version["process"])
    with expect_error(conn, "PUBLISHED_IMMUTABLE"):
        q(conn, "UPDATE exchange SET amount = 2 WHERE id = :x", x=ready_version["exchange"])
    with expect_error(conn, "PUBLISHED_IMMUTABLE"):
        make_reviewed_process(
            conn,
            "test-v1",
            ready_version["version"],
            ready_version["unit"],
            ready_version["source"],
            code="late-addition",
        )


@pytest.mark.check("V5")
def test_v05_source_links_of_published_values_are_immutable(conn, ready_version) -> None:
    """Regression for the gap found on 1 Dec: exchange_source rows could be deleted."""
    publish(conn, ready_version["version"])
    with expect_error(conn, "PUBLISHED_IMMUTABLE"):
        q(conn, "DELETE FROM exchange_source WHERE exchange_id = :x", x=ready_version["exchange"])
    with expect_error(conn, "PUBLISHED_IMMUTABLE"):
        q(
            conn,
            "UPDATE exchange_source SET locator = 'other page' WHERE exchange_id = :x",
            x=ready_version["exchange"],
        )


@pytest.mark.check("V5")
def test_v05_unverified_rows_block_publication(conn) -> None:
    # Team decision 4 Dec 2026 (migration 0004): no second-person review;
    # an unverified source-derived row still blocks publication.
    lic = make_licence(conn, "TEST-OK")
    src = make_source(conn, "test-src", lic)
    ver = make_version(conn, "test-draft")
    unit = make_unit(conn, ver)
    make_reviewed_process(conn, "test-draft", ver, unit, src, verified=False, reviewed=False)
    assert blockers(conn, ver) == {"NOT_VERIFIED"}
    with expect_error(conn, "PUBLISH_BLOCKED", sqlstate="MB002"):
        publish(conn, ver)


@pytest.mark.check("V5")
def test_v05_unverified_modeled_process_blocks_publication(conn) -> None:
    """A modeled factor still needs a curator check before publication."""
    lic = make_licence(conn, "TEST-MODEL-LICENCE")
    src = make_source(conn, "test-model-source", lic)
    ver = make_version(conn, "test-model-version")
    unit = make_unit(conn, ver)
    pid, _ = make_reviewed_process(
        conn, "test-model-version", ver, unit, src, verified=False, reviewed=False
    )
    q(
        conn,
        "UPDATE process SET estimation_basis = 'estimated', "
        "estimation_method = 'test model' WHERE id = :p",
        p=pid,
    )
    assert blockers(conn, ver) == {"NOT_VERIFIED"}
    with expect_error(conn, "PUBLISH_BLOCKED", sqlstate="MB002"):
        publish(conn, ver)


@pytest.mark.check("V12")
def test_v12_nonredistributable_source_blocks_publication(conn) -> None:
    lic = make_licence(conn, "TEST-NO-REDISTRIBUTION")
    q(
        conn,
        "UPDATE licence SET may_redistribute_values = false WHERE id = :lic",
        lic=lic,
    )
    src = make_source(conn, "test-no-redistribution-source", lic)
    ver = make_version(conn, "test-no-redistribution-version")
    unit = make_unit(conn, ver)
    make_reviewed_process(conn, "test-no-redistribution-version", ver, unit, src)
    assert blockers(conn, ver) == {"LICENCE_FORBIDS_REDISTRIBUTE"}
    with expect_error(conn, "PUBLISH_BLOCKED", sqlstate="MB002"):
        publish(conn, ver)


@pytest.mark.check("V5")
def test_v05_empty_version_cannot_be_published(conn) -> None:
    ver = make_version(conn, "test-empty")
    assert blockers(conn, ver) == {"EMPTY_VERSION"}
    with expect_error(conn, "EMPTY_VERSION", sqlstate="MB002"):
        publish(conn, ver)


@pytest.mark.check("V5")
def test_v05_curator_verified_draft_can_be_published(conn) -> None:
    # Team decision 4 Dec 2026 (migration 0004): a value checked by its curator
    # alone, with no reviewer and still in draft status, can be published.
    lic = make_licence(conn, "TEST-OK")
    src = make_source(conn, "test-src", lic)
    ver = make_version(conn, "test-self-check")
    unit = make_unit(conn, ver)
    make_reviewed_process(conn, "test-self-check", ver, unit, src, verified=True, reviewed=False)
    assert blockers(conn, ver) == set()
    publish(conn, ver)


# ---------------------------------------------------------------------------
# V12 · No source without a licence that allows storing its values
# ---------------------------------------------------------------------------
@pytest.mark.check("V12")
def test_v12_source_requires_licence(conn) -> None:
    with expect_error(conn, "licence_id"):
        q(
            conn,
            """INSERT INTO source (citation_key, title, source_type)
                   VALUES ('no-licence', 'x', 'government')""",
        )


@pytest.mark.check("V12")
def test_v12_restricted_licence_blocks_publication(conn) -> None:
    lic = make_licence(conn, "TEST-NO-STORE", may_store=False)
    src = make_source(conn, "restricted-src", lic)
    ver = make_version(conn, "test-restricted")
    unit = make_unit(conn, ver)
    make_reviewed_process(conn, "test-restricted", ver, unit, src)
    assert blockers(conn, ver) == {"LICENCE_FORBIDS_STORE"}
    with expect_error(conn, "LICENCE_FORBIDS_STORE"):
        publish(conn, ver)


@pytest.mark.check("V12")
def test_v12_seeded_database_has_no_restricted_sources_in_use(conn) -> None:
    """On the real database: every source cited by a published version is storable."""
    rows = q(
        conn,
        """SELECT b.* FROM dataset_version d, publish_blockers(d.id) b
           WHERE d.status = 'published' AND b.rule = 'LICENCE_FORBIDS_STORE'""",
    ).all()
    assert rows == []


# ---------------------------------------------------------------------------
# V13 · Taxonomy integrity and functional-unit match
# ---------------------------------------------------------------------------
@pytest.mark.check("V13")
def test_v13_same_functional_unit_is_comparable(conn) -> None:
    ver = make_version(conn, "test-v13")
    petrol = make_variant(conn, ver, "CAR_COMPACT_SUV", "ICE_PETROL", None)
    ev = make_variant(conn, ver, "CAR_COMPACT_SUV", "BEV", None)
    fu = q(conn, "SELECT assert_comparable(:a, :b)", a=petrol, b=ev).scalar_one()
    assert fu == "vehicle_km"


@pytest.mark.check("V13")
def test_v13_different_segment_refused(conn) -> None:
    ver = make_version(conn, "test-v13")
    car = make_variant(conn, ver, "CAR_COMPACT_SUV", "BEV", None)
    bus = make_variant(conn, ver, "BUS_CITY", "BEV", None)
    with expect_error(conn, "SEGMENT_MISMATCH", sqlstate="MB003"):
        q(conn, "SELECT assert_comparable(:a, :b)", a=car, b=bus)


@pytest.mark.check("V13")
def test_v13_different_subcategory_refused(conn) -> None:
    ver = make_version(conn, "test-v13")
    suv = make_variant(conn, ver, "CAR_COMPACT_SUV", "BEV", None)
    hatch = make_variant(conn, ver, "CAR_HATCHBACK", "BEV", None)
    with expect_error(conn, "SUBCATEGORY_MISMATCH", sqlstate="MB003"):
        q(conn, "SELECT assert_comparable(:a, :b)", a=suv, b=hatch)


@pytest.mark.check("V13")
def test_v13_unknown_variant_reported(conn) -> None:
    ver = make_version(conn, "test-v13")
    car = make_variant(conn, ver, "CAR_COMPACT_SUV", "BEV", None)
    with expect_error(conn, "UNKNOWN_VARIANT", sqlstate="MB004"):
        q(conn, "SELECT assert_comparable(:a, :b)", a=car, b=str(uuid.uuid4()))


@pytest.mark.check("V13")
def test_v13_invalid_segment_powertrain_pair_refused(conn) -> None:
    ver = make_version(conn, "test-v13")
    # e-rickshaws are electric by definition, so a petrol e-rickshaw is not a valid pair
    with expect_error(conn, "vehicle_variant_subcategory_code_powertrain_code_fkey"):
        make_variant(conn, ver, "3W_ERICKSHAW", "ICE_PETROL", None)


@pytest.mark.check("V13")
def test_v13_every_subcategory_has_a_functional_unit_and_segment(conn) -> None:
    orphans = q(
        conn,
        """SELECT s.code FROM subcategory s LEFT JOIN segment g ON g.code = s.segment_code
           WHERE g.code IS NULL OR s.functional_unit IS NULL""",
    ).all()
    assert orphans == []


# ---------------------------------------------------------------------------
# V15 · Composition mass balance within 3% of kerb weight
# ---------------------------------------------------------------------------
def _add_composition(
    conn, variant_id: str, process_id: str, masses: list[float], source_id: str | None = None
) -> None:
    for i, m in enumerate(masses):
        q(
            conn,
            """INSERT INTO vehicle_composition (variant_id, material_process_id, component,
                   mass_kg, basis, origin, method_note, source_id, locator)
               VALUES (:v, :p, :c, :m, 'estimated', 'india', 'TEST template line',
                       :source, 'test locator')""",
            v=variant_id,
            p=process_id,
            c=f"component-{i}",
            m=m,
            source=source_id,
        )


def _add_required_bev_specs(conn, variant_id: str, source_id: str) -> None:
    """Supply synthetic mandatory evidence so V15 isolates mass balance."""
    for code, value, unit in (
        ("kerb_weight_kg", 1000, "kg"),
        ("battery_capacity_kwh", 20, "kWh"),
        ("battery_pack_mass_kg", 200, "kg"),
    ):
        q(
            conn,
            """INSERT INTO vehicle_specification
                 (variant_id, code, value, unit_symbol, source_id, locator, quality)
               VALUES (:variant, :code, :value, :unit, :source, 'test locator',
                       '{"verification":"verified"}'::jsonb)""",
            variant=variant_id,
            code=code,
            value=value,
            unit=unit,
            source=source_id,
        )


def _add_publishable_vehicle_children(conn, variant_id: str, source_id: str) -> None:
    q(
        conn,
        """INSERT INTO category_profile
             (subcategory_code, powertrain_code, required_parameters)
           VALUES ('CAR_COMPACT_SUV', 'BEV', '{}'::text[]) ON CONFLICT DO NOTHING""",
    )
    q(
        conn,
        """INSERT INTO vehicle_specification
             (variant_id, code, value, unit_symbol, source_id, locator, quality)
           VALUES (:variant, 'test_spec', 1, 'kg', :source, 'test locator',
                   '{"verification":"verified"}'::jsonb)""",
        variant=variant_id,
        source=source_id,
    )
    _add_required_bev_specs(conn, variant_id, source_id)
    q(
        conn,
        """INSERT INTO vehicle_product_system
             (variant_id, engine, engine_version, model_ref, boundary,
              characterisation, synthetic, model_content_sha256)
           VALUES (:variant, 'openlca-ipc', 'test', 'test-model',
                   'combustion_only', 'test', false, repeat('a', 64))""",
        variant=variant_id,
    )


def test_vehicle_publication_needs_composition_and_specs(conn, ready_version) -> None:
    make_variant(conn, ready_version["version"], "CAR_COMPACT_SUV", "BEV", 1000)
    rules = blockers(conn, ready_version["version"])
    assert {"NO_COMPOSITION", "NO_VEHICLE_SPECS", "NO_PRODUCT_SYSTEM"} <= rules
    with expect_error(conn, "NO_COMPOSITION"):
        publish(conn, ready_version["version"])


def test_vehicle_source_licence_blocks_publication(conn, ready_version) -> None:
    held_licence = make_licence(conn, "TEST-HELD-VEHICLE")
    q(conn, "UPDATE licence SET may_redistribute_values = false WHERE id = :id", id=held_licence)
    held_source = make_source(conn, "test-held-vehicle-source", held_licence)
    var = make_variant(conn, ready_version["version"], "CAR_COMPACT_SUV", "BEV", 1000)
    _add_composition(conn, var, ready_version["process"], [1000], held_source)
    _add_publishable_vehicle_children(conn, var, held_source)
    assert "LICENCE_FORBIDS_REDISTRIBUTE" in blockers(conn, ready_version["version"])


@pytest.mark.check("V15")
def test_v15_balanced_composition_passes(conn, ready_version) -> None:
    # TEST DATA: 1,000 kg kerb weight, lines summing to 1,020 kg (2.0% off)
    var = make_variant(conn, ready_version["version"], "CAR_COMPACT_SUV", "BEV", 1000)
    _add_composition(conn, var, ready_version["process"], [600, 300, 120], ready_version["source"])
    _add_publishable_vehicle_children(conn, var, ready_version["source"])
    assert "MASS_BALANCE" not in blockers(conn, ready_version["version"])
    publish(conn, ready_version["version"])


@pytest.mark.check("V15")
def test_v15_unbalanced_composition_blocks_publication(conn, ready_version) -> None:
    # TEST DATA: 1,000 kg kerb weight, lines summing to 1,050 kg (5.0% off)
    var = make_variant(conn, ready_version["version"], "CAR_COMPACT_SUV", "BEV", 1000)
    _add_composition(conn, var, ready_version["process"], [600, 300, 150], ready_version["source"])
    _add_publishable_vehicle_children(conn, var, ready_version["source"])
    assert blockers(conn, ready_version["version"]) == {"MASS_BALANCE"}
    with expect_error(conn, "MASS_BALANCE"):
        publish(conn, ready_version["version"])


# ---------------------------------------------------------------------------
# V2 · Boundary tags: a provider must match the boundary its input slot needs
# ---------------------------------------------------------------------------
def _add_linked_input(
    conn, setup: dict[str, str], provider_boundary: str, required: str | None
) -> str:
    """A second process (the provider) and an input on the first process that uses it."""
    provider_code = f"provider-{provider_boundary}"
    provider_id = str(
        q(conn, "SELECT mobius_uuid5('process:test-v1:' || :c)", c=provider_code).scalar_one()
    )
    q(
        conn,
        """INSERT INTO process (id, dataset_version_id, code, name, stage, boundary,
               gas_basis, geography, source_type, verification, origin, estimation_basis,
               publication_status, curated_by, reviewed_by, reviewed_at)
           VALUES (:id, :v, :code, 'TEST provider', 'materials', :b, 'co2', 'IN',
               'government', 'verified', 'india', 'measured', 'reviewed', 'Track 1',
               'Track 5', '2026-12-03')""",
        id=provider_id,
        v=setup["version"],
        code=provider_code,
        b=provider_boundary,
    )
    q(
        conn,
        """INSERT INTO exchange (id, process_id, direction, flow_code, is_reference,
               amount, unit_id)
           VALUES (:x, :p, 'output', 'steel', true, 1, :u)""",
        x=str(uuid.uuid4()),
        p=provider_id,
        u=setup["unit"],
    )
    input_id = str(uuid.uuid4())
    q(
        conn,
        """INSERT INTO exchange (id, process_id, direction, flow_code, amount, unit_id,
               provider_id, required_boundary_tag)
           VALUES (:x, :p, 'input', 'steel', 1, :u, :prov, :req)""",
        x=input_id,
        p=setup["process"],
        u=setup["unit"],
        prov=provider_id,
        req=required,
    )
    return input_id


def violations(conn, version_id: str) -> list[str]:
    return [r.problem for r in q(conn, "SELECT * FROM boundary_violations(:v)", v=version_id)]


@pytest.mark.check("V2")
def test_v02_matching_boundary_passes(conn, ready_version) -> None:
    _add_linked_input(conn, ready_version, "cradle_to_gate", "cradle_to_gate")
    assert violations(conn, ready_version["version"]) == []
    publish(conn, ready_version["version"])


@pytest.mark.check("V2")
def test_v02_combustion_only_cannot_fill_cradle_to_gate(conn, ready_version) -> None:
    _add_linked_input(conn, ready_version, "combustion_only", "cradle_to_gate")
    assert violations(conn, ready_version["version"]) == ["BOUNDARY_MISMATCH"]
    with expect_error(conn, "BOUNDARY_MISMATCH", sqlstate="MB002"):
        publish(conn, ready_version["version"])


@pytest.mark.check("V2")
def test_v02_linked_input_without_tag_blocks_publication(conn, ready_version) -> None:
    _add_linked_input(conn, ready_version, "cradle_to_gate", None)
    assert violations(conn, ready_version["version"]) == ["MISSING_REQUIRED_TAG"]
    with expect_error(conn, "MISSING_REQUIRED_TAG", sqlstate="MB002"):
        publish(conn, ready_version["version"])


@pytest.mark.check("V2")
def test_v02_tag_only_allowed_on_inputs(conn, ready_version) -> None:
    with expect_error(conn, "exchange_boundary_tag_on_inputs"):
        q(
            conn,
            "UPDATE exchange SET required_boundary_tag = 'cradle_to_gate' WHERE id = :x",
            x=ready_version["exchange"],
        )
