"""
Scenarios for the live event stream, run as `python -m tests.live_events <name>`.

They need a process of their own: the stream's 5 second wait only ends when gevent
has patched the standard library. Keep this file directly in tests/. The packages
below it import CTFd before the first line here, so patching would come too late
and the program would not start the way the product does.
"""

if __name__ == "__main__":
    from gevent import monkey

    monkey.patch_all()

import json
import sys
import time
import uuid

import gevent
import redis
from flask import Flask

from CTFd.cache import cache
from CTFd.utils.events import EventManager, RedisEventManager
from tests.helpers import create_ctfd, destroy_ctfd, login_as_user, register_user

PING = ("ping", "ping")
# The stream pings every 5 seconds. The margins keep a busy machine from failing.
MIN_GAP, MAX_GAP = 4.5, 7.5
AT_ONCE = 2
DEADLINE = 45


class Reader:
    """Reads one stream in a greenlet and notes when each event arrived"""

    def __init__(self, open_stream):
        # open_stream returns (iterator, close). It is called inside the greenlet
        # because a Flask request has to be read where it was started.
        self.open_stream = open_stream
        self.received = []
        self.seen = 0
        self.stop = lambda event: False
        self.started = time.monotonic()
        self.greenlet = gevent.spawn(self._read)

    def _read(self):
        stream, close = self.open_stream()
        for event in stream:
            # Note the time before asking for the next item, so that a late
            # reader can only make a gap look longer
            self.received.append((time.monotonic(), event))
            if self.stop(event):
                close()
                return

    def wait_for(self, condition):
        while not condition():
            if self.greenlet.dead:
                self.greenlet.get()
                raise AssertionError(f"Stream ended early: {self.received}")
            gevent.sleep(0.01)

    def wait_until_connected(self):
        self.wait_for(lambda: self.received)
        assert self.received[0][1] == PING, self.received

    def events_until(self, last):
        """The events other than pings since the previous call, up to `last`"""
        self.wait_for(lambda: any(e == last for _, e in self.received[self.seen :]))
        new = [event for _, event in self.received[self.seen :]]
        end = new.index(last) + 1
        self.seen += end
        return [event for event in new[:end] if event != PING]


def subscription(manager, channel="ctf"):
    def open_stream():
        stream = manager.subscribe(channel=channel)
        return ((e.type, e.data) for e in stream), stream.close

    return open_stream


def connect(manager, count, channel="ctf"):
    readers = [Reader(subscription(manager, channel)) for _ in range(count)]
    for reader in readers:
        reader.wait_until_connected()
    return readers


def assert_delivered_once(manager, readers, label, channel="ctf"):
    """Publish a few events and check that each reader gets exactly those, in order"""

    def publish(name):
        manager.publish(data=name, type="notification", channel=channel)
        return ("notification", name)

    expected = [publish(f"{label}-{n}") for n in range(5)]
    marker = publish(f"{label}-marker")
    expected.append(marker)
    received = [reader.events_until(marker) for reader in readers]

    # A copy delivered by a second route may trail the marker. It arrives before a
    # later event, so look at everything up to a second marker.
    end = publish(f"{label}-end")
    for reader, events in zip(readers, received):
        events += reader.events_until(end)
        assert events == expected + [end], events


def close_after_next_delivery(manager, readers, label, channel="ctf"):
    """Disconnect the first reader and return the others"""
    leaving = readers[0]
    leaving.stop = lambda event: event == ("notification", f"{label}-end")
    before = len(manager.clients)
    assert_delivered_once(manager, readers, label, channel)
    leaving.greenlet.get()
    assert len(manager.clients) == before - 1, manager.clients
    return readers[1:]


def assert_gaps(reader, pings):
    reader.wait_for(lambda: len(reader.received) >= pings)
    times = [when for when, _ in reader.received[:pings]]
    events = [event for _, event in reader.received[:pings]]
    assert events == [PING] * pings, events
    assert times[0] - reader.started < AT_ONCE, times[0] - reader.started
    gaps = [later - earlier for earlier, later in zip(times, times[1:])]
    assert all(MIN_GAP <= gap <= MAX_GAP for gap in gaps), gaps


def rhythm():
    manager = EventManager()
    # A first connection and a second one after it has stopped
    for pings in (3, 2):
        reader = Reader(subscription(manager))
        reader.stop = lambda _, r=reader, n=pings: len(r.received) == n
        assert_gaps(reader, pings)
        reader.greenlet.get()
        assert manager.clients == {}


def delivery():
    manager = EventManager()
    readers = connect(manager, 3)
    assert len(manager.clients) == 3
    assert_delivered_once(manager, readers, "all")

    readers = close_after_next_delivery(manager, readers, "closing")
    assert_delivered_once(manager, readers, "remaining")

    readers += connect(manager, 1)
    assert len(manager.clients) == 3
    assert_delivered_once(manager, readers, "reconnected")


def endpoint():
    app = create_ctfd()
    try:
        register_user(app)
        player = login_as_user(app)
        admin = login_as_user(app, name="admin")

        def open_stream():
            response = player.get("/events")
            assert response.status_code == 200
            assert response.mimetype == "text/event-stream"
            return (parse(chunk) for chunk in response.response), response.close

        def parse(chunk):
            fields = dict(
                line.split(":", 1) for line in chunk.decode().strip().split("\n")
            )
            if fields["event"] == "ping":
                return (fields["event"], fields["data"])
            return (fields["event"], json.loads(fields["data"])["title"])

        def notify(title):
            r = admin.post(
                "/api/v1/notifications", json={"title": title, "content": "content"}
            )
            assert r.status_code == 200, r.get_data(as_text=True)
            return ("notification", title)

        def assert_notified_once(reader, title):
            first = notify(title)
            assert reader.events_until(first) == [first]
            # Anything delivered twice would show up before the next notification
            second = notify(f"{title} again")
            assert reader.events_until(second) == [second]

        for title in ("first connection", "second connection"):
            reader = Reader(open_stream)
            reader.wait_until_connected()
            assert len(app.events_manager.clients) == 1
            reader.stop = lambda e, t=title: e == ("notification", f"{t} again")
            assert_notified_once(reader, title)
            reader.greenlet.get()
            assert app.events_manager.clients == {}
    finally:
        destroy_ctfd(app)


def redis_listener():
    name = f"live-events-{uuid.uuid4().hex}"
    channel = name
    app = Flask(__name__)
    app.config["CACHE_TYPE"] = "RedisCache"
    app.config["CACHE_REDIS_URL"] = f"redis://localhost:6379/1?client_name={name}"
    cache.init_app(app)
    with app.app_context():
        manager = RedisEventManager()
    observer = redis.Redis.from_url("redis://localhost:6379/1")

    def wait_for_listener(previous=None):
        """The id of the connection this run's listener is subscribed on"""
        while True:
            for client in observer.client_list():
                if (
                    client["name"] == name
                    and int(client["sub"]) > 0
                    and client["id"] != previous
                ):
                    return client["id"]
            gevent.sleep(0.05)

    manager.listen(channel=channel)
    connection = wait_for_listener()
    readers = connect(manager, 2, channel)
    assert_delivered_once(manager, readers, "connected", channel)

    # Only this run's own connection is closed, once, as the retry wait grows
    assert observer.client_kill_filter(_id=connection) == 1
    with gevent.Timeout(15):
        wait_for_listener(previous=connection)
    assert_delivered_once(manager, readers, "recovered", channel)

    readers = close_after_next_delivery(manager, readers, "closing", channel)
    readers += connect(manager, 1, channel)
    assert_delivered_once(manager, readers, "reconnected", channel)


SCENARIOS = {
    "rhythm": rhythm,
    "delivery": delivery,
    "endpoint": endpoint,
    "redis": redis_listener,
}


if __name__ == "__main__":
    with gevent.Timeout(DEADLINE):
        SCENARIOS[sys.argv[1]]()
