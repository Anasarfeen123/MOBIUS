"""Scientific constraints exercised through PostgreSQL on an isolated test database."""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import psycopg
import pytest

pytestmark = pytest.mark.db


def _connect():
    return psycopg.connect(os.environ["MOBIUS_TEST_DATABASE_URL"].replace("+psycopg", "", 1))


def _version(db, *, parent=None, synthetic=False):
    return db.execute(
        "INSERT INTO mobius.dataset_version (label,parent_id,is_synthetic) "
        "VALUES (%s,%s,%s) RETURNING id",
        (f"scientific-integrity-{uuid4()}", parent, synthetic),
    ).fetchone()[0]


def _process(db, version):
    return db.execute(
        """
        INSERT INTO mobius.process (id,dataset_version_id,code,name,boundary,gas_basis,
                                    geography,source_type,origin,estimation_basis)
        VALUES (gen_random_uuid(),%s,%s,'Fixture','combustion_only','co2','IN',
                'team','india','measured') RETURNING id
        """,
        (version, str(uuid4())),
    ).fetchone()[0]


def _unit(db, version, family_version=None):
    family = db.execute(
        "INSERT INTO mobius.unit_family (dataset_version_id,code,reference_unit) "
        "VALUES (%s,%s,'kg') RETURNING id",
        (family_version or version, str(uuid4())),
    ).fetchone()[0]
    return db.execute(
        "INSERT INTO mobius.unit (dataset_version_id,family_id,symbol,factor_to_reference) "
        "VALUES (%s,%s,%s,1) RETURNING id",
        (version, family, "kg" if family_version is None else "other-kg"),
    ).fetchone()[0]


def _variant(db, version):
    return db.execute(
        "INSERT INTO mobius.vehicle_variant "
        "(id,dataset_version_id,subcategory_code,powertrain_code,model,variant) "
        "VALUES (gen_random_uuid(),%s,'CAR_COMPACT_SUV','BEV','Fixture','Fixture') RETURNING id",
        (version,),
    ).fetchone()[0]


def _parameter(db, version, code, unit, base, low=None, high=None, *, exception=None, source=None):
    return db.execute(
        """
        INSERT INTO mobius.parameter (
            dataset_version_id,code,description,unit_symbol,base_value,low_value,high_value,
            source_id,assumption_note,synthetic_range_exception
        ) VALUES (%s,%s,'Fixture',%s,%s,%s,%s,%s,'Test fixture',%s) RETURNING id
        """,
        (version, code, unit, base, low, high, source, exception),
    ).fetchone()[0]


def _run(db, version, variant):
    return db.execute(
        "INSERT INTO mobius.calc_run "
        "(dataset_version_id,variant_id,snapshot,snapshot_hash,engine) "
        "VALUES (%s,%s,'{}',repeat('a',64),'numpy-fallback') RETURNING id",
        (version, variant),
    ).fetchone()[0]


def test_owned_relationships_reject_cross_version_drafts():
    with _connect() as db, db.transaction(force_rollback=True):
        first, second = _version(db), _version(db)
        owner, other_process = _process(db, first), _process(db, second)
        unit, other_unit = _unit(db, first), _unit(db, second)
        variant = _variant(db, first)
        with (
            pytest.raises(psycopg.errors.ForeignKeyViolation, match="unit_family_same_version"),
            db.transaction(),
        ):
            _unit(db, first, second)

        exchange = """
            INSERT INTO mobius.exchange
                (id,process_id,direction,flow_code,amount,unit_id,provider_id)
            VALUES (gen_random_uuid(),%s,'input','fixture',1,%s,%s) RETURNING id
        """
        for u, provider, constraint in (
            (other_unit, owner, "exchange_unit_same_version"),
            (unit, other_process, "exchange_provider_same_version"),
        ):
            with (
                pytest.raises(psycopg.errors.ForeignKeyViolation, match=constraint),
                db.transaction(),
            ):
                db.execute(exchange, (owner, u, provider))
        exchange_id = db.execute(exchange, (owner, unit, owner)).fetchone()[0]
        with (
            pytest.raises(psycopg.errors.ForeignKeyViolation, match="exchange_unit_same_version"),
            db.transaction(),
        ):
            db.execute(
                "UPDATE mobius.exchange SET unit_id=%s WHERE id=%s", (other_unit, exchange_id)
            )

        composition = """
            INSERT INTO mobius.vehicle_composition
                (variant_id,material_process_id,component,mass_kg,basis,origin)
            VALUES (%s,%s,'fixture',1,'measured','india')
        """
        db.execute(composition, (variant, owner))
        with (
            pytest.raises(
                psycopg.errors.ForeignKeyViolation, match="composition_material_same_version"
            ),
            db.transaction(),
        ):
            db.execute(composition, (variant, other_process))
        with (
            pytest.raises(psycopg.errors.ForeignKeyViolation, match="run_variant_same_version"),
            db.transaction(),
        ):
            _run(db, second, variant)

        run = _run(db, first, variant)
        result = db.execute(
            "INSERT INTO mobius.result (run_id,total_kg_co2e,quality_shares) "
            "VALUES (%s,1,'{}') RETURNING id",
            (run,),
        ).fetchone()[0]
        hybrid = """
            INSERT INTO mobius.hybrid_result_detail (
                result_id,engine_kind,hybrid_engine_version,component_versions,numpy_kg_co2e,
                openlca_kg_co2e,execution_plan_sha256,export_hashes,characterisation_sha256,
                characterisation_method,dataset_version_id,functional_unit,demand,stage_contributions,
                inventory_completeness,scientific_suitability
            ) VALUES (%s,'hybrid','fixture','{}',1,0,repeat('b',64),'{}',repeat('c',64),
                      'fixture',%s,'vehicle_km','{}','{}','{}','{}')
        """
        with (
            pytest.raises(psycopg.errors.ForeignKeyViolation, match="hybrid_result_same_version"),
            db.transaction(),
        ):
            db.execute(hybrid, (result, second))
        db.execute(hybrid, (result, first))
        for name, record in (("process", owner), ("unit", unit), ("vehicle_variant", variant)):
            with pytest.raises(psycopg.errors.CheckViolation, match="copied"), db.transaction():
                db.execute(
                    psycopg.sql.SQL(
                        "UPDATE mobius.{} SET dataset_version_id=%s WHERE id=%s"
                    ).format(psycopg.sql.Identifier(name)),
                    (second, record),
                )


def test_global_source_document_and_taxonomy_can_be_shared():
    with _connect() as db, db.transaction(force_rollback=True):
        licence = db.execute(
            "INSERT INTO mobius.licence "
            "(code,original_licence,may_store_values,may_transform_values,"
            "may_redistribute_values,may_redistribute_documents,attribution,reviewed_on) "
            "VALUES (%s,'Fixture',true,true,true,false,'Fixture',current_date) RETURNING id",
            (str(uuid4()),),
        ).fetchone()[0]
        source = db.execute(
            "INSERT INTO mobius.source (citation_key,title,source_type,licence_id) "
            "VALUES (%s,'Fixture','team',%s) RETURNING id",
            (str(uuid4()), licence),
        ).fetchone()[0]
        doc = db.execute(
            "INSERT INTO mobius.source_document (source_id,sha256,storage_path,media_type) "
            "VALUES (%s,%s,'fixture','text/plain') RETURNING id",
            (source, uuid4().hex * 2),
        ).fetchone()[0]
        parent = _version(db)
        for version in (parent, _version(db, parent=parent)):
            _variant(db, version)
            _parameter(db, version, "petrol_density", "kg/m3", 700, 650, 800, source=source)
            exc = db.execute(
                "INSERT INTO mobius.exchange (id,process_id,direction,flow_code,amount,unit_id) "
                "VALUES (gen_random_uuid(),%s,'output','fixture',1,%s) RETURNING id",
                (_process(db, version), _unit(db, version)),
            ).fetchone()[0]
            db.execute(
                "INSERT INTO mobius.exchange_source "
                "(exchange_id,source_id,source_document_id,role,locator) "
                "VALUES (%s,%s,%s,'primary','fixture')",
                (exc, source, doc),
            )


def test_lineage_rejects_self_links_and_multirow_cycles():
    with _connect() as db, db.transaction(force_rollback=True):
        root = _version(db)
        child = _version(db, parent=root)
        grandchild = _version(db, parent=child)
        with (
            pytest.raises(psycopg.errors.CheckViolation, match="dataset_parent_not_self"),
            db.transaction(),
        ):
            db.execute("UPDATE mobius.dataset_version SET parent_id=id WHERE id=%s", (root,))
        with pytest.raises(psycopg.errors.CheckViolation, match="cycle"), db.transaction():
            db.execute(
                "UPDATE mobius.dataset_version SET parent_id=%s WHERE id=%s", (grandchild, root)
            )
        a, b = _version(db), _version(db)
        with pytest.raises(psycopg.errors.CheckViolation, match="cycle"), db.transaction():
            db.execute(
                "UPDATE mobius.dataset_version d SET parent_id=x.parent "
                "FROM (VALUES (%s::uuid,%s::uuid),(%s::uuid,%s::uuid)) x(id,parent) "
                "WHERE d.id=x.id",
                (a, b, b, a),
            )


def test_concurrent_lineage_edits_do_not_form_a_cycle():
    with _connect() as seed:
        a, b = _version(seed), _version(seed)
    with _connect() as first, _connect() as second:
        stmt = "UPDATE mobius.dataset_version SET parent_id=%s WHERE id=%s"
        first.execute(stmt, (b, a))
        second.execute("SET LOCAL lock_timeout='8s'")

        def link_back():
            with pytest.raises(psycopg.errors.CheckViolation, match="cycle") as error:
                second.execute(stmt, (a, b))
            return error.value.diag.constraint_name

        with ThreadPoolExecutor(max_workers=1) as worker:
            pending = worker.submit(link_back)
            first.commit()
            assert pending.result(timeout=10) == "dataset_lineage_acyclic"


@pytest.mark.parametrize(
    ("code", "unit", "base", "low", "high", "rule"),
    [
        ("eta_chg", "fraction", 0.8, 0.9, 1, "parameter_default_inside_range"),
        ("eta_chg", "fraction", 0.8, 0.9, None, "parameter_default_inside_range"),
        ("test", "kg", 1, None, 0, "parameter_default_inside_range"),
        ("charging_efficiency", "fraction", 1.1, None, None, "parameter_scientific_domain"),
        ("td_loss_share", "fraction", 1, None, None, "parameter_scientific_domain"),
        ("grid_ef", "MJ/kg", 1, None, None, "parameter_unit_contract"),
        ("test", "kg", float("nan"), None, None, "parameter_finite"),
        ("test", "kg", 1, None, float("inf"), "parameter_finite"),
        ("test", "kg", 1, float("-inf"), None, "parameter_finite"),
    ],
)
def test_parameter_contract(code, unit, base, low, high, rule):
    with _connect() as db, db.transaction(force_rollback=True):
        version = _version(db)
        with pytest.raises(psycopg.errors.CheckViolation) as error, db.transaction():
            _parameter(db, version, code, unit, base, low, high)
        assert error.value.diag.constraint_name == rule


def test_synthetic_exception_requires_authorization_and_only_waives_containment():
    with _connect() as db, db.transaction(force_rollback=True):
        synthetic, real = _version(db, synthetic=True), _version(db)
        reason = "Curator-approved test of a deliberately offset nominal case"
        with (
            pytest.raises(psycopg.errors.CheckViolation, match="synthetic draft"),
            db.transaction(),
        ):
            _parameter(db, real, "eta_chg", "fraction", 0.8, 0.9, 1, exception=reason)
        with (
            pytest.raises(psycopg.errors.CheckViolation, match="synthetic draft"),
            db.transaction(),
        ):
            _parameter(db, synthetic, "eta_chg", "fraction", 0.8, 0.9, 1, exception="\t")
        db.execute("GRANT INSERT ON mobius.parameter TO mobius_auditor")
        db.execute("SET LOCAL ROLE mobius_auditor")
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege, match="curator authority"),
            db.transaction(),
        ):
            _parameter(db, synthetic, "eta_chg", "fraction", 0.8, 0.9, 1, exception=reason)
        db.execute("SET LOCAL ROLE mobius_curator")
        record = _parameter(db, synthetic, "eta_chg", "fraction", 0.8, 0.9, 1, exception=reason)
        with (
            pytest.raises(psycopg.errors.CheckViolation, match="parameter_scientific_domain"),
            db.transaction(),
        ):
            db.execute("UPDATE mobius.parameter SET base_value=2 WHERE id=%s", (record,))
        with (
            pytest.raises(psycopg.errors.CheckViolation, match="parameter_default_inside_range"),
            db.transaction(),
        ):
            db.execute(
                "UPDATE mobius.parameter SET synthetic_range_exception=NULL WHERE id=%s", (record,)
            )
        _parameter(db, synthetic, "lambda_td", "fraction", 0, 0, None)
        _parameter(db, synthetic, "unclassified_negative_fixture", "kg", -2, -3, None)


def test_preflight_reports_identity_without_changing_legacy_row():
    with _connect() as db, db.transaction(force_rollback=True):
        db.execute("ALTER TABLE mobius.parameter DROP CONSTRAINT parameter_default_inside_range")
        version = _version(db, synthetic=True)
        record = _parameter(db, version, "eta_chg", "fraction", 0.8, 0.9, 1)
        issues = db.execute(
            "SELECT rule,relation_name,row_id,dataset_version_id "
            "FROM mobius_private.scientific_integrity_preflight() WHERE dataset_version_id=%s",
            (version,),
        ).fetchall()
        assert issues == [("PARAMETER_DEFAULT_OUTSIDE_RANGE", "parameter", str(record), version)]
        assert isinstance(version, UUID)
        assert db.execute(
            "SELECT synthetic_range_exception FROM mobius.parameter WHERE id=%s", (record,)
        ).fetchone() == (None,)


def test_inventory_and_results_require_finite_scalars():
    with _connect() as db, db.transaction(force_rollback=True):
        version = _version(db)
        process, unit, variant = _process(db, version), _unit(db, version), _variant(db, version)
        run = _run(db, version, variant)
        result = db.execute(
            "INSERT INTO mobius.result (run_id,total_kg_co2e,quality_shares) "
            "VALUES (%s,1,'{}') RETURNING id",
            (run,),
        ).fetchone()[0]
        for statement, params, constraint in (
            (
                "UPDATE mobius.unit SET factor_to_reference='Infinity' WHERE id=%s",
                (unit,),
                "unit_factor_finite",
            ),
            (
                "INSERT INTO mobius.exchange (id,process_id,direction,flow_code,amount,unit_id) "
                "VALUES (gen_random_uuid(),%s,'output','fixture','NaN',%s)",
                (process, unit),
                "exchange_amount_finite",
            ),
            (
                "INSERT INTO mobius.vehicle_composition "
                "(variant_id,material_process_id,component,mass_kg,mass_high_kg,basis,origin) "
                "VALUES (%s,%s,'fixture',2,1,'measured','india')",
                (variant, process),
                "composition_mass_range",
            ),
            (
                "INSERT INTO mobius.result_stage (result_id,stage,kg_co2e) "
                "VALUES (%s,'use','-Infinity')",
                (result,),
                "stage_amount_finite",
            ),
        ):
            with pytest.raises(psycopg.errors.CheckViolation) as error, db.transaction():
                db.execute(statement, params)
            assert error.value.diag.constraint_name == constraint
