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

    def test_mandatory_spec_accepts_an_identical_edition_with_value_rights(
        self, seeded: object
    ) -> None:
        engine, label, _ids = seeded  # type: ignore[misc]
        with engine.begin() as db:
            draft = self._clone_draft(db, label, f"linked-spec-{uuid4()}", redistributable=True)
            owner = self._clone_draft(db, label, f"document-owner-{uuid4()}", redistributable=True)
            source_id = uuid4()
            db.execute(
                text("""
                    INSERT INTO mobius.source
                        (id, citation_key, title, publisher, source_type, licence_id)
                    SELECT :id, :key, 'Shared edition', 'MOBIUS tests',
                           src.source_type, src.licence_id
                    FROM mobius.vehicle_variant v JOIN mobius.source src ON src.id = v.source_id
                    WHERE v.id = :variant_id
                    """),
                {**draft, "id": source_id, "key": f"linked-edition-{source_id}"},
            )

            def missing_kerb_weight() -> bool:
                return bool(
                    db.execute(
                        text("""
                            SELECT EXISTS (
                                SELECT FROM mobius.missing_required_vehicle_specs(:dataset_id)
                                WHERE variant_id = :variant_id AND code = 'kerb_weight_kg'
                            )
                            """),
                        draft,
                    ).scalar_one()
                )

            assert not missing_kerb_weight()
            db.execute(
                text("""
                    UPDATE mobius.vehicle_specification SET source_id = :source_id
                    WHERE variant_id = :variant_id AND code = 'kerb_weight_kg'
                    """),
                {**draft, "source_id": source_id},
            )
            assert missing_kerb_weight()
            db.execute(
                text("""
                    INSERT INTO mobius.source_document_link
                        (source_id, source_document_id, association_kind)
                    SELECT :source_id, d.id, 'shared_identical_edition'
                    FROM mobius.vehicle_variant v
                    JOIN mobius.source_document d ON d.source_id = v.source_id
                    WHERE v.id = :variant_id
                    """),
                {**owner, "source_id": source_id},
            )
            assert not missing_kerb_weight()
            db.execute(
                text("""
                    UPDATE mobius.licence l SET may_redistribute_values = false
                    FROM mobius.vehicle_variant v JOIN mobius.source src ON src.id = v.source_id
                    WHERE v.id = :variant_id AND l.id = src.licence_id
                    """),
                owner,
            )
            assert missing_kerb_weight()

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
            execution_module,
            "load_characterisation",
            lambda include_research=False: {METHOD: deepcopy(TEST_FACTOR_SET)},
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
                    WHERE d.is_synthetic IS TRUE
                      AND d.label LIKE 'synthetic-track3-%'
                      AND v.powertrain_code = 'BEV'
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
            execution_module,
            "load_characterisation",
            lambda include_research=False: {METHOD: deepcopy(TEST_FACTOR_SET)},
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


def test_migration_0020_upgrade_corrects_estimated_exemptions_and_protects_published() -> None:
    """Verify 0019->0020 SQL revokes mutable estimated exemptions safely & idempotently."""
    from pathlib import Path

    from sqlalchemy import create_engine

    from tests.production_fixture import seed_production

    url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE_URL to test migration 0020 upgrade")

    repo_root = Path(__file__).resolve().parents[2]
    sql_0020 = (
        repo_root / "db/migrations/0020_legacy_specification_exemption_correction.sql"
    ).read_text(encoding="utf-8")
    sql_0022 = (
        repo_root / "db/migrations/0022_explicit_declared_spec_classification.sql"
    ).read_text(encoding="utf-8")

    # Historical pre-PR#66 (commit 59fd5d8, sha256 b332ce62...) 6-arg predicate
    # that lacked `<> 'estimated'` on legacy_classification_exempt rows.
    pre_pr66_0019_fn = """
    CREATE OR REPLACE FUNCTION mobius.is_exact_verified_vehicle_spec(
        quality jsonb,
        evidence_class text,
        source_observation_status text,
        derivation_status text,
        evidence_grade text,
        legacy_classification_exempt boolean
    )
    RETURNS boolean
    LANGUAGE sql IMMUTABLE SET search_path = mobius, public AS $$
        SELECT coalesce(
            quality->>'verification' = 'verified'
            AND coalesce(quality->>'publication_status', 'draft') <> 'placeholder'
            AND coalesce(quality->>'transformation', 'none') = 'none'
            AND coalesce((quality->>'is_exact_oem_spec')::boolean, true) IS TRUE
            AND coalesce(quality->>'spec_grade', '') NOT IN (
                'model_family_range',
                'engineering_estimate',
                'historical_literature_proxy',
                'unpinned_external_evidence',
                'unverified_candidate'
            )
            AND coalesce(evidence_class, '') IN (
                'manufacturer_declared', 'certified_test', 'measured'
            )
            AND (
                (
                    coalesce(legacy_classification_exempt, false) IS FALSE
                    AND coalesce(quality->>'estimation_basis', '') = 'measured'
                    AND coalesce(evidence_grade, '') IN (
                        'exact_oem_measurement',
                        'exact_oem_declared',
                        'certified_test'
                    )
                    AND coalesce(source_observation_status, '') = 'source_observation_verified'
                    AND coalesce(derivation_status, '') = 'not_derived'
                )
                OR (
                    legacy_classification_exempt IS TRUE
                    AND (
                        evidence_grade IS NULL
                        OR evidence_grade IN (
                            'exact_oem_measurement',
                            'exact_oem_declared',
                            'certified_test'
                        )
                    )
                    AND (
                        source_observation_status IS NULL
                        OR source_observation_status = 'source_observation_verified'
                    )
                    AND (
                        derivation_status IS NULL
                        OR derivation_status = 'not_derived'
                    )
                )
            ),
            false
        );
    $$;
    """

    def _strip_tx(sql: str) -> str:
        lines = [
            line
            for line in sql.splitlines()
            if line.strip().upper()
            not in {"BEGIN;", "COMMIT;", "SET SEARCH_PATH = MOBIUS, PUBLIC;"}
        ]
        return "\n".join(lines)

    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SET search_path = mobius, public"))
            # Simulate pre-0020 b332ce62 0019 predicate in this isolated rolled-back connection
            conn.execute(text(pre_pr66_0019_fn))

            pub_label = f"test-0020-pub-{uuid4()}"
            draft_label = f"test-0020-draft-{uuid4()}"
            src_label = f"test-0020-src-{uuid4()}"
            seed_production(conn, src_label)
            pub = TestTrack3DatabaseHardening._clone_draft(
                conn, src_label, pub_label, redistributable=True
            )
            draft = TestTrack3DatabaseHardening._clone_draft(
                conn, src_label, draft_label, redistributable=False
            )

            # Set a historical pre-0020 estimated exempt spec on pub before publishing,
            # plus measured vs estimated exempt specs and documented research estimate on draft.
            est_qual = (
                '{"source_type":"manufacturer","verification":"verified",'
                '"origin":"india","transformation":"none",'
                '"estimation_basis":"estimated","publication_status":"draft"}'
            )
            meas_qual = (
                '{"source_type":"manufacturer","verification":"verified",'
                '"origin":"india","transformation":"none",'
                '"estimation_basis":"measured","publication_status":"draft"}'
            )
            conn.execute(
                text(
                    "UPDATE mobius.vehicle_specification "
                    "SET quality = CAST(:q AS jsonb), evidence_class = 'manufacturer_declared', "
                    "    source_observation_status = NULL, derivation_status = NULL, "
                    "    evidence_grade = NULL, legacy_classification_exempt = true "
                    "WHERE variant_id = :v AND code = 'battery_capacity_kwh'"
                ),
                {"v": pub["variant_id"], "q": est_qual},
            )
            conn.execute(
                text("UPDATE mobius.dataset_version SET status = 'published' WHERE id = :d"),
                {"d": pub["dataset_id"]},
            )
            conn.execute(
                text(
                    "UPDATE mobius.vehicle_specification "
                    "SET quality = CAST(:q AS jsonb), evidence_class = 'manufacturer_declared', "
                    "    source_observation_status = NULL, derivation_status = NULL, "
                    "    evidence_grade = NULL, legacy_classification_exempt = true "
                    "WHERE variant_id = :v AND code = 'battery_capacity_kwh'"
                ),
                {"v": draft["variant_id"], "q": est_qual},
            )
            conn.execute(
                text(
                    "UPDATE mobius.vehicle_specification "
                    "SET quality = CAST(:q AS jsonb), evidence_class = 'manufacturer_declared', "
                    "    source_observation_status = NULL, derivation_status = NULL, "
                    "    evidence_grade = NULL, legacy_classification_exempt = true "
                    "WHERE variant_id = :v AND code = 'kerb_weight_kg'"
                ),
                {"v": draft["variant_id"], "q": meas_qual},
            )
            conn.execute(
                text(
                    "UPDATE mobius.vehicle_specification "
                    "SET quality = CAST(:q AS jsonb), evidence_class = 'estimated', "
                    "    source_observation_status = 'unpinned_external_reference', "
                    "    derivation_status = 'derivation_verified', "
                    "    evidence_grade = 'engineering_estimate', "
                    "    assumption_note = 'Documented research pack mass derivation', "
                    "    legacy_classification_exempt = false "
                    "WHERE variant_id = :v AND code = 'battery_pack_mass_kg'"
                ),
                {"v": draft["variant_id"], "q": est_qual},
            )

            # Apply 0020 + 0022 upgrades idempotently (must succeed without PUBLISHED_IMMUTABLE)
            stripped_0020 = _strip_tx(sql_0020)
            stripped_0022 = _strip_tx(sql_0022)
            conn.execute(text(stripped_0020))
            conn.execute(text(stripped_0020))
            conn.execute(text(stripped_0022))
            conn.execute(text(stripped_0022))

            draft_rows = {
                r["code"]: r
                for r in conn.execute(
                    text(
                        "SELECT code, legacy_classification_exempt, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  quality, evidence_class, source_observation_status, "
                        "  derivation_status, evidence_grade, legacy_classification_exempt"
                        ") AS exact_ok, "
                        "mobius.is_permitted_internal_research_spec("
                        "  'draft', quality, assumption_note, evidence_class, "
                        "  source_observation_status, derivation_status, "
                        "  evidence_grade, legacy_classification_exempt"
                        ") AS internal_ok "
                        "FROM mobius.vehicle_specification WHERE variant_id = :v"
                    ),
                    {"v": draft["variant_id"]},
                ).mappings()
            }
            assert draft_rows["battery_capacity_kwh"]["legacy_classification_exempt"] is False
            assert draft_rows["battery_capacity_kwh"]["exact_ok"] is False
            assert draft_rows["kerb_weight_kg"]["legacy_classification_exempt"] is True
            assert draft_rows["kerb_weight_kg"]["exact_ok"] is True
            assert draft_rows["battery_pack_mass_kg"]["exact_ok"] is False
            assert draft_rows["battery_pack_mass_kg"]["internal_ok"] is True

            pub_row = (
                conn.execute(
                    text(
                        "SELECT legacy_classification_exempt, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  quality, evidence_class, source_observation_status, "
                        "  derivation_status, evidence_grade, legacy_classification_exempt"
                        ") AS exact_ok "
                        "FROM mobius.vehicle_specification "
                        "WHERE variant_id = :v AND code = 'battery_capacity_kwh'"
                    ),
                    {"v": pub["variant_id"]},
                )
                .mappings()
                .one()
            )
            # Published row kept untouched (respects immutability) yet exact_ok is now False
            assert pub_row["legacy_classification_exempt"] is True
            assert pub_row["exact_ok"] is False
            conn.rollback()
    finally:
        engine.dispose()


@pytest.mark.db
def test_migration_0021_oem_declared_internal_research_gate_without_weakening_exact_oem() -> None:
    """0021 permits audited OEM declarations in drafts without loosening exact OEM checks."""
    url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE_URL to test against isolated mobius_test")
    sql_0021 = (
        Path(__file__).resolve().parents[2]
        / "db"
        / "migrations"
        / "0021_internal_research_oem_declaration_gate.sql"
    ).read_text(encoding="utf-8")
    stripped_0021 = "\n".join(
        line
        for line in sql_0021.splitlines()
        if line.strip().upper() not in {"BEGIN;", "COMMIT;"}
        and not line.strip().upper().startswith("SET SEARCH_PATH")
    )
    from sqlalchemy import create_engine

    engine = create_engine(url)
    audited_oem_q = (
        '{"source_type":"manufacturer","verification":"verified","origin":"india",'
        '"transformation":"none","estimation_basis":"estimated","publication_status":"draft",'
        '"spec_grade":"exact_oem_declared","is_exact_oem_spec":true}'
    )
    try:
        with engine.connect() as conn:
            conn.execute(text(stripped_0021))
            # 1. Audited manufacturer_declared (`estimation_basis='estimated'` as schema lacks
            #    'declared'): permitted in draft internal research, STILL blocked for exact/pub.
            row = (
                conn.execute(
                    text(
                        "SELECT "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:q AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS exact_ok, "
                        "mobius.is_permitted_internal_research_spec("
                        "  'draft', CAST(:q AS jsonb),"
                        "  'Verified verbatim against local Tata PDF.',"
                        "  'manufacturer_declared', 'source_observation_verified',"
                        "  'not_derived', 'exact_oem_declared', false"
                        ") AS draft_internal_ok, "
                        "mobius.is_permitted_internal_research_spec("
                        "  'published', CAST(:q AS jsonb),"
                        "  'Verified verbatim against local Tata PDF.',"
                        "  'manufacturer_declared', 'source_observation_verified',"
                        "  'not_derived', 'exact_oem_declared', false"
                        ") AS pub_internal_ok, "
                        "mobius.is_permitted_internal_research_spec("
                        "  'draft', CAST(:q AS jsonb), NULL,"
                        "  'manufacturer_declared', 'source_observation_verified',"
                        "  'not_derived', 'exact_oem_declared', false"
                        ") AS no_note_ok, "
                        "mobius.is_permitted_internal_research_spec("
                        "  'draft', CAST(:q AS jsonb), 'Has note',"
                        "  'manufacturer_declared', NULL,"
                        "  'not_derived', 'exact_oem_declared', false"
                        ") AS no_obs_ok"
                    ),
                    {"q": audited_oem_q},
                )
                .mappings()
                .one()
            )
            assert row["exact_ok"] is False
            assert row["draft_internal_ok"] is True
            assert row["pub_internal_ok"] is False
            assert row["no_note_ok"] is False
            assert row["no_obs_ok"] is False
            conn.rollback()
    finally:
        engine.dispose()


@pytest.mark.db
class TestReadinessReportingConsistency(TestTrack3DatabaseHardening):
    def test_blocked_draft_dataset_is_not_marked_research_eligible(
        self, seeded: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        engine, label, _ids = seeded  # type: ignore[misc]
        blocked_label = f"readiness-blocked-{uuid4()}"
        ready_label = f"readiness-ok-{uuid4()}"
        with engine.begin() as db:
            blocked = self._clone_draft(db, label, blocked_label, redistributable=False)
            ready = self._clone_draft(db, label, ready_label, redistributable=False)
            bad_q = (
                '{"source_type":"manufacturer","verification":"verified","origin":"india",'
                '"transformation":"none","estimation_basis":"estimated","publication_status":"draft"}'
            )
            # Simulate an un-audited estimated legacy exemption revoked by 0020
            db.execute(
                text(
                    "UPDATE mobius.vehicle_specification "
                    "SET evidence_class = 'manufacturer_declared', "
                    "    source_observation_status = NULL, derivation_status = NULL, "
                    "    evidence_grade = NULL, assumption_note = NULL, "
                    "    legacy_classification_exempt = false, "
                    "    quality = CAST(:q AS jsonb) "
                    "WHERE variant_id = :v AND code = 'battery_capacity_kwh'"
                ),
                {"v": blocked["variant_id"], "q": bad_q},
            )
            good_q = (
                '{"source_type":"manufacturer","verification":"verified","origin":"india",'
                '"transformation":"none","estimation_basis":"estimated","publication_status":"draft",'
                '"spec_grade":"exact_oem_declared","is_exact_oem_spec":true}'
            )
            db.execute(
                text(
                    "UPDATE mobius.vehicle_specification "
                    "SET evidence_class = 'manufacturer_declared', "
                    "    source_observation_status = 'source_observation_verified', "
                    "    derivation_status = 'not_derived', "
                    "    evidence_grade = 'exact_oem_declared', "
                    "    assumption_note = 'Audited OEM brochure figure; estimation_basis "
                    "retained as estimated.', "
                    "    legacy_classification_exempt = false, "
                    "    quality = CAST(:q AS jsonb) "
                    "WHERE variant_id = :v AND code = 'battery_capacity_kwh'"
                ),
                {"v": ready["variant_id"], "q": good_q},
            )

        monkeypatch.setattr(
            execution_module,
            "load_characterisation",
            lambda include_research=False: {METHOD: deepcopy(TEST_FACTOR_SET)},
        )
        adapter = _adapter_with_factors()
        token = "readiness-token-check"
        service = ExecutionService(
            engine,
            adapter,
            timeout_s=10,
            poll_s=0.02,
            allow_internal_educational_use=True,
            allow_research_characterisation=True,
            internal_access_token=token,
        )
        with TestClient(create_app(service), headers={"X-Mobius-Internal-Token": token}) as client:
            versions = {v["label"]: v for v in client.get("/api/v1/dataset-versions").json()}
            assert versions[blocked_label]["research_eligible"] is False
            assert versions[ready_label]["research_eligible"] is True
            health = client.get("/health").json()
            assert health["internal_calculation_executable"] is True

            # New run on blocked_label is refused while ready_label succeeds
            blocked_res = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(blocked["variant_id"]),
                    "scenario": self._scenario(blocked_label),
                },
            )
            assert blocked_res.status_code == 409
            ready_res = client.post(
                "/api/v1/runs",
                json={
                    "variant_id": str(ready["variant_id"]),
                    "scenario": self._scenario(ready_label),
                },
            )
            assert ready_res.status_code == 202

    def test_quality_attribution_versioning_preserves_legacy_and_rejects_mismatch(
        self, seeded: object
    ) -> None:
        """Stamp v2 quality semantics; preserve legacy reruns; reject mismatched versions."""
        from copy import deepcopy

        from app.engine_adapter import SyntheticMatrixAdapter
        from app.execution import QUALITY_ATTRIBUTION_VERSION
        from app.provenance.snapshot import canonical_json, snapshot_hash
        from app.run_store import enqueue
        from tests.synthetic_fixture import seed_synthetic

        engine, _label, _ids = seeded  # type: ignore[misc]
        synth_label = f"synthetic-qa-{uuid4().hex[:8]}"
        svc = ExecutionService(engine, SyntheticMatrixAdapter(), timeout_s=10)
        with engine.begin() as conn:
            vid, _bev_id, var_id = seed_synthetic(conn, synth_label)

        client = TestClient(create_app(svc))

        def _drain_until_done(run_id: str) -> None:
            while client.get(f"/api/v1/runs/{run_id}").json()["status"] in {"queued", "running"}:
                assert svc.process_once() is True

        new_resp = client.post(
            "/api/v1/runs",
            json={"variant_id": str(var_id), "scenario": self._scenario(synth_label)},
        )
        assert new_resp.status_code == 202, new_resp.text
        new_id = new_resp.json()["id"]
        _drain_until_done(new_id)
        new_res = client.get(f"/api/v1/runs/{new_id}/results")
        assert new_res.status_code == 200, new_res.text
        assert new_res.json()["versions"].get("quality_attribution") == QUALITY_ATTRIBUTION_VERSION

        with engine.begin() as conn:
            base_snapshot = dict(
                conn.execute(
                    text("SELECT snapshot FROM mobius.calc_run WHERE id = :id"),
                    {"id": new_id},
                ).scalar_one()
            )
            legacy_snapshot = deepcopy(base_snapshot)
            legacy_versions = dict(legacy_snapshot["versions"])
            legacy_versions.pop("quality_attribution", None)
            legacy_snapshot["versions"] = legacy_versions
            legacy_id, legacy_hash = enqueue(conn, vid, var_id, legacy_snapshot, "numpy-fallback")

        _drain_until_done(str(legacy_id))
        stored_before = client.get(f"/api/v1/runs/{legacy_id}/results")
        assert stored_before.status_code == 200, stored_before.text
        before_json = stored_before.json()
        assert "quality_attribution" not in before_json["versions"]

        rerun_resp = client.post(f"/api/v1/runs/{legacy_id}/rerun")
        assert rerun_resp.status_code == 202, rerun_resp.text
        rerun_id = rerun_resp.json()["id"]
        assert rerun_id != str(legacy_id)
        _drain_until_done(rerun_id)
        rerun_json = client.get(f"/api/v1/runs/{rerun_id}/results").json()
        assert rerun_json["snapshot_hash"] == legacy_hash
        assert rerun_json["quality_shares"] == before_json["quality_shares"]
        assert client.get(f"/api/v1/runs/{legacy_id}/results").json() == before_json

        with engine.begin() as conn:
            bad_snapshot = deepcopy(base_snapshot)
            bad_snapshot["versions"] = {
                **bad_snapshot["versions"],
                "quality_attribution": "stage-parameter-v1-incompatible",
            }
            bad_id, _ = enqueue(conn, vid, var_id, bad_snapshot, "numpy-fallback")
            conn.execute(
                text(
                    "UPDATE mobius.calc_run SET snapshot = CAST(:s AS jsonb), "
                    "snapshot_hash = :h WHERE id = :id"
                ),
                {
                    "s": canonical_json(bad_snapshot),
                    "h": snapshot_hash(bad_snapshot),
                    "id": bad_id,
                },
            )
        mismatch_resp = client.post(f"/api/v1/runs/{bad_id}/rerun")
        assert mismatch_resp.status_code == 409
        assert mismatch_resp.json()["error"]["code"] == "VERSION_MISMATCH"
        _drain_until_done(str(bad_id))
        bad_status = client.get(f"/api/v1/runs/{bad_id}").json()
        assert bad_status["status"] == "failed"
        assert bad_status["error"]["code"] == "VERSION_MISMATCH"
        assert QUALITY_ATTRIBUTION_VERSION == "stage-parameter-v2"

        # Historical Era 1 (pre-be7706e 5-key quality_shares without attribution_basis):
        # stored result must remain retrievable (200) while rerun rejects ambiguously (409).
        with engine.begin() as conn:
            era1_id, _ = enqueue(conn, vid, var_id, legacy_snapshot, "numpy-fallback")
            era1_payload = deepcopy(before_json)
            era1_qs = {
                k: v
                for k, v in era1_payload["quality_shares"].items()
                if k in {"by_field", "proxy", "adapted", "estimated", "user_assumption"}
            }
            era1_payload["run_id"] = str(era1_id)
            era1_payload["quality_shares"] = era1_qs
            conn.execute(
                text(
                    "UPDATE mobius.calc_run SET status = 'succeeded', "
                    "finished_at = now() WHERE id = :id"
                ),
                {"id": era1_id},
            )
            era1_res_id = conn.execute(
                text(
                    "INSERT INTO mobius.result "
                    "(run_id, total_kg_co2e, eol_credit_kg_co2e, quality_shares, payload) "
                    "VALUES (:rid, :tot, :eol, CAST(:qs AS jsonb), CAST(:pay AS jsonb)) "
                    "RETURNING id"
                ),
                {
                    "rid": era1_id,
                    "tot": era1_payload["total_kg_co2e"],
                    "eol": era1_payload["eol_credit_kg_co2e"],
                    "qs": canonical_json(era1_qs),
                    "pay": canonical_json(era1_payload),
                },
            ).scalar_one()
            for stage_item in era1_payload["stages"]:
                conn.execute(
                    text(
                        "INSERT INTO mobius.result_stage (result_id, stage, kg_co2e) "
                        "VALUES (:res_id, CAST(:stage AS mobius.lca_stage), :kg)"
                    ),
                    {
                        "res_id": era1_res_id,
                        "stage": stage_item["stage"],
                        "kg": stage_item["kg_co2e"],
                    },
                )
        era1_get = client.get(f"/api/v1/runs/{era1_id}/results")
        assert era1_get.status_code == 200, era1_get.text
        assert era1_get.json()["quality_shares"].get("positive_total_kg_co2e") is None
        era1_rerun = client.post(f"/api/v1/runs/{era1_id}/rerun")
        assert era1_rerun.status_code == 409
        assert era1_rerun.json()["error"]["code"] == "VERSION_MISMATCH"


def test_vehicle_ingest_declared_classification_rules() -> None:
    """Explicit `declared` basis requires official un-derived sources without fake 'measured'."""
    spec = Specification(
        code="battery_capacity_kwh",
        value=45.0,
        unit="kWh",
        locator="Brochure p. 2",
        source_id=uuid4(),
        quality=Quality(
            source_type="manufacturer",
            verification="verified",
            origin="india",
            transformation="none",
            estimation_basis="declared",
            publication_status="draft",
        ),
        evidence_class="manufacturer_declared",
        evidence_grade="exact_oem_declared",
    )
    assert spec.quality.estimation_basis == "declared"
    assert spec.evidence_grade == "exact_oem_declared"

    with pytest.raises(ValueError, match="declared estimation_basis requires primary"):
        Specification(
            code="battery_capacity_kwh",
            value=45.0,
            unit="kWh",
            assumption_note="Team guess masquerading as declared",
            quality=Quality(
                source_type="team",
                verification="verified",
                origin="india",
                transformation="none",
                estimation_basis="declared",
                publication_status="draft",
            ),
        )

    with pytest.raises(ValueError):
        Specification(
            code="battery_capacity_kwh",
            value=45.0,
            unit="kWh",
            locator="Derived note",
            source_id=uuid4(),
            quality=Quality(
                source_type="manufacturer",
                verification="verified",
                origin="india",
                transformation="derived",
                estimation_basis="declared",
                publication_status="draft",
            ),
            evidence_class="manufacturer_declared",
            evidence_grade="exact_oem_declared",
        )


@pytest.mark.db
def test_migration_0022_explicit_declared_oem_gate() -> None:
    """0022 permits primary `declared` OEM specs and blocks invalid ones."""
    url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE_URL to test migration 0022 against isolated DB")
    sql_0022 = (
        Path(__file__).resolve().parents[2]
        / "db"
        / "migrations"
        / "0022_explicit_declared_spec_classification.sql"
    ).read_text(encoding="utf-8")
    stripped_0022 = "\n".join(
        line
        for line in sql_0022.splitlines()
        if line.strip().upper() not in {"BEGIN;", "COMMIT;"}
        and not line.strip().upper().startswith("SET SEARCH_PATH")
    )
    from sqlalchemy import create_engine

    engine = create_engine(url)
    declared_q = (
        '{"source_type":"manufacturer","verification":"verified","origin":"india",'
        '"transformation":"none","estimation_basis":"declared","publication_status":"draft",'
        '"spec_grade":"exact_oem_declared","is_exact_oem_spec":true}'
    )
    declared_cert_q = (
        '{"source_type":"government","verification":"verified","origin":"india",'
        '"transformation":"none","estimation_basis":"declared","publication_status":"draft",'
        '"spec_grade":"certified_test","is_exact_oem_spec":true}'
    )
    declared_team_q = (
        '{"source_type":"team","verification":"verified","origin":"india",'
        '"transformation":"none","estimation_basis":"declared","publication_status":"draft",'
        '"spec_grade":"exact_oem_declared","is_exact_oem_spec":true}'
    )
    declared_unverified_q = (
        '{"source_type":"manufacturer","verification":"unverified","origin":"india",'
        '"transformation":"none","estimation_basis":"declared","publication_status":"draft",'
        '"spec_grade":"exact_oem_declared","is_exact_oem_spec":true}'
    )
    declared_derived_q = (
        '{"source_type":"manufacturer","verification":"verified","origin":"india",'
        '"transformation":"derived","estimation_basis":"declared","publication_status":"draft",'
        '"spec_grade":"exact_oem_declared","is_exact_oem_spec":true}'
    )
    declared_no_exact_flag_q = (
        '{"source_type":"manufacturer","verification":"verified","origin":"india",'
        '"transformation":"none","estimation_basis":"declared","publication_status":"draft"}'
    )
    est_q = (
        '{"source_type":"manufacturer","verification":"verified","origin":"india",'
        '"transformation":"none","estimation_basis":"estimated","publication_status":"draft",'
        '"spec_grade":"exact_oem_declared","is_exact_oem_spec":true}'
    )
    try:
        with engine.connect() as conn:
            conn.execute(text(stripped_0022))
            row = (
                conn.execute(
                    text(
                        "SELECT "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dq AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS declared_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dcq AS jsonb), 'certified_test',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'certified_test', false"
                        ") AS declared_cert_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dt AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS declared_team_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dq AS jsonb), 'model_family_range',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'model_family_range', false"
                        ") AS declared_range_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dq AS jsonb), 'manufacturer_declared',"
                        "  'unpinned_external_reference', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS declared_unpinned_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dq AS jsonb), 'manufacturer_declared',"
                        "  'unverified_observation', 'not_derived',"
                        "  'unverified_candidate', false"
                        ") AS declared_wrong_variant_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:du AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS declared_unverified_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dd AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS declared_derived_q_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dq AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'derivation_verified',"
                        "  'exact_oem_declared', false"
                        ") AS declared_derived_status_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:dnf AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS declared_null_exact_flag_ok, "
                        "mobius.is_exact_verified_vehicle_spec("
                        "  CAST(:eq AS jsonb), 'manufacturer_declared',"
                        "  'source_observation_verified', 'not_derived',"
                        "  'exact_oem_declared', false"
                        ") AS estimated_still_blocked"
                    ),
                    {
                        "dq": declared_q,
                        "dcq": declared_cert_q,
                        "dt": declared_team_q,
                        "du": declared_unverified_q,
                        "dd": declared_derived_q,
                        "dnf": declared_no_exact_flag_q,
                        "eq": est_q,
                    },
                )
                .mappings()
                .one()
            )
            assert row["declared_ok"] is True
            assert row["declared_cert_ok"] is True
            assert row["declared_team_ok"] is False
            assert row["declared_range_ok"] is False
            assert row["declared_unpinned_ok"] is False
            assert row["declared_wrong_variant_ok"] is False
            assert row["declared_unverified_ok"] is False
            assert row["declared_derived_q_ok"] is False
            assert row["declared_derived_status_ok"] is False
            assert row["declared_null_exact_flag_ok"] is False
            assert row["estimated_still_blocked"] is False
            conn.rollback()
    finally:
        engine.dispose()


def test_mixed_input_use_stage_does_not_inherit_declared_from_spec() -> None:
    """Use-stage quality aggregates use-stage parameters and never leaks `declared` from specs."""
    from app.execution import _aggregate_use_phase_quality

    # BEV with one verified declared/measured grid_ef and an estimated eta_batt must resolve to
    # `estimated`, NOT `declared` or `measured`.
    bev_indexed = {
        "grid_ef": {
            "source_type": "government",
            "verification": "verified",
            "origin": "india",
            "transformation": "none",
            "estimation_basis": "measured",
            "publication_status": "draft",
        },
        "eta_batt": {
            "source_type": "team",
            "verification": "verified",
            "origin": "india",
            "transformation": "none",
            "estimation_basis": "estimated",
            "publication_status": "draft",
        },
        "eta_chg": {
            "source_type": "industry",
            "verification": "verified",
            "origin": "india",
            "transformation": "none",
            "estimation_basis": "measured",
            "publication_status": "draft",
        },
        "lambda_td": {
            "source_type": "government",
            "verification": "verified",
            "origin": "india",
            "transformation": "none",
            "estimation_basis": "measured",
            "publication_status": "draft",
        },
    }
    agg = _aggregate_use_phase_quality(bev_indexed, "BEV", set())
    assert agg is not None
    assert agg["estimation_basis"] == "estimated"
    assert agg["source_type"] == "team"
    assert agg["verification"] == "verified"

    # Mixed user assumption must degrade verification & mark estimated/team.
    agg_assumed = _aggregate_use_phase_quality(bev_indexed, "BEV", {"grid_ef"})
    assert agg_assumed is not None
    assert agg_assumed["verification"] == "unverified"
    assert agg_assumed["estimation_basis"] == "estimated"
    assert agg_assumed["source_type"] == "team"

    # Purely measured use parameters resolve to `measured` with primary driver source_type.
    pure_measured = {
        k: {**v, "source_type": "government", "estimation_basis": "measured"}
        for k, v in bev_indexed.items()
    }
    agg_pure = _aggregate_use_phase_quality(pure_measured, "BEV", set())
    assert agg_pure is not None
    assert agg_pure["estimation_basis"] == "measured"
    assert agg_pure["source_type"] == "government"


@pytest.mark.db
def test_sql_and_payload_classification_attack_vectors() -> None:
    """Enforce Phase D guards against spoofing, trim/fuel swaps, and SQL bypasses."""
    from pydantic import ValidationError
    from sqlalchemy import create_engine
    from sqlalchemy.exc import IntegrityError

    from app.vehicle_ingest import Quality, Specification
    from tests.production_fixture import seed_production

    url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set MOBIUS_TEST_DATABASE_URL to test SQL classification constraints")

    # 1. API Pydantic payload rejects claiming `declared` with team/adapted/derived inputs.
    with pytest.raises(ValidationError):
        Specification(
            code="battery_pack_mass_kg",
            value=283.02,
            unit="kg",
            source_id=uuid4(),
            locator="Estimate",
            evidence_class="manufacturer_declared",
            source_observation_status="source_observation_verified",
            derivation_status="not_derived",
            evidence_grade="exact_oem_declared",
            quality=Quality(
                source_type="team",
                verification="verified",
                origin="india",
                transformation="none",
                estimation_basis="declared",
                publication_status="draft",
            ),
        )

    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            # 2. Direct SQL predicate blocks estimated/proxy/family/trim-mismatch/unverified cases.
            vectors = [
                # Estimated row attempting exact_oem_declared grade
                (
                    '{"source_type":"manufacturer","verification":"verified","origin":"india",'
                    '"transformation":"none","estimation_basis":"estimated","spec_grade":"exact_oem_declared",'
                    '"is_exact_oem_spec":true}',
                    "manufacturer_declared",
                    "source_observation_verified",
                    "not_derived",
                    "exact_oem_declared",
                    True,
                    False,
                ),
                # Model-family range used as exact mandatory spec (even with legacy exemption)
                (
                    '{"source_type":"manufacturer","verification":"verified","origin":"india",'
                    '"transformation":"none","estimation_basis":"declared","spec_grade":"model_family_range",'
                    '"is_exact_oem_spec":false}',
                    "model_family_range",
                    "source_observation_verified",
                    "not_derived",
                    "model_family_range",
                    True,
                    False,
                ),
                # Historical proxy converted to verified flag without exact grade
                (
                    '{"source_type":"peer_reviewed","verification":"verified","origin":"india",'
                    '"transformation":"none","estimation_basis":"declared","spec_grade":"historical_literature_proxy",'
                    '"is_exact_oem_spec":false}',
                    "estimated",
                    "source_observation_verified",
                    "not_derived",
                    "historical_literature_proxy",
                    False,
                    False,
                ),
                # Wrong-trim/wrong-fuel mismatch held unverified
                (
                    '{"source_type":"manufacturer","verification":"unverified","origin":"india",'
                    '"transformation":"none","estimation_basis":"declared","is_exact_oem_spec":false}',
                    "unverified_candidate",
                    "unpinned_external_evidence",
                    "not_derived",
                    "unverified_candidate",
                    False,
                    False,
                ),
                # Genuine audited primary declared OEM spec accepted by 0022 strict gate
                (
                    '{"source_type":"manufacturer","verification":"verified","origin":"india",'
                    '"transformation":"none","estimation_basis":"declared","is_exact_oem_spec":true}',
                    "manufacturer_declared",
                    "source_observation_verified",
                    "not_derived",
                    "exact_oem_declared",
                    False,
                    True,
                ),
            ]
            for qual, ev_cls, src_obs, deriv, grade, exempt, expected in vectors:
                ok = conn.execute(
                    text(
                        "SELECT mobius.is_exact_verified_vehicle_spec("
                        "CAST(:q AS jsonb), :ec, :so, :ds, :eg, :ex)"
                    ),
                    {
                        "q": qual,
                        "ec": ev_cls,
                        "so": src_obs,
                        "ds": deriv,
                        "eg": grade,
                        "ex": exempt,
                    },
                ).scalar_one()
                assert ok is expected, (ev_cls, grade, exempt, ok)

            # 3. Direct SQL CHECK constraints reject bogus evidence_grade / class values.
            src_label = f"test-sql-check-src-{uuid4()}"
            draft_label = f"test-sql-check-draft-{uuid4()}"
            seed_production(conn, src_label)
            draft = TestTrack3DatabaseHardening._clone_draft(
                conn, src_label, draft_label, redistributable=True
            )
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(
                    text(
                        "UPDATE mobius.vehicle_specification SET evidence_grade = 'fabricated' "
                        "WHERE variant_id = :v AND code = 'kerb_weight_kg'"
                    ),
                    {"v": draft["variant_id"]},
                )
            # 4. Deleting vehicle_composition exposes NO_COMPOSITION blocker cleanly.
            conn.execute(
                text("DELETE FROM mobius.vehicle_composition WHERE variant_id = :v"),
                {"v": draft["variant_id"]},
            )
            blockers = set(
                conn.execute(
                    text("SELECT rule FROM mobius.publish_blockers(:d)"),
                    {"d": draft["dataset_id"]},
                ).scalars()
            )
            assert "NO_COMPOSITION" in blockers
            conn.rollback()
    finally:
        engine.dispose()
