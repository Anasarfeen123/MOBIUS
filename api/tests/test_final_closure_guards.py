"""Regression tests for final closure guards in analysis.py and strict_graph_sync.py."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from scripts.consolidation import strict_graph_sync
from sqlalchemy import create_engine, text

from app.engine_adapter import ProductionNumpyAdapter
from app.errors import MobiusError
from app.execution import ExecutionService, active_characterisation_sets
from app.routers.analysis import stored_result


def _make_strict_bundle(
    src_row: dict,
    *,
    table: str = "mobius.dataset_version",
    key: dict[str, str],
    destination: str = "dest",
    sf: str = "a" * 64,
    tf: str = "b" * 64,
    source_remaps: list[dict] | None = None,
    document_remaps: list[dict] | None = None,
    extra_approval: dict | None = None,
):
    h = strict_graph_sync.digest(src_row)
    manifest = {
        "destination": destination,
        "entries": [{"table": table, "key": key, "sha256": h, "row": src_row}],
    }
    approval = {
        "table": table,
        "key": key,
        "scope": "cloud_team",
        "rights_basis": "cc-by-4.0-reviewed",
        "rights_reviewed": True,
        "source_sha256": h,
        "sha256": h,
        **(extra_approval or {}),
    }
    review = {
        "destination": destination,
        "manifest_sha256": strict_graph_sync.digest(manifest),
        "reviewer": "reviewer",
        "approved_at": datetime.now(UTC).isoformat(),
        "basis": "test",
        "source_fingerprint": sf,
        "target_fingerprint": tf,
        "source_remaps": source_remaps or [],
        "document_remaps": document_remaps or [],
        "row_approvals": [approval],
        "existing_scope_rows": [],
    }
    return manifest, review, strict_graph_sync.digest(review)


def test_strict_sync_blocks_override_private_and_cli_fence(tmp_path: Path) -> None:
    ds_id = str(uuid4())
    row = {"id": ds_id, "label": "ds-1", "status": "draft", "is_synthetic": False}
    man, rev, auth = _make_strict_bundle(
        row, key={"id": ds_id}, extra_approval={"allow_nonredist_team_quarantine": True}
    )
    with pytest.raises(ValueError, match="Nonredistribution override is disabled"):
        strict_graph_sync.validate_review(
            manifest=man,
            review=rev,
            authorized_review_digest=auth,
            destination="dest",
            source_read=lambda t, k: row,
            target_read=lambda t, k: None,
            primary_keys=lambda t: ("id",),
            provenance_fingerprints=lambda: ("a" * 64, "b" * 64),
            review_dependency=lambda t, s, a: None,
        )

    priv_id = str(uuid4())
    prow = {"id": priv_id, "canonical_identity": "src-1"}
    pman, prev, pauth = _make_strict_bundle(
        prow,
        table="mobius_private.evidence_source",
        key={"id": priv_id},
        extra_approval={"private_cohort_approved": True},
    )
    with pytest.raises(ValueError, match="Private graph transfer requires explicit rights"):
        strict_graph_sync.validate_review(
            manifest=pman,
            review=prev,
            authorized_review_digest=pauth,
            destination="dest",
            source_read=lambda t, k: prow,
            target_read=lambda t, k: None,
            primary_keys=lambda t: ("id",),
            provenance_fingerprints=lambda: ("a" * 64, "b" * 64),
            review_dependency=strict_graph_sync._build_dependency_checker(
                None,  # type: ignore[arg-type]
                None,  # type: ignore[arg-type]
                pman["entries"],
                {"mobius_private.evidence_source": ("id",)},
                target_reader=lambda t, k: None,
            ),
        )

    mfile = tmp_path / "m.json"
    rfile = tmp_path / "r.json"
    bfile = tmp_path / "b.json"
    hfile = tmp_path / "h.json"
    for f in (mfile, rfile, bfile, hfile):
        f.write_text("{}", encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.consolidation.strict_graph_sync",
            "--manifest",
            str(mfile),
            "--review",
            str(rfile),
            "--authorized-review-digest",
            "a" * 64,
            "--destination",
            "dest",
            "--target-mode",
            "local",
            "--backup-receipt",
            str(bfile),
            "--rehearsal-receipt",
            str(hfile),
            "--execute",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "MOBIUS_STRICT_CLI_WRITE_FENCE" in proc.stderr


def test_strict_sync_source_and_document_remap_guards() -> None:
    ds_id = str(uuid4())
    row = {"id": ds_id, "label": "ds-1", "status": "draft", "is_synthetic": False}
    s1, s2 = str(uuid4()), str(uuid4())
    l1, l2 = str(uuid4()), str(uuid4())
    src_obj = {
        "id": s1,
        "citation_key": "k1",
        "title": "T1",
        "licence_id": l1,
        "publisher": "PubA",
        "source_type": "report",
        "edition": "1",
        "published_on": "2025-01-01",
        "url": "https://example.com",
        "doi": None,
    }
    tgt_obj = {**src_obj, "id": s2, "licence_id": l2, "publisher": "PubB"}
    lic_obj = {
        "id": l1,
        "code": "CC-BY-4.0",
        "original_licence": "CC-BY-4.0",
        "may_store_values": True,
        "may_transform_values": True,
        "may_redistribute_values": True,
        "may_redistribute_documents": False,
        "attribution": "A",
    }
    tlic_obj = {**lic_obj, "id": l2}
    remaps = [
        {
            "source_id": s1,
            "target_source_id": s2,
            "citation_key": "k1",
            "source_sha256": strict_graph_sync.digest(src_obj),
            "target_sha256": strict_graph_sync.digest(tgt_obj),
            "licence_code": "CC-BY-4.0",
        }
    ]
    man, rev, auth = _make_strict_bundle(row, key={"id": ds_id}, source_remaps=remaps)

    def s_read(t: str, k: dict[str, str]):
        if t == "mobius.source":
            return src_obj
        if t == "mobius.licence":
            return lic_obj
        return row

    def t_read(t: str, k: dict[str, str]):
        if t == "mobius.source":
            return tgt_obj
        if t == "mobius.licence":
            return tlic_obj
        return None

    with pytest.raises(ValueError, match="Source remap substantive identity differs"):
        strict_graph_sync.validate_review(
            manifest=man,
            review=rev,
            authorized_review_digest=auth,
            destination="dest",
            source_read=s_read,
            target_read=t_read,
            primary_keys=lambda t: ("id",),
            provenance_fingerprints=lambda: ("a" * 64, "b" * 64),
            review_dependency=lambda t, s, a: None,
        )


@pytest.mark.db
def test_stored_result_stage_key_nan_and_float_tolerance() -> None:
    """Verify stored_result rejects wrong/missing/nonfinite stages and accepts 1e-11 rounding."""
    url = os.environ["MOBIUS_TEST_DATABASE_URL"]
    eng = create_engine(url)
    base = ProductionNumpyAdapter()
    ap, rs = active_characterisation_sets(
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
        adapter=base,
    )
    svc = ExecutionService(
        eng,
        ProductionNumpyAdapter(
            approved_methods=tuple(ap), approved_factor_sets=ap, research_factor_sets=rs
        ),
        allow_internal_educational_use=True,
        allow_research_characterisation=True,
    )
    with eng.connect() as db:
        rid = db.execute(
            text("""
            SELECT cr.id
            FROM mobius.calc_run cr
            JOIN mobius.result r ON r.run_id = cr.id
            JOIN mobius.dataset_version d ON d.id = cr.dataset_version_id
            WHERE cr.status = 'succeeded' AND NOT d.is_synthetic
            LIMIT 1
        """)
        ).scalar_one_or_none()
        if rid is None:
            pytest.skip("No non-synthetic succeeded run in mobius_test")

        class _MappingsWrapper:
            def __init__(self, rows: list[dict]) -> None:
                self._rows = rows

            def mappings(self):
                return self

            def all(self):
                return self._rows

            def first(self):
                return self._rows[0] if self._rows else None

        class _ProxyConn:
            def __init__(self, real, mode: str) -> None:
                self._real = real
                self._mode = mode

            def execute(self, stmt, params=None):
                sql_str = str(stmt)
                res = self._real.execute(stmt, params or {})
                if "FROM mobius.result_stage" in sql_str:
                    rows = [dict(r) for r in res.mappings().all()]
                    if self._mode == "nan":
                        rows[0]["kg_co2e"] = float("nan")
                    elif self._mode == "wrong_key":
                        rows[0]["stage"] = "WRONG_STAGE"
                    elif self._mode == "missing":
                        rows = rows[:-1]
                    return _MappingsWrapper(rows)
                if "FROM mobius.result WHERE" in sql_str and self._mode == "tiny_diff":
                    rows = [dict(r) for r in res.mappings().all()]
                    rows[0]["total_kg_co2e"] = float(rows[0]["total_kg_co2e"]) + 1e-11
                    return _MappingsWrapper(rows)
                return res

        # 1. Tiny 1e-11 float representation diff passes
        _, payload = stored_result(
            _ProxyConn(db, "tiny_diff"), rid, svc, allow_internal_educational_use=True
        )
        assert math.isfinite(payload["total_kg_co2e"])

        # 2. NaN stage value rejected
        with pytest.raises(MobiusError, match="Stored stages and payload disagree"):
            stored_result(_ProxyConn(db, "nan"), rid, svc, allow_internal_educational_use=True)

        # 3. Wrong stage key rejected
        with pytest.raises(MobiusError, match="Stored stages and payload disagree"):
            stored_result(
                _ProxyConn(db, "wrong_key"), rid, svc, allow_internal_educational_use=True
            )

        # 4. Missing stage rejected
        with pytest.raises(MobiusError, match="Stored stages and payload disagree"):
            stored_result(_ProxyConn(db, "missing"), rid, svc, allow_internal_educational_use=True)
    eng.dispose()
