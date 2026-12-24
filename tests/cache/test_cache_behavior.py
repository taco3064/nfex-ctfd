"""
What the in-memory and Redis caches give back: counters, the rate limits built on
them, renewal after clearing, expiry and value types.

The in-memory tests move the clock. A Redis server keeps its own time, so the
Redis tests use short real expiries and generous limits.
"""

import time
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
import redis
from freezegun import freeze_time
from redis.exceptions import ConnectionError
from sqlalchemy import select

from CTFd.cache import cache, timed_lru_cache
from CTFd.config import TestingConfig
from CTFd.models import Users
from CTFd.utils import set_config
from tests.helpers import create_ctfd, destroy_ctfd, register_user

REDIS_URL = "redis://localhost:6379/7"
NOW = "2026-01-01 00:00:00"


@pytest.fixture(params=["simple", "redis"])
def backend(request):
    if request.param == "redis":
        try:
            redis.Redis.from_url(REDIS_URL).ping()
        except ConnectionError:
            pytest.skip("Redis is not reachable")
    return request.param


@contextmanager
def ctfd_app(backend, **settings):
    # A new class each time, because create_ctfd changes the one it is given
    class Config(TestingConfig):
        pass

    if backend == "redis":
        Config.REDIS_URL = REDIS_URL
        Config.CACHE_REDIS_URL = REDIS_URL
        Config.CACHE_TYPE = "RedisCache"
        # Keeps parallel workers from reading or clearing each other's keys
        Config.CACHE_KEY_PREFIX = f"test-{uuid.uuid4().hex}:"
    for key, value in settings.items():
        setattr(Config, key, value)

    app = create_ctfd(config=Config)
    try:
        yield app
    finally:
        destroy_ctfd(app)


@contextmanager
def clock(backend):
    """A frozen clock for the in-memory cache, or None where time is real"""
    if backend == "redis":
        yield None
    else:
        with freeze_time(NOW) as frozen:
            yield frozen


def wait_until(condition, timeout=10):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "Timed out waiting for expiry"
        time.sleep(0.1)


def form_client(app, path):
    client = app.test_client()
    client.get(path)
    with client.session_transaction() as sess:
        nonce = sess["nonce"]

    def post(**data):
        return client.post(path, data={"nonce": nonce, **data})

    return post


def test_counter_increases_expires_and_restarts(backend):
    with ctfd_app(backend) as app, app.app_context(), clock(backend) as frozen:
        assert [cache.inc("counter") for _ in range(3)] == [1, 2, 3]
        assert cache.expire("counter", 2)
        assert cache.get("counter") == 3

        if frozen:
            frozen.tick(timedelta(seconds=1))
            assert cache.get("counter") == 3
            frozen.tick(timedelta(seconds=1))
            assert cache.get("counter") is None
        else:
            wait_until(lambda: cache.get("counter") is None)

        assert cache.inc("counter") == 1
        assert cache.inc("counter") == 2


def test_login_rate_limit_blocks_and_lifts(backend):
    # In memory the default of 10 requests in 5 seconds costs no real time
    settings = {"RATELIMIT_LOGIN": (3, 3)} if backend == "redis" else {}
    limit = 3 if backend == "redis" else 10

    with ctfd_app(backend, **settings) as app, clock(backend) as frozen:
        post = form_client(app, "/login")

        def attempt():
            return post(name="nobody", password="wrong").status_code

        assert [attempt() for _ in range(limit)] == [200] * limit
        assert attempt() == 429

        if frozen:
            frozen.tick(timedelta(seconds=4))
            assert attempt() == 429
            frozen.tick(timedelta(seconds=1))
            assert attempt() == 200
        else:
            wait_until(lambda: attempt() == 200)

        # Counting starts again, the request above being the first
        assert [attempt() for _ in range(limit - 1)] == [200] * (limit - 1)
        assert attempt() == 429


def test_password_reset_limit_blocks_and_lifts(backend):
    refusal = "Too many password reset attempts"

    with ctfd_app(backend) as app, clock(backend) as frozen:
        register_user(app)
        with app.app_context():
            set_config("mail_server", "localhost")
            set_config("mail_port", 25)
            user_id = (
                app.db.session.scalars(select(Users).filter_by(name="user"))
                .unique()
                .one()
                .id
            )

        with patch("CTFd.utils.email.sendmail") as sendmail:
            post = form_client(app, "/reset_password")

            def attempt():
                response = post(email="user@examplectf.com")
                assert response.status_code == 200
                return response.get_data(as_text=True)

            for _ in range(5):
                assert refusal not in attempt()
            assert sendmail.call_count == 5

            assert refusal in attempt()
            assert sendmail.call_count == 5

            if frozen:
                frozen.tick(timedelta(seconds=180))
            else:
                # Shorten the 180 seconds instead of waiting for them
                key = f"reset_password_attempt_user_{user_id}"
                with app.app_context():
                    assert cache.expire(key, 1)
                    wait_until(lambda: cache.get(key) is None)

            assert refusal not in attempt()
            assert sendmail.call_count == 6


def test_memoized_results_are_renewed_after_clearing(backend):
    with ctfd_app(backend) as app, app.app_context():
        calls = Counter()

        @cache.memoize()
        def lookup(name):
            calls[name] += 1
            return calls[name]

        assert [lookup("a"), lookup("a"), lookup("b"), lookup("b")] == [1, 1, 1, 1]

        cache.delete_memoized(lookup, "a")
        assert [lookup("a"), lookup("b")] == [2, 1]

        cache.delete_memoized(lookup)
        assert [lookup("a"), lookup("b")] == [3, 2]

        cache.clear()
        assert [lookup("a"), lookup("b")] == [4, 3]


def assert_same(actual, expected):
    """Equal and of the same type, at every level"""
    assert type(actual) is type(expected), (actual, expected)
    assert actual == expected
    if isinstance(expected, dict):
        for key in expected:
            assert_same(actual[key], expected[key])
    elif isinstance(expected, (list, tuple)):
        for a, e in zip(actual, expected):
            assert_same(a, e)


def test_values_keep_their_type(backend):
    values = [
        0,
        42,
        -7,
        1.5,
        "",
        "123",
        "héllo 世界",
        True,
        False,
        b"bytes",
        datetime(2026, 1, 2, 3, 4, 5),
        [1, "2", True, [3.0]],
        {"a": {"b": [1, None, "x"], "t": (1, "2")}, "n": None},
    ]
    with ctfd_app(backend) as app, app.app_context():
        for number, value in enumerate(values):
            cache.set(f"value-{number}", value)
            assert_same(cache.get(f"value-{number}"), value)


def test_timed_lru_cache_expires_on_time():
    with freeze_time(NOW) as frozen:
        calls = Counter()

        # Decorated here, so that the first expiry is counted on the frozen clock
        @timed_lru_cache(timeout=10)
        def value():
            calls["value"] += 1
            return calls["value"]

        assert value() == 1
        for renewed in (2, 3):
            frozen.tick(timedelta(seconds=9.999))
            assert value() == renewed - 1
            frozen.tick(timedelta(seconds=0.001))
            assert value() == renewed
