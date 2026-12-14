"""Unit and isolated PostgreSQL regression tests for canonical release & validation modes."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.compare_canonical_datasets import compare_datasets  # noqa: E402
from scripts.consolidate_canonical_release import (  # noqa: E402
    consolidate_release,
    validate_target_dsn,
)

from app.canonical_release import (  # noqa: E402
    CANONICAL_CATEGORIES,
    resolve_category_dataset_label,
)
from app.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.validation_modes import (  # noqa: E402
    SpecificationResolutionService,
    validate_variant_for_mode,
)


def _spec(
    code: str,
    value: float | None,
    *,
    evidence_class: str = "manufacturer_declared",
    evidence_grade: str = "exact_oem_declared",
    derivation_status: str = "not_derived",
    source_observation_status: str = "source_observation_verified",
    source_id: str | None = "src-1",
    locator: str | None = "p. 10",
    source_document_id: str | None = "doc-1",
    may_store_values: bool = True,
    may_transform_values: bool = True,
    may_redistribute_values: bool = True,
    citation_key: str = "oem-2026",
) -> dict:
    return {
        "code": code,
        "value": value,
        "unit_symbol": "kg",
        "evidence_class": evidence_class,
        "evidence_grade": evidence_grade,
        "derivation_status": derivation_status,
        "source_observation_status": source_observation_status,
        "source_id": source_id,
        "locator": locator,
        "source_document_id": source_document_id,
        "may_store_values": may_store_values,
        "may_transform_values": may_transform_values,
        "may_redistribute_values": may_redistribute_values,
        "citation_key": citation_key,
        "dataset_version": "test-dv",
        "variant_id": "var-1",
    }


def test_six_canonical_categories_constant() -> None:
    assert CANONICAL_CATEGORIES == ("2W", "3W", "CAR", "BUS", "LGV", "MHGV")


def test_documented_estimate_passes_hackathon_and_fails_publication() -> None:
    specs = [
        _spec(
            "kerb_weight_kg",
            1229.0,
            evidence_class="model_family_range",
            evidence_grade="model_family_range",
            derivation_status="derived",
            source_document_id=None,
            may_redistribute_values=False,
        ),
        _spec("arai_fuel_efficiency_kmpl", 17.44),
    ]
    hack_ok, hack_findings = validate_variant_for_mode(
        dataset_version="test-dv",
        variant_id="var-1",
        powertrain_code="ICE_PETROL",
        specs=specs,
        has_product_system=True,
        has_compatible_product_system=True,
        unresolved_composition=False,
        mass_balance_ok=True,
        boundary_ok=True,
        mandatory_codes=("kerb_weight_kg", "arai_fuel_efficiency_kmpl", "wheelbase_mm"),
        mode="HACKATHON",
    )
    assert hack_ok is True
    assert any(f.severity == "WARNING" and f.field == "kerb_weight_kg" for f in hack_findings)
    assert any(f.severity == "INFO" and f.field == "wheelbase_mm" for f in hack_findings)

    pub_ok, pub_findings = validate_variant_for_mode(
        dataset_version="test-dv",
        variant_id="var-1",
        powertrain_code="ICE_PETROL",
        specs=specs,
        has_product_system=True,
        has_compatible_product_system=True,
        unresolved_composition=False,
        mass_balance_ok=True,
        boundary_ok=True,
        mandatory_codes=("kerb_weight_kg", "arai_fuel_efficiency_kmpl", "wheelbase_mm"),
        mode="PUBLICATION",
    )
    assert pub_ok is False
    assert any(f.severity == "ERROR" and f.field == "kerb_weight_kg" for f in pub_findings)
    assert any(f.severity == "ERROR" and f.field == "wheelbase_mm" for f in pub_findings)


@pytest.mark.parametrize(
    ("kwargs", "expected_code"),
    [
        ({"has_product_system": False}, "MISSING_PRODUCT_SYSTEM"),
        ({"has_compatible_product_system": False}, "INCOMPATIBLE_PRODUCT_SYSTEM"),
        ({"unresolved_composition": True}, "CROSS_VERSION_COMPOSITION"),
        ({"mass_balance_ok": False}, "MASS_BALANCE"),
        ({"boundary_ok": False}, "BOUNDARY_MISMATCH"),
    ],
)
def test_hard_scientific_invariants_remain_blocking_in_hackathon_mode(
    kwargs: dict, expected_code: str
) -> None:
    base = {
        "dataset_version": "test-dv",
        "variant_id": "var-1",
        "powertrain_code": "BEV",
        "specs": [
            _spec("kerb_weight_kg", 1585.0),
            _spec("battery_capacity_kwh", 45.0),
            _spec("energy_consumption_wh_per_km", 140.0),
        ],
        "has_product_system": True,
        "has_compatible_product_system": True,
        "unresolved_composition": False,
        "mass_balance_ok": True,
        "boundary_ok": True,
        "mode": "HACKATHON",
    }
    base.update(kwargs)
    ok, findings = validate_variant_for_mode(**base)
    assert ok is False
    assert any(f.severity == "ERROR" and f.rule_code == expected_code for f in findings)


def test_missing_essential_and_negative_values_block_all_modes() -> None:
    for mode in ("HACKATHON", "RESEARCH", "PUBLICATION"):
        ok_missing, f_missing = validate_variant_for_mode(
            dataset_version="test-dv",
            variant_id="var-1",
            powertrain_code="BEV",
            specs=[_spec("kerb_weight_kg", 1585.0)],
            has_product_system=True,
            has_compatible_product_system=True,
            unresolved_composition=False,
            mass_balance_ok=True,
            boundary_ok=True,
            mode=mode,  # type: ignore[arg-type]
        )
        assert ok_missing is False
        assert any(f.rule_code == "MISSING_ESSENTIAL_SPEC" for f in f_missing)

        ok_neg, f_neg = validate_variant_for_mode(
            dataset_version="test-dv",
            variant_id="var-1",
            powertrain_code="ICE_PETROL",
            specs=[_spec("kerb_weight_kg", -10.0), _spec("arai_fuel_efficiency_kmpl", 17.0)],
            has_product_system=True,
            has_compatible_product_system=True,
            unresolved_composition=False,
            mass_balance_ok=True,
            boundary_ok=True,
            mode=mode,  # type: ignore[arg-type]
        )
        assert ok_neg is False
        assert any(f.rule_code == "NEGATIVE_SPEC_VALUE" for f in f_neg)


def test_conflicting_spec_evidence_is_reported_and_deterministic() -> None:
    c1 = _spec("kerb_weight_kg", 1585.0, citation_key="tata-manual-2026")
    c2 = _spec(
        "kerb_weight_kg",
        1600.0,
        evidence_class="engineering_estimate",
        evidence_grade="engineering_estimate",
        derivation_status="derived",
        citation_key="third-party-2026",
    )
    resolved, findings = SpecificationResolutionService.resolve_candidates(
        [c2, c1], mode="HACKATHON"
    )
    assert resolved["kerb_weight_kg"].value == 1585.0
    assert any(f.rule_code == "CONFLICTING_SPEC_EVIDENCE" for f in findings)


def test_restricted_source_cannot_become_publication_eligible() -> None:
    q = SpecificationResolutionService.qualify_spec(
        _spec("kerb_weight_kg", 1585.0, may_redistribute_values=False)
    )
    assert q.exact_variant_applicable is True
    assert q.redistribution_eligible is False
    assert q.publication_eligible is False
    assert q.effective_disposition == "restricted_evidence"


def test_consolidation_script_refuses_live_supabase_host() -> None:
    with pytest.raises(ValueError, match="Refusing live Supabase host"):
        validate_target_dsn(
            "postgresql://user:pw@aws-1-ap-northeast-2.pooler.supabase.com:5432/postgres",
            dry_run=True,
            confirm_disposable_db=False,
            allow_authorized_target=False,
        )


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="Requires isolated disposable PostgreSQL (MOBIUS_TEST_DATABASE=1)",
)
def test_canonical_release_postgres_lifecycle_and_endpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"]
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    try:
        with engine.begin() as conn:
            src = (
                conn.execute(
                    text(
                        "SELECT id, label FROM mobius.dataset_version "
                        "WHERE NOT is_synthetic LIMIT 1"
                    )
                )
                .mappings()
                .first()
            )
            if src is None:
                # Seed a minimal non-synthetic published dataset for isolated verification
                dv_id = uuid.uuid4()
                conn.execute(
                    text("""
                        INSERT INTO mobius.dataset_version(
                            id, label, status, is_synthetic, research_reference_only
                        ) VALUES (:id, 'canonical-test-base-v1', 'draft', false, false)
                    """),
                    {"id": dv_id},
                )
                src_label = "canonical-test-base-v1"
            else:
                dv_id = src["id"]
                src_label = src["label"]

            target_lbl = f"test-canon-ds-{uuid.uuid4().hex[:6]}"
            # Dry run
            dry = consolidate_release(
                conn,
                source_dataset_label=src_label,
                target_dataset_label=target_lbl,
                release_key="test-canonical-v1",
                release_label="Test Canonical v1",
                dry_run=True,
            )
            assert dry["dry_run"] is True

            # Apply twice -> idempotent
            for _ in range(2):
                applied = consolidate_release(
                    conn,
                    source_dataset_label=src_label,
                    target_dataset_label=target_lbl,
                    release_key="test-canonical-v1",
                    release_label="Test Canonical v1",
                    dry_run=False,
                )
                assert applied["dry_run"] is False

            # Unapproved candidate activation is rejected
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text("SELECT mobius.activate_canonical_release('test-canonical-v1', 'pytest')")
                )

            # Both approve and activate reject if any of the 6 categories is empty
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text("SELECT mobius.approve_canonical_release('test-canonical-v1', 'pytest')")
                )
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text("SELECT mobius.activate_canonical_release('test-canonical-v1', 'pytest')")
                )

            # Verify synthetic dataset cannot be activated
            synth_id = uuid.uuid4()
            rel_synth_id = uuid.uuid4()
            synth_label = f"synth-blocked-{synth_id.hex[:8]}"
            synth_rel_key = f"synth-blocked-rel-{rel_synth_id.hex[:8]}"
            conn.execute(
                text("""
                    INSERT INTO mobius.dataset_version(
                        id, label, status, is_synthetic, research_reference_only
                    ) VALUES (:id, :lbl, 'draft', true, false)
                """),
                {"id": synth_id, "lbl": synth_label},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.canonical_release(
                        id, release_key, label, release_role, dataset_version_id, is_active
                    ) VALUES (:rid, :rkey, 'Synth Blocked', 'synthetic', :dv, false)
                """),
                {"rid": rel_synth_id, "rkey": synth_rel_key, "dv": synth_id},
            )
            with pytest.raises(DBAPIError), conn.begin_nested():
                conn.execute(
                    text("SELECT mobius.activate_canonical_release(:rkey, 'pytest')"),
                    {"rkey": synth_rel_key},
                )

            # Audit query & comparison tool
            audit_rows = (
                conn.execute(
                    text("SELECT * FROM mobius.operational_readiness_audit('test-canonical-v1')")
                )
                .mappings()
                .all()
            )
            assert len(audit_rows) == 6
            cmp_res = compare_datasets(conn, old_label=src_label, new_label=src_label)
            assert cmp_res["model_hash_changes"] == []

            # Feature flag disabled -> None
            get_settings.cache_clear()
            monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_ENABLED", "false")
            assert resolve_category_dataset_label(conn, category="CAR") is None

            # Feature flag enabled -> resolves active release
            get_settings.cache_clear()
            monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_ENABLED", "true")
            monkeypatch.setenv("MOBIUS_CANONICAL_RELEASE_KEY", "test-canonical-v1")
            assert resolve_category_dataset_label(conn, category="CAR") == target_lbl

        # API endpoint check (after transaction committed)
        monkeypatch.setenv("MOBIUS_DATABASE_URL", sa_url)
        get_settings.cache_clear()
        with TestClient(create_app()) as client:
            r_cat = client.get("/api/v1/categories")
            assert r_cat.status_code == 200
            codes = [item["code"] for item in r_cat.json()]
            assert codes == ["2W", "3W", "CAR", "BUS", "LGV", "MHGV"]

            r_rel = client.get("/api/v1/canonical-release")
            assert r_rel.status_code == 200
            assert r_rel.json()["active_release"]["release_key"] == "test-canonical-v1"

            r_aud = client.get("/api/v1/audit/canonical?mode=HACKATHON")
            assert r_aud.status_code == 403
    finally:
        get_settings.cache_clear()
        engine.dispose()


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="Requires isolated disposable PostgreSQL (MOBIUS_TEST_DATABASE=1)",
)
def test_canonical_hardening_discovery_conflicts_approval_and_privileges() -> None:
    from scripts.consolidate_canonical_release import discover_eligible_source_datasets

    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"]
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    try:
        with engine.begin() as conn:
            # Automatic discovery without explicit source labels must never fail on ambiguous id
            # and must exclude canonical targets and synthetic datasets
            discovered = discover_eligible_source_datasets(conn)
            canon_targets = set(
                conn.execute(
                    text("SELECT dataset_version_id FROM mobius.canonical_release")
                ).scalars()
            )
            assert all(d["id"] not in canon_targets for d in discovered)

        # Non-superuser runtime role must NOT be able to execute approve/activate
        rt_dsn = os.environ.get("MOBIUS_RUNTIME_DATABASE_URL")
        if rt_dsn:
            rt_sa = (
                "postgresql+psycopg://" + rt_dsn[len("postgresql://") :]
                if rt_dsn.startswith("postgresql://")
                else rt_dsn
            )
            rt_engine = create_engine(rt_sa)
            try:
                with rt_engine.begin() as rconn:
                    with pytest.raises(DBAPIError), rconn.begin_nested():
                        rconn.execute(
                            text(
                                "SELECT mobius.approve_canonical_release('test-canonical-v1', 'rt')"
                            )
                        )
                    with pytest.raises(DBAPIError), rconn.begin_nested():
                        rconn.execute(
                            text(
                                "SELECT mobius.activate_canonical_release("
                                "'test-canonical-v1', 'rt')"
                            )
                        )
            finally:
                rt_engine.dispose()
    finally:
        engine.dispose()


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="Requires isolated disposable PostgreSQL (MOBIUS_TEST_DATABASE=1)",
)
def test_scientific_process_conflict_preservation_and_approval_block() -> None:
    from scripts.consolidate_canonical_release import consolidate_multi_dataset_release

    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"]
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    uid_hex = uuid.uuid4().hex[:6]
    lbl_1 = f"proc-src-1-{uid_hex}"
    lbl_2 = f"proc-src-2-{uid_hex}"
    tgt_lbl = f"proc-tgt-{uid_hex}"
    rel_key = f"proc-rel-{uid_hex}"
    try:
        with engine.begin() as conn:
            dv1, dv2 = uuid.uuid4(), uuid.uuid4()
            for dv_id, lbl in ((dv1, lbl_1), (dv2, lbl_2)):
                conn.execute(
                    text(
                        "INSERT INTO mobius.dataset_version("
                        "id, label, status, is_synthetic, research_reference_only) "
                        "VALUES (:id, :lbl, 'draft', false, false)"
                    ),
                    {"id": dv_id, "lbl": lbl},
                )
                uf_id, u_id, pid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
                conn.execute(
                    text(
                        "INSERT INTO mobius.unit_family("
                        "id, dataset_version_id, code, reference_unit) "
                        "VALUES (:id, :dv, 'mass', 'kg')"
                    ),
                    {"id": uf_id, "dv": dv_id},
                )
                conn.execute(
                    text(
                        "INSERT INTO mobius.unit("
                        "id, dataset_version_id, family_id, symbol, factor_to_reference) "
                        "VALUES (:id, :dv, :fid, 'kg', 1.0)"
                    ),
                    {"id": u_id, "dv": dv_id, "fid": uf_id},
                )
                conn.execute(
                    text("""
                        INSERT INTO mobius.process(
                            id, dataset_version_id, code, name, stage, boundary, gas_basis,
                            embeds_electricity, geography, reference_year, source_type,
                            verification, origin, origin_geography, origin_year, transformation,
                            estimation_basis, publication_status
                        ) VALUES (
                            :id, :dv, 'shared-steel', 'Shared Steel', 'materials', 'cradle_to_gate',
                            'co2', false, 'IN', 2026, 'industry', 'verified', 'india', 'IN', 2026,
                            'none', 'measured', 'draft'
                        )
                    """),
                    {"id": pid, "dv": dv_id},
                )
                amt = 2.0 if dv_id == dv1 else 3.5
                conn.execute(
                    text("""
                        INSERT INTO mobius.exchange(
                            id, process_id, direction, flow_code, is_reference, is_elementary,
                            amount, unit_id
                        ) VALUES (:id, :pid, 'output', 'co2_fossil_air', false, true, :amt, :uid)
                    """),
                    {"id": uuid.uuid4(), "pid": pid, "amt": amt, "uid": u_id},
                )

            out = consolidate_multi_dataset_release(
                conn,
                source_dataset_labels=[lbl_1, lbl_2],
                target_dataset_label=tgt_lbl,
                release_key=rel_key,
                release_label="Process Conflict Release",
                dry_run=False,
            )
            assert any(c["type"] == "PROCESS_CONFLICT" for c in out["conflicts"])
            cand_dv = uuid.UUID(out["target_dataset_id"])
            proc_codes = set(
                conn.execute(
                    text("SELECT code FROM mobius.process WHERE dataset_version_id = :dv"),
                    {"dv": cand_dv},
                ).scalars()
            )
            assert "shared-steel" in proc_codes
            assert any(c.startswith("shared-steel__src_") for c in proc_codes)

            # Unresolved material conflict must block approve_canonical_release
            with (
                pytest.raises(DBAPIError, match="unresolved material consolidation conflicts"),
                conn.begin_nested(),
            ):
                conn.execute(
                    text("SELECT mobius.approve_canonical_release(:rk, 'pytest')"), {"rk": rel_key}
                )
    finally:
        engine.dispose()


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="Requires isolated disposable PostgreSQL (MOBIUS_TEST_DATABASE=1)",
)
def test_canonical_release_content_hash_covers_all_domains() -> None:
    """Verify release-level SHA-256 covers parameters, rights, applicability, and specs."""
    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"]
    sa_url = (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )
    engine = create_engine(sa_url)
    uid_hex = uuid.uuid4().hex[:6]
    rel_key = f"hash-rel-{uid_hex}"
    dv_id = uuid.uuid4()
    rel_id = uuid.uuid4()
    lic_id = uuid.uuid4()
    src_id = uuid.uuid4()
    vid = uuid.uuid4()
    pid = uuid.uuid4()
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO mobius.licence("
                    "id, code, original_licence, may_store_values, may_transform_values, "
                    "may_redistribute_values, may_redistribute_documents, attribution, reviewed_on"
                    ") VALUES (:id, :c, 'CC-BY-4.0', true, true, true, true, 'Test', CURRENT_DATE)"
                ),
                {"id": lic_id, "c": f"LIC-{uid_hex}"},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.source(id, citation_key, title, publisher, source_type, "
                    "licence_id) VALUES (:id, :ck, 'Title', 'Pub', 'peer_reviewed', :lid)"
                ),
                {"id": src_id, "ck": f"src-{uid_hex}", "lid": lic_id},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.dataset_version("
                    "id, label, status, is_synthetic, research_reference_only) "
                    "VALUES (:id, :lbl, 'draft', false, false)"
                ),
                {"id": dv_id, "lbl": f"hash-dv-{uid_hex}"},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.canonical_release("
                    "id, release_key, label, release_role, dataset_version_id, is_active) "
                    "VALUES (:id, :rk, 'Hash Test', 'candidate', :dv, false)"
                ),
                {"id": rel_id, "rk": rel_key, "dv": dv_id},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.canonical_release_category("
                    "release_id, segment_code, dataset_version_id) VALUES (:rid, 'CAR', :dv)"
                ),
                {"rid": rel_id, "dv": dv_id},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.vehicle_variant(
                        id, dataset_version_id, subcategory_code, powertrain_code,
                        make, model, variant, model_year, kerb_weight_kg, source_id
                    ) VALUES (
                        :id, :dv, 'CAR_HATCHBACK', 'BEV', 'Test', 'HashCar', 'Base',
                        2025, 1200.0, :sid
                    )
                """),
                {"id": vid, "dv": dv_id, "sid": src_id},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.parameter(
                        id, dataset_version_id, code, description, unit_symbol,
                        base_value, low_value, high_value, source_id, locator,
                        publication_status, verification
                    ) VALUES (
                        :id, :dv, 'grid_ef', 'Grid EF', 'kg CO2/kWh',
                        0.675, 0.5, 0.8, :sid, 'p. 1', 'draft', 'verified'
                    )
                """),
                {"id": pid, "dv": dv_id, "sid": src_id},
            )
            # Seed unit family, unit, material process, provider process, exchanges,
            # composition, spec, and source_document to test full-record hash sensitivity.
            uf_id, u_id = uuid.uuid4(), uuid.uuid4()
            proc_id, prov_proc_id, prov_proc_2_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            ex_id, prov_ex_id = uuid.uuid4(), uuid.uuid4()
            comp_id, spec_id = uuid.uuid4(), uuid.uuid4()
            doc_id = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO mobius.unit_family("
                    "id, dataset_version_id, code, reference_unit) "
                    "VALUES (:id, :dv, 'mass', 'kg')"
                ),
                {"id": uf_id, "dv": dv_id},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.unit("
                    "id, dataset_version_id, family_id, symbol, factor_to_reference) "
                    "VALUES (:id, :dv, :fid, 'kg', 1.0)"
                ),
                {"id": u_id, "dv": dv_id, "fid": uf_id},
            )
            for pid_row, p_dv, p_code in (
                (prov_proc_id, dv_id, f"prov-steel-{uid_hex}"),
                (prov_proc_2_id, dv_id, f"prov-steel-2-{uid_hex}"),
                (proc_id, dv_id, f"mat-steel-{uid_hex}"),
            ):
                conn.execute(
                    text("""
                        INSERT INTO mobius.process(
                            id, dataset_version_id, code, name, stage, boundary, gas_basis,
                            embeds_electricity, geography, reference_year, source_type,
                            verification, origin, origin_geography, origin_year, transformation,
                            estimation_basis, publication_status
                        ) VALUES (
                            :id, :dv, :code, :code, 'materials', 'cradle_to_gate',
                            'co2', false, 'IN', 2026, 'industry', 'verified', 'india', 'IN', 2026,
                            'none', 'measured', 'draft'
                        )
                    """),
                    {"id": pid_row, "dv": p_dv, "code": p_code},
                )
            conn.execute(
                text("""
                    INSERT INTO mobius.exchange(
                        id, process_id, direction, flow_code, is_reference, is_elementary,
                        amount, unit_id
                    ) VALUES (:id, :pid, 'output', 'co2_fossil_air', false, true, 2.5, :uid)
                """),
                {"id": prov_ex_id, "pid": prov_proc_id, "uid": u_id},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.exchange(
                        id, process_id, direction, flow_code, is_reference, is_elementary,
                        amount, unit_id, provider_id
                    ) VALUES (:id, :pid, 'input', 'steel_feed', false, false, 1.0, :uid, :prov)
                """),
                {"id": ex_id, "pid": proc_id, "uid": u_id, "prov": prov_proc_id},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.vehicle_composition(
                        id, variant_id, material_process_id, component, mass_kg,
                        basis, origin, method_note, source_id
                    ) VALUES (
                        :id, :vid, :mpid, 'steel_body', 1200.0,
                        'estimated', 'india', 'Initial composition note', :sid
                    )
                """),
                {"id": comp_id, "vid": vid, "mpid": proc_id, "sid": src_id},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.vehicle_specification(
                        id, variant_id, code, value, unit_symbol, source_id, locator,
                        evidence_class, source_observation_status, derivation_status,
                        evidence_grade, quality
                    ) VALUES (
                        :id, :vid, 'kerb_weight_kg', 1200.0, 'kg', :sid, 'p. 4',
                        'manufacturer_declared', 'source_observation_verified',
                        'derivation_verified', 'exact_oem_declared',
                        '{"verification": "verified"}'::jsonb
                    )
                """),
                {"id": spec_id, "vid": vid, "sid": src_id},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.source_document(
                        id, source_id, sha256, storage_path, media_type
                    ) VALUES (:id, :sid, :sha, 'sources/test.pdf', 'application/pdf')
                """),
                {"id": doc_id, "sid": src_id, "sha": "a" * 64},
            )
            conn.execute(
                text("""
                    INSERT INTO mobius.source_document_link(
                        source_id, source_document_id, association_kind, note
                    )
                    VALUES (:sid, :did, 'primary_owned', 'Primary doc')
                """),
                {"sid": src_id, "did": doc_id},
            )

            h0 = conn.execute(
                text("SELECT mobius.canonical_release_content_sha256(:rid)"), {"rid": rel_id}
            ).scalar_one()
            assert len(h0) == 64

            mutations = [
                (
                    "numerical parameter",
                    "UPDATE mobius.parameter SET base_value = 0.700 WHERE id = :id",
                    {"id": pid},
                ),
                (
                    "source licence rights",
                    "UPDATE mobius.licence SET may_redistribute_values = false WHERE id = :id",
                    {"id": lic_id},
                ),
                (
                    "vehicle identity",
                    "UPDATE mobius.vehicle_variant SET model = 'HashCarV2' WHERE id = :id",
                    {"id": vid},
                ),
                (
                    "actual lifecycle exchange",
                    "UPDATE mobius.exchange SET amount = 1.25 WHERE id = :id",
                    {"id": ex_id},
                ),
                (
                    "recursive provider-linked process exchange",
                    "UPDATE mobius.exchange SET amount = 3.1 WHERE id = :id",
                    {"id": prov_ex_id},
                ),
                (
                    "provider link",
                    "UPDATE mobius.exchange SET provider_id = :prov2 WHERE id = :id",
                    {"id": ex_id, "prov2": prov_proc_2_id},
                ),
                (
                    "composition provenance",
                    "UPDATE mobius.vehicle_composition SET method_note = 'Updated note' "
                    "WHERE id = :id",
                    {"id": comp_id},
                ),
                (
                    "specification quality",
                    "UPDATE mobius.vehicle_specification "
                    'SET quality = \'{"verification": "provisional"}\'::jsonb WHERE id = :id',
                    {"id": spec_id},
                ),
                (
                    "unit conversion",
                    "UPDATE mobius.unit SET factor_to_reference = 1.001 WHERE id = :id",
                    {"id": u_id},
                ),
                (
                    "source-document association",
                    "UPDATE mobius.source_document_link "
                    "SET association_kind = 'shared_identical_edition' "
                    "WHERE source_id = :sid AND source_document_id = :did",
                    {"sid": src_id, "did": doc_id},
                ),
            ]
            prev = h0
            for label, sql, params in mutations:
                conn.execute(text(sql), params)
                nxt = conn.execute(
                    text("SELECT mobius.canonical_release_content_sha256(:rid)"), {"rid": rel_id}
                ).scalar_one()
                assert nxt != prev, f"Release hash did not change on {label} mutation"
                prev = nxt
            conn.rollback()
    finally:
        engine.dispose()
