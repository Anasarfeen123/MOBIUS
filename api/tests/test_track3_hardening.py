"""Track 3 hardening regression tests: hashes, credits, scopes, and /health."""

from __future__ import annotations

import hashlib
import os
import time
from copy import deepcopy
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import execution as execution_module
from app.config import get_settings
from app.engine.numpy_solver import NumpyEngine
from app.engine_adapter import CalculationError, ProductionNumpyAdapter
from app.errors import MobiusError
from app.execution import ExecutionService
from app.main import create_app
from app.production_model import load_product_system, model_content_hash
from app.provenance.ids import mobius_uuid5
from app.provenance.snapshot import snapshot_hash
from app.routers import analysis as analysis_module
from tests.production_fixture import METHOD, TEST_FACTOR_SET, seed_production
from tests.test_production_numpy_adapter import SNAPSHOT


def _adapter_with_factors(factors: dict[str, Any] | None = None) -> ProductionNumpyAdapter:
    return ProductionNumpyAdapter(
        approved_factor_sets={METHOD: deepcopy(factors or TEST_FACTOR_SET)}
    )


def test_tampered_product_system_hash_is_refused() -> None:
    snap = deepcopy(SNAPSHOT)
    snap["product_system"]["model_content_sha256"] = model_content_hash(snap["product_system"])
    snap["model_content_sha256"] = snap["product_system"]["model_content_sha256"]
    snap["product_system"]["processes"][1]["elementary"][0]["amount"] = 999.0
    with pytest.raises(CalculationError) as exc:
        _adapter_with_factors().calculate(snap)
    assert exc.value.code == "VERSION_MISMATCH"


def test_tampered_or_changed_characterisation_factors_are_refused() -> None:
    snap = deepcopy(SNAPSHOT)
    snap["characterisation_sha256"] = snapshot_hash(snap["characterisation_set"])
    tampered = deepcopy(snap)
    tampered["characterisation_set"]["factors"]["co2_fossil_air"]["value"] = 2.0
    with pytest.raises(CalculationError) as exc1:
        _adapter_with_factors().calculate(tampered)
    assert exc1.value.code == "VERSION_MISMATCH"

    changed_factors = deepcopy(TEST_FACTOR_SET)
    changed_factors["version"] = "tampered-v2"
    with pytest.raises(CalculationError) as exc2:
        _adapter_with_factors(changed_factors).calculate(snap)
    assert exc2.value.code == "VERSION_MISMATCH"


def _repin(snap: dict[str, Any]) -> None:
    pin = model_content_hash(snap["product_system"])
    snap["product_system"]["model_content_sha256"] = pin
    snap["model_content_sha256"] = pin


def test_eol_credit_decomposition_and_negative_flow_guards() -> None:
    snap = deepcopy(SNAPSHOT)
    recycling = snap["product_system"]["processes"][-1]
    recycling["elementary"] = [
        {"flow": "co2_fossil_air", "direction": "output", "amount": 25.0, "unit": "kg"},
        {
            "flow": "co2_fossil_air",
            "direction": "output",
            "amount": -150.0,
            "unit": "kg",
            "credit_kind": "avoided_product",
            "credit_evidence": "Closed-loop scrap recovery",
        },
    ]
    _repin(snap)
    res = _adapter_with_factors().calculate(snap)
    assert res.engine_result.stages["end_of_life"] == pytest.approx(50.0 + 25.0)
    assert res.engine_result.eol_credit_kg_co2e == pytest.approx(-150.0)

    unclassified = deepcopy(SNAPSHOT)
    del unclassified["product_system"]["processes"][-1]["elementary"][0]["credit_kind"]
    _repin(unclassified)
    with pytest.raises(CalculationError) as exc:
        _adapter_with_factors().calculate(unclassified)
    assert exc.value.code == "BOUNDARY_MISMATCH"

    no_evid = deepcopy(SNAPSHOT)
    no_evid["product_system"]["processes"][-1]["elementary"][0]["credit_evidence"] = "   "
    _repin(no_evid)
    with pytest.raises(CalculationError) as exc2:
        _adapter_with_factors().calculate(no_evid)
    assert exc2.value.code == "BOUNDARY_MISMATCH"

    biogenic = deepcopy(SNAPSHOT)
    biogenic["product_system"]["processes"][1]["elementary"].append(
        {
            "flow": "co2_fossil_air",
            "direction": "output",
            "amount": -0.5,
            "unit": "kg",
            "credit_kind": "biogenic_removal",
            "credit_evidence": "Verified plantation uptake",
        }
    )
    _repin(biogenic)
    bio_res = _adapter_with_factors().calculate(biogenic)
    assert bio_res.engine_result.stages["materials"] == pytest.approx(1500.0)
    assert bio_res.engine_result.eol_credit_kg_co2e == pytest.approx(-150.0)


@pytest.mark.db
class TestTrack3DatabaseHardening:
    @pytest.fixture
    def seeded(self, monkeypatch: pytest.MonkeyPatch):
        url = os.environ["MOBIUS_TEST_DATABASE_URL"]
        monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
        get_settings.cache_clear()
        label = f"test-hardening-{uuid4()}"
        engine = create_engine(url)
        with engine.begin() as db:
            ids = seed_production(db, label)
        return engine, label, ids

    @staticmethod
    def _scenario(label: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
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
            "overrides": overrides or {},
            "user_assumptions": [],
        }

    @staticmethod
    def _wait(client: TestClient, run_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            body = client.get(f"/api/v1/runs/{run_id}").json()
            if body["status"] in {"succeeded", "failed"}:
                return body
            time.sleep(0.05)
        pytest.fail(f"Run {run_id} did not finish")

    @staticmethod
    def _clone_draft(
        db: Any,
        src_label: str,
        dst_label: str,
        *,
        redistributable: bool,
    ) -> dict[str, Any]:
        """Clone an existing production fixture into a mutable draft dataset version."""
        src_vid = db.execute(
            text("SELECT id FROM mobius.dataset_version WHERE label = :l"), {"l": src_label}
        ).scalar_one()
        dst_vid = mobius_uuid5(f"draft:{dst_label}")
        db.execute(
            text(
                "INSERT INTO mobius.dataset_version (id, label, is_synthetic, change_log) "
                "VALUES (:id, :l, false, 'Draft hardening test')"
            ),
            {"id": dst_vid, "l": dst_label},
        )
        lic_id = mobius_uuid5(f"draft-lic:{dst_label}")
        src_id = mobius_uuid5(f"draft-src:{dst_label}")
        doc_id = mobius_uuid5(f"draft-doc:{dst_label}")
        db.execute(
            text(
                "INSERT INTO mobius.licence "
                "(id, code, original_licence, may_store_values, may_transform_values, "
                "may_redistribute_values, may_redistribute_documents, attribution, reviewed_on) "
                "VALUES (:id, :c, 'Draft test', true, true, :r, false, 'Tests', current_date)"
            ),
            {"id": lic_id, "c": f"DRAFT-{dst_label}", "r": redistributable},
        )
        db.execute(
            text(
                "INSERT INTO mobius.source "
                "(id, citation_key, title, publisher, source_type, licence_id) "
                "VALUES (:id, :k, 'Draft source', 'MOBIUS tests', 'team', :l)"
            ),
            {"id": src_id, "k": f"draft-src-{dst_label}", "l": lic_id},
        )
        db.execute(
            text(
                "INSERT INTO mobius.source_document "
                "(id, source_id, sha256, storage_path, media_type) "
                "VALUES (:id, :s, :sha, 'tests/draft.txt', 'text/plain')"
            ),
            {"id": doc_id, "s": src_id, "sha": hashlib.sha256(dst_label.encode()).hexdigest()},
        )
        fam_map: dict[Any, Any] = {}
        uf_rows = db.execute(
            text(
                "SELECT id, code, reference_unit FROM mobius.unit_family "
                "WHERE dataset_version_id = :v"
            ),
            {"v": src_vid},
        ).fetchall()
        for old_fid, code, ref_u in uf_rows:
            nf = mobius_uuid5(f"draft-uf:{dst_label}:{code}")
            fam_map[old_fid] = nf
            db.execute(
                text(
                    "INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit) "
                    "VALUES (:id, :v, :c, :r)"
                ),
                {"id": nf, "v": dst_vid, "c": code, "r": ref_u},
            )
        unit_map: dict[Any, Any] = {}
        u_rows = db.execute(
            text(
                "SELECT id, family_id, symbol, factor_to_reference FROM mobius.unit "
                "WHERE dataset_version_id = :v"
            ),
            {"v": src_vid},
        ).fetchall()
        for old_uid, old_fid, sym, fac in u_rows:
            nu = mobius_uuid5(f"draft-u:{dst_label}:{sym}")
            unit_map[old_uid] = nu
            db.execute(
                text(
                    "INSERT INTO mobius.unit "
                    "(id, dataset_version_id, family_id, symbol, factor_to_reference) "
                    "VALUES (:id, :v, :f, :s, :fac)"
                ),
                {"id": nu, "v": dst_vid, "f": fam_map[old_fid], "s": sym, "fac": fac},
            )
        proc_map: dict[Any, Any] = {}
        proc_rows = (
            db.execute(
                text(
                    "SELECT id, code, name, stage, boundary, gas_basis, gwp_set "
                    "FROM mobius.process WHERE dataset_version_id = :v"
                ),
                {"v": src_vid},
            )
            .mappings()
            .all()
        )
        for row in proc_rows:
            np = mobius_uuid5(f"draft-p:{dst_label}:{row['code']}")
            proc_map[row["id"]] = np
            db.execute(
                text(
                    "INSERT INTO mobius.process "
                    "(id, dataset_version_id, code, name, stage, boundary, gas_basis, gwp_set, "
                    "geography, source_type, verification, origin, estimation_basis) "
                    "VALUES (:id, :v, :c, :n, :st, :b, :gb, :gw, "
                    "'IN', 'team', 'verified', 'india', 'measured')"
                ),
                {
                    "id": np,
                    "v": dst_vid,
                    "c": row["code"],
                    "n": row["name"],
                    "st": row["stage"],
                    "b": row["boundary"],
                    "gb": row["gas_basis"],
                    "gw": row["gwp_set"],
                },
            )
        ex_rows = (
            db.execute(
                text(
                    "SELECT e.id, e.process_id, e.direction, e.flow_code, e.is_reference, "
                    "e.is_elementary, e.amount, e.unit_id, e.provider_id, e.is_cutoff, "
                    "e.cutoff_reason, e.required_boundary_tag, e.credit_kind, e.credit_evidence "
                    "FROM mobius.exchange e JOIN mobius.process p ON p.id = e.process_id "
                    "WHERE p.dataset_version_id = :v"
                ),
                {"v": src_vid},
            )
            .mappings()
            .all()
        )
        for row in ex_rows:
            ne = mobius_uuid5(f"draft-e:{dst_label}:{row['id']}")
            db.execute(
                text(
                    "INSERT INTO mobius.exchange "
                    "(id, process_id, direction, flow_code, is_reference, is_elementary, amount, "
                    "unit_id, provider_id, is_cutoff, cutoff_reason, required_boundary_tag, "
                    "credit_kind, credit_evidence) "
                    "VALUES (:id, :p, :d, :f, :r, :el, :a, :u, :pr, :cu, :cr, :rb, :ck, :ce)"
                ),
                {
                    "id": ne,
                    "p": proc_map[row["process_id"]],
                    "d": row["direction"],
                    "f": row["flow_code"],
                    "r": row["is_reference"],
                    "el": row["is_elementary"],
                    "a": row["amount"],
                    "u": unit_map[row["unit_id"]],
                    "pr": proc_map[row["provider_id"]] if row["provider_id"] else None,
                    "cu": row["is_cutoff"],
                    "cr": row["cutoff_reason"],
                    "rb": row["required_boundary_tag"],
                    "ck": row["credit_kind"],
                    "ce": row["credit_evidence"],
                },
            )
            db.execute(
                text(
                    "INSERT INTO mobius.exchange_source "
                    "(exchange_id, source_id, role, locator, source_document_id) "
                    "VALUES (:e, :s, 'primary', 'draft link', :d)"
                ),
                {"e": ne, "s": src_id, "d": doc_id},
            )
        p_rows = (
            db.execute(
                text(
                    "SELECT code, description, unit_symbol, base_value, low_value, high_value "
                    "FROM mobius.parameter WHERE dataset_version_id = :v"
                ),
                {"v": src_vid},
            )
            .mappings()
            .all()
        )
        for row in p_rows:
            db.execute(
                text(
                    "INSERT INTO mobius.parameter "
                    "(dataset_version_id, code, description, unit_symbol, base_value, low_value, "
                    "high_value, source_id, locator, verification, source_type, origin, "
                    "transformation, estimation_basis) "
                    "VALUES (:v, :c, :d, :u, :b, :lo, :hi, :s, 'draft param', 'verified', "
                    "'team', 'india', 'none', 'measured')"
                ),
                {
                    "v": dst_vid,
                    "c": row["code"],
                    "d": row["description"],
                    "u": row["unit_symbol"],
                    "b": row["base_value"],
                    "lo": row["low_value"],
                    "hi": row["high_value"],
                    "s": src_id,
                },
            )
        bev_vid = mobius_uuid5(f"draft-var:{dst_label}:BEV")
        db.execute(
            text(
                "INSERT INTO mobius.vehicle_variant "
                "(id, dataset_version_id, subcategory_code, powertrain_code, model, variant, "
                "model_year, kerb_weight_kg, use_profile, make, source_id, source_locator) "
                "VALUES (:id, :v, 'CAR_COMPACT_SUV', 'BEV', 'Draft EV', 'pinned', 2026, "
                "1000, 'private_mixed', 'Test', :s, 'draft variant')"
            ),
            {"id": bev_vid, "v": dst_vid, "s": src_id},
        )
        qual = (
            '{"source_type":"team","verification":"verified","origin":"india",'
            '"transformation":"none","estimation_basis":"measured","publication_status":"draft"}'
        )
        specs = (
            ("kerb_weight_kg", 1000, "kg"),
            ("battery_capacity_kwh", 30, "kWh"),
            ("battery_pack_mass_kg", 200, "kg"),
        )
        for code, val, unit in specs:
            db.execute(
                text(
                    "INSERT INTO mobius.vehicle_specification "
                    "(variant_id, code, value, unit_symbol, source_id, locator, quality, "
                    "evidence_class, source_observation_status, derivation_status, "
                    "evidence_grade, legacy_classification_exempt) "
                    "VALUES (:v, :c, :val, :u, :s, 'draft spec', CAST(:q AS jsonb), "
                    "'measured', 'source_observation_verified', 'not_derived', "
                    "'exact_oem_measurement', false)"
                ),
                {"v": bev_vid, "c": code, "val": val, "u": unit, "s": src_id, "q": qual},
            )
        steel_id = db.execute(
            text("SELECT id FROM mobius.process WHERE dataset_version_id = :v AND code = 'steel'"),
            {"v": src_vid},
        ).scalar_one()
        db.execute(
            text(
                "INSERT INTO mobius.vehicle_composition "
                "(variant_id, material_process_id, component, mass_kg, basis, origin, "
                "source_id, locator) "
                "VALUES (:v, :p, 'glider steel', 1000, 'measured', 'india', :s, 'draft comp')"
            ),
            {"v": bev_vid, "p": proc_map[steel_id], "s": src_id},
        )
        pinned_hash = model_content_hash(load_product_system(db, dst_vid, "vehicle"))
        db.execute(
            text(
                "INSERT INTO mobius.vehicle_product_system "
                "(variant_id, engine, engine_version, model_ref, boundary, "
                "characterisation, synthetic, model_content_sha256) "
                "VALUES (:v, 'numpy-fallback', :ev, 'vehicle', 'cradle_to_grave', "
                ":m, false, :h)"
            ),
            {"v": bev_vid, "ev": NumpyEngine().version, "m": METHOD, "h": pinned_hash},
        )
        return {"dataset_id": dst_vid, "variant_id": bev_vid}

    def test_standalone_battery_ef_override_refused_and_internal_scope_enforced(
        self, seeded: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, label, _ids = seeded
        draft_label = f"draft-{uuid4()}"
        with engine.begin() as db:
            draft = self._clone_draft(db, label, draft_label, redistributable=False)

        monkeypatch.setattr(
            execution_module,
            "load_characterisation",
            lambda **_kwargs: {METHOD: deepcopy(TEST_FACTOR_SET)},
        )
        adapter = _adapter_with_factors()

        # Strict public client refuses draft / non-redistributable dataset
        strict = ExecutionService(
            engine, adapter, timeout_s=10, poll_s=0.02, allow_internal_educational_use=False
        )
        with TestClient(create_app(strict)) as client:
            resp = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(draft["variant_id"]),
                    "scenario": self._scenario(draft_label),
                },
            )
            assert resp.status_code == 409

        # Internal educational client accepts draft, refuses battery_ef override
        internal = ExecutionService(
            engine, adapter, timeout_s=10, poll_s=0.02, allow_internal_educational_use=True
        )
        with TestClient(create_app(internal)) as client:
            bad_override = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(draft["variant_id"]),
                    "scenario": self._scenario(draft_label, overrides={"battery_ef": 90.0}),
                },
            )
            assert bad_override.status_code == 422

            ok_resp = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(draft["variant_id"]),
                    "scenario": self._scenario(draft_label),
                },
            )
            assert ok_resp.status_code == 202, ok_resp.text
            run = self._wait(client, ok_resp.json()["id"])
            assert run["status"] == "succeeded", run
            run_id = run["id"]
            res = client.get(f"/api/v1/runs/{run_id}/results")
            assert res.status_code == 200
            assert res.json()["disclosure_scope"] == "internal_educational"

        # Strict public client must still refuse exposing stored internal_educational result
        with TestClient(create_app(strict)) as client:
            assert client.get(f"/api/v1/runs/{run_id}/results").status_code == 409

        # Research-reference-only datasets cannot host models or runs (DB trigger + API 409)
        ref_label = f"draft-ref-{uuid4()}"
        ref_vid = mobius_uuid5(f"ref-ds:{ref_label}")
        with engine.begin() as db:
            db.execute(
                text(
                    "INSERT INTO mobius.dataset_version "
                    "(id, label, is_synthetic, research_reference_only, change_log) "
                    "VALUES (:id, :l, false, true, 'Reference-only test')"
                ),
                {"id": ref_vid, "l": ref_label},
            )
            with pytest.raises(Exception, match="reference quantities are not a calculation model"):
                db.execute(
                    text(
                        "INSERT INTO mobius.vehicle_variant "
                        "(id, dataset_version_id, subcategory_code, powertrain_code, "
                        "model, variant, model_year) "
                        "VALUES (:id, :v, 'CAR_COMPACT_SUV', 'BEV', 'Ref EV', 'ref', 2026)"
                    ),
                    {"id": uuid4(), "v": ref_vid},
                )
        with TestClient(create_app(internal)) as client:
            ref_resp = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(draft["variant_id"]),
                    "scenario": self._scenario(ref_label),
                },
            )
            assert ref_resp.status_code == 409

    def test_immutable_rerun_refuses_when_characterisation_changes(
        self, seeded: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, label, ids = seeded
        monkeypatch.setattr(
            execution_module,
            "load_characterisation",
            lambda **_kwargs: {METHOD: deepcopy(TEST_FACTOR_SET)},
        )
        monkeypatch.setattr(
            analysis_module, "load_characterisation", lambda: {METHOD: deepcopy(TEST_FACTOR_SET)}
        )
        adapter = ProductionNumpyAdapter(approved_methods=(METHOD,))
        service = ExecutionService(engine, adapter, timeout_s=10, poll_s=0.02)
        with TestClient(create_app(service)) as client:
            created = client.post(
                "/api/v1/runs",
                json={"variant_id": str(ids["pinned"]), "scenario": self._scenario(label)},
            )
            assert created.status_code == 202
            run = self._wait(client, created.json()["id"])
            assert run["status"] == "succeeded"
            run_id = run["id"]

            mutated = deepcopy(TEST_FACTOR_SET)
            mutated["factors"]["co2_fossil_air"]["value"] = 1.5
            monkeypatch.setattr(analysis_module, "load_characterisation", lambda: {METHOD: mutated})
            rerun = client.post(f"/api/v1/runs/{run_id}/rerun")
            assert rerun.status_code == 409
            assert rerun.json()["error"]["code"] == "VERSION_MISMATCH"

    def test_malformed_closure_links_and_health_readiness(
        self, seeded: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, label, _ids = seeded
        draft_label = f"draft-bad-{uuid4()}"
        with engine.begin() as db:
            draft = self._clone_draft(db, label, draft_label, redistributable=True)
            db.execute(
                text(
                    """
                    UPDATE mobius.exchange
                    SET required_boundary_tag = 'end_of_life'::mobius.boundary_tag
                    WHERE process_id = (
                        SELECT id FROM mobius.process
                        WHERE dataset_version_id = :v AND code = 'vehicle'
                    )
                    AND flow_code = 'steel'
                    """
                ),
                {"v": draft["dataset_id"]},
            )
            with pytest.raises(MobiusError) as exc:
                load_product_system(db, draft["dataset_id"], "vehicle")
            assert exc.value.code == "BOUNDARY_MISMATCH"

        monkeypatch.setenv(
            "MOBIUS_DATABASE_URL", "postgresql+psycopg://mobius:mobius@127.0.0.1:1/nonexistent"
        )
        get_settings.cache_clear()
        bad_service = ExecutionService(engine, _adapter_with_factors())
        with TestClient(create_app(bad_service)) as client:
            health = client.get("/health").json()
            assert health["database_accessible"] is False
            assert health["production_executable"] is False
            assert health["product_system_available"] is False
