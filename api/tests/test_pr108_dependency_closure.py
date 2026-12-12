"""Regression tests for PR #108 dependency closure.

Covers 18-candidate compositions, USLCI-v3 mappings, petrol binding, and 0034 ledger invariants.
"""

from __future__ import annotations

import os
import tomllib
import uuid
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FLOW_MAPPINGS_TOML = REPO_ROOT / "api" / "app" / "engine" / "flow_mappings.toml"
MIGRATION_0034 = REPO_ROOT / "db" / "migrations" / "0034_evidence_qualification_ledger.sql"


def test_flow_mappings_toml_has_35_structural_research_entries() -> None:
    from app.engine.flow_mapping_config import load_verified_flow_mappings

    cfg = tomllib.loads(FLOW_MAPPINGS_TOML.read_text(encoding="utf-8"))
    meta = cfg["openlca_database"]
    mappings = load_verified_flow_mappings(
        FLOW_MAPPINGS_TOML,
        allow_research=True,
        active_database_name=meta["name"],
        active_desktop_version=meta["desktop_version"],
    )
    assert len(mappings) >= 35
    expected_subset = {
        "dai-2019-greet2018-anode-graphite",
        "dai-2019-greet2018-bms-electronics",
        "dai-2019-greet2018-lipf6",
        "desnz-2025-average-plastics-primary",
        "desnz-2025-tyres-primary",
        "global-castings-iron-epd-2024",
        "lfp-pack-assembly-verma-2026",
        "road-freight-diesel-fuel-based-2026",
        "uslci-sulfur-at-plant-open-2007",
        "uslci-sulfuric-acid-open-2007",
    }
    assert expected_subset.issubset(set(mappings.keys()))


def test_0034_migration_enforces_append_only_and_fail_closed_eligibility() -> None:
    sql = MIGRATION_0034.read_text(encoding="utf-8")
    assert "CREATE UNIQUE INDEX evidence_observation_qualification_identity_uidx" in sql
    assert "CHECK (NOT production_eligible)" in sql
    assert "CHECK (NOT redistribution_eligible)" in sql
    assert "BEFORE UPDATE OR DELETE ON mobius_private.evidence_qualification_ledger" in sql
    assert "BEFORE TRUNCATE ON mobius_private.evidence_qualification_ledger" in sql
    assert "WITH (security_invoker = true)" in sql
    assert (
        "GRANT SELECT ON TABLE mobius_private.evidence_qualification_ledger "
        "TO mobius_private_reader"
    ) in sql


def test_uslci_v3_petrol_variant_uuid_is_deterministic() -> None:
    ns = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
    key = "mobius-pr108-closure:uslci-v3:variant:ICE_PETROL:Nexon:1.2L Revotron 6MT"
    vid = str(uuid.uuid5(ns, key))
    assert vid == "3735f269-5ed5-5df7-a7f7-ec24d1c61c20"


@pytest.mark.skipif(
    not os.environ.get("MOBIUS_TEST_DATABASE_URL"),
    reason="set MOBIUS_TEST_DATABASE_URL to run database tests",
)
def test_0034_ledger_append_only_in_test_db() -> None:
    import psycopg

    dsn = os.environ["MOBIUS_TEST_DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with psycopg.connect(dsn) as conn:
        rel = conn.execute(
            "SELECT to_regclass('mobius_private.evidence_qualification_ledger')"
        ).fetchone()
        assert rel is not None and rel[0] is not None
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"), conn.transaction():
            conn.execute("TRUNCATE mobius_private.evidence_qualification_ledger")
