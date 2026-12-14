from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.verify_canonical_hashes import verify_release_hashes  # noqa: E402

from app.production_model import model_content_hash  # noqa: E402

APP_DIR = REPO_ROOT / "api" / "app"

EXPECTED_SIX_REPAIRED_IDS = {
    "4209fd9f-2a50-6749-6cec-822e43f3f54b",
    "f88836c3-d003-5d9d-aa74-6149eca7e1ae",
    "9d8b34cd-8625-7000-76b5-9052ee0e4fc9",
    "a50bc35d-e9d3-ac65-1ea7-3f7b7bbefe73",
    "fdeddb8f-a3c6-0745-470e-2a5abba513ec",
    "b37cfcb8-cabe-0a20-d3d9-30ad9f426f4d",
}


def test_local_efd3_manifest_differs_only_on_six_precision_variants() -> None:
    live_pins = json.loads((APP_DIR / "internal_demo_pins.json").read_text(encoding="utf-8"))
    local_pins = json.loads(
        (APP_DIR / "internal_demo_pins_local_efd3.json").read_text(encoding="utf-8")
    )

    assert len(live_pins) == 100
    assert len(local_pins) == 100
    assert set(live_pins) == set(local_pins)

    changed = {vid for vid in live_pins if live_pins[vid] != local_pins[vid]}
    assert changed == EXPECTED_SIX_REPAIRED_IDS


def test_model_content_hash_rejects_exchange_tampering() -> None:
    ps = {
        "root": "proc-root",
        "processes": [
            {
                "code": "proc-root",
                "name": "Root",
                "stage": "assembly",
                "boundary": "cradle_to_gate",
                "gas_basis": "co2e",
                "gwp_set": "ipcc_ar6",
                "quality": {
                    "source_type": "team",
                    "verification": "verified",
                    "origin": "measured",
                },
                "reference": {"flow": "vehicle", "amount": 1.0, "unit": "unit"},
                "inputs": [
                    {
                        "flow": "steel",
                        "amount": 57.32459016393441,
                        "unit": "kg",
                        "provider": None,
                        "cutoff": False,
                    }
                ],
                "elementary": [],
                "source": None,
                "exchange_sources": [],
            }
        ],
        "closure_permissions": {},
    }
    tampered = deepcopy(ps)
    tampered["processes"][0]["inputs"][0]["amount"] = 58.0

    assert model_content_hash(ps) == model_content_hash(deepcopy(ps))
    assert model_content_hash(ps) != model_content_hash(tampered)


def test_verify_release_hashes_aborts_on_wrong_db_or_fingerprint() -> None:
    db = MagicMock()
    db.execute.return_value.scalar_one.return_value = "wrong_db"

    with pytest.raises(ValueError, match="Target database mismatch"):
        verify_release_hashes(db, release_key="canon-2026-v1", expected_db_name="mobius")

    db2 = MagicMock()
    db2.execute.return_value.scalar_one.return_value = "mobius"
    db2.execute.return_value.scalar_one_or_none.return_value = "deadbeef"

    with pytest.raises(ValueError, match="Release fingerprint mismatch"):
        verify_release_hashes(
            db2,
            release_key="canon-2026-v1",
            expected_db_name="mobius",
            expected_fingerprint="4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56",
        )
