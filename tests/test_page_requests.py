#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""What players, admins and API clients get back for their page requests."""

import json
import os
import re
import shutil
import uuid
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest
from sqlalchemy import func, select
from werkzeug.exceptions import SecurityError
from werkzeug.test import Client

from CTFd.cache import clear_user_session
from CTFd.config import TestingConfig
from CTFd.models import Tracking, Users
from CTFd.utils import set_config
from CTFd.utils.security.auth import generate_user_token
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_file,
    login_as_user,
    register_user,
)

JSON = "application/json"


@contextmanager
def ctfd_app(**kwargs):
    app = create_ctfd(**kwargs)
    try:
        with app.app_context():
            yield app
    finally:
        destroy_ctfd(app)


def assert_same_page(address, page):
    """Compare where an address leads, whatever way it is encoded"""
    target, wanted = urlsplit(address), urlsplit(page)
    assert target.netloc in ("", "localhost")
    assert target.path == wanted.path
    assert parse_qsl(target.query, keep_blank_values=True) == parse_qsl(
        wanted.query, keep_blank_values=True
    )


def assert_login_link(location, page, login="/login"):
    url = urlsplit(location)
    assert url.netloc in ("", "localhost")
    assert url.path == login
    assert_same_page(parse_qs(url.query)["next"][0], page)


def nonce_of(client):
    with client.session_transaction() as sess:
        return sess["nonce"]


def test_login_returns_to_the_requested_page():
    with ctfd_app() as app:
        register_user(app)
        pages = [
            "/settings",
            "/settings?note=a%20b%26c&name=%C3%A9t%C3%A9",
            "/admin/statistics",
        ]
        with app.test_client() as client:
            for page in pages:
                r = client.get(page)
                assert r.status_code == 302
                assert_login_link(r.location, page)

        def sign_in(address):
            with app.test_client() as client:
                client.get("/login")
                data = {
                    "name": "user",
                    "password": "password",
                    "nonce": nonce_of(client),
                }
                r = client.post(address, data=data)
                assert r.status_code == 302
                return r.location, client.get(r.location).status_code

        with app.test_client() as client:
            login_link = client.get(pages[1]).location
        location, status = sign_in(login_link)
        assert_same_page(location, pages[1])
        assert status == 200

        for off_site in ("https://evil.example.com/", "//evil.example.com"):
            location, _ = sign_in(f"/login?next={off_site}")
            assert_same_page(location, "/challenges")


def test_csrf_nonce_and_api_token():
    with ctfd_app() as app:
        register_user(app)

        # A form post
        with app.test_client() as client:
            client.get("/login")
            form = {"name": "user", "password": "password"}
            assert client.post("/login", data=form).status_code == 403
            r = client.post("/login", data={**form, "nonce": "wrong"})
            assert r.status_code == 403
            r = client.post("/login", data={**form, "nonce": nonce_of(client)})
            assert r.status_code == 302

            # A JSON change from the signed-in session
            def change(website, headers):
                return client.patch(
                    "/api/v1/users/me",
                    data=json.dumps({"website": website}),
                    content_type=JSON,
                    headers=headers,
                )

            url = "https://session.example.com"
            assert change(url, {}).status_code == 403
            assert change(url, {"CSRF-Token": "wrong"}).status_code == 403
            assert change(url, {"CSRF-Token": nonce_of(client)}).status_code == 200

        token = generate_user_token(
            app.db.session.scalars(select(Users).filter_by(id=2).limit(1)).first()
        ).value
        headers = {"Authorization": f"Token {token}"}
        client = app.test_client(use_cookies=False)

        r = client.get("/api/v1/users/me", headers=headers, content_type=JSON)
        assert r.status_code == 200
        assert r.get_json()["data"]["name"] == "user"
        r = client.patch(
            "/api/v1/users/me",
            headers=headers,
            data=json.dumps({"website": "https://token.example.com"}),
            content_type=JSON,
        )
        assert r.status_code == 200
        user = app.db.session.scalars(select(Users).filter_by(id=2).limit(1)).first()
        assert user.website == "https://token.example.com"

        r = client.get(
            "/api/v1/users/me",
            headers={"Authorization": "Token"},
            content_type=JSON,
        )
        assert r.status_code == 401

        # Without the JSON content type the token does not sign the request in
        r = client.get("/api/v1/users/me", headers=headers)
        assert r.status_code == 302
        assert_login_link(r.location, "/api/v1/users/me")


def test_access_of_anonymous_player_admin_and_banned_accounts():
    with ctfd_app() as app:
        register_user(app)
        register_user(app, name="outlaw", email="outlaw@examplectf.com")

        admin_urls = ["/admin/statistics", "/api/v1/configs"]
        own_urls = ["/settings", "/api/v1/users/me"]
        clients = {
            "anonymous": (app.test_client(), []),
            "player": (login_as_user(app), own_urls),
            "admin": (login_as_user(app, "admin"), admin_urls + own_urls),
        }
        for who, (client, allowed) in clients.items():
            for url in admin_urls + own_urls:
                r = client.get(url)
                if url in allowed:
                    assert r.status_code == 200, (who, url)
                else:
                    assert r.status_code == 302, (who, url)
                    assert_login_link(r.location, url)
                if url.startswith("/api/"):
                    r = client.get(url, data="", content_type=JSON)
                    assert r.status_code == (200 if url in allowed else 403), (who, url)

        name = str(uuid.uuid4())
        directory = os.path.join(app.config["UPLOAD_FOLDER"], name)
        try:
            os.makedirs(directory)
            with open(os.path.join(directory, "notes.txt"), "w") as f:
                f.write("notes")
            gen_file(app.db, f"{name}/notes.txt")
            download = f"/files/{name}/notes.txt"
            with clients["player"][0].get(download) as r:
                assert r.status_code == 200

            outlaw = app.db.session.scalars(
                select(Users).filter_by(name="outlaw").limit(1)
            ).first()
            outlaw_id = outlaw.id
            outlaw.banned = True
            app.db.session.commit()
            clear_user_session(user_id=outlaw_id)

            # Signing in works; login_as_user checks that a session was made
            client = login_as_user(app, "outlaw")
            for url in own_urls + [download]:
                assert client.get(url).status_code == 403, url
            r = client.get("/api/v1/users/me", data="", content_type=JSON)
            assert r.status_code == 403
        finally:
            shutil.rmtree(directory, ignore_errors=True)


def test_login_under_a_subdirectory():
    class SubdirectoryConfig(TestingConfig):
        APPLICATION_ROOT = "/ctf"

    with ctfd_app(config=SubdirectoryConfig, application_root="/ctf") as app:
        register_user(app)
        # The raw Werkzeug client sends paths as written, without adding /ctf
        client = Client(app)
        remote = {"environ_base": {"REMOTE_ADDR": "127.0.0.1"}}

        r = client.get("/ctf/settings", **remote)
        assert r.status_code == 302
        assert_login_link(r.location, "/ctf/settings", login="/ctf/login")
        login_link = r.location

        r = client.get(login_link, **remote)
        nonce = re.search(r'name="nonce"[^>]*value="(\w+)"', r.get_data(as_text=True))
        data = {"name": "user", "password": "password", "nonce": nonce.group(1)}
        r = client.post(login_link, data=data, **remote)
        assert r.status_code == 302
        assert_same_page(r.location, "/ctf/settings")
        cookie = r.headers["Set-Cookie"]
        assert cookie.startswith("session=")
        assert "Path=/ctf" in [part.strip() for part in cookie.split(";")]
        assert client.get(r.location, **remote).status_code == 200


@pytest.mark.parametrize("reverse_proxy", [True, False])
@patch("smtplib.SMTP")
def test_forwarded_headers(mock_smtp, reverse_proxy):
    class ProxyConfig(TestingConfig):
        SERVER_NAME = None
        REVERSE_PROXY = reverse_proxy

    with ctfd_app(config=ProxyConfig) as app:
        set_config("mail_server", "localhost")
        set_config("mail_port", 25)
        register_user(app)
        forwarded = {
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "ctf.example.org",
            "X-Forwarded-Port": "8443",
            "X-Forwarded-For": "203.0.113.7",
        }

        with app.test_client() as client:
            client.get("/reset_password")
            data = {"email": "user@examplectf.com", "nonce": nonce_of(client)}
            r = client.post("/reset_password", data=data, headers=forwarded)
            assert r.status_code == 200

        # Long lines are wrapped in the raw message, so decode the body first
        message = mock_smtp.return_value.send_message.call_args[0][0]
        link = re.search(r"\S+/reset_password/[0-9a-f]+", message.get_content())
        origin = "https://ctf.example.org:8443" if reverse_proxy else "http://localhost"
        assert link.group(0).startswith(origin + "/reset_password/")

        if reverse_proxy:
            client = login_as_user(app)
            assert client.get("/challenges", headers=forwarded).status_code == 200
            assert (
                app.db.session.scalar(
                    select(func.count())
                    .select_from(Tracking)
                    .filter_by(user_id=2, ip="203.0.113.7")
                )
                == 1
            )


def test_trusted_hosts():
    class HostsConfig(TestingConfig):
        SERVER_NAME = None
        # localhost is what the setup helper sends
        TRUSTED_HOSTS = ["localhost", "ctf.example.com", ".sub.example.com"]

    with ctfd_app(config=HostsConfig) as app:
        client = app.test_client(use_cookies=False)
        for host in ("ctf.example.com", "ctf.example.com:8000", "a.sub.example.com"):
            r = client.get("/login", headers={"Host": host})
            assert r.status_code == 200, host

        for host in ("ctf.example.com.evil.com", "evilsub.example.com"):
            # A refused host is raised by the test client or answered with 400
            try:
                r = client.get("/login", headers={"Host": host})
            except SecurityError:
                continue
            assert r.status_code == 400, host


def test_trusted_hosts_behind_a_reverse_proxy_under_a_subdirectory():
    class ProxiedHostsConfig(TestingConfig):
        SERVER_NAME = None
        APPLICATION_ROOT = "/ctf"
        REVERSE_PROXY = True
        # localhost is what the setup helper sends
        TRUSTED_HOSTS = ["localhost", "ctf.example.com"]

    with ctfd_app(config=ProxiedHostsConfig, application_root="/ctf") as app:
        # The raw Werkzeug client sends paths as written, without adding /ctf
        client = Client(app, use_cookies=False)

        def login_page(headers):
            environ = {"REMOTE_ADDR": "127.0.0.1"}
            return client.get("/ctf/login", headers=headers, environ_base=environ)

        assert login_page({"Host": "ctf.example.com"}).status_code == 200
        forwarded = {"Host": "localhost", "X-Forwarded-Host": "ctf.example.com"}
        assert login_page(forwarded).status_code == 200

        # A refused host is raised by the test client or answered with 400
        forwarded = {"Host": "ctf.example.com", "X-Forwarded-Host": "evil.com"}
        try:
            r = login_page(forwarded)
        except SecurityError:
            pass
        else:
            assert r.status_code == 400


def test_theme_files_are_cached():
    # Theme files are served before setup, so no setup is needed
    with ctfd_app(setup=False) as app:
        client = app.test_client()
        url = "/themes/core/static/manifest.json"
        with client.get(url) as r:
            assert r.status_code == 200
            assert r.cache_control.public
            assert r.cache_control.max_age == 3600
            etag = r.headers["ETag"]
            modified = r.headers["Last-Modified"]

        for headers in ({"If-None-Match": etag}, {"If-Modified-Since": modified}):
            with client.get(url, headers=headers) as r:
                assert r.status_code == 304
                assert r.data == b""
