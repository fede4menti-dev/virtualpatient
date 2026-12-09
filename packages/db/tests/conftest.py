"""Database test fixtures.

Set ``VP_TEST_ADMIN_URL`` to a PostgreSQL 16 superuser URL (SQLAlchemy form, psycopg driver).
Each test gets a fresh, fully migrated database that is dropped afterwards.
Without the variable, DB tests are skipped locally, but FAIL when ``VP_REQUIRE_DB=1`` (CI),
so CI can never silently skip the integrity tests.
"""

import os
import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from vp_db import upgrade_to_head


@pytest.fixture(scope="session")
def admin_url() -> str:
    url = os.environ.get("VP_TEST_ADMIN_URL")
    if not url:
        if os.environ.get("VP_REQUIRE_DB") == "1":
            pytest.fail("VP_REQUIRE_DB=1 but VP_TEST_ADMIN_URL is not set")
        pytest.skip("VP_TEST_ADMIN_URL not set: database integrity tests skipped")
    return url


@pytest.fixture
def db_url(admin_url: str) -> Iterator[str]:
    name = f"vp_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    try:
        yield url
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def engine(db_url: str) -> Iterator[Engine]:
    upgrade_to_head(db_url)
    eng = create_engine(db_url)
    try:
        yield eng
    finally:
        eng.dispose()
