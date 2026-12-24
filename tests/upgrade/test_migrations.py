"""Server databases, empty or left by an earlier release, migrate without losing data"""

import pytest
import sqlalchemy as sa
from alembic.script import ScriptDirectory

from CTFd.models import db
from tests.upgrade.helpers import (
    IS_POSTGRES,
    IS_SQLITE,
    ROOT,
    assert_accounts_usable,
    assert_stored,
    assert_usable,
    close_app,
    config_values,
    empty_install,
    load_fixture,
    open_app,
    reflect,
    release_database,
    scratch_dir,
)

pytestmark = pytest.mark.skipif(IS_SQLITE, reason="SQLite does not run migrations")


def assert_upgrades(fixture):
    with release_database(fixture) as uri, scratch_dir() as uploads:
        app = open_app(uri, uploads)
        try:
            assert_stored(app, fixture)
            assert_usable(app, fixture)
        finally:
            close_app(app)


def test_empty_database_migrates_to_head():
    with empty_install() as app:
        with app.app_context():
            inspector = sa.inspect(app.db.engine)
            for name, table in db.metadata.tables.items():
                columns = {c["name"] for c in inspector.get_columns(name)}
                assert columns >= set(table.columns.keys()), name

            script = ScriptDirectory(str(ROOT / "migrations"))
            with app.db.engine.connect() as conn:
                version = reflect(conn, "alembic_version")
                stored = conn.execute(version.select()).fetchall()
            assert [row.version_num for row in stored] == script.get_heads()
            assert len(stored) == 1

        plugin = ScriptDirectory(
            str(ROOT / "CTFd/plugins/dynamic_challenges/migrations"),
            version_locations=[
                str(ROOT / "CTFd/plugins/dynamic_challenges/migrations")
            ],
        )
        assert config_values(app)["dynamic_challenges_alembic_version"] == [
            plugin.get_current_head()
        ]


@pytest.mark.xfail(
    IS_POSTGRES,
    reason="PostgreSQL cannot add the challenge logic column, which has no default, "
    "to a table that holds challenges",
    raises=sa.exc.IntegrityError,
    strict=True,
)
def test_database_of_release_2_2_opens_with_its_data():
    assert_upgrades(load_fixture("export_2_2.json"))


def test_database_of_release_2_2_without_challenges_opens_with_its_data():
    """Accounts, tokens, pages and settings upgrade on every server"""
    fixture = load_fixture("export_2_2.json")
    for name in (
        "challenges",
        "dynamic_challenge",
        "flags",
        "hints",
        "tags",
        "files",
        "submissions",
        "solves",
    ):
        fixture[f"db/{name}.json"] = []

    with release_database(fixture) as uri, scratch_dir() as uploads:
        app = open_app(uri, uploads)
        try:
            assert_stored(app, fixture)
            assert_accounts_usable(app, fixture)
        finally:
            close_app(app)


def test_database_of_release_3_8_0_opens_with_its_data():
    assert_upgrades(load_fixture("export_3_8_0.json"))
