"""PostgreSQL least-privilege and non-superuser runtime verification tests."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError


@pytest.mark.db
def test_group_roles_have_no_login_and_no_public_table_grants() -> None:
    db_url = os.environ.get("MOBIUS_TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("MOBIUS_TEST_DATABASE_URL not set")
    engine = create_engine(db_url)
    with engine.connect() as conn:
        group_rows = (
            conn.execute(
                text(
                    "SELECT rolname, rolcanlogin, rolsuper FROM pg_roles "
                    "WHERE rolname IN ("
                    "  'mobius_app', 'mobius_auditor', 'mobius_curator', "
                    "  'mobius_exporter', 'mobius_migrator', 'mobius_private_reader'"
                    ")"
                )
            )
            .mappings()
            .all()
        )
        if not group_rows:
            pytest.skip("Least-privilege group roles not created on test cluster")
        for row in group_rows:
            assert row["rolcanlogin"] is False
            assert row["rolsuper"] is False

        public_grants = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.table_privileges "
                "WHERE grantee = 'PUBLIC' AND table_schema = 'mobius'"
            )
        ).scalar_one()
        assert public_grants == 0


@pytest.mark.db
def test_non_superuser_runtime_connection_if_configured() -> None:
    runtime_url = os.environ.get("MOBIUS_RUNTIME_DATABASE_URL")
    if not runtime_url:
        pytest.skip("MOBIUS_RUNTIME_DATABASE_URL not set")
    engine = create_engine(runtime_url)
    with engine.begin() as conn:
        me = (
            conn.execute(
                text(
                    "SELECT current_user AS u, usesuper, current_database() AS db "
                    "FROM pg_user WHERE usename = current_user"
                )
            )
            .mappings()
            .first()
        )
        assert me is not None
        assert me["usesuper"] is False
        assert me["db"] == "mobius_test"
        with pytest.raises(ProgrammingError):
            conn.execute(text("CREATE TABLE mobius.unauth_probe(id int)"))
