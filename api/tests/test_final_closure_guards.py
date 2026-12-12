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
    repo_root = str(Path(__file__).resolve().parents[2])
    existing_pp = os.environ.get("PYTHONPATH", "")
    sub_env = {
        **os.environ,
        "PYTHONPATH": f"{repo_root}{os.pathsep}{existing_pp}" if existing_pp else repo_root,
        "MOBIUS_PG_HOST": "127.0.0.1",
        "MOBIUS_PG_PORT": "1",
    }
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
            "local:mobius_test",
            "--target-mode",
            "local",
            "--target-db",
            "mobius_test",
            "--backup-receipt",
            str(bfile),
            "--rehearsal-receipt",
            str(hfile),
            "--execute",
        ],
        cwd=repo_root,
        env=sub_env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "Destination must match manifest and review destination" in proc.stderr

    # Negative unit checks for validate_cli_destination_and_receipts
    valid_b = {
        "destination": "local:mobius_test",
        "verified_restore": True,
        "backup_sha256": "c" * 64,
        "pre_target_fingerprint": "b" * 64,
    }
    valid_h = {
        "mode": "committed",
        "manifest_sha256": strict_graph_sync.digest(man),
        "review_sha256": strict_graph_sync.digest(rev),
        "authorized_review_digest": auth,
        "rehearsal_restored_from_backup_sha256": "c" * 64,
        "post_target_fingerprint": "d" * 64,
        "txid": "12345",
        "inserted": 1,
    }
    sman, srev, sauth = _make_strict_bundle(row, key={"id": ds_id}, destination="local:mobius_test")
    valid_h["manifest_sha256"] = strict_graph_sync.digest(sman)
    valid_h["review_sha256"] = strict_graph_sync.digest(srev)
    valid_h["authorized_review_digest"] = sauth

    with pytest.raises(ValueError, match="Local target mode cannot target a Supabase destination"):
        sman_supa, srev_supa, sauth_supa = _make_strict_bundle(
            row, key={"id": ds_id}, destination="supabase:jldfgzzhcathebqtpnwu"
        )
        strict_graph_sync.validate_cli_destination_and_receipts(
            target_mode="local",
            target_db="mobius_test",
            supabase_user="postgres.jldfgzzhcathebqtpnwu",
            destination="supabase:jldfgzzhcathebqtpnwu",
            manifest=sman_supa,
            review=srev_supa,
            authorized_review_digest=sauth_supa,
            backup_receipt={**valid_b, "destination": "supabase:jldfgzzhcathebqtpnwu"},
            rehearsal_receipt=valid_h,
        )

    with pytest.raises(ValueError, match="verified_restore=true"):
        strict_graph_sync.validate_cli_destination_and_receipts(
            target_mode="local",
            target_db="mobius_test",
            supabase_user="postgres.jldfgzzhcathebqtpnwu",
            destination="local:mobius_test",
            manifest=sman,
            review=srev,
            authorized_review_digest=sauth,
            backup_receipt={**valid_b, "verified_restore": False},
            rehearsal_receipt=valid_h,
        )

    with pytest.raises(ValueError, match="backup_sha256"):
        strict_graph_sync.validate_cli_destination_and_receipts(
            target_mode="local",
            target_db="mobius_test",
            supabase_user="postgres.jldfgzzhcathebqtpnwu",
            destination="local:mobius_test",
            manifest=sman,
            review=srev,
            authorized_review_digest=sauth,
            backup_receipt=valid_b,
            rehearsal_receipt={**valid_h, "rehearsal_restored_from_backup_sha256": "e" * 64},
        )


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


@pytest.mark.parametrize(
    ("invalid", "expected"),
    [
        ("destination", "Destination must match manifest and review destination"),
        ("dry_destination", "Destination must match manifest and review destination"),
        ("dry_manifest", "Manifest must be a JSON object"),
        ("authorization", "Review digest not authorized"),
        ("manifest", "Reviewed manifest mismatch"),
        ("backup", "Backup receipt must confirm verified_restore=true"),
        ("missing_backup", "Verified backup and rehearsal receipt files are required"),
        ("rehearsal", "Rehearsal receipt must record mode='committed'"),
    ],
)
def test_strict_sync_cli_invalid_request_never_connects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid: str, expected: str
) -> None:
    import json

    row = {"id": str(uuid4())}
    manifest, review, auth = _make_strict_bundle(
        row, key={"id": row["id"]}, destination="local:mobius_test"
    )
    backup = {
        "destination": "local:mobius_test",
        "verified_restore": True,
        "backup_sha256": "c" * 64,
        "pre_target_fingerprint": review["target_fingerprint"],
    }
    rehearsal = {
        "mode": "committed",
        "manifest_sha256": strict_graph_sync.digest(manifest),
        "review_sha256": strict_graph_sync.digest(review),
        "authorized_review_digest": auth,
        "rehearsal_restored_from_backup_sha256": backup["backup_sha256"],
        "post_target_fingerprint": "d" * 64,
        "txid": "1",
        "inserted": 1,
    }
    if invalid == "backup":
        backup["verified_restore"] = False
    elif invalid == "rehearsal":
        rehearsal["mode"] = "dry_run"
    elif invalid == "manifest":
        review["manifest_sha256"] = "0" * 64
        auth = strict_graph_sync.digest(review)
    elif invalid == "authorization":
        auth = "0" * 64
    destination = "wrong" if invalid in {"destination", "dry_destination"} else "local:mobius_test"
    if invalid == "dry_manifest":
        manifest = []
    paths = [
        tmp_path / name
        for name in ("manifest.json", "review.json", "backup.json", "rehearsal.json")
    ]
    for path, value in zip(paths, (manifest, review, backup, rehearsal), strict=True):
        path.write_text(json.dumps(value), encoding="utf-8")
    if invalid == "missing_backup":
        paths[2].unlink()

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Database connection opened before offline validation")

    monkeypatch.setattr(strict_graph_sync, "local_conn", forbidden)
    monkeypatch.setattr(strict_graph_sync, "remote_conn", forbidden)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "strict_graph_sync",
            "--manifest",
            str(paths[0]),
            "--review",
            str(paths[1]),
            "--authorized-review-digest",
            auth,
            "--destination",
            destination,
            "--target-mode",
            "local",
            "--target-db",
            "mobius_test",
            "--backup-receipt",
            str(paths[2]),
            "--rehearsal-receipt",
            str(paths[3]),
            *([] if invalid.startswith("dry_") else ["--execute"]),
        ],
    )
    with pytest.raises((ValueError, TypeError, FileNotFoundError), match=expected):
        strict_graph_sync.main()


def test_strict_sync_dry_run_needs_no_execution_receipts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    row = {"id": str(uuid4())}
    manifest, review, auth = _make_strict_bundle(
        row, key={"id": row["id"]}, destination="local:mobius_test"
    )
    mfile = tmp_path / "manifest.json"
    rfile = tmp_path / "review.json"
    mfile.write_text(json.dumps(manifest), encoding="utf-8")
    rfile.write_text(json.dumps(review), encoding="utf-8")

    def reached_live_stage(*args: object, **kwargs: object) -> None:
        raise AssertionError("offline validation succeeded")

    monkeypatch.setattr(strict_graph_sync, "local_conn", reached_live_stage)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "strict_graph_sync",
            "--manifest",
            str(mfile),
            "--review",
            str(rfile),
            "--authorized-review-digest",
            auth,
            "--destination",
            "local:mobius_test",
            "--target-mode",
            "local",
            "--target-db",
            "mobius_test",
            "--backup-receipt",
            str(tmp_path / "absent-backup.json"),
            "--rehearsal-receipt",
            str(tmp_path / "absent-rehearsal.json"),
        ],
    )
    with pytest.raises(AssertionError, match="offline validation succeeded"):
        strict_graph_sync.main()


@pytest.mark.skipif(
    os.environ.get("MOBIUS_TEST_DATABASE") != "1",
    reason="requires MOBIUS_TEST_DATABASE=1",
)
def test_strict_sync_cli_execute_positive_pg_integration(tmp_path: Path) -> None:
    import json

    import psycopg
    from psycopg.rows import dict_row
    from sqlalchemy.engine import make_url

    test_url = make_url(os.environ["MOBIUS_TEST_DATABASE_URL"])
    pg_host = test_url.host or "127.0.0.1"
    pg_port = str(test_url.port or 5432)
    pg_user = test_url.username or "mobius"
    pg_pass = test_url.password or "mobius"
    admin_dsn = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/postgres"

    suffix = uuid4().hex[:8]
    src_db = f"mobius_sync_cli_src_{suffix}"
    reh_db = f"mobius_sync_cli_reh_{suffix}"
    dst_db = f"mobius_sync_cli_dst_{suffix}"

    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        for d in (src_db, reh_db, dst_db):
            admin.execute(f"DROP DATABASE IF EXISTS {d}")
            admin.execute(f"CREATE DATABASE {d}")

    migrations_dir = Path(__file__).resolve().parents[2] / "db" / "migrations"
    migration_files = sorted(migrations_dir.glob("*.sql"))
    assert migration_files, f"No migrations found in {migrations_dir}"

    try:
        for d in (src_db, reh_db, dst_db):
            with psycopg.connect(
                f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{d}",
                autocommit=True,
            ) as dconn:
                for mf in migration_files:
                    dconn.execute(mf.read_text(encoding="utf-8"))

        src_dsn = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{src_db}"
        reh_dsn = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{reh_db}"
        dst_dsn = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{dst_db}"

        new_ds_id = str(uuid4())
        with psycopg.connect(src_dsn, autocommit=True, row_factory=dict_row) as sconn:
            sconn.execute(
                """
                INSERT INTO mobius.dataset_version (
                    id, label, status, is_synthetic, research_reference_only
                )
                VALUES (%s, %s, 'draft', false, false)
                """,
                (new_ds_id, "cli-positive-sync-test-2026"),
            )
            live_ds_row = dict(
                sconn.execute(
                    "SELECT * FROM mobius.dataset_version WHERE id = %s", (new_ds_id,)
                ).fetchone()
            )
            src_fp = strict_graph_sync.strict_provenance_fingerprint(sconn)

        with psycopg.connect(dst_dsn, row_factory=dict_row) as dconn:
            tgt_fp = strict_graph_sync.strict_provenance_fingerprint(dconn)

        dest = f"local:{dst_db}"
        manifest, review, auth_digest = _make_strict_bundle(
            live_ds_row,
            table="mobius.dataset_version",
            key={"id": new_ds_id},
            destination=dest,
            sf=src_fp,
            tf=tgt_fp,
        )

        # Rehearsal commit against reh_db
        with (
            psycopg.connect(src_dsn, row_factory=dict_row) as sconn,
            psycopg.connect(reh_dsn, row_factory=dict_row) as rconn,
        ):
            reh_res = strict_graph_sync.execute_reviewed_graph_transfer(
                sconn,
                rconn,
                manifest=manifest,
                review=review,
                authorized_review_digest=auth_digest,
                destination=dest,
                execute=True,
            )
        assert reh_res["mode"] == "committed"

        backup_sha = "a" * 64
        backup_receipt = {
            "destination": dest,
            "verified_restore": True,
            "backup_sha256": backup_sha,
            "pre_target_fingerprint": tgt_fp,
        }
        rehearsal_receipt = {
            **reh_res,
            "authorized_review_digest": auth_digest,
            "rehearsal_restored_from_backup_sha256": backup_sha,
        }

        mfile = tmp_path / "manifest.json"
        rfile = tmp_path / "review.json"
        bfile = tmp_path / "backup_receipt.json"
        hfile = tmp_path / "rehearsal_receipt.json"
        out_file = tmp_path / "commit_receipt.json"
        mfile.write_text(json.dumps(manifest, default=str), encoding="utf-8")
        rfile.write_text(json.dumps(review, default=str), encoding="utf-8")
        bfile.write_text(json.dumps(backup_receipt), encoding="utf-8")
        hfile.write_text(json.dumps(rehearsal_receipt), encoding="utf-8")

        repo_root = str(Path(__file__).resolve().parents[2])
        existing_pp = os.environ.get("PYTHONPATH", "")
        cli_env = {
            **os.environ,
            "PYTHONPATH": f"{repo_root}{os.pathsep}{existing_pp}" if existing_pp else repo_root,
            "MOBIUS_PG_HOST": pg_host,
            "MOBIUS_PG_PORT": pg_port,
            "MOBIUS_PG_USER": pg_user,
            "MOBIUS_PG_PASSWORD": pg_pass,
        }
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
                auth_digest,
                "--destination",
                dest,
                "--source-db",
                src_db,
                "--target-mode",
                "local",
                "--target-db",
                dst_db,
                "--backup-receipt",
                str(bfile),
                "--rehearsal-receipt",
                str(hfile),
                "--receipt-out",
                str(out_file),
                "--execute",
            ],
            cwd=repo_root,
            env=cli_env,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stderr
        committed = json.loads(out_file.read_text(encoding="utf-8"))
        assert committed["mode"] == "committed"
        assert committed["post_commit_verified"] is True
        assert committed["inserted"] == 1

        with psycopg.connect(dst_dsn, row_factory=dict_row) as dconn:
            row = dconn.execute(
                "SELECT label FROM mobius.dataset_version WHERE id = %s", (new_ds_id,)
            ).fetchone()
            assert row is not None
            assert row["label"] == "cli-positive-sync-test-2026"
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as admin:
            for d in (src_db, reh_db, dst_db):
                admin.execute(f"DROP DATABASE IF EXISTS {d} WITH (FORCE)")


def test_numpy_solver_equilibration_preserves_singularity_guard() -> None:
    import numpy as np

    from app.engine.numpy_solver import SingularTechnosphereError, _solve_equilibrated

    # 1. Ill-scaled but mathematically valid 2x2 matrix (raw cond > 1e12, eq cond ~ 1.0)
    a_scaled = np.array([[1.0, -1.2e6], [0.0, 1.0]], dtype=np.float64)
    b_scaled = np.array([0.0, 1.0], dtype=np.float64)
    assert float(np.linalg.cond(a_scaled)) > 1e12
    x = _solve_equilibrated(a_scaled, b_scaled, condition_limit=1e12)
    assert np.allclose(x, np.array([1.2e6, 1.0]), rtol=1e-12, atol=1e-12)

    # 2. Truly singular matrix must be rejected
    a_true_singular = np.array([[1.0, 1.0], [1.0, 1.0]], dtype=np.float64)
    with pytest.raises(SingularTechnosphereError):
        _solve_equilibrated(a_true_singular, np.array([1.0, 1.0]), condition_limit=1e12)

    # 3. Nearly singular matrix (eq_cond > 1e12) must still be rejected
    a_nearly_singular = np.array([[1.0, 1.0], [1.0, 1.0 + 1e-15]], dtype=np.float64)
    with pytest.raises(SingularTechnosphereError, match="ill-conditioned"):
        _solve_equilibrated(a_nearly_singular, np.array([1.0, 1.0]), condition_limit=1e12)


def test_numpy_engine_calculate_uses_single_equilibrated_solve_and_versions_provenance() -> None:
    import numpy as np

    from app.engine.base import STAGES
    from app.engine.numpy_solver import MatrixModel, NumpyEngine

    n = 7
    tech = np.eye(n, dtype=np.float64)
    tech[0, 1] = -1.5e6  # raw condition > 1e12, equilibrated condition ~ 1.0
    assert float(np.linalg.cond(tech)) > 1e12

    interventions = np.eye(n, dtype=np.float64) * 2.0
    char = np.ones(n, dtype=np.float64)
    model = MatrixModel(
        technology=tech,
        interventions=interventions,
        characterisation=char,
        process_ids=[f"p:{s}" for s in STAGES],
        product_flow_ids=tuple(f"pf:{s}" for s in STAGES),
        elementary_flow_ids=tuple(f"ef:{s}" for s in STAGES),
        process_stages=tuple(STAGES),
        impact_method="IPCC AR6",
        impact_method_version="2021",
        export_manifest_sha256="a" * 64,
        demand_flow_id="pf:materials",
        demand_amount=1.0,
    )
    demand = np.ones(n, dtype=np.float64)
    res = NumpyEngine().calculate(model, demand)
    expected_p0_scale = 1.0 + 1.5e6
    assert math.isclose(res.process_scaling["p:materials"], expected_p0_scale, rel_tol=1e-12)
    assert math.isclose(res.inventory["ef:materials"], 2.0 * expected_p0_scale, rel_tol=1e-12)
    assert math.isclose(
        res.process_contributions_kg_co2e["p:materials"], 2.0 * expected_p0_scale, rel_tol=1e-12
    )
    assert res.solver_configuration["solver_algorithm"] == "equilibrated_inf_norm_v1"
    assert res.solver_configuration["backward_error_tolerance"] == 1e-12
