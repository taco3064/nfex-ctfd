"""
What a start of the platform does with the stored version and the update check,
and the start time and run identifier it takes.
"""

import re
from contextlib import contextmanager
from unittest.mock import Mock, patch

import pytest
import requests
from freezegun import freeze_time

import CTFd
import CTFd.utils
from CTFd import CTFdFlask
from CTFd.config import TestingConfig
from CTFd.utils import get_config, set_config
from tests.helpers import create_ctfd, destroy_ctfd

PRESENT_VERSION = "3.10.0"


@pytest.fixture(scope="module", autouse=True)
def imported_application():
    """
    The first start in a process imports many modules. Do that before any test
    replaces something, so no module keeps a replacement for later tests.
    """
    destroy_ctfd(create_ctfd())


@contextmanager
def started_app(stored, config=TestingConfig):
    """
    Start the platform as version 3.10.0 on a database already holding `stored`.

    Yields the app and the mock that stands in for the database upgrade step.
    """
    real_get_config = CTFd.utils.get_config
    upgrade_patcher = patch.object(CTFd, "upgrade")
    upgrade = None

    def prepare_then_get_config(key, *args, **kwargs):
        nonlocal upgrade
        # The tables exist by the time the start asks for the stored version
        if key == "ctf_version" and upgrade is None:
            for name, value in stored.items():
                set_config(name, value)
            upgrade = upgrade_patcher.start()
        return real_get_config(key, *args, **kwargs)

    try:
        with (
            patch.object(CTFd, "__version__", PRESENT_VERSION),
            patch.object(CTFd.utils, "get_config", prepare_then_get_config),
            # Never wait for an answer when the tests run in a terminal
            patch.object(CTFd, "confirm_upgrade", lambda: True),
        ):
            app = create_ctfd(setup=False, config=config)
    finally:
        if upgrade is not None:
            upgrade_patcher.stop()

    try:
        yield app, upgrade
    finally:
        destroy_ctfd(app)


@pytest.mark.parametrize(
    "stored_version,upgrades,version_afterwards",
    [
        ("3.9.9", 1, PRESENT_VERSION),
        ("3.10.0b1", 1, PRESENT_VERSION),
        ("3.10a1", 1, PRESENT_VERSION),
        ("3.10.0", 0, "3.10.0"),
        ("3.10", 0, "3.10"),
        ("3.10.1", 0, "3.10.1"),
        ("3.11.0b2", 0, "3.11.0b2"),
        (None, 0, PRESENT_VERSION),
    ],
)
def test_start_with_a_stored_version(stored_version, upgrades, version_afterwards):
    stored = {} if stored_version is None else {"ctf_version": stored_version}
    with started_app(stored) as (app, upgrade):
        assert upgrade.call_count == upgrades
        with app.app_context():
            assert get_config("ctf_version") == version_afterwards


def test_a_new_start_checks_for_updates_before_the_wait_is_over():
    class UpdateCheckConfig(TestingConfig):
        UPDATE_CHECK = True

    stored = {"setup": True, "next_update_check": 2**31 - 1}
    with patch.object(requests, "get") as fake_get:
        fake_get.return_value = Mock(json=lambda: {"resource": {}})
        with started_app(stored, config=UpdateCheckConfig):
            assert fake_get.call_count == 1


@pytest.fixture
def production_mode(monkeypatch):
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)


def start_at(time_of_day):
    with freeze_time(f"2026-01-15 {time_of_day}"):
        return CTFdFlask("CTFd")


def test_start_time_is_the_utc_time_of_the_start(production_mode):
    with freeze_time("2026-01-15 12:00:29") as frozen_time:
        app = CTFdFlask("CTFd")
        # Compared without a zone, so a zone aware UTC value also passes
        assert app.start_time.replace(tzinfo=None) == frozen_time()


def test_run_id_is_shared_within_a_rounded_minute(production_mode):
    first = start_at("12:00:00").run_id
    second = start_at("12:00:31").run_id

    assert re.fullmatch(r"[0-9a-f]{8}", first)
    assert start_at("12:00:29").run_id == first
    assert second != first
    assert start_at("12:01:29").run_id == second


def test_run_id_follows_the_exact_start_time_in_debug_mode(monkeypatch):
    monkeypatch.setenv("FLASK_DEBUG", "1")
    assert start_at("12:00:00").run_id != start_at("12:00:01").run_id


def test_run_id_setting_replaces_the_time_based_identifier(production_mode):
    app = start_at("12:00:00")
    app.config["RUN_ID"] = "deployment-42"
    assert app.run_id == "deployment-42"


def test_run_id_is_added_to_theme_file_links(production_mode):
    app = start_at("12:00:00")
    with app.app_context():
        # The module can only be imported inside an app context
        from CTFd.utils.helpers import asset_cache_url_default

        values = {"theme": "core", "path": "js/page.js"}
        asset_cache_url_default("views.themes", values)

    assert values["d"] == app.run_id
