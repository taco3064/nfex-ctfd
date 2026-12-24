"""
How the Redis client of the cache is set up. Building a client opens no
connection, so these tests need no Redis server.
"""

from flask import Flask

from CTFd.cache import cache

REDIS_URL = "redis://localhost:6379/7"


def build_app(**config):
    app = Flask(__name__)
    app.config.update(config)
    cache.init_app(app)
    return app


def redis_client(url=REDIS_URL):
    app = build_app(CACHE_TYPE="RedisCache", CACHE_REDIS_URL=url)
    with app.app_context():
        return cache.cache._write_client


def test_redis_pool_is_not_limited_to_100_connections():
    pool = redis_client().connection_pool

    # Take connections without connecting them, as that many requests would
    connections = [pool.make_connection() for _ in range(101)]

    assert len(connections) == 101


def test_redis_commands_are_not_retried():
    # A repeated PUBLISH or INCR would deliver an event twice or count twice
    connection = redis_client().connection_pool.make_connection()

    assert connection.retry.get_retries() == 0


def test_redis_url_option_overrides_the_default():
    client = redis_client(f"{REDIS_URL}?max_connections=50")

    assert client.connection_pool.max_connections == 50


def test_other_cache_types_receive_no_redis_options():
    app = build_app(CACHE_TYPE="SimpleCache")

    assert "CACHE_OPTIONS" not in app.config
