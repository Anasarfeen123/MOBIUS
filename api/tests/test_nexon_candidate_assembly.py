"""Candidate assembly SQL and identity guards; no fake database data."""

import importlib.util
from pathlib import Path

import pytest


def load_script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "assemble_nexon_candidate.py"
    spec = importlib.util.spec_from_file_location("assemble_nexon_candidate", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pair_is_exact_and_disjoint():
    mod = load_script()
    assert len(mod.PAIR) == 2
    assert {row[-1] for row in mod.PAIR.values()} == {"BEV", "ICE_PETROL"}
    assert {row[-2] for row in mod.PAIR.values()} == {"CAR_COMPACT_SUV"}


def test_candidate_uses_new_ids_and_preserves_source_columns():
    mod = load_script()
    sql = mod.clone_sql(
        "parameter",
        "mobius.parameter src",
        "src.dataset_version_id=:science",
        {"id": mod.new_id("parameter", "src.id"), "dataset_version_id": ":target"},
    )
    assert "jsonb_populate_record(NULL::mobius.parameter" in sql
    assert "to_jsonb(src)" in sql
    assert "mobius.mobius_uuid5(CAST(:prefix AS text)" in sql
    assert "UPDATE" not in sql and "DELETE" not in sql


@pytest.mark.parametrize(
    "scientific,vehicles,target",
    [
        ("same", "same", "other"),
        ("a", "b", "a"),
        ("a", "b", " "),
    ],
)
def test_candidate_refuses_overlapping_versions_before_db_call(scientific, vehicles, target):
    mod = load_script()
    with pytest.raises(ValueError, match="distinct"):
        mod.assemble(None, scientific, vehicles, target, False)


def test_candidate_version_binding_has_explicit_type():
    import inspect

    assert "CAST(:target AS uuid)" in inspect.getsource(load_script().assemble)
