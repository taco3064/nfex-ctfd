import io
import json
import zipfile

from tests.e2e.client import path_of
from tests.e2e.conftest import CTF_NAME


def test_admin_downloads_an_export(platform):
    response = platform.admin.get("/admin/export")
    assert response.status_code == 200
    assert response.headers["Content-Disposition"].startswith("attachment")
    assert "zip" in response.headers["Content-Type"]

    # The export holds password hashes and tokens: keep it in memory and keep
    # its content out of failure messages
    with zipfile.ZipFile(io.BytesIO(response.content)) as export:
        config = json.loads(export.read("db/config.json"))["results"]
        users = json.loads(export.read("db/users.json"))["results"]

    has_name = any(
        row["key"] == "ctf_name" and row["value"] == CTF_NAME for row in config
    )
    assert has_name, "the export does not hold the name of the competition"
    account = platform.admin_account
    has_admin = any(
        row["name"] == account.name and row["email"] == account.email for row in users
    )
    assert has_admin, "the export does not hold the account of the admin"


def test_player_cannot_export(player):
    client, _ = player
    response = client.get("/admin/export")
    assert path_of(response) == "/login"
    assert "zip" not in response.headers["Content-Type"]
