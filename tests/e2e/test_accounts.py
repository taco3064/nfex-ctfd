import datetime

import requests

from tests.e2e.client import TIMEOUT, Account, path_of


def test_register_sign_out_and_sign_in(new_client):
    client = new_client()
    account = Account("member")

    assert path_of(client.register(account)) == "/challenges"
    assert client.api("GET", "/api/v1/users/me")["name"] == account.name

    client.logout()
    assert path_of(client.get("/settings")) == "/login"

    assert path_of(client.login(account.name, "not the password")) == "/login"
    assert path_of(client.get("/settings")) == "/login"

    for identifier in (account.name, account.email):
        assert path_of(client.login(identifier, account.password)) == "/challenges"
        assert path_of(client.get("/settings")) == "/settings"
        client.logout()
        assert path_of(client.get("/settings")) == "/login"


def test_api_token_acts_as_its_owner(platform, player):
    client, account = player
    expiration = datetime.date.today() + datetime.timedelta(days=7)
    token = client.api(
        "POST",
        "/api/v1/tokens",
        {"expiration": expiration.isoformat(), "description": "end-to-end"},
    )

    def get_me(value):
        # A plain request, so that no session cookie takes part
        return requests.get(
            platform.base_url.rstrip("/") + "/api/v1/users/me",
            headers={
                "Authorization": f"Token {value}",
                "Content-Type": "application/json",
            },
            timeout=TIMEOUT,
        )

    response = get_me(token["value"])
    assert response.status_code == 200
    assert response.json()["data"]["name"] == account.name

    assert get_me("ctfd_unknown").status_code == 401
