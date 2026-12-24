"""Shared fixtures of the end-to-end tests.

The tests set up the platform that E2E_BASE_URL names, so each run needs a
fresh one, and they run in one process:

    E2E_BASE_URL=http://127.0.0.1:8000 uv run pytest -rf tests/e2e

Without E2E_BASE_URL every test in this folder is skipped.
"""

import os

import pytest

from tests.e2e.client import Account, Client, path_of

CTF_NAME = "End to end CTF"
PAGES_BEFORE_SETUP = (
    "/",
    "/login",
    "/register",
    "/challenges",
    "/scoreboard",
    "/admin",
    "/api/v1/challenges",
    "/events",
    "/a-page-that-does-not-exist",
)


class Platform:
    def __init__(self, base_url, admin, admin_account, pages_before_setup):
        self.base_url = base_url
        self.admin = admin
        self.admin_account = admin_account
        # Where each sample page led before the setup
        self.pages_before_setup = pages_before_setup


@pytest.fixture(scope="session", autouse=True)
def platform(request):
    """Set the platform up once, before any test, whatever the test order"""
    base_url = os.environ.get("E2E_BASE_URL")
    if not base_url:
        pytest.skip("E2E_BASE_URL is not set")

    # Workers of a parallel run would set up the same platform at the same time
    worker = getattr(request.config, "workerinput", {})
    if worker.get("workercount", 1) > 1:
        pytest.fail(
            "These tests share one platform and must run in one process. "
            "Run them without -n.",
            pytrace=False,
        )

    admin = Client(base_url)
    if path_of(admin.get("/setup")) != "/setup":
        pytest.fail(
            "The platform at E2E_BASE_URL is already set up. "
            "These tests need a fresh platform.",
            pytrace=False,
        )

    pages = {page: path_of(Client(base_url).get(page)) for page in PAGES_BEFORE_SETUP}

    account = Account("admin")
    response = admin.submit(
        "/setup",
        {
            "ctf_name": CTF_NAME,
            "ctf_description": "A competition for the end-to-end tests",
            "user_mode": "users",
            "name": account.name,
            "email": account.email,
            "password": account.password,
        },
    )
    assert response.status_code == 200, f"setup answered {response.status_code}"
    assert path_of(response) == "/", "the setup form was not accepted"

    return Platform(base_url, admin, account, pages)


@pytest.fixture(scope="session")
def admin(platform):
    return platform.admin


@pytest.fixture
def new_client(platform):
    """Make a session that is not signed in"""
    return lambda: Client(platform.base_url)


@pytest.fixture(scope="session")
def new_player(platform):
    """Register a new player and return their signed-in session and account"""

    def register():
        client = Client(platform.base_url)
        account = Account("player")
        assert path_of(client.register(account)) == "/challenges"
        return client, account

    return register


@pytest.fixture(scope="session")
def player(new_player):
    """One player shared by the tests that do not need a new one.

    Registrations are rate limited per address, so tests should not make more
    players than they need.
    """
    return new_player()
