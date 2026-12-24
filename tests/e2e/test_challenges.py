import uuid
from urllib.parse import parse_qs, urlencode, urlsplit


def create_challenge(admin, value=100):
    return admin.api(
        "POST",
        "/api/v1/challenges",
        {
            "name": f"challenge-{uuid.uuid4().hex[:12]}",
            "category": "end-to-end",
            "description": "A challenge of the end-to-end tests",
            "value": value,
            "type": "standard",
            "state": "visible",
        },
    )


def scores(client, name):
    """The scores the scoreboard lists for an account"""
    standings = client.api("GET", "/api/v1/scoreboard")
    return [entry["score"] for entry in standings if entry["name"] == name]


def test_solving_a_challenge_changes_the_scoreboard(admin, new_player):
    challenge = create_challenge(admin, value=137)
    flag = f"flag{{{uuid.uuid4().hex}}}"
    admin.api(
        "POST",
        "/api/v1/flags",
        {"challenge_id": challenge["id"], "content": flag, "type": "static"},
    )
    client, account = new_player()
    assert scores(client, account.name) == []

    def attempt(submission):
        return client.api(
            "POST",
            "/api/v1/challenges/attempt",
            {"challenge_id": challenge["id"], "submission": submission},
        )["status"]

    assert attempt("flag{wrong}") == "incorrect"
    assert attempt(flag) == "correct"
    assert attempt(flag) == "already_solved"
    assert scores(client, account.name) == [137]


def test_uploaded_file_downloads_through_its_signed_link(admin, player, new_client):
    client, _ = player
    challenge = create_challenge(admin)
    content = uuid.uuid4().bytes * 1024
    response = admin.submit(
        "/api/v1/files",
        {"challenge_id": challenge["id"], "type": "challenge"},
        files={"file": ("attachment.bin", content)},
    )
    assert response.status_code == 200
    assert response.json()["success"] is True

    links = client.api("GET", f"/api/v1/challenges/{challenge['id']}")["files"]
    assert len(links) == 1
    link = urlsplit(links[0])
    token = parse_qs(link.query)["token"][0]

    # A new client has no session, so only the token can grant the download
    download = new_client().get(links[0])
    assert download.status_code == 200
    assert download.content == content

    assert new_client().get(link.path).status_code == 403

    # Change a character inside the signature at the end of the token
    changed = token[:-5] + ("A" if token[-5] != "A" else "B") + token[-4:]
    tampered = f"{link.path}?{urlencode({'token': changed})}"
    assert new_client().get(tampered).status_code == 403
