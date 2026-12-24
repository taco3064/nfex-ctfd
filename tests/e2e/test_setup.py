from tests.e2e.client import path_of
from tests.e2e.conftest import PAGES_BEFORE_SETUP


def test_every_page_led_to_the_setup_page(platform):
    assert platform.pages_before_setup == dict.fromkeys(PAGES_BEFORE_SETUP, "/setup")


def test_setup_created_the_competition_and_its_admin(platform, new_client):
    visitor = new_client()
    assert path_of(visitor.get("/setup")) == "/"

    home = visitor.get("/")
    assert home.status_code == 200
    assert path_of(home) == "/"

    panel = platform.admin.get("/admin")
    assert panel.status_code == 200
    assert path_of(panel).startswith("/admin")

    me = platform.admin.api("GET", "/api/v1/users/me")
    assert me["name"] == platform.admin_account.name
