"""
How the update check orders the version in the answer against the present one,
and how long it waits before asking again. No request leaves the machine.
"""

import datetime
from unittest.mock import Mock, patch

import pytest
import requests
from freezegun import freeze_time

from CTFd.utils import get_config, set_config
from CTFd.utils.updates import update_check
from tests.helpers import create_ctfd, destroy_ctfd, login_as_user

OLD_LINK = "https://example.com/releases/old-notice"
NEW_LINK = "https://example.com/releases/new-version"
DEFAULT_WAIT = 43200


@pytest.fixture
def app():
    app = create_ctfd()
    app.config["UPDATE_CHECK"] = True
    app.VERSION = "3.10.0"
    with app.app_context():
        set_config("version_latest", OLD_LINK)
        set_config("next_update_check", 1)
    yield app
    destroy_ctfd(app)


@pytest.fixture
def fake_get():
    with patch.object(requests, "get") as fake_get:
        yield fake_get


def answer(fake_get, **resource):
    fake_get.return_value = Mock(json=lambda: {"resource": resource})


@pytest.mark.parametrize(
    "latest,notice",
    [
        ("3.10.1", NEW_LINK),
        ("3.11", NEW_LINK),
        ("3.11.0b1", NEW_LINK),
        ("3.10.0", None),
        ("3.10", None),
        ("3.9.9", None),
        ("3.10.0b1", None),
    ],
)
def test_update_notice_follows_the_version_order(app, fake_get, latest, notice):
    answer(fake_get, tag=latest, html_url=NEW_LINK)
    with app.app_context(), freeze_time("2026-01-15 12:00:00") as frozen_time:
        now = frozen_time().replace(tzinfo=datetime.timezone.utc).timestamp()
        update_check()

        assert get_config("version_latest") == notice
        assert get_config("next_update_check") == int(now) + DEFAULT_WAIT
        assert fake_get.call_count == 1


@pytest.mark.parametrize("latest,shown", [("3.10.1", True), ("3.10.0", False)])
def test_admin_sees_the_notice_only_for_a_newer_version(app, fake_get, latest, shown):
    answer(fake_get, tag=latest, html_url=NEW_LINK)
    with app.app_context():
        update_check()

    client = login_as_user(app, name="admin", password="password")
    r = client.get("/admin/config")
    assert r.status_code == 200
    page = r.get_data(as_text=True)
    assert (NEW_LINK in page) is shown
    assert OLD_LINK not in page


@pytest.mark.parametrize(
    "latest",
    ["garbage", "v3.11.0", "3.11.0-dev", "3.10.0rc1", "4", "3.10.0.1"],
)
def test_malformed_version_raises_and_changes_nothing(app, fake_get, latest):
    answer(fake_get, tag=latest, html_url=NEW_LINK, next=2000000000)
    with app.app_context():
        with pytest.raises(ValueError):
            update_check()

        assert get_config("version_latest") == OLD_LINK
        assert get_config("next_update_check") == 1
        assert fake_get.call_count == 1


def test_answer_without_a_version_clears_the_notice(app, fake_get):
    answer(fake_get, html_url=NEW_LINK)
    with app.app_context():
        update_check()

        assert get_config("version_latest") is None
        assert fake_get.call_count == 1


def test_update_check_waits_twelve_hours_between_requests(app, fake_get):
    answer(fake_get, tag="3.10.1", html_url=NEW_LINK)
    with app.app_context(), freeze_time("2026-01-15 12:00:00") as frozen_time:
        update_check()
        assert fake_get.call_count == 1

        frozen_time.tick(datetime.timedelta(seconds=1))
        update_check()
        assert fake_get.call_count == 1

        frozen_time.tick(datetime.timedelta(seconds=DEFAULT_WAIT - 1))
        update_check()
        assert fake_get.call_count == 1

        frozen_time.tick(datetime.timedelta(seconds=1))
        update_check()
        assert fake_get.call_count == 2
