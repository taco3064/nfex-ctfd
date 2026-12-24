"""An export holds the whole competition, and an import brings it back unchanged"""

import datetime
import json
import zipfile
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

import pytest
import sqlalchemy as sa
from werkzeug.datastructures import FileStorage

from CTFd.models import Awards, Fails, Solves, Tokens, UserFieldEntries, Users
from CTFd.plugins.dynamic_challenges import DynamicChallenge
from CTFd.utils.exports import export_ctf, import_ctf
from CTFd.utils.uploads import upload_file
from tests.helpers import (
    gen_audience,
    gen_audience_member,
    gen_bracket,
    gen_challenge,
    gen_comment,
    gen_field,
    gen_flag,
    gen_hint,
    gen_module,
    gen_module_audience_access,
    gen_notification,
    gen_page,
    gen_rating,
    gen_solution,
    gen_tag,
    gen_team,
    gen_topic,
    gen_tracking,
    gen_unlock,
    setup_ctfd,
)
from tests.upgrade.helpers import (
    IS_POSTGRES,
    IS_SQLITE,
    assert_stored,
    assert_upload,
    assert_usable,
    build_export,
    close_app,
    config_values,
    empty_install,
    load_fixture,
    open_app,
    reflect,
    scratch_dir,
    table_rows,
)

servers_only = pytest.mark.skipif(
    IS_SQLITE, reason="Importing into SQLite is not supported"
)

# The tables of an installation with the bundled plugins. Servers also get
# dynamic_challenge from the plugin, and SQLite creates it with the others.
TABLES = """
    alembic_version audience_members audiences awards brackets challenge_topics
    challenges comments config dynamic_challenge field_entries fields files flags
    hints module_audience_access module_challenges modules notifications pages
    ratings solutions solves submissions tags teams tokens topics tracking
    unlocks users
""".split()

WHOLE_SECOND = datetime.datetime(2020, 1, 2, 3, 4, 5)
WITH_MICROSECONDS = datetime.datetime(2020, 1, 2, 3, 4, 5, 123456)
UPLOAD = b"Invented notes\n"


def populate(app):
    """Fill a set up competition through the current models"""
    db = app.db
    player = Users(
        name="Zoë Ångström",
        email="zoe@fixture.example",
        password="fixture-zoe-password",
        verified=True,
        created=WITH_MICROSECONDS,
    )
    db.session.add(player)
    db.session.commit()
    gen_team(db, name="Fixture Team", email="team@fixture.example", member_count=1)

    standard = gen_challenge(db, name="Warm up 🐺")
    dynamic = DynamicChallenge(
        name="Decaying",
        category="misc",
        type="dynamic",
        state="visible",
        initial=500,
        minimum=100,
        decay=20,
        function="linear",
        requirements={"prerequisites": [standard.id]},
    )
    db.session.add(dynamic)
    db.session.commit()
    gen_flag(db, standard.id, content="flag{fixture}")
    gen_hint(db, standard.id, requirements={"prerequisites": []})
    gen_tag(db, standard.id, value="intro")
    gen_page(db, title="Regler", route="rules", content="Var snäll")
    gen_bracket(db, name="Students")
    module = gen_module(db, name="Basics")
    standard.module_ids = [module.id]

    db.session.add(
        Solves(
            user_id=player.id,
            challenge_id=standard.id,
            ip="10.0.0.5",
            provided="flag{fixture}",
            date=WHOLE_SECOND,
        )
    )
    db.session.add(
        Fails(
            user_id=player.id,
            challenge_id=dynamic.id,
            ip="10.0.0.5",
            provided="flag{wrong}",
            date=WITH_MICROSECONDS,
        )
    )
    db.session.add(
        Awards(
            user_id=player.id,
            name="First blood",
            value=25,
            date=WHOLE_SECOND,
            requirements={"note": "invented"},
        )
    )
    db.session.add(
        Tokens(
            type="user",
            user_id=player.id,
            expiration=datetime.datetime(2099, 1, 1),
            value="ctfd_" + "0f" * 32,
        )
    )

    text = gen_field(db, name="Motto", field_type="text")
    boolean = gen_field(db, name="Newcomer", field_type="boolean")
    quiz = gen_field(db, name="Likes puzzles", field_type="text")
    for field, answer in ((text, "blue"), (boolean, True), (quiz, "true")):
        db.session.add(
            UserFieldEntries(user_id=player.id, field_id=field.id, value=answer)
        )
    db.session.commit()

    upload_file(
        file=FileStorage(BytesIO(UPLOAD), filename="notes.txt"),
        location="0123456789abcdef/notes.txt",
        type="challenge",
        challenge_id=standard.id,
    )


def sample_value(column):
    """A value of the column's type. 1 is also an id that every table has."""
    for kind, value in (
        (sa.DateTime, WHOLE_SECOND),
        (sa.JSON, {"note": "invented"}),
        (sa.Boolean, True),
        (sa.Integer, 1),
        (sa.String, "fixture"),
    ):
        if isinstance(column.type, kind):
            return value
    raise AssertionError(f"no sample value for {column}")


def fill_every_table(app):
    """
    Give every table a row and every column a value, because a comparison cannot
    notice the loss of something that was never there
    """
    db = app.db
    with app.app_context():
        audience = gen_audience(db)
        gen_audience_member(db, audience.id, user_id=1)
        gen_module_audience_access(db, module_id=1, audience_id=audience.id)
        gen_comment(db, author_id=1, challenge_id=1)
        gen_notification(db)
        gen_rating(db, user_id=1, challenge_id=1)
        gen_solution(db, challenge_id=1)
        gen_topic(db, challenge_id=1)
        gen_tracking(db, user_id=1)
        gen_unlock(db, user_id=1, target=1)
        db.session.remove()

        with db.engine.begin() as conn:
            for name in TABLES:
                if name == "alembic_version":
                    continue
                table = reflect(conn, name)
                rows = list(conn.execute(table.select()).mappings())
                values = {
                    column.name: sample_value(column)
                    for column in table.columns
                    if all(row[column.name] is None for row in rows)
                }
                if values:
                    first = min(row["id"] for row in rows)
                    conn.execute(
                        table.update().where(table.columns.id == first).values(**values)
                    )


def assert_nothing_is_empty(app):
    for name, rows in source_rows(app).items():
        assert rows, f"{name} has no row to lose"
        for column in rows[0]:
            assert any(row[column] is not None for row in rows), (name, column)


def read_table(export, name):
    data = export.read(f"db/{name}.json")
    if not data:
        return []
    content = json.loads(data)
    assert set(content) == {"count", "results", "meta"}
    assert content["count"] == len(content["results"])
    assert content["meta"] == {}
    return content["results"]


def source_rows(app):
    """Every row the database holds, to compare an export with"""
    rows = {
        name: list(table_rows(app, name).values())
        for name in TABLES
        if name != "alembic_version"
    }
    with app.app_context():
        with app.db.engine.connect() as conn:
            query = sa.text("SELECT version_num FROM alembic_version")
            rows["alembic_version"] = [dict(r) for r in conn.execute(query).mappings()]
    return rows


def as_exported(row):
    """An export writes times as ISO 8601 text"""
    return {
        key: value.isoformat() if isinstance(value, datetime.datetime) else value
        for key, value in row.items()
    }


def by_id(rows):
    return sorted(rows, key=lambda row: row.get("id", 0))


def assert_export(export, source):
    assert sorted(export.namelist()) == sorted(
        [f"db/{name}.json" for name in TABLES] + ["uploads/0123456789abcdef/notes.txt"]
    )
    assert export.read("uploads/0123456789abcdef/notes.txt") == UPLOAD
    tables = {name: read_table(export, name) for name in TABLES}
    # Every column of every row. Booleans written as 1 and 0 equal True and False.
    for name in TABLES:
        expected = [as_exported(row) for row in source[name]]
        assert by_id(tables[name]) == by_id(expected), name
    users = {row["name"]: row for row in tables["users"]}
    player = users["Zoë Ångström"]
    assert player["created"] == "2020-01-02T03:04:05.123456"
    assert player["email"] == "zoe@fixture.example"
    assert player["password"].startswith("$bcrypt-sha256$")
    # Some databases write booleans as 1 and 0
    assert bool(player["verified"]) is True
    assert bool(player["banned"]) is False
    assert bool(users["admin"]["hidden"]) is True

    dates = sorted(row["date"] for row in tables["submissions"])
    assert dates == ["2020-01-02T03:04:05", "2020-01-02T03:04:05.123456"]
    assert tables["awards"][0]["date"] == "2020-01-02T03:04:05"
    assert tables["awards"][0]["requirements"] == {"note": "invented"}
    assert tables["tokens"][0]["expiration"] == "2099-01-01T00:00:00"

    challenges = {row["name"]: row for row in tables["challenges"]}
    assert challenges["Decaying"]["requirements"] == {
        "prerequisites": [challenges["Warm up 🐺"]["id"]]
    }
    assert tables["hints"][0]["requirements"] == {"prerequisites": []}
    (dynamic,) = tables["dynamic_challenge"]
    assert dynamic["dynamic_initial"] == 500
    assert dynamic["dynamic_minimum"] == 100
    assert dynamic["dynamic_decay"] == 20
    assert dynamic["dynamic_function"] == "linear"

    entries = sorted(tables["field_entries"], key=lambda row: row["id"])
    answers = [row["value"] for row in entries]
    assert answers == ["blue", True, "true"]
    assert answers[1] is True
    pages = {row["route"]: row["content"] for row in tables["pages"]}
    assert pages["rules"] == "Var snäll"


@contextmanager
def set_up_app():
    """A set up competition with the bundled plugins"""
    if not IS_SQLITE:
        with empty_install() as app:
            setup_ctfd(app)
            yield app
        return
    with scratch_dir() as directory:
        # The export opens the database itself, so it has to be a file
        app = open_app(f"sqlite:///{directory}/ctfd.db", f"{directory}/uploads")
        try:
            setup_ctfd(app)
            yield app
        finally:
            close_app(app)


def test_export_holds_every_table_and_upload():
    with set_up_app() as app:
        with app.app_context():
            populate(app)
        fill_every_table(app)
        assert_nothing_is_empty(app)
        source = source_rows(app)
        with app.app_context():
            backup = export_ctf()
        with zipfile.ZipFile(backup) as export:
            assert_export(export, source)


def assert_next_id_is_unused(app):
    before = table_rows(app, "challenges")
    with app.app_context():
        challenge_id = gen_challenge(app.db, name="Added after the import").id
    assert challenge_id not in before


def assert_imports(fixture):
    with empty_install() as app:
        with app.app_context():
            import_ctf(build_export(fixture))
        assert_stored(app, fixture)
        assert_upload(app, fixture)
        assert_usable(app, fixture)
        assert_next_id_is_unused(app)


@servers_only
@pytest.mark.xfail(
    IS_POSTGRES,
    reason="PostgreSQL cannot add the challenge logic column, which has no default, "
    "to the challenges an older export holds",
    raises=sa.exc.IntegrityError,
    strict=True,
)
def test_import_of_a_release_2_2_export():
    assert_imports(load_fixture("export_2_2.json"))


@servers_only
def test_import_of_a_release_3_8_0_export():
    assert_imports(load_fixture("export_3_8_0.json"))


def snapshot(app):
    tables = {
        name: table_rows(app, name)
        for name in TABLES
        if name not in ("alembic_version", "config")
    }
    tables["config"] = config_values(app)
    upload = Path(app.config["UPLOAD_FOLDER"], "0123456789abcdef/notes.txt")
    tables["upload"] = upload.read_bytes()
    return tables


@pytest.fixture(scope="module")
def current_import():
    """
    Export a competition with the current version, import it into another
    installation and return both contents. No app stays open for the tests.
    """
    if IS_SQLITE:
        pytest.skip("Importing into SQLite is not supported")

    with set_up_app() as source:
        with source.app_context():
            populate(source)
        fill_every_table(source)
        assert_nothing_is_empty(source)
        before = snapshot(source)
        with source.app_context():
            backup = BytesIO(export_ctf().read())

    with empty_install() as target:
        with target.app_context():
            import_ctf(backup)
        after = snapshot(target)
        assert_next_id_is_unused(target)

    return before, after


DYNAMIC_SETTINGS = (
    "dynamic_initial",
    "dynamic_minimum",
    "dynamic_decay",
    "dynamic_function",
)


def test_import_of_a_current_export_keeps_the_content(current_import):
    """All but dynamic scoring settings and the text answer "true", tested below"""
    before, after = current_import
    assert set(before) == set(after)
    for name in before:
        expected, stored = before[name], after[name]
        if name == "dynamic_challenge":
            expected, stored = set(expected), set(stored)
        elif name == "field_entries":
            expected = {**expected, 3: {**expected[3], "value": None}}
            stored = {**stored, 3: {**stored[3], "value": None}}
        assert stored == expected, name


@pytest.mark.xfail(
    not IS_SQLITE,
    reason="An import replaces a dynamic challenge's initial value, minimum, decay "
    "and decay function",
    raises=AssertionError,
    strict=True,
)
def test_import_of_a_current_export_keeps_dynamic_scoring(current_import):
    before, after = current_import
    for key in DYNAMIC_SETTINGS:
        assert [row[key] for row in after["dynamic_challenge"].values()] == [
            row[key] for row in before["dynamic_challenge"].values()
        ], key


@pytest.mark.xfail(
    not IS_SQLITE,
    reason='An import rewrites the text field answer "true" as "True"',
    raises=AssertionError,
    strict=True,
)
def test_import_of_a_current_export_keeps_a_text_answer_of_true(current_import):
    before, after = current_import
    assert before["field_entries"][3]["value"] == "true"
    assert after["field_entries"][3]["value"] == "true"
