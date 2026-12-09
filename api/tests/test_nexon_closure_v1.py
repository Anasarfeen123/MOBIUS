"""Unit and safety checks for the Track 3 final closure-v1 builder."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from scripts.build_nexon_closure_v1 import (
    DIESEL_DENSITY_IS1460_KG_PER_L,
    DIESEL_NCV_MJ_PER_KG,
    EV_COOLANT_KG_PER_KM,
    FREIGHT_TTW_KG_CO2_PER_L,
    GLOBAL_CASTINGS_GWP_GHG_KG_CO2E_PER_KG,
    HDV_FUEL_L_PER_TKM,
    ICE_COOLANT_40_60_CO2E_PER_KG,
    ICE_COOLANT_KG_PER_KM,
    _ensure_closure_licences_and_sources,
    build_nexon_closure_v1,
)
from scripts.integrate_scientific_update import integrate_scientific_update
from sqlalchemy import create_engine, text

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_pr76_diesel_density_wtw_alignment() -> None:
    """PR #76 IS 1460 midpoint density (827.5 kg/m3) gives exact WTT + TTW components."""
    assert Decimal("0.8275") == DIESEL_DENSITY_IS1460_KG_PER_L
    ttw = float(HDV_FUEL_L_PER_TKM * FREIGHT_TTW_KG_CO2_PER_L)
    wtt = float(
        HDV_FUEL_L_PER_TKM
        * DIESEL_DENSITY_IS1460_KG_PER_L
        * DIESEL_NCV_MJ_PER_KG
        / Decimal("1000000")
        * Decimal("16400")
    )
    assert abs(ttw - 0.0518510) < 1e-6
    assert abs(wtt - 0.0114422) < 1e-6
    assert abs((ttw + wtt) - 0.0632932) < 1e-6


def test_maintenance_coolant_derivations() -> None:
    """EV (50:50 BCS+TCS 8.2 L) and ICE (40:60 5.5 L) coolant schedules match OEM manuals."""
    assert abs(EV_COOLANT_KG_PER_KM - (2.0 * 8.2 * 1.072 / 150000.0)) < 1e-12
    assert abs(ICE_COOLANT_KG_PER_KM - (2.0 * 5.5 * 1.058 / 150000.0)) < 1e-12
    assert abs(ICE_COOLANT_40_60_CO2E_PER_KG - (0.40 * 1.134 + 0.60 * 0.00019130156)) < 1e-12


def test_global_castings_factor_matches_printed_epd() -> None:
    assert GLOBAL_CASTINGS_GWP_GHG_KG_CO2E_PER_KG == 2.98


def test_closure_builder_contains_no_restricted_anl_or_secrets_or_personal_paths() -> None:
    src = (REPO_ROOT / "scripts" / "build_nexon_closure_v1.py").read_text(encoding="utf-8")
    assert "283.018" not in src
    assert "anl-greet" not in src
    assert "mobius:mobius@" not in src
    assert "/home/udarsh" not in src


def test_closure_builder_refuses_remote_host_without_flag() -> None:
    with pytest.raises(RuntimeError, match="Refusing remote database host"):
        build_nexon_closure_v1("postgresql://user@db.example.com:5432/staging_db")


def test_integrate_refuses_remote_host_without_flag(tmp_path: Path) -> None:
    manifest = tmp_path / "m.json"
    eol = tmp_path / "eol.json"
    eol.write_text("{}", encoding="utf-8")
    manifest.write_text(f'{{"eol_credit_path": "{eol.as_posix()}"}}', encoding="utf-8")
    with pytest.raises(RuntimeError, match="Refusing remote database host"):
        integrate_scientific_update(
            "postgresql://user@db.example.com:5432/staging_db",
            manifest_path=manifest,
            confirm_target="staging_db",
        )


def test_closure_builder_missing_or_mismatched_doc_fails_closed(tmp_path: Path) -> None:
    db = MagicMock()
    with pytest.raises(FileNotFoundError, match="refusing to register as preserved"):
        _ensure_closure_licences_and_sources(
            db, private_dir=tmp_path, verify_documents_on_disk=True
        )
    # Write first doc with corrupted bytes -> SHA-256 mismatch must fail closed
    bad_file = tmp_path / "recovered-sources" / "GlobalCastings_7589b96c.pdf"
    bad_file.parent.mkdir(parents=True, exist_ok=True)
    bad_file.write_bytes(b"corrupted")
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        _ensure_closure_licences_and_sources(
            db, private_dir=tmp_path, verify_documents_on_disk=True
        )


def test_closure_builder_preserves_caller_transaction_and_checks_guards() -> None:
    if os.getenv("MOBIUS_TEST_DATABASE") != "1":
        pytest.skip("Set MOBIUS_TEST_DATABASE=1 to test DB guards")
    url = os.getenv("MOBIUS_TEST_DATABASE_URL", "")
    assert url
    sa_url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_engine(sa_url, future=True)
    try:
        db_name = eng.connect().execute(text("SELECT current_database()")).scalar_one()
        # Refuses apply without matching confirm_database
        with pytest.raises(RuntimeError, match="Explicit confirm_database="):
            build_nexon_closure_v1(url, apply=True, confirm_database="wrong_db")

        # Existing connection keeps outer transaction open & rolls back cleanly
        with eng.connect() as outer:
            tx = outer.begin()
            marker = f"missing-src-{uuid4().hex[:8]}"
            with pytest.raises(RuntimeError, match=f"Source dataset {marker} not found"):
                build_nexon_closure_v1(
                    url,
                    apply=False,
                    src_label=marker,
                    existing_conn=outer,
                    confirm_database=db_name,
                )
            assert tx.is_active
            tx.rollback()
    finally:
        eng.dispose()
