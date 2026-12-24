"""A database password with special characters reaches the database unchanged"""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url

from CTFd.utils.exports import export_ctf
from tests.upgrade.helpers import (
    IS_SQLITE,
    ROOT,
    TEST_URL,
    close_app,
    drop_server_database,
    open_app,
    scratch_dir,
    server_url,
)

SPECIAL = "p@:/w%+ #?é"
# A percent sign followed by two hex digits
LOOKS_ENCODED = "a%40b"

CHILD = """
import json
from CTFd.config import Config
print(json.dumps(Config.SQLALCHEMY_DATABASE_URI))
"""


def configured_uri(form, password, url):
    """
    The database URL the configuration builds, in a new process, from either
    DATABASE_URL or the separate DATABASE_* settings.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("DATABASE_", "REDIS_", "TESTING_"))
    }
    env.update(SECRET_KEY="invented-secret-key", PYTHONUTF8="1")
    if form == "DATABASE_URL":
        port = f":{url.port}" if url.port else ""
        env["DATABASE_URL"] = (
            f"{url.drivername}://{url.username}:{quote(password, safe='')}"
            f"@{url.host}{port}/{url.database}"
        )
    else:
        settings = {
            "PROTOCOL": url.drivername,
            "USER": url.username,
            "PASSWORD": password,
            "HOST": url.host,
            "PORT": url.port,
            "NAME": url.database,
        }
        env.update(
            {f"DATABASE_{k}": str(v) for k, v in settings.items() if v is not None}
        )
    output = subprocess.run(  # noqa: S603
        [sys.executable, "-c", CHILD],
        cwd=ROOT,
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout
    return json.loads(output.splitlines()[-1])


FORMS = ["DATABASE_URL", "separate settings"]


@pytest.mark.parametrize(
    "form,password",
    [
        ("DATABASE_URL", SPECIAL),
        ("separate settings", SPECIAL),
        ("DATABASE_URL", LOOKS_ENCODED),
        pytest.param(
            "separate settings",
            LOOKS_ENCODED,
            marks=pytest.mark.xfail(
                reason="A password containing % and two hex digits is decoded",
                raises=AssertionError,
                strict=True,
            ),
        ),
    ],
)
def test_configuration_keeps_the_password(form, password):
    url = make_url("postgresql://ctfd@database.invalid:5432/ctfd")
    assert make_url(configured_uri(form, password, url)).password == password


@pytest.mark.skipif(IS_SQLITE, reason="SQLite has no password")
@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(
    "password",
    [
        SPECIAL,
        pytest.param(
            LOOKS_ENCODED,
            marks=pytest.mark.xfail(
                not IS_SQLITE,
                reason="A password containing % and two hex digits is decoded "
                "before it reaches the database",
                raises=AssertionError,
                strict=True,
            ),
        ),
    ],
)
def test_connections_receive_the_password(form, password):
    database = str(uuid.uuid4())
    url = server_url(database)
    # The test server with an invented password. The listener below records it
    # and connects with the real one.
    test_url = url.set(drivername=TEST_URL.drivername)
    uri = configured_uri(form, password, test_url)
    received = []

    def record_password(dialect, connection_record, args, params):
        key = "passwd" if "passwd" in params else "password"
        received.append(params.get(key))
        # Connect with a copy. The engine hands the same dict to every later
        # connection, which would then be recorded with the real password.
        return dialect.connect(*args, **{**params, key: TEST_URL.password})

    event.listen(Engine, "do_connect", record_password)
    try:
        with scratch_dir() as directory:
            app = open_app(uri, str(Path(directory, "uploads")))
            try:
                with app.app_context():
                    export_ctf().close()
            finally:
                close_app(app)
    finally:
        event.remove(Engine, "do_connect", record_password)
        drop_server_database(url)

    assert received
    assert set(received) == {password}
