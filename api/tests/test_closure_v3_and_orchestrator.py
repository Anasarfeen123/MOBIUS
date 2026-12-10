"""Focused safety and idempotency tests for closure-v3 builder and canonical orchestrator."""

from __future__ import annotations

from pathlib import Path

import pytest
from scripts.build_nexon_closure_v3 import build_closure_v3
from scripts.orchestrate_canonical_integration import orchestrate_integration


def test_closure_v3_builder_refuses_canonical_system_and_remote_targets(tmp_path: Path) -> None:
    priv = tmp_path / "priv"
    priv.mkdir()

    with pytest.raises(RuntimeError, match="canonical `mobius`"):
        build_closure_v3(
            "postgresql+psycopg://mobius:mobius@localhost:55441/mobius",
            "mobius",
            priv,
        )

    for sys_db in ("postgres", "template0", "template1"):
        with pytest.raises(RuntimeError, match="system database"):
            build_closure_v3(
                f"postgresql+psycopg://mobius:mobius@localhost:55441/{sys_db}",
                sys_db,
                priv,
            )

    with pytest.raises(RuntimeError, match="non-loopback target host"):
        build_closure_v3(
            "postgresql+psycopg://mobius:mobius@db.example.com:5432/mobius_staging",
            "mobius_staging",
            priv,
        )

    with pytest.raises(RuntimeError, match="Connection port mismatch"):
        build_closure_v3(
            "postgresql+psycopg://mobius:mobius@localhost:5432/mobius_test",
            "mobius_test",
            priv,
            expected_port=55441,
        )


def test_canonical_orchestrator_refuses_unauthorized_canonical_and_bad_backup(
    tmp_path: Path,
) -> None:
    priv = tmp_path / "priv"
    priv.mkdir()
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}\n")
    eol = tmp_path / "eol.json"
    eol.write_text("{}\n")
    bak = tmp_path / "bak.dump"
    bak.write_bytes(b"dump-bytes")

    with pytest.raises(RuntimeError, match="requires explicit --authorize-canonical-target"):
        orchestrate_integration(
            database_url="postgresql+psycopg://mobius:mobius@localhost:55441/mobius",
            confirm_target="mobius",
            manifest_path=manifest,
            eol_credit_path=eol,
            private_dir=priv,
            authorize_canonical_target=False,
        )

    with pytest.raises(RuntimeError, match="Backup SHA-256 mismatch"):
        orchestrate_integration(
            database_url="postgresql+psycopg://mobius:mobius@localhost:55441/mobius_test",
            confirm_target="mobius_test",
            manifest_path=manifest,
            eol_credit_path=eol,
            private_dir=priv,
            backup_path=bak,
            expected_backup_sha256="0" * 64,
        )

    with pytest.raises(RuntimeError, match="Connection port mismatch"):
        orchestrate_integration(
            database_url="postgresql+psycopg://mobius:mobius@localhost:5432/mobius_test",
            confirm_target="mobius_test",
            manifest_path=manifest,
            eol_credit_path=eol,
            private_dir=priv,
            expected_port=55441,
        )
