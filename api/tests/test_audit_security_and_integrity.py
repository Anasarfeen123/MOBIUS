"""Independent audit security, tornado cache disclosure, factor-set, and /health checks."""

from __future__ import annotations

import os
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import execution as execution_module
from app.config import get_settings
from app.engine.numpy_solver import NumpyEngine
from app.engine_adapter import ProductionNumpyAdapter
from app.execution import ExecutionService
from app.main import create_app
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5
from app.routers import health as health_router
from app.routers.analysis import _TORNADO_CACHE
from tests import test_track3_hardening as _hardening_mod
from tests.production_fixture import METHOD, TEST_FACTOR_SET, seed_production

pytestmark = pytest.mark.db


def _scenario(label: str) -> dict[str, object]:
    return {
        "dataset_version": label,
        "lifetime_km": 150000,
        "years": 10,
        "grid_scenario": "constant",
        "blend": "E0",
        "full_chain": False,
        "occupancy": 1,
        "battery_replacement": 0,
        "cell_country": "IN",
        "overrides": {},
        "user_assumptions": [],
    }


def _wait_run(client: TestClient, run_id: str, headers: dict[str, str] | None = None) -> dict:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        res = client.get(f"/api/v1/runs/{run_id}", headers=headers or {})
        assert res.status_code == 200, res.text
        data = res.json()
        if data["status"] in {"succeeded", "failed"}:
            return data
        time.sleep(0.05)
    pytest.fail(f"run {run_id} did not finish")


def _add_draft_petrol_variant(db: object, draft_dataset_id: object, dst_label: str) -> object:
    petrol_vid = mobius_uuid5(f"draft-petrol:{dst_label}")
    src_id = mobius_uuid5(f"draft-src:{dst_label}")
    db.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO mobius.vehicle_variant "
            "(id, dataset_version_id, subcategory_code, powertrain_code, model, variant, "
            "model_year, kerb_weight_kg, use_profile, make, source_id, source_locator) "
            "VALUES (:id, :v, 'CAR_COMPACT_SUV', 'ICE_PETROL', 'Draft Petrol', 'pinned', 2026, "
            "1000, 'private_mixed', 'Test', :s, 'draft variant')"
        ),
        {"id": petrol_vid, "v": draft_dataset_id, "s": src_id},
    )
    qual = (
        '{"source_type":"team","verification":"verified","origin":"india",'
        '"transformation":"none","estimation_basis":"measured","publication_status":"draft"}'
    )
    for code, val, unit in (
        ("kerb_weight_kg", 1000, "kg"),
        ("arai_fuel_efficiency_kmpl", 15, "km/L"),
    ):
        db.execute(  # type: ignore[attr-defined]
            text(
                "INSERT INTO mobius.vehicle_specification "
                "(variant_id, code, value, unit_symbol, source_id, locator, quality, "
                "evidence_class, source_observation_status, derivation_status, "
                "evidence_grade, legacy_classification_exempt) "
                "VALUES (:v, :c, :val, :u, :s, 'draft spec', CAST(:q AS jsonb), "
                "'measured', 'source_observation_verified', 'not_derived', "
                "'exact_oem_measurement', false)"
            ),
            {"v": petrol_vid, "c": code, "val": val, "u": unit, "s": src_id, "q": qual},
        )
    steel_id = db.execute(  # type: ignore[attr-defined]
        text("SELECT id FROM mobius.process WHERE dataset_version_id = :v AND code = 'steel'"),
        {"v": draft_dataset_id},
    ).scalar_one()
    db.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO mobius.vehicle_composition "
            "(variant_id, material_process_id, component, mass_kg, basis, origin, "
            "source_id, locator) "
            "VALUES (:v, :p, 'glider steel', 1000, 'measured', 'india', :s, 'draft comp')"
        ),
        {"v": petrol_vid, "p": steel_id, "s": src_id},
    )
    pinned_hash = model_content_hash(load_product_system(db, draft_dataset_id, "vehicle-petrol"))  # type: ignore[arg-type]
    db.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO mobius.vehicle_product_system "
            "(variant_id, engine, engine_version, model_ref, boundary, "
            "characterisation, synthetic, model_content_sha256) "
            "VALUES (:v, 'numpy-fallback', :ev, 'vehicle-petrol', 'cradle_to_grave', "
            ":m, false, :h)"
        ),
        {"v": petrol_vid, "ev": NumpyEngine().version, "m": METHOD, "h": pinned_hash},
    )
    return petrol_vid


def test_internal_access_auth_tornado_cache_and_scenario_classification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    src_label = f"test-audit-src-{uuid4()}"
    draft_label = f"draft-audit-sec-{uuid4()}"
    engine = create_engine(url)
    with engine.begin() as db:
        seed_production(db, src_label)
        draft = _hardening_mod.TestTrack3DatabaseHardening._clone_draft(
            db, src_label, draft_label, redistributable=False
        )
        petrol_id = _add_draft_petrol_variant(db, draft["dataset_id"], draft_label)

    # Draft internal educational dataset triggers internal_research_scenario!
    monkeypatch.setattr(
        execution_module,
        "load_characterisation",
        lambda **_kwargs: {METHOD: TEST_FACTOR_SET},
    )
    token = "audit-secret-token-2026"
    adapter = ProductionNumpyAdapter(
        approved_methods=(METHOD,),
        approved_factor_sets={METHOD: TEST_FACTOR_SET},
    )
    service = ExecutionService(
        engine,
        adapter,
        timeout_s=10,
        poll_s=0.02,
        allow_internal_educational_use=True,
        internal_access_token=token,
    )
    auth_headers = {"X-Mobius-Internal-Token": token}
    try:
        _TORNADO_CACHE.clear()
        with TestClient(create_app(service)) as client:
            # Unauthorized caller checks
            unauth_health = client.get("/health")
            assert unauth_health.status_code == 200
            h_unauth = unauth_health.json()
            assert h_unauth["internal_calculation_configured"] is True
            assert h_unauth["internal_access_authorized"] is False
            assert h_unauth["internal_calculation_executable"] is False

            versions_unauth = client.get("/api/v1/dataset-versions")
            assert versions_unauth.status_code == 200
            assert draft_label not in {item["label"] for item in versions_unauth.json()}

            for bad_headers in (
                {},
                {"X-Mobius-Internal-Token": "wrong"},
                {"X-Forwarded-For": "203.0.113.10"},
            ):
                assert (
                    client.get(
                        "/api/v1/variants",
                        params={"dataset_version": draft_label},
                        headers=bad_headers,
                    ).status_code
                    == 403
                )
                assert (
                    client.get(
                        "/api/v1/parameters",
                        params={"dataset_version": draft_label},
                        headers=bad_headers,
                    ).status_code
                    == 403
                )
                assert (
                    client.get(
                        f"/api/v1/variants/{draft['variant_id']}/coverage",
                        headers=bad_headers,
                    ).status_code
                    == 403
                )

            # Authorized caller runs BEV + ICE research pair
            auth_health = client.get("/health", headers=auth_headers).json()
            assert auth_health["internal_access_authorized"] is True
            assert auth_health["internal_calculation_executable"] is True

            versions_auth = client.get("/api/v1/dataset-versions", headers=auth_headers)
            assert draft_label in {item["label"] for item in versions_auth.json()}

            ev_req = client.post(
                "/api/v1/runs",
                json={"variant_id": str(draft["variant_id"]), "scenario": _scenario(draft_label)},
                headers=auth_headers,
            )
            assert ev_req.status_code == 202, ev_req.text
            ice_req = client.post(
                "/api/v1/runs",
                json={"variant_id": str(petrol_id), "scenario": _scenario(draft_label)},
                headers=auth_headers,
            )
            assert ice_req.status_code == 202, ice_req.text
            ev_run = _wait_run(client, ev_req.json()["id"], auth_headers)
            ice_run = _wait_run(client, ice_req.json()["id"], auth_headers)
            assert ev_run["status"] == "succeeded", ev_run
            assert ice_run["status"] == "succeeded", ice_run

            ev_res = client.get(f"/api/v1/runs/{ev_run['id']}/results", headers=auth_headers)
            assert ev_res.status_code == 200
            ev_payload = ev_res.json()
            assert ev_payload["disclosure_scope"] == "internal_educational"
            assert ev_payload["research_scenario"] is True
            assert ev_payload["scenario_classification"] == "internal_research_scenario"
            assert len(ev_payload["limitations"]) >= 1

            comp_ok = client.post(
                "/api/v1/comparisons",
                json={"run_ids": [ev_run["id"], ice_run["id"]]},
                headers=auth_headers,
            )
            assert comp_ok.status_code == 200
            assert comp_ok.json()["research_scenario"] is True
            assert comp_ok.json()["scenario_classification"] == "internal_research_scenario"
            assert len(comp_ok.json()["limitations"]) >= 1

            # Warm _TORNADO_CACHE with authorized request
            sens_ok = client.post(
                "/api/v1/sensitivity/tornado",
                json={"run_ids": [ev_run["id"], ice_run["id"]]},
                headers=auth_headers,
            )
            assert sens_ok.status_code == 200, sens_ok.text
            assert sens_ok.json()["research_scenario"] is True
            assert sens_ok.json()["scenario_classification"] == "internal_research_scenario"

            # Unauthorized clients STILL get 403 on ALL endpoints including warmed tornado!
            for bad_headers in (
                {},
                {"X-Mobius-Internal-Token": "wrong"},
                {"X-Forwarded-For": "198.51.100.7"},
            ):
                assert (
                    client.post(
                        "/api/v1/runs",
                        json={
                            "variant_id": str(draft["variant_id"]),
                            "scenario": _scenario(draft_label),
                        },
                        headers=bad_headers,
                    ).status_code
                    == 403
                )
                assert (
                    client.get(f"/api/v1/runs/{ev_run['id']}", headers=bad_headers).status_code
                    == 403
                )
                assert (
                    client.get(
                        f"/api/v1/runs/{ev_run['id']}/snapshot", headers=bad_headers
                    ).status_code
                    == 403
                )
                assert (
                    client.get(
                        f"/api/v1/runs/{ev_run['id']}/results", headers=bad_headers
                    ).status_code
                    == 403
                )
                assert (
                    client.post(
                        f"/api/v1/runs/{ev_run['id']}/rerun", headers=bad_headers
                    ).status_code
                    == 403
                )
                assert (
                    client.post(
                        "/api/v1/comparisons",
                        json={"run_ids": [ev_run["id"], ice_run["id"]]},
                        headers=bad_headers,
                    ).status_code
                    == 403
                )
                sens_denied = client.post(
                    "/api/v1/sensitivity/tornado",
                    json={"run_ids": [ev_run["id"], ice_run["id"]]},
                    headers=bad_headers,
                )
                assert sens_denied.status_code == 403
                assert sens_denied.json()["error"]["code"] == "INTERNAL_ACCESS_DENIED"

        # Loopback-only mode without configured token still blocks X-Forwarded-For remote proxies
        loopback_only_service = ExecutionService(
            engine,
            adapter,
            timeout_s=10,
            poll_s=0.02,
            allow_internal_educational_use=True,
            internal_access_token=None,
        )
        with TestClient(create_app(loopback_only_service)) as loopback_client:
            assert (
                loopback_client.get(
                    f"/api/v1/runs/{ev_run['id']}/results",
                    headers={"X-Forwarded-For": "203.0.113.42"},
                ).status_code
                == 403
            )
            assert loopback_client.get(f"/api/v1/runs/{ev_run['id']}/results").status_code == 200
    finally:
        _TORNADO_CACHE.clear()
        engine.dispose()


def test_comparison_rejects_mismatched_characterisation_set_even_with_same_method(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    label = f"test-audit-fs-{uuid4()}"
    engine = create_engine(url)
    with engine.begin() as db:
        ids = seed_production(db, label)
    try:
        monkeypatch.setattr(
            execution_module, "load_characterisation", lambda **_kwargs: {METHOD: TEST_FACTOR_SET}
        )
        adapter_v1 = ProductionNumpyAdapter(
            approved_methods=(METHOD,),
            approved_factor_sets={METHOD: TEST_FACTOR_SET},
        )
        with TestClient(
            create_app(ExecutionService(engine, adapter_v1, timeout_s=10, poll_s=0.02))
        ) as c1:
            ev_req = c1.post(
                "/api/v1/runs",
                json={"variant_id": str(ids["pinned"]), "scenario": _scenario(label)},
            )
            ev_run = _wait_run(c1, ev_req.json()["id"])
            assert ev_run["status"] == "succeeded", ev_run

        altered_fs = {**TEST_FACTOR_SET, "version": "modified-gwp-v2"}
        monkeypatch.setattr(
            execution_module, "load_characterisation", lambda **_kwargs: {METHOD: altered_fs}
        )
        adapter_v2 = ProductionNumpyAdapter(
            approved_methods=(METHOD,),
            approved_factor_sets={METHOD: altered_fs},
        )
        with TestClient(
            create_app(ExecutionService(engine, adapter_v2, timeout_s=10, poll_s=0.02))
        ) as c2:
            ice_req = c2.post(
                "/api/v1/runs",
                json={"variant_id": str(ids["petrol"]), "scenario": _scenario(label)},
            )
            ice_run = _wait_run(c2, ice_req.json()["id"])
            assert ice_run["status"] == "succeeded", ice_run

            comp = c2.post(
                "/api/v1/comparisons",
                json={"run_ids": [ev_run["id"], ice_run["id"]]},
            )
            assert comp.status_code == 409
            assert comp.json()["error"]["code"] == "NOT_COMPARABLE"
            assert "characterisation_set differs" in comp.json()["error"]["details"]["reasons"]
    finally:
        engine.dispose()


def test_health_validates_pin_hashes_and_requires_approved_toml(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    src_label = f"test-audit-health-src-{uuid4()}"
    dst_label = f"test-audit-health-dst-{uuid4()}"
    custom_engine_version = f"health-pin-test-{uuid4().hex[:8]}"
    engine = create_engine(url)
    with engine.begin() as db:
        seed_production(db, src_label)
        draft = _hardening_mod.TestTrack3DatabaseHardening._clone_draft(
            db, src_label, dst_label, redistributable=True
        )
        # Corrupt pin BEFORE publishing so immutability trigger allows draft mutation.
        db.execute(
            text("""
                UPDATE mobius.vehicle_product_system
                SET model_content_sha256 = :bad_sha,
                    engine_version = :ev
                WHERE variant_id = :v
            """),
            {"v": draft["variant_id"], "ev": custom_engine_version, "bad_sha": "0" * 64},
        )
        db.execute(
            text("UPDATE mobius.dataset_version SET status = 'published' WHERE id = :d"),
            {"d": draft["dataset_id"]},
        )

    try:
        # 1) Even with adapter approved_methods, empty toml => method_approved False
        monkeypatch.setattr(execution_module, "load_characterisation", lambda **_kwargs: {})
        mem_adapter = ProductionNumpyAdapter(
            approved_methods=(METHOD,),
            approved_factor_sets={METHOD: TEST_FACTOR_SET},
            version=custom_engine_version,
        )
        with TestClient(create_app(ExecutionService(engine, mem_adapter))) as client:
            h1 = client.get("/health").json()
            assert h1["method_approved"] is False
            assert h1["production_executable"] is False
            assert h1["valid_product_systems_available"] is False
            assert h1["pinned_product_system_available"] is False
            assert any("characterisation.toml" in b for b in h1["production_blockers"])

        # 2) With approved characterisation mocked, corrupted hash STILL marks pin invalid
        monkeypatch.setattr(
            execution_module, "load_characterisation", lambda **_kwargs: {METHOD: TEST_FACTOR_SET}
        )
        with TestClient(create_app(ExecutionService(engine, mem_adapter))) as client:
            h2 = client.get("/health").json()
            assert h2["method_approved"] is True
            assert h2["valid_product_systems_available"] is False
            assert h2["pinned_product_system_available"] is False
            assert h2["production_executable"] is False
            assert any("Pinned hash mismatch" in b for b in h2["production_blockers"])

        token = "internal-research-health-test"
        monkeypatch.setattr(execution_module, "load_characterisation", lambda: {})
        monkeypatch.setattr(
            health_router,
            "load_research_characterisation",
            lambda: {"RESEARCH-ONLY": TEST_FACTOR_SET},
        )
        monkeypatch.setattr(
            health_router, "_data_status", lambda *_args, **_kwargs: (False, False, True, [], [])
        )
        # Without allow_research_characterisation=True, internal research calculations stay blocked.
        unopted_service = ExecutionService(
            engine,
            mem_adapter,
            allow_internal_educational_use=True,
            allow_research_characterisation=False,
            internal_access_token=token,
        )
        with TestClient(
            create_app(unopted_service), headers={"X-Mobius-Internal-Token": token}
        ) as client:
            unopted_health = client.get("/health").json()
            assert unopted_health["method_approved"] is False
            assert unopted_health["research_characterisation_enabled"] is False
            assert unopted_health["internal_calculation_executable"] is False
            assert unopted_health["production_executable"] is False

        research_adapter = ProductionNumpyAdapter(
            approved_methods=(),
            approved_factor_sets={},
            research_factor_sets={"RESEARCH-ONLY": TEST_FACTOR_SET},
        )
        internal_service = ExecutionService(
            engine,
            research_adapter,
            allow_internal_educational_use=True,
            allow_research_characterisation=True,
            internal_access_token=token,
        )
        with TestClient(
            create_app(internal_service), headers={"X-Mobius-Internal-Token": token}
        ) as client:
            internal_health = client.get("/health").json()
            assert internal_health["method_approved"] is False
            assert internal_health["research_characterisation_enabled"] is True
            assert internal_health["internal_calculation_executable"] is True
            assert internal_health["production_executable"] is False
    finally:
        engine.dispose()


def test_disabled_internal_mode_blocks_draft_and_ref_datasets_and_refuses_ref_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Draft and reference data stay blocked when internal mode is disabled and never execute."""
    url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE_URL to test against isolated mobius_test")
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    src_label = f"test-ref-src-{uuid4()}"
    draft_label = f"test-ref-draft-{uuid4()}"
    ref_label = f"test-ref-only-{uuid4()}"
    engine = create_engine(url)
    with engine.begin() as db:
        seed_production(db, src_label)
        draft = _hardening_mod.TestTrack3DatabaseHardening._clone_draft(
            db, src_label, draft_label, redistributable=False
        )
        ref_ds_id = mobius_uuid5(f"ref-ds:{ref_label}")
        ref_src_id = db.execute(text("SELECT id FROM mobius.source LIMIT 1")).scalar_one()
        db.execute(
            text(
                "INSERT INTO mobius.dataset_version "
                "(id, label, is_synthetic, research_reference_only, change_log) "
                "VALUES (:id, :l, false, true, 'Reference-only test')"
            ),
            {"id": ref_ds_id, "l": ref_label},
        )
        db.execute(
            text(
                "INSERT INTO mobius.parameter "
                "(dataset_version_id, code, description, unit_symbol, base_value, "
                "source_id, locator, verification, source_type, origin, "
                "transformation, estimation_basis) "
                "VALUES (:v, 'eta_chg', 'Ref efficiency', 'fraction', 0.87, :s, 'ref p1', "
                "'verified', 'team', 'india', 'none', 'measured')"
            ),
            {"v": ref_ds_id, "s": ref_src_id},
        )

    try:
        monkeypatch.setattr(
            execution_module, "load_characterisation", lambda: {METHOD: TEST_FACTOR_SET}
        )
        adapter = ProductionNumpyAdapter(
            approved_methods=(METHOD,),
            approved_factor_sets={METHOD: TEST_FACTOR_SET},
        )
        # 1) When allow_internal_educational_use=False, draft and reference-only stay blocked.
        disabled_service = ExecutionService(
            engine,
            adapter,
            allow_internal_educational_use=False,
            allow_research_characterisation=False,
        )
        with TestClient(create_app(disabled_service)) as client:
            unauth_versions = client.get("/api/v1/dataset-versions").json()
            assert {v["label"] for v in unauth_versions} & {draft_label, ref_label} == set()
            assert all(
                v["status"] == "published" and not v.get("research_reference_only")
                for v in unauth_versions
            )
            assert (
                client.get("/api/v1/variants", params={"dataset_version": draft_label}).status_code
                == 403
            )
            assert (
                client.get("/api/v1/variants", params={"dataset_version": ref_label}).status_code
                == 403
            )
            assert (
                client.get(
                    "/api/v1/parameters", params={"dataset_version": draft_label}
                ).status_code
                == 403
            )
            assert (
                client.get("/api/v1/parameters", params={"dataset_version": ref_label}).status_code
                == 403
            )
            unauth_variants = client.get("/api/v1/variants").json()
            assert all(v.get("dataset_status") == "published" for v in unauth_variants)
            assert {v["dataset_version"] for v in unauth_variants} & {
                draft_label,
                ref_label,
            } == set()
            assert client.get(f"/api/v1/variants/{draft['variant_id']}/coverage").status_code == 403

        # 2) Even when authorized for internal research, reference-only CANNOT execute.
        token = "ref-exec-block-token"
        enabled_service = ExecutionService(
            engine,
            adapter,
            allow_internal_educational_use=True,
            allow_research_characterisation=True,
            internal_access_token=token,
        )
        with TestClient(
            create_app(enabled_service), headers={"X-Mobius-Internal-Token": token}
        ) as client:
            versions = client.get("/api/v1/dataset-versions").json()
            ref_entry = next(v for v in versions if v["label"] == ref_label)
            assert ref_entry["research_reference_only"] is True
            assert ref_entry["production_eligible"] is False
            assert ref_entry["research_eligible"] is False

        # Direct snapshot resolution also refuses any reference-only dataset regardless of opt-in.
        class _RefRowConn:
            def execute(self, *_args: object, **_kwargs: object) -> object:
                class _Res:
                    def mappings(self) -> object:
                        return self

                    def first(self) -> dict[str, object]:
                        return {
                            "label": ref_label,
                            "research_reference_only": True,
                            "dataset_version_id": ref_ds_id,
                            "status": "draft",
                            "is_synthetic": False,
                        }

                return _Res()

        from app.errors import MobiusError
        from app.schemas import Scenario

        with pytest.raises(MobiusError, match="Reference-only"):
            execution_module.resolve_snapshot(
                _RefRowConn(),  # type: ignore[arg-type]
                draft["variant_id"],
                Scenario.model_validate(_scenario(ref_label)),
                adapter,
                allow_internal_educational_use=True,
                allow_research_characterisation=True,
            )
    finally:
        with engine.begin() as db:
            db.execute(
                text("DELETE FROM mobius.parameter WHERE dataset_version_id = :id"),
                {"id": ref_ds_id},
            )
            db.execute(text("DELETE FROM mobius.dataset_version WHERE id = :id"), {"id": ref_ds_id})
        engine.dispose()


def test_mobius_audit_ro_rls_and_privilege_isolation() -> None:
    """Verify PR #100/#101 policy: mobius_audit_ro sees published only, research sees drafts."""
    from pathlib import Path

    from sqlalchemy.exc import ProgrammingError

    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    repo_root = Path(__file__).resolve().parents[2]
    roles_sql = (repo_root / "db" / "security" / "least_privilege_roles.sql").read_text(
        encoding="utf-8"
    )
    rls_sql = (repo_root / "db" / "security" / "supabase_quarantine_rls.sql").read_text(
        encoding="utf-8"
    )

    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            trans = conn.begin()
            try:
                conn.execute(
                    text(
                        "DO $$ BEGIN "
                        "IF NOT EXISTS ("
                        "SELECT 1 FROM pg_roles WHERE rolname = 'mobius_auditor'"
                        ") THEN "
                        "CREATE ROLE mobius_auditor "
                        "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT; "
                        "END IF; "
                        "IF NOT EXISTS ("
                        "SELECT 1 FROM pg_roles WHERE rolname = 'mobius_audit_ro'"
                        ") THEN "
                        "CREATE ROLE mobius_audit_ro "
                        "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT; "
                        "END IF; "
                        "END $$;"
                    )
                )
                raw_cur = conn.connection.cursor()
                # 1-4. Reproduce PG 16+ failure: INHERIT FALSE then ALTER ROLE INHERIT
                raw_cur.execute("REVOKE mobius_auditor FROM mobius_audit_ro;")
                raw_cur.execute("ALTER ROLE mobius_audit_ro NOINHERIT;")
                raw_cur.execute("GRANT mobius_auditor TO mobius_audit_ro WITH INHERIT FALSE;")
                raw_cur.execute("ALTER ROLE mobius_audit_ro INHERIT;")
                raw_cur.execute("REVOKE ALL ON SCHEMA mobius FROM mobius_audit_ro;")
                assert (
                    conn.execute(
                        text("SELECT pg_has_role('mobius_audit_ro', 'mobius_auditor', 'USAGE')")
                    ).scalar()
                    is False
                )

                # Remove obsolete direct writes and inherit only the read-only group.
                raw_cur.execute("GRANT UPDATE ON mobius.dataset_version TO mobius_audit_ro;")
                raw_cur.execute(roles_sql)
                membership = conn.execute(
                    text(
                        "SELECT am.inherit_option, am.set_option, am.admin_option "
                        "FROM pg_auth_members am "
                        "JOIN pg_roles r ON r.oid = am.roleid "
                        "JOIN pg_roles m ON m.oid = am.member "
                        "WHERE r.rolname = 'mobius_auditor' AND m.rolname = 'mobius_audit_ro'"
                    )
                ).one()
                assert tuple(membership) == (True, False, False)
                assert (
                    conn.execute(
                        text("SELECT pg_has_role('mobius_audit_ro', 'mobius_auditor', 'USAGE')")
                    ).scalar()
                    is True
                )
                # Seed valid published non-synthetic fixture before quarantine overlay
                raw_cur.execute(roles_sql)
                pub_lbl = f"test-audit-pub-{uuid4().hex[:8]}"
                lic_id = str(uuid4())
                src_id = str(uuid4())
                conn.execute(
                    text(
                        "INSERT INTO mobius.licence (id, code, original_licence, "
                        "may_store_values, may_transform_values, may_redistribute_values, "
                        "may_redistribute_documents, attribution, reviewed_on) "
                        "VALUES (:id, :code, 'Fixture', true, true, true, false, 'Test', "
                        "current_date)"
                    ),
                    {"id": lic_id, "code": f"lic-{lic_id[:8]}"},
                )
                conn.execute(
                    text(
                        "INSERT INTO mobius.source (id, citation_key, title, source_type, "
                        "licence_id) VALUES (:id, :ck, 'Audit Fixture', 'team', :lid)"
                    ),
                    {"id": src_id, "ck": f"src-{src_id[:8]}", "lid": lic_id},
                )
                pub_id = str(
                    conn.execute(
                        text(
                            "INSERT INTO mobius.dataset_version (label, is_synthetic) "
                            "VALUES (:lbl, false) RETURNING id"
                        ),
                        {"lbl": pub_lbl},
                    ).scalar()
                )
                conn.execute(
                    text(
                        "INSERT INTO mobius.parameter (dataset_version_id, code, description, "
                        "unit_symbol, base_value, assumption_note, source_id, locator, "
                        "verification) VALUES (:dv, :code, 'Fixture', 'fraction', 1, "
                        "'Fixture', :src, 'fixture', 'verified')"
                    ),
                    {"dv": pub_id, "code": f"p-{pub_id[:8]}", "src": src_id},
                )
                conn.execute(
                    text("UPDATE mobius.dataset_version SET status = 'published' WHERE id = :id"),
                    {"id": pub_id},
                )
                # A local install has the same publication boundary without the cloud overlay.
                local_draft = conn.execute(
                    text("INSERT INTO mobius.dataset_version (label) VALUES (:label) RETURNING id"),
                    {"label": f"test-local-audit-draft-{uuid4()}"},
                ).scalar_one()
                conn.execute(text("SET LOCAL ROLE mobius_audit_ro"))
                assert (
                    conn.execute(text("SELECT mobius.has_research_db_access()")).scalar() is False
                )
                assert (
                    conn.execute(
                        text("SELECT id FROM mobius.dataset_version WHERE id=:id"),
                        {"id": local_draft},
                    ).first()
                    is None
                )
                conn.execute(text("RESET ROLE"))
                raw_cur.execute(rls_sql)
                draft_id = str(uuid4())
                quar_id = str(uuid4())
                conn.execute(
                    text(
                        "INSERT INTO mobius.dataset_version (id, label, status) "
                        "VALUES (:d_id, :d_lbl, 'draft'), (:q_id, :q_lbl, 'draft')"
                    ),
                    {
                        "d_id": draft_id,
                        "d_lbl": f"audit-draft-{draft_id[:8]}",
                        "q_id": quar_id,
                        "q_lbl": f"audit-quar-{quar_id[:8]}",
                    },
                )
                conn.execute(
                    text(
                        "DELETE FROM mobius_private.quarantined_dataset "
                        "WHERE dataset_version_id IN (:p_id, :d_id)"
                    ),
                    {"p_id": pub_id, "d_id": draft_id},
                )
                conn.execute(
                    text(
                        "INSERT INTO mobius_private.public_runtime_dataset_allowlist "
                        "(dataset_version_id, label, tier_reason) "
                        "VALUES (:p_id, :p_lbl, 'test'), (:d_id, :d_lbl, 'test')"
                    ),
                    {
                        "p_id": pub_id,
                        "p_lbl": pub_lbl,
                        "d_id": draft_id,
                        "d_lbl": f"audit-draft-{draft_id[:8]}",
                    },
                )
                conn.execute(
                    text(
                        "INSERT INTO mobius_private.quarantined_dataset "
                        "(dataset_version_id, label, reason) VALUES (:id, :lbl, 'test')"
                    ),
                    {"id": quar_id, "lbl": f"audit-quar-{quar_id[:8]}"},
                )

                # 5-8, 10-14. Auditor sees published only; drafts/quarantined/private/writes denied
                conn.execute(text("SET LOCAL ROLE mobius_audit_ro"))
                visible_ids = {
                    str(r[0])
                    for r in conn.execute(text("SELECT id FROM mobius.dataset_version")).fetchall()
                }
                assert pub_id in visible_ids
                assert draft_id not in visible_ids
                assert quar_id not in visible_ids

                bad_stmts = (
                    "INSERT INTO mobius.dataset_version (id, label, status) "
                    f"VALUES ('{uuid4()}', 'bad', 'draft')",
                    f"UPDATE mobius.dataset_version SET label = 'bad' WHERE id = '{pub_id}'",
                    f"DELETE FROM mobius.dataset_version WHERE id = '{pub_id}'",
                    "TRUNCATE mobius.dataset_version",
                    "CREATE TABLE mobius.audit_ro_forbidden (id int)",
                    "SELECT * FROM mobius_private.quarantined_dataset",
                )
                for stmt in bad_stmts:
                    sp = conn.begin_nested()
                    with pytest.raises(ProgrammingError):
                        conn.execute(text(stmt))
                    sp.rollback()
                assert (
                    conn.execute(
                        text("SELECT pg_has_role('mobius_audit_ro', 'mobius_app', 'MEMBER')")
                    ).scalar()
                    is False
                )
                assert (
                    conn.execute(
                        text(
                            "SELECT pg_has_role("
                            "'mobius_audit_ro', 'mobius_team_researcher', 'MEMBER')"
                        )
                    ).scalar()
                    is False
                )

                # 9. Separately authorized research login can read permitted draft records
                conn.execute(text("RESET ROLE"))
                conn.execute(
                    text(
                        "CREATE ROLE audit_research_login NOLOGIN INHERIT; "
                        "GRANT mobius_auditor, mobius_team_researcher "
                        "TO audit_research_login WITH INHERIT TRUE;"
                    )
                )
                conn.execute(text("SET LOCAL ROLE audit_research_login"))
                research_ids = {
                    str(r[0])
                    for r in conn.execute(text("SELECT id FROM mobius.dataset_version")).fetchall()
                }
                assert draft_id in research_ids
                assert not conn.execute(
                    text("SELECT has_schema_privilege(current_user, 'mobius_private', 'USAGE')")
                ).scalar()
                with pytest.raises(ProgrammingError), conn.begin_nested():
                    conn.execute(text("UPDATE mobius.dataset_version SET label='forbidden'"))

                # 15-16. Runtime & public isolation
                conn.execute(text("RESET ROLE"))
                assert (
                    conn.execute(
                        text("SELECT has_schema_privilege('mobius_app', 'mobius_private', 'USAGE')")
                    ).scalar()
                    is False
                )
            finally:
                trans.rollback()
    finally:
        engine.dispose()
