from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text

from app.errors import MobiusError
from app.execution import require_run_disclosure


def _sa_url() -> str:
    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"]
    return (
        "postgresql+psycopg://" + dsn[len("postgresql://") :]
        if dsn.startswith("postgresql://")
        else dsn
    )


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="Requires isolated disposable PostgreSQL (MOBIUS_TEST_DATABASE=1)",
)
def test_dependency_aware_require_run_disclosure() -> None:
    engine = create_engine(_sa_url())
    try:
        with engine.begin() as conn:
            dv_id = uuid.uuid4()
            var_id = uuid.uuid4()
            open_lic = uuid.uuid4()
            restr_lic = uuid.uuid4()
            open_src = uuid.uuid4()
            restr_src = uuid.uuid4()
            root_proc = uuid.uuid4()
            unrel_proc = uuid.uuid4()
            unit_id = uuid.uuid4()
            fam_id = uuid.uuid4()

            conn.execute(
                text(
                    "INSERT INTO mobius.licence(id, code, original_licence, may_store_values, "
                    "may_transform_values, may_redistribute_values, may_redistribute_documents, "
                    "attribution, reviewed_on) VALUES "
                    "(:oid, :ocode, 'Open', true, true, true, true, 'Open', CURRENT_DATE), "
                    "(:rid, :rcode, 'Restricted', true, false, false, false, 'Restr', CURRENT_DATE)"
                ),
                {
                    "oid": open_lic,
                    "ocode": f"OPEN-{open_lic.hex[:8]}",
                    "rid": restr_lic,
                    "rcode": f"RESTR-{restr_lic.hex[:8]}",
                },
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.source("
                    "id, citation_key, title, publisher, source_type, licence_id) VALUES "
                    "(:osid, :ock, 'Open Src', 'MOBIUS', 'government', :oid), "
                    "(:rsid, :rck, 'Restr Src', 'OEM', 'peer_reviewed', :rid)"
                ),
                {
                    "osid": open_src,
                    "ock": f"open-src-{open_src.hex[:8]}",
                    "oid": open_lic,
                    "rsid": restr_src,
                    "rck": f"restr-src-{restr_src.hex[:8]}",
                    "rid": restr_lic,
                },
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.dataset_version(id, label, status) "
                    "VALUES (:dv, :lbl, 'draft')"
                ),
                {"dv": dv_id, "lbl": f"dep-perm-{dv_id.hex[:8]}"},
            )
            sub = conn.execute(text("SELECT code FROM mobius.subcategory LIMIT 1")).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO mobius.vehicle_variant(id, dataset_version_id, subcategory_code, "
                    "powertrain_code, make, model, variant, model_year, source_id) "
                    "VALUES (:vid, :dv, :sub, 'BEV', 'Test', 'Dep', 'v1', 2026, :osid)"
                ),
                {"vid": var_id, "dv": dv_id, "sub": sub, "osid": open_src},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.unit_family("
                    "id, dataset_version_id, code, reference_unit) "
                    "VALUES (:fid, :dv, 'mass', 'kg')"
                ),
                {"fid": fam_id, "dv": dv_id},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.unit("
                    "id, dataset_version_id, family_id, symbol, factor_to_reference) "
                    "VALUES (:uid, :dv, :fid, 'kg', 1.0)"
                ),
                {"uid": unit_id, "dv": dv_id, "fid": fam_id},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.process("
                    "id, dataset_version_id, code, name, stage, boundary, gas_basis, "
                    "gwp_set, geography, source_type, origin, estimation_basis) VALUES "
                    "(:rp, :dv, :rc, 'Root', 'assembly', 'cradle_to_gate', 'co2e', "
                    "'ipcc_ar6', 'IN', 'team', 'india', 'measured'), "
                    "(:up, :dv, :uc, 'Unrelated', 'assembly', 'cradle_to_gate', 'co2e', "
                    "'ipcc_ar6', 'IN', 'team', 'india', 'measured')"
                ),
                {
                    "rp": root_proc,
                    "dv": dv_id,
                    "rc": f"root-{root_proc.hex[:8]}",
                    "up": unrel_proc,
                    "uc": f"unrel-{unrel_proc.hex[:8]}",
                },
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.vehicle_product_system("
                    "variant_id, engine, engine_version, model_ref, boundary, "
                    "characterisation, model_content_sha256) "
                    "VALUES (:vid, 'numpy-fallback', 'numpy-2.5.5', :mr, "
                    "'cradle_to_gate', 'ipcc_ar6', :h)"
                ),
                {
                    "vid": var_id,
                    "mr": f"root-{root_proc.hex[:8]}",
                    "h": "a" * 64,
                },
            )
            # Unused restricted metadata spec + unrelated benchmark param + unrelated exchange
            conn.execute(
                text(
                    "INSERT INTO mobius.vehicle_specification("
                    "variant_id, code, value, unit_symbol, quality, source_id, locator) "
                    "VALUES (:vid, 'max_power_kw', 90.0, 'kW', '{}'::jsonb, :rsid, 'p.2')"
                ),
                {"vid": var_id, "rsid": restr_src},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.parameter("
                    "dataset_version_id, code, description, unit_symbol, base_value, "
                    "source_id, locator) "
                    "VALUES (:dv, 'research-benchmark-unused', 'Bench', 'kg', 1.0, :rsid, 'p.3')"
                ),
                {"dv": dv_id, "rsid": restr_src},
            )
            ex_unrel = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO mobius.exchange("
                    "id, process_id, flow_code, direction, amount, unit_id, is_elementary) "
                    "VALUES (:eid, :up, 'co2', 'output', 1.0, :uid, true)"
                ),
                {"eid": ex_unrel, "up": unrel_proc, "uid": unit_id},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.exchange_source(exchange_id, source_id, role, locator) "
                    "VALUES (:eid, :rsid, 'primary', 'p.4')"
                ),
                {"eid": ex_unrel, "rsid": restr_src},
            )

            # 1. Unused restricted metadata / unrelated param / unrelated exchange must pass
            require_run_disclosure(conn, dv_id, var_id, allow_internal_educational_use=True)

            # 2. Restricted reachable exchange DOES block
            ex_reach = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO mobius.exchange("
                    "id, process_id, flow_code, direction, amount, unit_id, is_elementary) "
                    "VALUES (:eid, :rp, 'co2', 'output', 1.0, :uid, true)"
                ),
                {"eid": ex_reach, "rp": root_proc, "uid": unit_id},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.exchange_source(exchange_id, source_id, role, locator) "
                    "VALUES (:eid, :rsid, 'primary', 'p.5')"
                ),
                {"eid": ex_reach, "rsid": restr_src},
            )
            with pytest.raises(MobiusError, match="storage and transformation"):
                require_run_disclosure(conn, dv_id, var_id, allow_internal_educational_use=True)

            # Remove reachable exchange, test restricted required spec
            conn.execute(
                text("DELETE FROM mobius.exchange_source WHERE exchange_id = :eid"),
                {"eid": ex_reach},
            )
            conn.execute(
                text(
                    "INSERT INTO mobius.vehicle_specification("
                    "variant_id, code, value, unit_symbol, quality, source_id, locator) "
                    "VALUES (:vid, 'arai_fuel_efficiency_kmpl', 20.0, 'km/L', "
                    "'{}'::jsonb, :rsid, 'p.6')"
                ),
                {"vid": var_id, "rsid": restr_src},
            )
            with pytest.raises(MobiusError, match="storage and transformation"):
                require_run_disclosure(conn, dv_id, var_id, allow_internal_educational_use=True)

            # Deliberately omitting required spec from snapshot must NOT bypass permission check
            with pytest.raises(MobiusError, match="storage and transformation"):
                require_run_disclosure(
                    conn,
                    dv_id,
                    var_id,
                    allow_internal_educational_use=True,
                    snapshot={"specifications": {}, "parameter_provenance": {}},
                )
            conn.rollback()
    finally:
        engine.dispose()
