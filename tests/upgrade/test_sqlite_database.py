"""A SQLite file left by an earlier release opens with its data"""

import os
import sqlite3
from contextlib import contextmanager

import pytest
import sqlalchemy as sa

from CTFd.models import Challenges
from tests.upgrade.helpers import (
    FIXTURES,
    IS_SQLITE,
    assert_stored,
    assert_usable,
    close_app,
    load_fixture,
    open_app,
    scratch_dir,
)

pytestmark = pytest.mark.skipif(
    not IS_SQLITE, reason="SQLite and server databases cannot share a test process"
)


def release_3_8_9():
    """The rows of the SQLite script, which are those of the 3.8.0 export"""
    fixture = load_fixture("export_3_8_0.json")
    fixture["db/alembic_version.json"] = [{"version_num": "a3e1c5d7b9f2"}]
    return fixture


@contextmanager
def sqlite_app(changes=()):
    with scratch_dir() as directory:
        path = os.path.join(directory, "ctfd.db")
        connection = sqlite3.connect(path)
        script = (FIXTURES / "sqlite_3_8_9.sql").read_text(encoding="utf-8")
        connection.executescript(script)
        for change in changes:
            connection.execute(change)
        connection.commit()
        connection.close()

        app = open_app(f"sqlite:///{path}", os.path.join(directory, "uploads"))
        try:
            yield app
        finally:
            close_app(app)


def test_sqlite_database_of_release_3_8_9_opens_with_its_data():
    fixture = release_3_8_9()
    with sqlite_app() as app:
        assert_stored(app, fixture)
        assert_usable(app, fixture)


@pytest.mark.xfail(
    IS_SQLITE,
    reason="Opening a SQLite database does not add columns that later releases "
    "brought to existing tables",
    raises=sa.exc.OperationalError,
    strict=True,
)
def test_sqlite_database_without_later_columns_opens_with_its_data():
    fixture = release_3_8_9()
    changes = (
        "ALTER TABLE challenges DROP COLUMN scheduled_at",
        "ALTER TABLE unlocks DROP COLUMN ip",
        "ALTER TABLE tracking DROP COLUMN user_agent",
    )
    with sqlite_app(changes) as app:
        assert_stored(app, fixture)
        assert_usable(app, fixture)


@pytest.mark.xfail(
    IS_SQLITE,
    reason="Opening a SQLite database does not carry a challenge's module over to "
    "the table that now holds it",
    raises=AssertionError,
    strict=True,
)
def test_sqlite_database_of_release_3_8_9_keeps_challenge_modules():
    with sqlite_app() as app:
        with app.app_context():
            challenge = app.db.session.get(Challenges, 1)
            assert challenge.module_ids == [1]
