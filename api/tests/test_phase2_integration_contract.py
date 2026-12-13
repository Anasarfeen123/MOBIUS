"""Release-candidate API contracts on disposable PostgreSQL."""

import base64
import os
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.engine_adapter import ProductionNumpyAdapter, SyntheticMatrixAdapter
from app.execution import ExecutionService, result_method_metadata
from app.main import create_app
from tests.test_publication_security import _draft, _source, _url


def test_result_method_means_pinned_evidence_and_preserves_unknown() -> None:
    identifier = "IPCC-AR6-GWP100-ERRATA-2025"
    snapshot = {
        "characterisation": identifier,
        "versions": {"engine": "fixture"},
        "characterisation_set": {"method": identifier, "status": "proposed", "version": "fixture"},
    }
    original = repr(snapshot)
    metadata = result_method_metadata(snapshot)
    assert metadata["versions"]["method"] == identifier
    assert metadata["characterisation"] == {
        "method_id": identifier,
        "edition": "errata_2025",
        "version": "fixture",
        "approval_status": "proposed",
        "status": "pinned",
    }
    assert repr(snapshot) == original
    assert (
        result_method_metadata({"characterisation": identifier})["characterisation"][
            "approval_status"
        ]
        == "unknown"
    )
    assert result_method_metadata({})["characterisation"]["status"] == "unavailable"
    synthetic = result_method_metadata(
        {
            "synthetic": True,
            "model_ref": "synthetic-seven-stage-v1",
            "versions": {"engine": SyntheticMatrixAdapter.version},
        }
    )
    assert synthetic["characterisation"]["approval_status"] == "illustrative"
    assert synthetic["versions"]["method"] == "synthetic-gwp100"


@pytest.mark.db
def test_reference_flows_source_comparison_and_request_boundaries() -> None:
    engine = create_engine(os.environ["MOBIUS_TEST_DATABASE_URL"])
    auth = {"Authorization": "Bearer fixture-token"}
    try:
        with psycopg.connect(_url()) as conn:
            old, new = _draft(conn), _draft(conn)
            first, second = (_source(conn, redistributable=v) for v in (True, False))
            correction = uuid4()
            conn.execute(
                """
                INSERT INTO mobius.correction (
                    id, code, found_on, old_dataset_version_id, new_dataset_version_id,
                    item, problem, evidence
                ) VALUES (%s, %s, current_date, %s, %s, 'fixture', 'fixture', 'fixture')
                """,
                (correction, str(correction), old, new),
            )
            same_version = uuid4()
            conn.execute(
                """
                INSERT INTO mobius.correction (
                    id, code, found_on, old_dataset_version_id, new_dataset_version_id,
                    item, problem, evidence
                ) VALUES (%s, %s, current_date, %s, %s, 'fixture', 'metadata', 'fixture')
                """,
                (same_version, str(same_version), new, new),
            )
            for version, source, value in ((old, first, 1), (new, second, 5467)):
                conn.execute(
                    """
                    INSERT INTO mobius.parameter (
                        dataset_version_id, code, description, unit_symbol, base_value,
                        source_id, locator, verification
                    )
                    VALUES (%s,'fixture-code','fixture','kg',%s,%s,%s,'verified')
                    """,
                    (version, value, source, "sample" if source == first else "hidden locator"),
                )
            process = uuid4()
            conn.execute(
                """
                INSERT INTO mobius.process (
                    id, dataset_version_id, code, name, boundary, gas_basis,
                    geography, source_type, verification, origin, estimation_basis
                )
                VALUES (%s,%s,'fixture-proc','fixture','cradle_to_gate','co2','IN',
                        'team','verified','india','measured')
                """,
                (process, new),
            )
            conn.execute(
                """
                WITH family AS (
                    INSERT INTO mobius.unit_family (dataset_version_id,code,reference_unit)
                    VALUES (%s,'mass','kg') RETURNING id
                ), unit AS (
                    INSERT INTO mobius.unit (
                        dataset_version_id,family_id,symbol,factor_to_reference
                    )
                    SELECT %s,id,'kg',1 FROM family RETURNING id
                )
                INSERT INTO mobius.exchange (
                    id,process_id,direction,flow_code,amount,unit_id,is_reference,is_elementary
                )
                SELECT gen_random_uuid(),%s,'output',f.code,1,unit.id,f.ref,NOT f.ref
                FROM unit CROSS JOIN
                    (VALUES ('reference-output',true),('emission',false)) f(code,ref)
                """,
                (new, new, process),
            )
            version_label = conn.execute(
                "SELECT label FROM mobius.dataset_version WHERE id=%s", (new,)
            ).fetchone()
            assert version_label
        service = ExecutionService(
            engine,
            ProductionNumpyAdapter(),
            allow_internal_educational_use=True,
            internal_access_token="fixture-token",
        )
        root = "/api/v1"
        path = f"{root}/corrections/{correction}/source-differences"
        with TestClient(create_app(service)) as client:
            assert client.get(path).status_code == 403
            assert client.post(path, headers=auth).status_code == 405
            listing = client.get(
                f"{root}/corrections", params={"dataset_version": version_label[0]}, headers=auth
            ).json()["items"]
            applicability = {row["id"]: row["source_comparison"] for row in listing}
            assert applicability[str(correction)] == "paired"
            assert applicability[str(same_version)] == "not_applicable"
            missing_pair = client.get(
                f"{root}/corrections/{same_version}/source-differences", headers=auth
            )
            assert missing_pair.status_code == 404
            assert missing_pair.json()["error"]["code"] == "SOURCE_COMPARISON_NOT_APPLICABLE"

            changes = client.get(path, headers=auth)
            assert changes.status_code == 200, changes.text
            assert "no-store" in changes.headers["cache-control"]
            assert "authorization" in changes.headers["vary"].lower()
            assert "5467" not in changes.text and "hidden locator" not in changes.text
            rows = changes.json()["items"]
            assert len(rows) == 1
            assert rows[0]["previous"]["value"] == 1
            assert rows[0]["previous"]["citation"]["locator"] == "sample"
            assert rows[0]["successor"]["withheld"]
            assert rows[0]["successor"]["value"] is None
            assert rows[0]["successor"]["citation"] is None
            assert rows[0]["successor"]["licence"]["may_redistribute_values"] is False
            assert client.get(path, headers=auth, params={"limit": 101}).status_code == 422
            assert (
                client.get(
                    f"{root}/corrections/{uuid4()}/source-differences", headers=auth
                ).status_code
                == 404
            )

            params = {"dataset_version": version_label[0], "process_id": str(process)}
            result = client.get(f"{root}/observations", params=params, headers=auth)
            assert result.status_code == 200, result.text
            items = {item["code"]: item for item in result.json()["items"]}
            assert items["reference-output"]["quality"]["verification"] == "verified"
            assert items["reference-output"]["is_reference"] is True
            assert items["reference-output"]["observation_kind"] == "reference_flow"
            assert items["reference-output"]["citation_status"] == "missing"
            assert items["emission"]["observation_kind"] == "inventory_observation"
            summary = client.get(
                f"{root}/processes", params={"dataset_version": version_label[0]}, headers=auth
            )
            assert summary.status_code == 200, summary.text
            assert summary.json()["items"][0]["verified_observation_count"] == 1
            bad_cursor = base64.urlsafe_b64encode(b'{"offset":9223372036854775808}').decode()
            assert (
                client.get(
                    f"{root}/observations", params={**params, "cursor": bad_cursor}, headers=auth
                ).status_code
                == 422
            )
            login = client.post(f"{root}/internal/session", json={"token": "é"})
            assert login.status_code == 403
            assert login.json()["error"]["code"] == "INTERNAL_ACCESS_DENIED"
    finally:
        engine.dispose()
