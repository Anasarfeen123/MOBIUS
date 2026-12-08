"""ICCT original-table parser must fail closed on ambiguous rows."""
import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest


def load_script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "qualify_icct_references.py"
    spec = importlib.util.spec_from_file_location("qualify_icct_references", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Artificial parser fixture; not scientific source values.
TABLE = """Carbon intensity of gasoline
Table A.9.
China Gasoline 5 0.1 0.2 0.3 0.4
     Gasoline 5–20 1.1 1.2 1.3 1.4
India Diesel 0–5 2.1 2.2 2.3 2.4
"""


def test_source_table_only_india_row():
    mod = load_script()
    assert mod.parse_table(TABLE) == tuple(
        Decimal(v) for v in ("1.1", "1.2", "1.3", "1.4")
    )


@pytest.mark.parametrize("page", ["", TABLE.replace("India Diesel", "China Diesel"), TABLE * 2])
def test_source_table_must_be_unique(page):
    with pytest.raises(ValueError):
        load_script().parse_table(page)


def test_postgres_note_binding_has_explicit_type():
    import inspect

    assert "CAST(:note AS text)" in inspect.getsource(load_script().qualify)
