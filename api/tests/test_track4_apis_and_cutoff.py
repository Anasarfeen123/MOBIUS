"""Focused tests for Track 4 endpoints, historical disclosure, and cast-Al sensitivity."""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, text

from app.config import get_settings
from app.engine_adapter import ProductionNumpyAdapter
from app.errors import MobiusError
from app.execution import ExecutionService, require_run_disclosure
from app.main import create_app
from app.production_model import apply_cast_al_recycled_share
from app.provenance.ids import mobius_uuid5
from app.schemas import GridScenario, Scenario
from tests import test_track3_hardening as _hardening_mod
from tests.production_fixture import METHOD, TEST_FACTOR_SET, seed_production


def _delete_draft_dataset(db: Connection, dataset_id: object) -> None:
    db.execute(
        text(
            "DELETE FROM mobius.exchange_source WHERE exchange_id IN "
            "(SELECT e.id FROM mobius.exchange e JOIN mobius.process p ON p.id = e.process_id "
            " WHERE p.dataset_version_id = :d)"
        ),
        {"d": dataset_id},
    )
    db.execute(
        text(
            "DELETE FROM mobius.exchange WHERE process_id IN "
            "(SELECT id FROM mobius.process WHERE dataset_version_id = :d)"
        ),
        {"d": dataset_id},
    )
    db.execute(
        text(
            "DELETE FROM mobius.vehicle_product_system WHERE variant_id IN "
            "(SELECT id FROM mobius.vehicle_variant WHERE dataset_version_id = :d)"
        ),
        {"d": dataset_id},
    )
    db.execute(
        text(
            "DELETE FROM mobius.vehicle_composition WHERE variant_id IN "
            "(SELECT id FROM mobius.vehicle_variant WHERE dataset_version_id = :d)"
        ),
        {"d": dataset_id},
    )
    db.execute(
        text(
            "DELETE FROM mobius.vehicle_specification WHERE variant_id IN "
            "(SELECT id FROM mobius.vehicle_variant WHERE dataset_version_id = :d)"
        ),
        {"d": dataset_id},
    )
    db.execute(
        text("DELETE FROM mobius.vehicle_variant WHERE dataset_version_id = :d"),
        {"d": dataset_id},
    )
    db.execute(text("DELETE FROM mobius.process WHERE dataset_version_id = :d"), {"d": dataset_id})
    db.execute(
        text("DELETE FROM mobius.parameter WHERE dataset_version_id = :d"), {"d": dataset_id}
    )
    db.execute(text("DELETE FROM mobius.unit WHERE dataset_version_id = :d"), {"d": dataset_id})
    db.execute(
        text("DELETE FROM mobius.unit_family WHERE dataset_version_id = :d"), {"d": dataset_id}
    )
    db.execute(text("DELETE FROM mobius.dataset_version WHERE id = :d"), {"d": dataset_id})


def test_cast_al_recycled_share_rewrites_primary_and_secondary_symmetrically() -> None:
    # 40 kg wrought + 88.64489 kg cast -> 0.12864489 t total primary at 0% secondary
    product_system: dict[str, object] = {
        "root": "nexon-petrol-vehicle",
        "processes": [
            {
                "code": "nexon-petrol-vehicle",
                "inputs": [
                    {
                        "provider": "aluminium-primary-india",
                        "unit": "t",
                        "amount": 0.12864489,
                        "cutoff": False,
                    },
                    {
                        "provider": "aluminium-secondary-india",
                        "unit": "t",
                        "amount": 0.0,
                        "cutoff": False,
                    },
                    {
                        "provider": "steel-india-bfbof",
                        "unit": "t",
                        "amount": 0.70,
                        "cutoff": False,
                    },
                ],
            }
        ],
    }

    zero_sec = apply_cast_al_recycled_share(
        product_system,
        0.0,
        wrought_al_tonnes=0.04,
        cast_al_tonnes=0.08864489,
    )
    assert zero_sec is not product_system
    z_inputs = {i["provider"]: i["amount"] for i in zero_sec["processes"][0]["inputs"]}
    assert z_inputs["aluminium-primary-india"] == pytest.approx(0.12864489)
    assert z_inputs["aluminium-secondary-india"] == pytest.approx(0.0)
    assert z_inputs["steel-india-bfbof"] == pytest.approx(0.70)

    full_sec = apply_cast_al_recycled_share(
        product_system,
        1.0,
        wrought_al_tonnes=0.04,
        cast_al_tonnes=0.08864489,
    )
    f_inputs = {i["provider"]: i["amount"] for i in full_sec["processes"][0]["inputs"]}
    assert f_inputs["aluminium-primary-india"] == pytest.approx(0.04)
    assert f_inputs["aluminium-secondary-india"] == pytest.approx(0.08864489)
    total_z = z_inputs["aluminium-primary-india"] + z_inputs["aluminium-secondary-india"]
    total_f = f_inputs["aluminium-primary-india"] + f_inputs["aluminium-secondary-india"]
    assert total_f == pytest.approx(total_z)


def test_cast_al_bounds_rejected_on_scenario() -> None:
    ok = Scenario(
        dataset_version="test",
        lifetime_km=150000,
        years=10,
        grid_scenario=GridScenario.CONSTANT,
        blend="E0",
        full_chain=False,
        occupancy=1,
        battery_replacement=0,
        cell_country="IN",
        overrides={"cast_al_recycled_share": 0.5},
    )
    assert ok.overrides["cast_al_recycled_share"] == pytest.approx(0.5)

    with pytest.raises(ValueError, match="cast_al_recycled_share"):
        Scenario(
            dataset_version="test",
            lifetime_km=150000,
            years=10,
            grid_scenario=GridScenario.CONSTANT,
            blend="E0",
            full_chain=False,
            occupancy=1,
            battery_replacement=0,
            cell_country="IN",
            overrides={"cast_al_recycled_share": 1.2},
        )


def test_retired_historical_run_disclosure_allows_public_and_blocks_restricted() -> None:
    class _FakeConn:
        def __init__(self, row: dict[str, Any]) -> None:
            self._row = row

        def execute(self, *_args: object, **_kwargs: object) -> object:
            row = self._row

            class _Res:
                def scalar_one_or_none(self) -> bool:
                    return row["public_allowed"]

                def mappings(self) -> object:
                    return self

                def first(self) -> dict[str, Any]:
                    return row

            return _Res()

    base_row: dict[str, Any] = {
        "is_synthetic": False,
        "research_reference_only": False,
        "status": "retired",
        "public_allowed": True,
        "vehicle_unusable": False,
        "vehicle_nonredistributable": False,
        "param_unusable": False,
        "param_nonredistributable": False,
        "spec_unusable": False,
        "spec_nonredistributable": False,
        "comp_unusable": False,
        "comp_nonredistributable": False,
        "exchange_unusable": False,
        "exchange_nonredistributable": False,
    }
    ds_id, var_id = uuid4(), uuid4()

    # 1) Retired historical run under public scope + all redistributable licences is readable.
    require_run_disclosure(
        _FakeConn(base_row),  # type: ignore[arg-type]
        ds_id,
        var_id,
        allow_internal_educational_use=False,
        run_disclosure_scope="public",
    )

    # 2) Retired historical run under restricted scope stays blocked to public callers.
    with pytest.raises(MobiusError) as exc:
        require_run_disclosure(
            _FakeConn(base_row),  # type: ignore[arg-type]
            ds_id,
            var_id,
            allow_internal_educational_use=False,
            run_disclosure_scope="restricted",
        )
    assert exc.value.code == "SOURCE_REQUIRED"
    assert exc.value.status_code == 409

    # 3) Even under public scope, if any current source forbids redistribution, fail closed.
    non_redist = {**base_row, "public_allowed": False, "exchange_nonredistributable": True}
    with pytest.raises(MobiusError) as exc2:
        require_run_disclosure(
            _FakeConn(non_redist),  # type: ignore[arg-type]
            ds_id,
            var_id,
            allow_internal_educational_use=False,
            run_disclosure_scope="public",
        )
    assert exc2.value.code == "SOURCE_REQUIRED"

    # 4) Internal authorized callers retain access to restricted historical runs.
    require_run_disclosure(
        _FakeConn(non_redist),  # type: ignore[arg-type]
        ds_id,
        var_id,
        allow_internal_educational_use=True,
        run_disclosure_scope="restricted",
    )


@pytest.mark.db
def test_track4_catalog_processes_observations_sources_and_variants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    monkeypatch.setenv("MOBIUS_DATABASE_URL", url)
    get_settings.cache_clear()
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    tag = f"track4-{uuid4().hex[:8]}"
    draft_label = f"test-t4-draft-{tag}"

    unusable_lic_id = mobius_uuid5(f"t4-lic-unusable:{tag}")
    internal_lic_id = mobius_uuid5(f"t4-lic-internal:{tag}")
    unusable_src_id = mobius_uuid5(f"t4-src-unusable:{tag}")
    internal_src_id = mobius_uuid5(f"t4-src-internal:{tag}")
    unusable_proc_id = mobius_uuid5(f"t4-proc-unusable:{tag}")
    internal_proc_id = mobius_uuid5(f"t4-proc-internal:{tag}")
    unusable_ex_id = mobius_uuid5(f"t4-ex-unusable:{tag}")
    internal_ex_id = mobius_uuid5(f"t4-ex-internal:{tag}")

    with engine.begin() as db:
        pub_label = f"test-production-{tag}"
        published_variant_id = seed_production(db, pub_label)["pinned"]
        draft = _hardening_mod.TestTrack3DatabaseHardening._clone_draft(
            db, pub_label, draft_label, redistributable=True
        )
        db.execute(
            text("""
                UPDATE mobius.vehicle_variant AS draft
                SET make = original.make, model = original.model, variant = original.variant
                FROM mobius.vehicle_variant original
                JOIN mobius.dataset_version v ON v.id = original.dataset_version_id
                WHERE draft.id = :draft_id AND v.label = :published_label
                  AND original.id = :published_variant
            """),
            {
                "draft_id": draft["variant_id"],
                "published_label": pub_label,
                "published_variant": published_variant_id,
            },
        )
        unit_kg = db.execute(
            text("SELECT id FROM mobius.unit WHERE dataset_version_id = :d AND symbol = 'kg'"),
            {"d": draft["dataset_id"]},
        ).scalar_one()
        db.execute(
            text(
                "INSERT INTO mobius.licence (id, code, original_licence, may_store_values, "
                "may_transform_values, may_redistribute_values, may_redistribute_documents, "
                "attribution, reviewed_on, notes) VALUES "
                "(:id, :code, 'Locked Rights', false, false, false, false, "
                "'Locked Lab', current_date, 'no storage/transform allowed')"
            ),
            {"id": unusable_lic_id, "code": f"LIC-LOCKED-{tag}"},
        )
        db.execute(
            text(
                "INSERT INTO mobius.licence (id, code, original_licence, may_store_values, "
                "may_transform_values, may_redistribute_values, may_redistribute_documents, "
                "attribution, reviewed_on, notes) VALUES "
                "(:id, :code, 'Internal Research Rights', true, true, false, false, "
                "'Internal Lab', current_date, 'internal allowed, public redacted')"
            ),
            {"id": internal_lic_id, "code": f"LIC-INT-{tag}"},
        )
        db.execute(
            text(
                "INSERT INTO mobius.source (id, citation_key, title, publisher, edition, url, "
                "source_type, licence_id) VALUES (:id, :ck, 'Locked Study', "
                "'Locked Lab', '2026', 'https://example.invalid/locked', 'industry', :lid)"
            ),
            {"id": unusable_src_id, "ck": f"locked-src-{tag}", "lid": unusable_lic_id},
        )
        db.execute(
            text(
                "INSERT INTO mobius.source (id, citation_key, title, publisher, edition, url, "
                "source_type, licence_id) VALUES (:id, :ck, 'Internal Study', "
                "'Internal Lab', '2026', 'https://example.invalid/internal', 'industry', :lid)"
            ),
            {"id": internal_src_id, "ck": f"internal-src-{tag}", "lid": internal_lic_id},
        )
        for pid, pcode, pname in (
            (unusable_proc_id, f"locked-proc-{tag}", "Locked Process"),
            (internal_proc_id, f"internal-proc-{tag}", "Internal Process"),
        ):
            db.execute(
                text(
                    "INSERT INTO mobius.process (id, dataset_version_id, code, name, stage, "
                    "boundary, gas_basis, gwp_set, embeds_electricity, geography, reference_year, "
                    "source_type, verification, origin, origin_geography, origin_year, "
                    "transformation, estimation_basis, publication_status) VALUES "
                    "(:id, :dv, :code, :name, 'components', 'cradle_to_gate', "
                    "'co2e', :gwp, false, 'IN', 2026, 'industry', 'verified', 'india', 'IN', "
                    "2026, 'none', 'measured', 'reviewed')"
                ),
                {
                    "id": pid,
                    "dv": draft["dataset_id"],
                    "code": pcode,
                    "name": pname,
                    "gwp": METHOD,
                },
            )
        for eid, pid, fc, sid, loc in (
            (
                unusable_ex_id,
                unusable_proc_id,
                f"locked-flow-{tag}",
                unusable_src_id,
                "SECRET-PAGE-99",
            ),
            (
                internal_ex_id,
                internal_proc_id,
                f"internal-flow-{tag}",
                internal_src_id,
                "INTERNAL-PAGE-7",
            ),
        ):
            db.execute(
                text(
                    "INSERT INTO mobius.exchange (id, process_id, direction, flow_code, "
                    "is_reference, is_elementary, amount, unit_id, is_cutoff) VALUES "
                    "(:id, :pid, 'output', :fc, false, true, 12.345, :uid, false)"
                ),
                {"id": eid, "pid": pid, "fc": fc, "uid": unit_kg},
            )
            db.execute(
                text(
                    "INSERT INTO mobius.exchange_source (exchange_id, source_id, role, "
                    "attribution_weight, locator) VALUES (:eid, :sid, :role, 1.0, :loc)"
                ),
                {
                    "eid": eid,
                    "sid": sid,
                    "loc": loc,
                    "role": "supporting" if eid == unusable_ex_id else "primary",
                },
            )
        db.execute(
            text("""
                INSERT INTO mobius.exchange_source (exchange_id, source_id, role, locator)
                SELECT :exchange_id, id, 'primary', 'Public fixture locator'
                FROM mobius.source WHERE citation_key = :citation_key
            """),
            {"exchange_id": unusable_ex_id, "citation_key": f"draft-src-{draft_label}"},
        )

    adapter = ProductionNumpyAdapter(
        approved_methods=(METHOD,),
        approved_factor_sets={METHOD: TEST_FACTOR_SET},
    )
    pub_service = ExecutionService(engine, adapter, allow_internal_educational_use=False)
    token = f"tok-{tag}"
    int_service = ExecutionService(
        engine,
        adapter,
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
        internal_access_token=token,
    )

    try:
        with (
            TestClient(create_app(pub_service)) as pub_client,
            TestClient(
                create_app(int_service), headers={"X-Mobius-Internal-Token": token}
            ) as int_client,
        ):
            v_res = pub_client.get(
                "/api/v1/variants",
                params={"dataset_version": pub_label, "limit": 10, "offset": 0},
            )
            assert v_res.status_code == 200, v_res.text
            variants = v_res.json()
            assert len(variants) >= 2
            for v in variants:
                assert v["vehicle_identity_id"]
                assert v["coverage_status"] in {
                    "complete",
                    "incomplete",
                    "metadata_only",
                    "unknown",
                }
                assert isinstance(v["coverage_reasons"], list)
            draft_variants = int_client.get(
                "/api/v1/variants", params={"dataset_version": draft_label}
            )
            assert draft_variants.status_code == 200
            (draft_vehicle,) = draft_variants.json()
            published_ev = next(v for v in variants if v["id"] == str(published_variant_id))
            assert draft_vehicle["dataset_version"] == draft_label
            assert published_ev["dataset_version"] == pub_label
            assert draft_vehicle["id"] != published_ev["id"]
            assert draft_vehicle["vehicle_identity_id"] == published_ev["vehicle_identity_id"]

            assert (
                pub_client.get(
                    "/api/v1/processes", params={"dataset_version": draft_label}
                ).status_code
                == 403
            )

            p1 = pub_client.get(
                "/api/v1/processes",
                params={"dataset_version": pub_label, "limit": 2},
            )
            assert p1.status_code == 200, p1.text
            b1 = p1.json()
            assert len(b1["items"]) == 2
            assert b1["total"] >= 3
            assert b1["next_cursor"] is not None
            assert isinstance(b1["category_counts"], dict)
            for item in b1["items"]:
                assert {
                    "id",
                    "code",
                    "name",
                    "category",
                    "stage",
                    "dataset_version",
                    "verified_observation_count",
                    "unverified_observation_count",
                    "source_count",
                    "disclosure_status",
                    "verification",
                    "gwp_set",
                    "boundary",
                }.issubset(item.keys())

            p2 = pub_client.get(
                "/api/v1/processes",
                params={"dataset_version": pub_label, "limit": 2, "cursor": b1["next_cursor"]},
            )
            assert p2.status_code == 200
            seen_ids = {i["id"] for i in b1["items"]}
            assert seen_ids.isdisjoint({i["id"] for i in p2.json()["items"]})

            # Locked observation (may_store=False) is withheld even for internal callers
            obs_locked = int_client.get(
                "/api/v1/observations",
                params={"dataset_version": draft_label, "process_id": str(unusable_proc_id)},
            )
            assert obs_locked.status_code == 200, obs_locked.text
            lo = obs_locked.json()["items"][0]
            assert lo["value"] is None
            assert lo["withheld"] is not None
            assert lo["may_redistribute_values"] is False
            assert lo["source"]["locator"] == ""
            assert {
                "source_type",
                "verification",
                "origin",
                "transformation",
                "estimation_basis",
                "publication_status",
            } == set(lo["quality"].keys())

            # Searching by hidden locator text MUST return 0 items
            leak_check = int_client.get(
                "/api/v1/observations",
                params={"dataset_version": draft_label, "q": "SECRET-PAGE-99"},
            )
            assert leak_check.status_code == 200
            assert leak_check.json()["total"] == 0

            # Internal observation returns full value & locator to authorized caller
            obs_int = int_client.get(
                "/api/v1/observations",
                params={"dataset_version": draft_label, "process_id": str(internal_proc_id)},
            )
            assert obs_int.status_code == 200
            io0 = obs_int.json()["items"][0]
            assert io0["value"] == pytest.approx(12.345)
            assert io0["withheld"] is None
            assert io0["may_redistribute_values"] is False
            assert io0["source"]["locator"] == "INTERNAL-PAGE-7"

            # A known UUID does not disclose private source identity or metadata.
            src_pub = pub_client.get(f"/api/v1/sources/{internal_src_id}")
            assert src_pub.status_code == 404
            assert "Internal Study" not in src_pub.text

            src_int = int_client.get(f"/api/v1/sources/{internal_src_id}")
            assert src_int.status_code == 200
            si = src_int.json()
            assert si["title"] == "Internal Study"
            assert si["citation_key"] == f"internal-src-{tag}"
            assert isinstance(si["history"], list)

            assert pub_client.get(f"/api/v1/sources/{uuid4()}").status_code == 404
    finally:
        with engine.begin() as db:
            _delete_draft_dataset(db, draft["dataset_id"])
            for sid in (unusable_src_id, internal_src_id):
                db.execute(text("DELETE FROM mobius.source WHERE id = :s"), {"s": sid})
            for lid in (unusable_lic_id, internal_lic_id):
                db.execute(text("DELETE FROM mobius.licence WHERE id = :l"), {"l": lid})
            db.execute(
                text(
                    "DELETE FROM mobius.source_document WHERE source_id IN "
                    "(SELECT id FROM mobius.source WHERE citation_key = :ck)"
                ),
                {"ck": f"draft-src-{draft_label}"},
            )
            db.execute(
                text("DELETE FROM mobius.source WHERE citation_key = :ck"),
                {"ck": f"draft-src-{draft_label}"},
            )
            db.execute(
                text("DELETE FROM mobius.licence WHERE code = :c"),
                {"c": f"DRAFT-{draft_label}"},
            )
        engine.dispose()
