from __future__ import annotations

import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.consolidate_canonical_release import remap_spec_quality  # noqa: E402


def test_remap_spec_quality_updates_embedded_canonical_ids() -> None:
    old_cap = str(uuid.uuid4())
    old_den = str(uuid.uuid4())
    new_cap = str(uuid.uuid4())
    new_den = str(uuid.uuid4())

    remapped = remap_spec_quality(
        {
            "method": "CAPACITY_OVER_STUDY_PACK_SPECIFIC_ENERGY",
            "capacity_spec_id": old_cap,
            "density_parameter_id": old_den,
        },
        spec_id_by_code={"battery_capacity_kwh": new_cap},
        param_id_map={old_den: new_den},
    )

    assert remapped["method"] == "CAPACITY_OVER_STUDY_PACK_SPECIFIC_ENERGY"
    assert remapped["capacity_spec_id"] == new_cap
    assert remapped["density_parameter_id"] == new_den
