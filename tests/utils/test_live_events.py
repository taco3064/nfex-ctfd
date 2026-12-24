"""
The live event stream with real waiting. Each scenario is in tests/live_events.py
and runs in a process that gevent patches before anything else is imported.
"""

import subprocess
import sys
from pathlib import Path

import pytest
import redis
from redis.exceptions import ConnectionError

ROOT = Path(__file__).resolve().parents[2]


def run_scenario(name):
    result = subprocess.run(
        [sys.executable, "-m", "tests.live_events", name],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("scenario", ["rhythm", "delivery", "endpoint"])
def test_live_events(scenario):
    """Pings, delivery and reconnection with the in-memory event manager"""
    run_scenario(scenario)


def test_redis_listener_recovers():
    """The Redis listener subscribes again and delivers once after losing Redis"""
    try:
        redis.Redis.from_url("redis://localhost:6379/1").ping()
    except ConnectionError:
        pytest.skip("Redis is not reachable")
    run_scenario("redis")
