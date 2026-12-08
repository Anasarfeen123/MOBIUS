"""Enforce OEM vs estimated/research spec separation and portable script paths."""

from __future__ import annotations

import os
import sys
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import execution as execution_module
from app.execution import INTERNAL_SESSION_COOKIE, ExecutionService
from app.main import create_app
from app.vehicle_ingest import Quality, Specification
from tests.production_fixture import METHOD, TEST_FACTOR_SET
from tests.test_track3_hardening import TestTrack3DatabaseHardening, _adapter_with_factors


@pytest.mark.db
class TestSpecClassificationAndIntegrity(TestTrack3DatabaseHardening):
    def test_is_exact_verified_vehicle_spec_matrix(self, seeded: object) -> None:
        engine, _label, _ids = seeded  # type: ignore[misc]
        cases = [
            # exact OEM declared -> TRUE
            (
                '{"source_type":"manufacturer","verification":"verified","origin":"india","transformation":"none","estimation_basis":"measured","spec_grade":"exact_oem_declared","is_exact_oem_spec":true}',
                "manufacturer_declared",
                "source_observation_verified",
                "not_derived",
                "exact_oem_declared",
                True,
            ),
            # model-family range even if verification='verified' -> FALSE
            (
                '{"source_type":"manufacturer","verification":"verified","origin":"india","transformation":"none","estimation_basis":"estimated"}',
                "model_family_range",
                "source_observation_verified",
                "not_derived",
                "model_family_range",
                False,
            ),
            # verified derivation of estimate -> FALSE for production OEM spec
            (
                '{"source_type":"team","verification":"verified","origin":"india","transformation":"derived","estimation_basis":"estimated"}',
                "calculated",
                "source_observation_verified",
                "derivation_verified",
                "engineering_estimate",
                False,
            ),
            # historical literature proxy -> FALSE
            (
                '{"source_type":"team","verification":"unverified","origin":"india","transformation":"derived","estimation_basis":"estimated","spec_grade":"historical_literature_proxy","is_exact_oem_spec":false}',
                "estimated",
                "source_observation_verified",
                "derivation_verified",
                "historical_literature_proxy",
                False,
            ),
            # unpinned external reference -> FALSE
            (
                '{"source_type":"team","verification":"unverified","origin":"foreign_or_generic","transformation":"derived","estimation_basis":"estimated","spec_grade":"unpinned_external_evidence","is_exact_oem_spec":false}',
                "estimated",
                "unpinned_external_reference",
                "derivation_verified",
                "unpinned_external_evidence",
                False,
            ),
        ]
        with engine.connect() as db:
            for qual, ev_cls, src_obs, deriv, grade, expected in cases:
                actual = db.execute(
                    text(
                        "SELECT mobius.is_exact_verified_vehicle_spec("
                        "CAST(:q AS jsonb), :ec, :so, :ds, :eg)"
                    ),
                    {"q": qual, "ec": ev_cls, "so": src_obs, "ds": deriv, "eg": grade},
                ).scalar_one()
                assert actual is expected, (ev_cls, grade, actual)

    def test_estimated_research_spec_blocked_for_production_allowed_internal_draft(
        self, seeded: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, label, _ids = seeded  # type: ignore[misc]
        draft_label = f"spec-guard-{uuid4()}"
        with engine.begin() as db:
            draft = self._clone_draft(db, label, draft_label, redistributable=False)
            # Reclassify kerb_weight_kg on cloned draft BEV to model_family_range + unverified
            db.execute(
                text(
                    """
                    UPDATE mobius.vehicle_specification
                    SET evidence_class = 'model_family_range',
                        source_observation_status = 'source_observation_verified',
                        derivation_status = 'derivation_verified',
                        evidence_grade = 'model_family_range',
                        assumption_note = (
                            'Scenario midpoint of family range; exact single-trim mass unpublished.'
                        ),
                        quality = jsonb_set(
                            jsonb_set(
                                jsonb_set(quality, '{verification}', '"unverified"'),
                                '{spec_grade}', '"model_family_range"'
                            ),
                            '{is_exact_oem_spec}', 'false'
                        )
                    WHERE variant_id = :v AND code = 'kerb_weight_kg'
                    """
                ),
                {"v": draft["variant_id"]},
            )
            missing_prod = (
                db.execute(
                    text(
                        "SELECT code FROM mobius.missing_required_vehicle_specs(:d) "
                        "WHERE variant_id = :v"
                    ),
                    {"d": draft["dataset_id"], "v": draft["variant_id"]},
                )
                .scalars()
                .all()
            )
            pub_blockers = [
                (r, detail)
                for r, _i, detail in db.execute(
                    text("SELECT rule, item, detail FROM mobius.publish_blockers(:d)"),
                    {"d": draft["dataset_id"]},
                ).all()
            ]
            int_blockers = db.execute(
                text("SELECT rule, item, detail FROM mobius.internal_calculation_blockers(:d)"),
                {"d": draft["dataset_id"]},
            ).all()

        assert "kerb_weight_kg" in missing_prod
        assert any(r == "SPEC_SOURCE_REQUIRED" and "kerb_weight_kg" in d for r, d in pub_blockers)
        # Documented midpoint with source_id, locator & assumption_note is permitted internally
        assert not any(r == "SPEC_SOURCE_REQUIRED" for r, _i, _d in int_blockers)

        monkeypatch.setattr(
            execution_module,
            "load_characterisation",
            lambda include_research=False: {METHOD: deepcopy(TEST_FACTOR_SET)},
        )
        adapter = _adapter_with_factors()

        strict = ExecutionService(
            engine, adapter, timeout_s=10, poll_s=0.02, allow_internal_educational_use=False
        )
        with TestClient(create_app(strict)) as client:
            res = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(draft["variant_id"]),
                    "scenario": self._scenario(draft_label),
                },
            )
            assert res.status_code == 409

        internal = ExecutionService(
            engine, adapter, timeout_s=10, poll_s=0.02, allow_internal_educational_use=True
        )
        with TestClient(create_app(internal)) as client:
            created = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(draft["variant_id"]),
                    "scenario": self._scenario(draft_label),
                },
            )
            assert created.status_code == 202, created.text
            done = self._wait(client, created.json()["id"])
            assert done["status"] == "succeeded", done
            result = client.get(f"/api/v1/runs/{done['id']}/results").json()
            assert result["research_scenario"] is True
            assert result["scenario_classification"] == "internal_research_scenario"
            assert "KERB_MASS_MIDPOINT" in result["limitation_codes"]

    def test_placeholder_spec_still_blocked_even_in_internal_blockers(self, seeded: object) -> None:
        engine, label, _ids = seeded  # type: ignore[misc]
        draft_label = f"placeholder-guard-{uuid4()}"
        with engine.begin() as db:
            draft = self._clone_draft(db, label, draft_label, redistributable=False)
            db.execute(
                text(
                    """
                    UPDATE mobius.vehicle_specification
                    SET quality = jsonb_set(quality, '{publication_status}', '"placeholder"')
                    WHERE variant_id = :v AND code = 'kerb_weight_kg'
                    """
                ),
                {"v": draft["variant_id"]},
            )
            int_blockers = db.execute(
                text("SELECT rule, item, detail FROM mobius.internal_calculation_blockers(:d)"),
                {"d": draft["dataset_id"]},
            ).all()
        assert any(r == "SPEC_SOURCE_REQUIRED" for r, _i, _d in int_blockers)

    def test_battery_ef_production_exclusion_and_synthetic_inclusion(
        self, seeded: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, label, ids = seeded  # type: ignore[misc]
        monkeypatch.setattr(
            execution_module, "load_characterisation", lambda: {METHOD: deepcopy(TEST_FACTOR_SET)}
        )
        adapter = _adapter_with_factors()
        service = ExecutionService(engine, adapter, timeout_s=10, poll_s=0.02)
        with TestClient(create_app(service)) as client:
            bev_id = str(ids["pinned"])
            cov = client.get(f"/api/v1/variants/{bev_id}/coverage").json()
            assert cov["complete"] is True
            refused = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": bev_id,
                    "scenario": self._scenario(label, overrides={"battery_ef": 88.0}),
                },
            )
            assert refused.status_code == 422

        # Synthetic BEV explicitly includes battery_ef
        with engine.connect() as db:
            syn_vid = db.execute(
                text(
                    """
                    SELECT d.id
                    FROM mobius.dataset_version d
                    JOIN mobius.vehicle_variant v ON v.dataset_version_id = d.id
                    WHERE d.is_synthetic IS TRUE AND v.powertrain_code = 'BEV'
                    LIMIT 1
                    """
                ),
            ).scalar_one_or_none()
            if syn_vid is not None:
                syn_cov = db.execute(
                    text(
                        "SELECT code FROM mobius.parameter "
                        "WHERE dataset_version_id = :d AND code = 'battery_ef'"
                    ),
                    {"d": syn_vid},
                ).scalar_one_or_none()
                assert syn_cov == "battery_ef"


def test_portable_scripts_honor_env_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts_dir = Path(__file__).resolve().parents[2] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    fake_private = tmp_path / "priv"
    fake_ext = tmp_path / "ext"
    (fake_private / "batch02_pdfs").mkdir(parents=True)
    fake_ext.mkdir(parents=True)

    monkeypatch.setenv("MOBIUS_PRIVATE_DIR", str(fake_private))
    monkeypatch.setenv("MOBIUS_EXTERNAL_SOURCES_DIR", str(fake_ext))

    import run_nexon_research_scenario as rnrs
    import verify_batch02_pdfs as vb02

    assert (
        Path(rnrs._default_output_path()) == fake_private / "NEXON_RESEARCH_SCENARIO_RESULTS.json"
    )
    assert vb02.resolve_spec_pdf_path(Path("private://batch02_pdfs/icct.pdf")) == (
        fake_private / "batch02_pdfs" / "icct.pdf"
    )
    _ = os.environ["MOBIUS_PRIVATE_DIR"]


@pytest.mark.db
class TestMigration0019StrictClassification(TestTrack3DatabaseHardening):
    def test_new_incomplete_or_estimated_spec_blocked_while_legacy_compatible(
        self, seeded: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, label, _ids = seeded  # type: ignore[misc]
        draft_label = f"strict0019-{uuid4()}"
        with engine.begin() as db:
            draft = self._clone_draft(db, label, draft_label, redistributable=False)

            # 1. Incomplete classification columns (NULL) fail strict 0019 exact predicate
            null_col_exact = db.execute(
                text(
                    "SELECT mobius.is_exact_verified_vehicle_spec("
                    "CAST(:q AS jsonb), NULL, 'source_observation_verified', 'not_derived', "
                    "'exact_oem_declared', false)"
                ),
                {
                    "q": '{"source_type":"manufacturer","verification":"verified",'
                    '"origin":"india","transformation":"none","estimation_basis":"measured"}'
                },
            ).scalar_one()
            null_grade_exact = db.execute(
                text(
                    "SELECT mobius.is_exact_verified_vehicle_spec("
                    "CAST(:q AS jsonb), 'manufacturer_declared', 'source_observation_verified', "
                    "'not_derived', NULL, false)"
                ),
                {
                    "q": '{"source_type":"manufacturer","verification":"verified",'
                    '"origin":"india","transformation":"none","estimation_basis":"measured"}'
                },
            ).scalar_one()
            # New estimated spec claiming 'manufacturer_declared' STILL fails strict 0019
            new_est_exact = db.execute(
                text(
                    "SELECT mobius.is_exact_verified_vehicle_spec("
                    "CAST(:q AS jsonb), 'manufacturer_declared', 'source_observation_verified', "
                    "'not_derived', 'exact_oem_declared', false)"
                ),
                {
                    "q": '{"source_type":"manufacturer","verification":"verified",'
                    '"origin":"india","transformation":"none","estimation_basis":"estimated"}'
                },
            ).scalar_one()
            # Legacy compatibility cannot turn an explicitly estimated value into
            # an exact OEM specification.
            legacy_exact = db.execute(
                text(
                    "SELECT mobius.is_exact_verified_vehicle_spec("
                    "CAST(:q AS jsonb), 'manufacturer_declared', NULL, NULL, NULL, true)"
                ),
                {
                    "q": '{"source_type":"manufacturer","verification":"verified",'
                    '"origin":"india","transformation":"none","estimation_basis":"estimated"}'
                },
            ).scalar_one()
            legacy_measured = db.execute(
                text(
                    "SELECT mobius.is_exact_verified_vehicle_spec("
                    "CAST(:q AS jsonb), 'manufacturer_declared', NULL, NULL, NULL, true)"
                ),
                {
                    "q": '{"source_type":"manufacturer","verification":"verified",'
                    '"origin":"india","transformation":"none","estimation_basis":"measured"}'
                },
            ).scalar_one()

            assert null_col_exact is False
            assert null_grade_exact is False
            assert new_est_exact is False
            assert legacy_exact is False
            assert legacy_measured is True

            # 2. Simulate newly inserted incomplete spec (NULL evidence_class/grade) on draft
            db.execute(
                text(
                    """
                    UPDATE mobius.vehicle_specification
                    SET evidence_class = NULL,
                        source_observation_status = NULL,
                        derivation_status = NULL,
                        evidence_grade = NULL,
                        legacy_classification_exempt = false
                    WHERE variant_id = :v AND code = 'kerb_weight_kg'
                    """
                ),
                {"v": draft["variant_id"]},
            )
            int_blockers = db.execute(
                text("SELECT rule, item, detail FROM mobius.internal_calculation_blockers(:d)"),
                {"d": draft["dataset_id"]},
            ).all()
            assert any(r == "SPEC_SOURCE_REQUIRED" for r, _i, _d in int_blockers)

        monkeypatch.setattr(
            execution_module, "load_characterisation", lambda: {METHOD: deepcopy(TEST_FACTOR_SET)}
        )
        adapter = _adapter_with_factors()
        internal = ExecutionService(
            engine,
            adapter,
            timeout_s=10,
            poll_s=0.02,
            allow_internal_educational_use=True,
            internal_access_token="secret-0019-tok",
        )
        with TestClient(create_app(internal)) as client:
            headers = {"X-Mobius-Internal-Token": "secret-0019-tok"}
            refused = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(draft["variant_id"]),
                    "scenario": self._scenario(draft_label),
                },
                headers=headers,
            )
            assert refused.status_code == 409

            # Verify no-store cache headers & logout clearing on restricted/session endpoints
            sess_login = client.post(
                "/api/v1/internal/session",
                json={"token": "secret-0019-tok"},
            )
            assert sess_login.status_code == 200
            assert "no-store" in sess_login.headers.get("cache-control", "")
            assert INTERNAL_SESSION_COOKIE in client.cookies

            ds_res = client.get("/api/v1/dataset-versions")
            assert ds_res.status_code == 200
            assert "no-store" in ds_res.headers.get("cache-control", "")

            logout_res = client.delete("/api/v1/internal/session")
            assert logout_res.status_code == 200
            assert "no-store" in logout_res.headers.get("cache-control", "")
            assert logout_res.json() == {"authorized": False}

            after_logout = client.get(f"/api/v1/variants?dataset_version={draft_label}")
            assert after_logout.status_code == 403


def test_vehicle_ingest_rejects_contradictory_exact_oem_grade_on_estimate() -> None:
    with pytest.raises(ValueError, match="exact OEM"):
        Specification(
            code="kerb_weight_kg",
            value=1229.0,
            unit="kg",
            assumption_note="Model family midpoint",
            quality=Quality(
                source_type="team",
                verification="verified",
                origin="india",
                transformation="derived",
                estimation_basis="estimated",
                publication_status="draft",
            ),
            evidence_grade="exact_oem_declared",
        )
