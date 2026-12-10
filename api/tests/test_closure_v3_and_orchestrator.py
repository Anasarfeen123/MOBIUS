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


def test_orchestrator_detects_corrupted_state_and_exposes_stage_recovery_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import MagicMock

    import scripts.orchestrate_canonical_integration as orch

    class FakeCur:
        def __init__(self, labels: set[str], has_0024: bool) -> None:
            self.labels = labels
            self.has_0024 = has_0024
            self._rows: list[dict] = []
            self._one: dict = {}

        def execute(self, sql: str, *args: object) -> FakeCur:
            if "FROM mobius.dataset_version" in sql:
                self._rows = [{"label": lbl} for lbl in sorted(self.labels)]
            elif "to_regclass" in sql or "pg_enum" in sql or "pg_roles" in sql:
                self._one = {"ok": self.has_0024}
            return self

        def fetchall(self) -> list[dict]:
            return self._rows

        def fetchone(self) -> dict:
            return self._one

        def __enter__(self) -> FakeCur:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def _mock_conn(labels: set[str], has_0024: bool) -> MagicMock:
        conn = MagicMock()
        conn.__enter__.return_value = conn
        conn.cursor.return_value = FakeCur(labels, has_0024)
        return conn

    monkeypatch.setattr(
        orch.psycopg,
        "connect",
        lambda *a, **k: _mock_conn({"nexon-research-scenario-20261210-closure-v2"}, True),
    )
    with pytest.raises(RuntimeError, match="closure-v2 exists without closure-v1"):
        orch._inspect_stage_state("postgresql://u:p@localhost:55441/mobius_test")

    monkeypatch.setattr(
        orch.psycopg,
        "connect",
        lambda *a, **k: _mock_conn(
            {
                "nexon-research-scenario-20261209-open-v4",
                "nexon-research-scenario-20261209-closure-v1",
                "nexon-research-scenario-20261210-closure-v2",
                "nexon-research-scenario-20261210-closure-v3",
            },
            False,
        ),
    )
    with pytest.raises(RuntimeError, match="without prerequisite closure-v2 and migration 0024"):
        orch._inspect_stage_state("postgresql://u:p@localhost:55441/mobius_test")

    err = orch.OrchestrationStageError(
        "boom",
        partial_state={"failed_stage": "closure_v3", "completed_checkpoints": ["stage1_integrate"]},
    )
    assert isinstance(err, RuntimeError)
    assert err.partial_state["failed_stage"] == "closure_v3"
