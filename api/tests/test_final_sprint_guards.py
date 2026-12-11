"""Regression guards for expansion receipt integrity and destination selection."""

import json
from pathlib import Path

import pytest
from scripts import register_itf_api_models as registrar
from scripts.consolidation.db_utils import CheckpointStore, LocalPgConfig, RemotePgConfig
from scripts.consolidation.sync_engine import execute_sync_push


@pytest.mark.parametrize(
    "field", ["as_shipped_mass_kg", "average_occupancy", "lifetime_reporting_vkm"]
)
def test_changed_receipt_rejected_before_database_connection(
    tmp_path: Path, monkeypatch, field: str
):
    case = next(iter(registrar.CASES))
    expected = {"graph": {"source_column": case}, field: "1"}
    monkeypatch.setattr(registrar, "CASES", {case: "fixture"})
    monkeypatch.setattr(registrar, "load_cells", lambda _: {})
    monkeypatch.setattr(registrar, "evaluate", lambda *_: expected)
    actual = {"graph": {"source_column": case}, field: "2"}
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps({"models": [actual]}))
    with pytest.raises(ValueError, match="Receipt does not match"):
        registrar.register(
            "host=127.0.0.1 port=55441 dbname=mobius_evidence_v2_isolated user=fixture",
            receipt,
            tmp_path / "workbook.xlsx",
        )


def test_selective_write_rejects_override_dsn(tmp_path: Path):
    with pytest.raises(RuntimeError, match="not DSN override"):
        execute_sync_push(
            local_cfg=LocalPgConfig(),
            remote_cfg=RemotePgConfig(),
            work_dir=tmp_path,
            checkpoint=CheckpointStore(tmp_path / "checkpoint.json"),
            authorize_sync=True,
            approval_manifest=tmp_path / "approval.json",
            remote_dsn_override="dbname=unapproved",
        )
