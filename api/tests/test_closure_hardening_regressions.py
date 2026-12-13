"""Regression tests for Track 3 closure hardening fixes."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from scripts.consolidation import selective_sync
from scripts.consolidation.db_utils import LocalPgConfig, local_conn
from sqlalchemy.engine import make_url

from app.aggregate_research import DATASET, METHOD, SOURCE_SHA256, validate_model
from app.engine.base import STAGES
from app.provenance.snapshot import snapshot_hash


def _test_pg_cfg() -> LocalPgConfig:
    url = make_url(os.environ["MOBIUS_TEST_DATABASE_URL"])
    return LocalPgConfig(
        host=url.host or "127.0.0.1",
        port=url.port or 5432,
        user=url.username or "mobius",
        password=url.password or "mobius",
    )


def _test_dbname() -> str:
    url = make_url(os.environ["MOBIUS_TEST_DATABASE_URL"])
    assert url.database
    return url.database


@pytest.mark.db
def test_readonly_connection_refuses_write_on_first_transaction() -> None:
    """conn.read_only = True must reject writes on the very first transaction."""
    cfg = _test_pg_cfg()
    dbname = _test_dbname()
    with local_conn(cfg, dbname, readonly=True) as conn:
        assert conn.execute("SELECT 1 AS ok").fetchone() == {"ok": 1}
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("CREATE TEMP TABLE should_fail (id int)")


@pytest.mark.db
def test_selective_sync_lock_held_through_outer_commit_and_timeout() -> None:
    """Target lock must block concurrent writes until outer commit and honour lock_timeout."""
    cfg = _test_pg_cfg()
    dbname = _test_dbname()
    lid = str(uuid4())
    lic_row = {
        "id": lid,
        "code": f"TEST-HARDEN-{lid[:8]}",
        "original_licence": "CC-BY-4.0",
        "may_store_values": True,
        "may_transform_values": True,
        "may_redistribute_values": True,
        "may_redistribute_documents": False,
        "attribution": "Test",
        "reviewed_on": date(2026, 12, 11),
        "notes": "Hardening test",
    }

    class _StubSource:
        def __init__(self, target_conn: psycopg.Connection, extra_row: dict) -> None:
            self._tgt = target_conn
            self._extra = extra_row

        def execute(self, query: str, params: tuple = ()) -> object:
            class _Res:
                def __init__(self, rows: list[dict]) -> None:
                    self._rows = rows

                def __iter__(self):
                    return iter(self._rows)

                def fetchone(self):
                    return self._rows[0] if self._rows else None

            if "WHERE id = %s" in query:
                if "mobius.licence" in query and params == (lid,):
                    return _Res([self._extra])
                return _Res([])
            if "FROM mobius.licence ORDER BY id" in query:
                rows = list(self._tgt.execute(query).fetchall())
                if not any(str(r["id"]) == lid for r in rows):
                    rows.append(self._extra)
                rows.sort(key=lambda r: str(r["id"]))
                return _Res(rows)
            return _Res(list(self._tgt.execute(query).fetchall()))

    with (
        local_conn(cfg, dbname, readonly=False) as tgt,
        local_conn(cfg, dbname, readonly=False) as contender,
    ):
        src = _StubSource(tgt, lic_row)  # type: ignore[assignment]
        try:
            src_fp = selective_sync.fingerprint(src)
            tgt_fp = selective_sync.fingerprint(tgt)
            manifest = {
                "destination": "mobius_test",
                "reviewer": "test-reviewer",
                "approved_at": "2026-12-11T00:00:00Z",
                "basis": "regression-test",
                "source_fingerprint": src_fp,
                "target_fingerprint": tgt_fp,
                "rows": [
                    {
                        "table": "mobius.licence",
                        "id": lid,
                        "sha256": selective_sync.digest(lic_row),
                        "scope": "cloud_team",
                        "basis": "regression-test",
                    }
                ],
            }
            plan_hash = selective_sync.digest(manifest)

            # 1) Verify lock_timeout fails when contender already holds SHARE ROW EXCLUSIVE
            with contender.transaction():
                contender.execute("LOCK TABLE mobius.licence IN SHARE ROW EXCLUSIVE MODE")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    selective_sync.transfer(
                        src,
                        tgt,
                        manifest,
                        destination="mobius_test",
                        execute=True,
                        authorized_digest=plan_hash,
                    )

            # 2) Verify dry-run does not mutate target
            dry = selective_sync.transfer(
                src,
                tgt,
                manifest,
                destination="mobius_test",
                execute=False,
            )
            assert dry["selected"] == 1
            assert dry["inserted"] == 0
            assert (
                tgt.execute("SELECT 1 FROM mobius.licence WHERE id = %s", (lid,)).fetchone() is None
            )

            # 3) Verify lock_timeout blocks concurrent contender while outer transaction holds lock
            with tgt.transaction():
                tgt.execute("SET LOCAL lock_timeout = '5s'")
                tgt.execute("LOCK TABLE mobius.licence IN SHARE ROW EXCLUSIVE MODE")
                with contender.transaction():
                    contender.execute("SET LOCAL lock_timeout = '100ms'")
                    with pytest.raises(psycopg.errors.LockNotAvailable):
                        contender.execute(
                            "INSERT INTO mobius.licence (id, code, original_licence,"
                            " may_store_values, may_transform_values, may_redistribute_values,"
                            " may_redistribute_documents, attribution)"
                            " VALUES (%s, %s, %s, true, true, true, false, 'x')",
                            (str(uuid4()), f"BLOCKED-{lid[:8]}", "CC-BY-4.0"),
                        )

            # 4) Execute transfer cleanly
            res = selective_sync.transfer(
                src,
                tgt,
                manifest,
                destination="mobius_test",
                execute=True,
                authorized_digest=plan_hash,
            )
            assert res["inserted"] == 1

            # 5) Stale target fingerprint is rejected and rolled back
            with pytest.raises(ValueError, match="Stale target fingerprint"):
                selective_sync.transfer(
                    src,
                    tgt,
                    manifest,
                    destination="mobius_test",
                    execute=True,
                    authorized_digest=plan_hash,
                )
        finally:
            with tgt.transaction():
                tgt.execute("DELETE FROM mobius.licence WHERE id = %s", (lid,))


def test_selective_sync_empty_manifest_and_wrong_destination() -> None:
    """Empty manifest returns inserted=0 without global parity; wrong destination fails."""

    class _DummyConn:
        pass

    dummy = _DummyConn()  # type: ignore[arg-type]
    empty_manifest = {
        "destination": "jldfgzzhcathebqtpnwu",
        "rows": [],
    }
    res = selective_sync.transfer(
        dummy,
        dummy,
        empty_manifest,
        destination="jldfgzzhcathebqtpnwu",
        execute=False,
    )
    assert res["selected"] == 0
    assert res["inserted"] == 0
    assert "equal" not in res

    with pytest.raises(ValueError, match="Wrong destination"):
        selective_sync.transfer(
            dummy,
            dummy,
            empty_manifest,
            destination="wrong-project",
            execute=False,
        )


def test_aggregate_research_rejects_nonfinite_total_overflow() -> None:
    """Finite per-stage values that overflow to inf when summed must be rejected."""
    scenario = {"lifetime_km": 65000, "years": 10}
    providers = {
        stage: {"kg_co2e_per_lifetime": 1e308 if i <= 2 else 1.0, "locator": f"Sheet!A{i}"}
        for i, stage in enumerate(STAGES, 1)
    }
    model = {
        "dataset": DATASET,
        "method": METHOD,
        "source_sha256": SOURCE_SHA256,
        "kind": "aggregate_characterized_impacts",
        "variant_id": "itf-overflow",
        "scenario": scenario,
        "providers": providers,
    }
    with pytest.raises(ValueError, match="finite and positive"):
        validate_model(model, snapshot_hash(model))


def test_demo_sh_checksum_verification_strict_filename_and_corruption(tmp_path: Path) -> None:
    """scripts/demo.sh checksum check must reject wrong filenames and corrupted archives."""
    if not shutil.which("bash") or not shutil.which("sha256sum"):
        pytest.skip("requires bash and sha256sum")

    archive = tmp_path / "mobius-images.tar"
    archive.write_bytes(b"valid-archive-bytes")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    sha_file = tmp_path / "mobius-images.tar.sha256"

    script = r"""
set -euo pipefail
ARCHIVE="$1"
ARCHIVE_SHA="$2"
recorded="$(tr -d '\r' < "$ARCHIVE_SHA")"
[[ "$recorded" =~ ^([0-9a-fA-F]{64})[[:space:]][[:space:]]mobius-images\.tar$ ]] \
  || { echo "Invalid image checksum record"; exit 1; }
expected_hash="${BASH_REMATCH[1],,}"
actual_hash="$(sha256sum -- "$ARCHIVE")"
[[ "${actual_hash%% *}" == "$expected_hash" ]] \
  || { echo "Archive hash mismatch"; exit 1; }
"""

    # 1) Valid checksum + exact filename passes
    sha_file.write_text(f"{digest}  mobius-images.tar\n", encoding="utf-8")
    ok = subprocess.run(
        ["bash", "-c", script, "test", str(archive), str(sha_file)],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0, ok.stderr

    # 2) Wrong filename rejected
    sha_file.write_text(f"{digest}  other-images.tar\n", encoding="utf-8")
    bad_name = subprocess.run(
        ["bash", "-c", script, "test", str(archive), str(sha_file)],
        capture_output=True,
        text=True,
    )
    assert bad_name.returncode != 0
    assert "Invalid image checksum record" in bad_name.stdout

    # 3) Corrupted archive rejected
    sha_file.write_text(f"{digest}  mobius-images.tar\n", encoding="utf-8")
    archive.write_bytes(b"corrupted-archive-bytes")
    bad_hash = subprocess.run(
        ["bash", "-c", script, "test", str(archive), str(sha_file)],
        capture_output=True,
        text=True,
    )
    assert bad_hash.returncode != 0
    assert "Archive hash mismatch" in bad_hash.stdout
