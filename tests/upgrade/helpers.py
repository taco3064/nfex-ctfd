"""Shared helpers of the tests that hold today's data handling in place for upgrades.

The code here is written so that SQLAlchemy 1.4 and 2 both accept it.
"""

import datetime
import io
import json
import os
import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path

import sqlalchemy as sa
from flask_migrate import upgrade as migration_upgrade
from sqlalchemy.engine.url import make_url
from sqlalchemy_utils import drop_database as drop_database_util

from CTFd import __version__, create_app
from CTFd.cache import cache
from CTFd.config import TestingConfig
from CTFd.plugins.migrations import upgrade as plugin_upgrade
from CTFd.utils.migrations import create_database, drop_database
from tests.helpers import CTFdTestClient, create_ctfd, get_scores, login_as_user

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Read from the environment because create_ctfd() rewrites the URL that
# TestingConfig holds.
TEST_URL = make_url(os.getenv("TESTING_DATABASE_URL") or "sqlite://")
IS_SQLITE = TEST_URL.get_backend_name() == "sqlite"
IS_POSTGRES = TEST_URL.get_backend_name().startswith("postgres")

# The accounts of the fixtures, with the passwords their hashes were made from
ACCOUNTS = {
    "admin": "fixture-admin-password",
    "Zoë Ångström": "fixture-zoe-password",
    "marlow": "fixture-marlow-password",
}
ZOE_ID = 2


def load_fixture(name):
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


def build_export(fixture):
    """Zip a fixture the way an export holds it, in memory"""
    backup = io.BytesIO()
    with zipfile.ZipFile(backup, "w") as z:
        for member, content in fixture.items():
            if member.startswith("db/"):
                content = json.dumps(
                    {"count": len(content), "results": content, "meta": {}}
                )
            z.writestr(member, content)
    backup.seek(0)
    return backup


@contextmanager
def scratch_dir():
    """A temporary directory under the Git-ignored .data/ of the repository"""
    base = ROOT / ".data"
    base.mkdir(exist_ok=True)
    path = tempfile.mkdtemp(dir=base)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def server_url(database):
    drivername = "postgresql" if IS_POSTGRES else TEST_URL.drivername
    return TEST_URL.set(drivername=drivername, database=database)


def drop_server_database(url):
    """Drop a database even when a failed start left connections to it open"""
    if url.get_backend_name() == "postgresql":
        engine = sa.create_engine(url.set(database="postgres"))
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :name AND pid <> pg_backend_pid()"
                ),
                {"name": url.database},
            )
        engine.dispose()
    try:
        drop_database_util(url)
    except sa.exc.DBAPIError as e:
        # Nothing to clean up when the start failed before creating it
        if "exist" not in str(e.orig):
            raise


def app_config(uri, upload_folder, safe_mode=False):
    class Config(TestingConfig):
        SQLALCHEMY_DATABASE_URI = uri
        UPLOAD_FOLDER = upload_folder
        SAFE_MODE = safe_mode

    return Config


def open_app(uri, upload_folder):
    """Start the platform on a database that already holds data"""
    app = create_app(app_config(uri, upload_folder))
    app.test_client_class = CTFdTestClient
    with app.app_context():
        cache.clear()
    return app


def close_app(app):
    with app.app_context():
        app.db.session.remove()
        app.db.engine.dispose()
        cache.clear()


def parse_value(column, value):
    """Turn a fixture value into what the column holds"""
    if isinstance(column.type, sa.DateTime) and isinstance(value, str):
        return datetime.datetime.fromisoformat(value)
    return value


def reflect(conn, name):
    return sa.Table(name, sa.MetaData(), autoload_with=conn)


def insert_rows(engine, fixture):
    captains = {}
    with engine.begin() as conn:
        for member, rows in fixture.items():
            if not member.startswith("db/") or member == "db/alembic_version.json":
                continue
            table = reflect(conn, member[3:-5])
            for row in rows:
                values = {}
                for key, value in row.items():
                    value = parse_value(table.columns[key], value)
                    # MariaDB shows its JSON columns as text
                    if isinstance(value, dict) and not isinstance(
                        table.columns[key].type, sa.JSON
                    ):
                        value = json.dumps(value)
                    values[key] = value
                if table.name == "teams":
                    captains[values["id"]] = values.pop("captain_id")
                conn.execute(table.insert().values(**values))
            if IS_POSTGRES:
                conn.execute(
                    sa.text(
                        "SELECT setval(pg_get_serial_sequence(:table, 'id'), "  # noqa: S608
                        f'coalesce(max(id), 0) + 1, false) FROM "{table.name}"'
                    ),
                    {"table": table.name},
                )
        for team_id, captain_id in captains.items():
            teams = reflect(conn, "teams")
            conn.execute(
                teams.update()
                .where(teams.columns.id == team_id)
                .values(captain_id=captain_id)
            )


@contextmanager
def empty_install(enable_plugins=True):
    """A migrated server database without a competition, and its app"""
    with scratch_dir() as uploads:
        app = None
        try:
            # create_ctfd() replaces the database name with a new one
            app = create_ctfd(
                setup=False,
                enable_plugins=enable_plugins,
                config=app_config(
                    TEST_URL.render_as_string(hide_password=False), uploads
                ),
            )
            yield app
        finally:
            if app is not None:
                url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
                close_app(app)
                drop_server_database(url)


@contextmanager
def release_database(fixture):
    """
    Create a server database as the release of the fixture left it and yield its
    URL. The plugin migrations are run up to the version the fixture's settings
    name, if they name one.
    """
    revision = fixture["db/alembic_version.json"][0]["version_num"]
    settings = {row["key"]: row["value"] for row in fixture["db/config.json"]}
    plugin_revision = settings.get("dynamic_challenges_alembic_version")

    with empty_install(enable_plugins=False) as app:
        with app.app_context():
            url = app.config["SQLALCHEMY_DATABASE_URI"]
            app.db.session.remove()
            app.db.engine.dispose()
            drop_database()
            create_database()
            migration_upgrade(directory=str(ROOT / "migrations"), revision=revision)
            if plugin_revision:
                plugin_upgrade(
                    plugin_name="dynamic_challenges", revision=plugin_revision
                )
            app.db.session.remove()
            with app.db.engine.begin() as conn:
                conn.execute(sa.text("DELETE FROM config"))
            insert_rows(app.db.engine, fixture)
        close_app(app)
        yield url


def table_rows(app, name):
    """The rows of a table by id, with JSON that is stored as text decoded"""
    with app.app_context():
        with app.db.engine.connect() as conn:
            table = reflect(conn, name)
            rows = {}
            for row in conn.execute(table.select()).mappings():
                row = dict(row)
                for key in ("requirements", "value"):
                    if (
                        (key == "requirements" or name == "field_entries")
                        and isinstance(row.get(key), str)
                        and not isinstance(table.columns[key].type, sa.JSON)
                    ):
                        row[key] = json.loads(row[key])
                rows[row["id"]] = row
        return rows


def config_values(app):
    values = {}
    for row in table_rows(app, "config").values():
        values.setdefault(row["key"], []).append(row["value"])
    return values


def expected_after_upgrade(fixture):
    """The fixture's rows with the changes the migrations make on purpose"""
    expected = {
        member[3:-5]: [dict(row) for row in rows]
        for member, rows in fixture.items()
        if member.startswith("db/") and member != "db/alembic_version.json"
    }
    settings = {row["key"]: row["value"] for row in expected.pop("config")}

    for row in expected["dynamic_challenge"]:
        for key in ("initial", "minimum", "decay", "function"):
            if key in row:
                row[f"dynamic_{key}"] = row.pop(key)
        # Releases without a decay function scored logarithmically
        row.setdefault("dynamic_function", "logarithmic")
    # The theme core-beta was renamed to core
    for page in expected["pages"]:
        page["content"] = page["content"].replace(
            "themes/core-beta/static", "themes/core/static"
        )
    if settings["ctf_theme"] == "core-beta":
        settings["ctf_theme"] = "core"
    # Custom CSS moved into the theme's header
    if "css" in settings:
        settings["theme_header"] = f"<style>\n{settings['css']}\n</style>"
    settings["ctf_version"] = __version__
    settings["dynamic_challenges_alembic_version"] = "93284ed9c099"
    return expected, settings


def assert_stored(app, fixture):
    """Every row and setting of the fixture is in the upgraded database"""
    expected, settings = expected_after_upgrade(fixture)

    for name, rows in expected.items():
        stored = table_rows(app, name)
        assert sorted(stored) == sorted(row["id"] for row in rows), name
        with app.app_context():
            with app.db.engine.connect() as conn:
                table = reflect(conn, name)
        for row in rows:
            for key, value in row.items():
                assert key in table.columns, f"column {name}.{key} is gone"
                assert stored[row["id"]][key] == parse_value(
                    table.columns[key], value
                ), f"{name}.{key} of row {row['id']}"

    stored_settings = config_values(app)
    for key, value in settings.items():
        assert stored_settings.get(key) == [value], f"setting {key}"


def assert_accounts_usable(app, fixture):
    """People can sign in with their passwords and use their token"""
    for name, password in ACCOUNTS.items():
        login_as_user(app, name=name, password=password)

    token = fixture["db/tokens.json"][0]["value"]
    with app.test_client() as client:
        r = client.get(
            "/api/v1/users/me",
            headers={
                "Authorization": f"Token {token}",
                "Content-Type": "application/json",
            },
        )
        assert r.status_code == 200
        assert r.get_json()["data"]["id"] == ZOE_ID


def assert_usable(app, fixture):
    """People can sign in, use their token, see the scores and solve a challenge"""
    assert_accounts_usable(app, fixture)

    settings = {row["key"]: row["value"] for row in fixture["db/config.json"]}
    client = login_as_user(app, name="marlow", password=ACCOUNTS["marlow"])
    scores = [(entry["name"], entry["score"]) for entry in get_scores(client)]
    if settings["user_mode"] == "teams":
        assert scores == [("Fixture Team", 625)]
        members = get_scores(client)[0]["members"]
        assert sorted((m["name"], m["score"]) for m in members) == [
            ("Zoë Ångström", 600),
            ("marlow", 25),
        ]
    else:
        assert scores == [("Zoë Ångström", 600), ("marlow", 25)]

    r = client.post(
        "/api/v1/challenges/attempt",
        json={"challenge_id": 3, "submission": "flag{fixture-fresh}"},
    )
    assert r.get_json()["data"]["status"] == "correct"


def assert_upload(app, fixture):
    for member, content in fixture.items():
        if member.startswith("uploads/"):
            path = Path(app.config["UPLOAD_FOLDER"], member[len("uploads/") :])
            assert path.read_text(encoding="utf-8") == content
