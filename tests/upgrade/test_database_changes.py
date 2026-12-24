"""Changes made outside the models are saved, and a failed statement is recovered"""

import textwrap
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

from CTFd.plugins.migrations import current, upgrade
from CTFd.utils.exports import import_ctf
from CTFd.utils.migrations import get_database_url
from tests.upgrade.helpers import (
    IS_POSTGRES,
    IS_SQLITE,
    assert_stored,
    build_export,
    config_values,
    empty_install,
    load_fixture,
    scratch_dir,
)

servers_only = pytest.mark.skipif(
    IS_SQLITE, reason="SQLite runs no migrations and accepts no import"
)

CREATE = """
    op.create_table(
        "invented_notes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("note", sa.String(32)),
    )
"""
INSERT = """
    op.execute("INSERT INTO invented_notes (note) VALUES ('{}')")
"""


def write_plugin(plugins_dir, *bodies):
    """A plugin whose migrations run the given upgrade bodies, one per revision"""
    migrations = Path(plugins_dir, "invented", "migrations")
    migrations.mkdir(parents=True)
    down_revision = None
    for number, body in enumerate(bodies, start=1):
        revision = f"invented{number}"
        migrations.joinpath(f"{revision}.py").write_text(
            "import sqlalchemy as sa\n\n"
            f"revision = {revision!r}\n"
            f"down_revision = {down_revision!r}\n\n\n"
            "def upgrade(op=None):\n" + textwrap.indent(body, "    "),
            encoding="utf-8",
        )
        down_revision = revision


def run_plugin(*bodies):
    """Run the migrations of an invented plugin and return the notes they saved"""
    with empty_install() as app, scratch_dir() as plugins_dir:
        write_plugin(plugins_dir, *bodies)
        app.plugins_dir = plugins_dir
        with app.app_context():
            upgrade(plugin_name="invented")
            assert current("invented") == f"invented{len(bodies)}"
            app.db.session.remove()
            with app.db.engine.connect() as conn:
                query = sa.text("SELECT note FROM invented_notes ORDER BY id")
                return list(conn.execute(query).scalars())


def body(*statements):
    return "".join(textwrap.dedent(statement) for statement in statements)


@servers_only
def test_plugin_migration_keeps_its_last_data_change():
    assert run_plugin(body(CREATE, INSERT.format("kept"))) == ["kept"]


@servers_only
def test_plugin_migration_can_use_an_autocommit_block():
    autocommit = """
        with op.get_context().autocommit_block():
            op.execute("INSERT INTO invented_notes (note) VALUES ('inside')")
    """
    notes = run_plugin(body(CREATE), body(INSERT.format("before"), autocommit))
    assert notes == ["before", "inside"]


@servers_only
def test_import_with_a_repeated_setting_keeps_the_later_row():
    fixture = load_fixture("export_3_8_0.json")
    rows = fixture["db/config.json"]
    (name,) = [row for row in rows if row["key"] == "ctf_name"]
    rows.append({**name, "value": "Later name"})

    with empty_install() as app:
        with app.app_context():
            import_ctf(build_export(fixture))
        assert config_values(app)["ctf_name"] == ["Later name"]


@pytest.mark.skipif(not IS_POSTGRES, reason="Only PostgreSQL ends the transaction")
def test_import_continues_when_foreign_key_checks_cannot_be_switched():
    """An ordinary PostgreSQL role may not switch the checks off"""
    fixture = load_fixture("export_3_8_0.json")
    # The checks stay on, and teams are inserted before their captains
    for team in fixture["db/teams.json"]:
        team["captain_id"] = None
    refused = []

    def refuse_switch(conn, cursor, statement, parameters, context, executemany):
        if "session_replication_role" in statement:
            refused.append(statement)
            statement = "SELECT 1/0"
        return statement, parameters

    with empty_install() as app:
        sa.event.listen(Engine, "before_cursor_execute", refuse_switch, retval=True)
        try:
            with app.app_context():
                import_ctf(build_export(fixture))
        finally:
            sa.event.remove(Engine, "before_cursor_execute", refuse_switch)
        assert len(refused) == 2
        assert_stored(app, fixture)


@pytest.mark.parametrize(
    "url,drivername",
    [
        ("postgres://", "postgresql+psycopg2"),
        ("postgresql://", "postgresql+psycopg2"),
        ("postgresql+psycopg://", "postgresql+psycopg"),
        ("mysql+pymysql://", "mysql+pymysql"),
    ],
)
def test_database_url_names_the_driver_and_keeps_the_password(url, drivername):
    parsed = get_database_url(f"{url}ctfd:p%40ss@database.invalid/ctfd")
    assert parsed.drivername == drivername
    assert parsed.password == "p@ss"
    rendered = parsed.render_as_string(hide_password=False)
    assert make_url(rendered).password == "p@ss"
