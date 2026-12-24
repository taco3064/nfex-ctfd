#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Sessions and links that already exist must keep working after an upgrade.

The values below are literals on purpose. They were written by CTFd 3.8.9 on
Python 3.11 with Flask 2.2.5, Werkzeug 2.2.3, Flask-Caching 2.4.0 and cachelib
0.9.0: the cookie and cache content by a real POST /login, the email links by
their generator functions and the file link by the challenge API. Nothing here
computes a cookie, cache file name, Redis key or token, because doing so would
follow a changed format instead of detecting it. All data is invented.
"""

import json
import os
import shutil
import struct
import uuid
from contextlib import contextmanager
from unittest.mock import patch

import pytest
import redis
from freezegun import freeze_time
from sqlalchemy import select, update

from CTFd.config import TestingConfig
from CTFd.models import Users
from CTFd.utils import set_config
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_challenge,
    gen_file,
    login_as_user,
    register_user,
)

RECORDED_SECRET_KEY = "nfex-test-only-secret-key-not-for-production"
NAME = "veteran"
EMAIL = "veteran@examplectf.com"
PASSWORD_HASH = "$bcrypt-sha256$v=2,t=2b,r=12$KrqCJwQN2QN94X4hBMTgZO$rI1VWrk0HhlpxLv/CgeAU4pHEiDzCW6"

SESSION_ID = "3c496b24-b7d5-4788-ae6e-298b3b308147"
COOKIE = SESSION_ID + ".ZbF58PIv8yYuwKycKF_bbInO4hk"
NONCE = "b5d65ebf3788aeb7dfb9a31b48d51eff767f1373b24d4a28a464f6b8556a85e9"
CONFIRM_LINK = (
    "/confirm/76b6a3f51e922dfb0d68a3cf8e112ec57df3cb6acf75f0733edaf80f0f49d3c4"
)
RESET_LINK = (
    "/reset_password/e5500359627a8261403db441964b4c2852ed8c4fab88f6a79ec9cc838a5a3e16"
)
# The token signs user 2, no team and file 1 at 2026-01-15 12:00:00 UTC
FILE_DIR = "9d41c7a06b2e4f5380d1a7e65c3b20f4"
FILE_TOKEN = "eyJ1c2VyX2lkIjoyLCJ0ZWFtX2lkIjpudWxsLCJmaWxlX2lkIjoxfQ.aWjWwA.ULVD8cb0oxEEEcBIAvh9zBHK_s4"

# Each entry: cache file name, Redis key, stored pickled string
SESSION_ENTRY = (
    "371c0e5d2c000efce5119c1c3c9d4555",
    "flask_cache_session3c496b24-b7d5-4788-ae6e-298b3b308147",
    b'\x80\x05\x95\x9b\x00\x00\x00\x00\x00\x00\x00\x8c\x97{"_permanent":true,"hash":"b9923fc728d31fde55280628c68ec2cc4a0417e4","id":2,"nonce":"b5d65ebf3788aeb7dfb9a31b48d51eff767f1373b24d4a28a464f6b8556a85e9"}\x94.',
)
CONFIRM_ENTRY = (
    "a42bbefa6548f43c9996c64ff6095a7c",
    "flask_cache_confirm_email_76b6a3f51e922dfb0d68a3cf8e112ec57df3cb6acf75f0733edaf80f0f49d3c4",
    b"\x80\x05\x95\x1a\x00\x00\x00\x00\x00\x00\x00\x8c\x16veteran@examplectf.com\x94.",
)
RESET_ENTRY = (
    "bdfadce6ff8699f23213e53cd90b91d4",
    "flask_cache_reset_password_e5500359627a8261403db441964b4c2852ed8c4fab88f6a79ec9cc838a5a3e16",
    b"\x80\x05\x95\x1a\x00\x00\x00\x00\x00\x00\x00\x8c\x16veteran@examplectf.com\x94.",
)

# 2100-01-01, so a stored file does not expire while the recording ages
FAR_FUTURE = 4102444800

# Redis databases 1 to 6 are used by other tests, and tests run in parallel
BACKENDS = ["filesystem", "redis"]
CACHE_TYPES = {"filesystem": "FileSystemCache", "redis": "RedisCache"}


@contextmanager
def stored_app(backend, redis_db):
    """
    Yield an app holding the recorded account, and a function that stores a
    recorded cache entry the way the given backend lays it out
    """

    class StoredConfig(TestingConfig):
        SECRET_KEY = RECORDED_SECRET_KEY
        CACHE_TYPE = CACHE_TYPES[backend]
        CACHE_THRESHOLD = 0

    cache_dir = None
    if backend == "redis":
        client = redis.Redis(host="localhost", port=6379, db=redis_db)
        try:
            client.ping()
        except redis.exceptions.ConnectionError:
            pytest.skip("No Redis server on localhost:6379")
        url = f"redis://localhost:6379/{redis_db}"
        StoredConfig.REDIS_URL = StoredConfig.CACHE_REDIS_URL = url

        def store(entry):
            client.set(entry[1], b"!" + entry[2], ex=1800)

    else:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cache_dir = os.path.join(root, ".data", str(uuid.uuid4()))
        StoredConfig.CACHE_DIR = cache_dir

        def store(entry):
            with open(os.path.join(cache_dir, entry[0]), "wb") as f:
                f.write(struct.pack("I", FAR_FUTURE) + entry[2])

    try:
        app = create_ctfd(config=StoredConfig)
        try:
            with app.app_context():
                add_account(app)
                yield app, store
        finally:
            destroy_ctfd(app)
    finally:
        if cache_dir:
            shutil.rmtree(cache_dir, ignore_errors=True)


def add_account(app):
    register_user(app, name=NAME, email=EMAIL)
    # A bulk update keeps the hash as is; assigning the attribute hashes again
    app.db.session.execute(
        update(Users).filter_by(id=2).values({"password": PASSWORD_HASH})
    )
    app.db.session.commit()


def use_mail():
    set_config("mail_server", "localhost")
    set_config("mail_port", 25)


@pytest.mark.parametrize("backend", BACKENDS)
def test_stored_session_stays_signed_in(backend):
    with stored_app(backend, redis_db=7) as (app, store):
        store(SESSION_ENTRY)
        client = app.test_client(use_cookies=False)
        headers = {"Cookie": f"session={COOKIE}"}

        r = client.get("/settings", headers=headers)
        assert r.status_code == 200
        assert EMAIL in r.get_data(as_text=True)
        r = client.get(
            "/api/v1/users/me", headers=headers, content_type="application/json"
        )
        assert r.status_code == 200
        assert r.get_json()["data"]["id"] == 2
        assert r.get_json()["data"]["name"] == NAME

        r = client.patch(
            "/api/v1/users/me",
            headers={**headers, "CSRF-Token": NONCE},
            data=json.dumps({"website": "https://veteran.example.com"}),
            content_type="application/json",
        )
        assert r.status_code == 200
        user = app.db.session.scalars(select(Users).filter_by(id=2).limit(1)).first()
        assert user.website == "https://veteran.example.com"

        # Control: a session id that was not signed does not sign anyone in
        first = "4" if COOKIE[0] != "4" else "5"
        altered = {"Cookie": f"session={first}{COOKIE[1:]}"}
        r = client.get("/settings", headers=altered)
        assert r.status_code == 302
        assert r.location.startswith("/login")
        r = client.get(
            "/api/v1/users/me", headers=altered, content_type="application/json"
        )
        assert r.status_code == 403


@patch("smtplib.SMTP")
@pytest.mark.parametrize("backend", BACKENDS)
def test_stored_confirmation_link_is_accepted(mock_smtp, backend):
    with stored_app(backend, redis_db=8) as (app, store):
        use_mail()
        set_config("verify_emails", True)
        assert (
            app.db.session.scalars(select(Users).filter_by(id=2).limit(1))
            .first()
            .verified
            is False
        )

        store(CONFIRM_ENTRY)
        with app.test_client() as client:
            r = client.get(CONFIRM_LINK)
        assert r.status_code == 302
        assert (
            app.db.session.scalars(select(Users).filter_by(id=2).limit(1))
            .first()
            .verified
            is True
        )


@patch("smtplib.SMTP")
@pytest.mark.parametrize("backend", BACKENDS)
def test_stored_password_reset_link_is_accepted(mock_smtp, backend):
    with stored_app(backend, redis_db=9) as (app, store):
        use_mail()

        store(RESET_ENTRY)
        with app.test_client() as client:
            r = client.get(RESET_LINK)
            assert r.status_code == 200
            assert 'name="password"' in r.get_data(as_text=True)
            with client.session_transaction() as sess:
                data = {"nonce": sess.get("nonce"), "password": "a-new-password"}
            r = client.post(RESET_LINK, data=data)
            assert r.status_code == 302

        login_as_user(app, name=NAME, password="a-new-password")


def test_sent_file_link_is_accepted():
    class SignedLinkConfig(TestingConfig):
        SECRET_KEY = RECORDED_SECRET_KEY

    app = create_ctfd(config=SignedLinkConfig)
    directory = os.path.join(app.config["UPLOAD_FOLDER"], FILE_DIR)
    try:
        with app.app_context():
            add_account(app)
            challenge = gen_challenge(app.db)
            os.makedirs(directory, exist_ok=True)
            with open(os.path.join(directory, "recorded.txt"), "w") as f:
                f.write("recorded file")
            gen_file(app.db, f"{FILE_DIR}/recorded.txt", challenge_id=challenge.id)
            set_config("challenge_visibility", "private")

            path = f"/files/{FILE_DIR}/recorded.txt?token="
            middle = len(FILE_TOKEN) - 10
            other = "A" if FILE_TOKEN[middle] != "A" else "B"
            altered = FILE_TOKEN[:middle] + other + FILE_TOKEN[middle + 1 :]

            with app.test_client() as client:
                with freeze_time("2026-01-15 12:30:00"):
                    r = client.get(path + FILE_TOKEN)
                    assert r.status_code == 200
                    assert r.get_data(as_text=True) == "recorded file"
                    r.close()
                    assert client.get(path + altered).status_code == 403
                with freeze_time("2026-01-15 13:00:01"):
                    assert client.get(path + FILE_TOKEN).status_code == 403
    finally:
        shutil.rmtree(directory, ignore_errors=True)
        destroy_ctfd(app)
