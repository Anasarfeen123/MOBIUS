"""PostgreSQL regression tests for strict-identity graph sync & legacy fence."""

from __future__ import annotations

import copy
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from scripts.consolidation import selective_sync, strict_graph_sync
from scripts.consolidation.db_utils import LocalPgConfig, local_conn
from sqlalchemy.engine import make_url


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


def test_legacy_graph_sync_fence_refuses_broad_and_write_calls() -> None:
    """Containment fence must keep legacy broad/write graph paths blocked."""
    with pytest.raises(ValueError, match="explicit row-level review"):
        selective_sync.build_dataset_graph_manifest(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            destination="x",
            dataset_labels=("seed-v0.1",),
            include_private_tables=True,
            reviewer="test",
            basis="test",
        )
    with pytest.raises(RuntimeError, match="MOBIUS_GRAPH_WRITES_REQUIRE_REVIEWED_CLOSURE"):
        selective_sync.transfer_dataset_graph(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            {"destination": "x", "entries": []},
            destination="x",
            execute=True,
        )


def _make_manifest_and_review(
    src, tgt, *, destination: str, entries: list[dict], existing: list[dict] | None = None
) -> tuple[dict, dict, str]:
    sf = strict_graph_sync.strict_provenance_fingerprint(src)
    tf = strict_graph_sync.strict_provenance_fingerprint(tgt)
    manifest = {
        "destination": destination,
        "entries": entries,
    }
    approvals = [
        {
            "table": e["table"],
            "key": e["key"],
            "scope": "cloud_team",
            "rights_basis": "test-reviewed-cc-by",
            "rights_reviewed": True,
            "source_sha256": e["sha256"],
            "sha256": e["sha256"],
        }
        for e in entries
    ]
    review = {
        "destination": destination,
        "manifest_sha256": strict_graph_sync.digest(manifest),
        "reviewer": "test-reviewer",
        "approved_at": datetime.now(UTC).isoformat(),
        "basis": "test-owner-review",
        "source_fingerprint": sf,
        "target_fingerprint": tf,
        "row_approvals": approvals,
        "existing_scope_rows": existing or [],
    }
    return manifest, review, strict_graph_sync.digest(review)


@pytest.mark.db
def test_strict_graph_sync_pg_guards_and_commit() -> None:
    """Verify PostgreSQL FK closure, forged rows, restrictions, wrong destination, and commit."""
    cfg = _test_pg_cfg()
    dbname = _test_dbname()
    ds_id = str(uuid4())
    uf_id = str(uuid4())
    label = f"test-strict-sync-{ds_id[:8]}"

    # Use mobius_test as source and a fresh disposable database initialized from db/migrations.
    from pathlib import Path

    migrations_dir = Path(__file__).resolve().parents[2] / "db" / "migrations"
    with local_conn(cfg, "postgres", readonly=False) as adm:
        adm.autocommit = True
        adm.execute("DROP DATABASE IF EXISTS mobius_test_sync_tgt")
        adm.execute("CREATE DATABASE mobius_test_sync_tgt")
    with local_conn(cfg, "mobius_test_sync_tgt", readonly=False) as tgt_init:
        tgt_init.autocommit = True
        for sql_file in sorted(migrations_dir.glob("*.sql")):
            tgt_init.execute(sql_file.read_text(encoding="utf-8"))

    try:
        with (
            local_conn(cfg, dbname, readonly=False) as src,
            local_conn(cfg, "mobius_test_sync_tgt", readonly=False) as tgt,
        ):
            src.execute(
                """
                INSERT INTO mobius.dataset_version (id, label, status, is_synthetic)
                VALUES (%s, %s, 'draft', false)
                """,
                (ds_id, label),
            )
            src.execute(
                """
                INSERT INTO mobius.unit_family (id, dataset_version_id, code, reference_unit)
                VALUES (%s, %s, 'mass', 'kg')
                """,
                (uf_id, ds_id),
            )
            src.commit()

            ds_row = dict(
                src.execute(
                    "SELECT * FROM mobius.dataset_version WHERE id = %s", (ds_id,)
                ).fetchone()
            )
            uf_row = dict(
                src.execute("SELECT * FROM mobius.unit_family WHERE id = %s", (uf_id,)).fetchone()
            )
            e_ds = {
                "table": "mobius.dataset_version",
                "key": {"id": ds_id},
                "sha256": strict_graph_sync.digest(ds_row),
                "row": ds_row,
            }
            e_uf = {
                "table": "mobius.unit_family",
                "key": {"id": uf_id},
                "sha256": strict_graph_sync.digest(uf_row),
                "row": uf_row,
            }

            manifest, review, auth = _make_manifest_and_review(
                src, tgt, destination="mobius_test_sync_tgt", entries=[e_ds, e_uf]
            )

            # 1. Wrong destination
            with pytest.raises(ValueError, match="Destination mismatch"):
                strict_graph_sync.execute_reviewed_graph_transfer(
                    src,
                    tgt,
                    manifest=manifest,
                    review=review,
                    authorized_review_digest=auth,
                    destination="wrong_dest",
                    execute=False,
                )

            # 2. Wrong owner digest
            with pytest.raises(ValueError, match="Review digest not authorized"):
                strict_graph_sync.execute_reviewed_graph_transfer(
                    src,
                    tgt,
                    manifest=manifest,
                    review=review,
                    authorized_review_digest="0" * 64,
                    destination="mobius_test_sync_tgt",
                    execute=False,
                )

            # 3. Forged payload
            bad_manifest = copy.deepcopy(manifest)
            bad_manifest["entries"][0]["row"]["label"] = "forged"
            bad_review = copy.deepcopy(review)
            bad_review["manifest_sha256"] = strict_graph_sync.digest(bad_manifest)
            with pytest.raises(ValueError, match="Manifest payload differs from live source"):
                strict_graph_sync.execute_reviewed_graph_transfer(
                    src,
                    tgt,
                    manifest=bad_manifest,
                    review=bad_review,
                    authorized_review_digest=strict_graph_sync.digest(bad_review),
                    destination="mobius_test_sync_tgt",
                    execute=False,
                )

            # 4. Duplicate key
            dup_manifest = copy.deepcopy(manifest)
            dup_manifest["entries"].append(copy.deepcopy(e_ds))
            dup_review = copy.deepcopy(review)
            dup_review["manifest_sha256"] = strict_graph_sync.digest(dup_manifest)
            with pytest.raises(ValueError, match="Duplicate graph key"):
                strict_graph_sync.execute_reviewed_graph_transfer(
                    src,
                    tgt,
                    manifest=dup_manifest,
                    review=dup_review,
                    authorized_review_digest=strict_graph_sync.digest(dup_review),
                    destination="mobius_test_sync_tgt",
                    execute=False,
                )

            # 5. Missing FK closure (unit_family without dataset_version)
            fk_manifest, fk_review, fk_auth = _make_manifest_and_review(
                src, tgt, destination="mobius_test_sync_tgt", entries=[e_uf]
            )
            with pytest.raises(ValueError, match="missing FK closure"):
                strict_graph_sync.execute_reviewed_graph_transfer(
                    src,
                    tgt,
                    manifest=fk_manifest,
                    review=fk_review,
                    authorized_review_digest=fk_auth,
                    destination="mobius_test_sync_tgt",
                    execute=False,
                )

            # 6. Stale provenance fingerprint
            stale_review = copy.deepcopy(review)
            stale_review["target_fingerprint"] = "f" * 64
            with pytest.raises(ValueError, match="Provenance or data fingerprint changed"):
                strict_graph_sync.execute_reviewed_graph_transfer(
                    src,
                    tgt,
                    manifest=manifest,
                    review=stale_review,
                    authorized_review_digest=strict_graph_sync.digest(stale_review),
                    destination="mobius_test_sync_tgt",
                    execute=False,
                )

            # 7. Dry-run succeeds with 0 inserts
            dry = strict_graph_sync.execute_reviewed_graph_transfer(
                src,
                tgt,
                manifest=manifest,
                review=review,
                authorized_review_digest=auth,
                destination="mobius_test_sync_tgt",
                execute=False,
            )
            assert dry["mode"] == "dry_run"
            assert dry["inserted"] == 0
            assert (
                tgt.execute(
                    "SELECT 1 FROM mobius.dataset_version WHERE id = %s", (ds_id,)
                ).fetchone()
                is None
            )

            # 8. Actual commit succeeds and verifies inserted rows
            committed = strict_graph_sync.execute_reviewed_graph_transfer(
                src,
                tgt,
                manifest=manifest,
                review=review,
                authorized_review_digest=auth,
                destination="mobius_test_sync_tgt",
                execute=True,
            )
            assert committed["mode"] == "committed"
            assert committed["inserted"] == 2
            assert (
                tgt.execute(
                    "SELECT label FROM mobius.dataset_version WHERE id = %s", (ds_id,)
                ).fetchone()["label"]
                == label
            )

            # 9. Divergent existing target row rejected
            tgt.execute(
                "UPDATE mobius.dataset_version SET label = 'divergent' WHERE id = %s", (ds_id,)
            )
            tgt.commit()
            m2, r2, a2 = _make_manifest_and_review(
                src, tgt, destination="mobius_test_sync_tgt", entries=[e_ds]
            )
            with pytest.raises(ValueError, match="Divergent existing target key"):
                strict_graph_sync.execute_reviewed_graph_transfer(
                    src,
                    tgt,
                    manifest=m2,
                    review=r2,
                    authorized_review_digest=a2,
                    destination="mobius_test_sync_tgt",
                    execute=False,
                )
    finally:
        with local_conn(cfg, dbname, readonly=False) as src:
            src.execute("DELETE FROM mobius.unit_family WHERE id = %s", (uf_id,))
            src.execute("DELETE FROM mobius.dataset_version WHERE id = %s", (ds_id,))
            src.commit()
        with local_conn(cfg, "postgres", readonly=False) as adm:
            adm.autocommit = True
            adm.execute("DROP DATABASE IF EXISTS mobius_test_sync_tgt")
