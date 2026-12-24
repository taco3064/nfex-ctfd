"""HTTP helpers for the end-to-end tests.

Nothing here imports CTFd or the in-process test helpers: the tests talk to a
running platform and must not depend on the server's packages.
"""

import re
import time
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit

import requests

# Seconds to wait for a connection, or between two parts of an answer
TIMEOUT = 30
# Longer than the 5 seconds between two pings, so only a silent stream hits it
STREAM_READ_TIMEOUT = 15
# Total seconds a wait for events may take, long enough for any normal wait
EVENT_WAIT_LIMIT = 20


def path_of(response):
    """The path a request ended at, after redirects"""
    return urlsplit(response.url).path


class Account:
    """An invented account for the throwaway platform"""

    def __init__(self, prefix):
        unique = uuid.uuid4().hex[:12]
        self.name = f"{prefix}-{unique}"
        self.email = f"{prefix}-{unique}@example.com"
        self.password = uuid.uuid4().hex


class Client:
    """One browser-like session against the platform"""

    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def request(self, method, path, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        return self.session.request(method, self.base_url + path, **kwargs)

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def nonce(self, page="/"):
        """Read the CSRF nonce from a page. It changes at every sign-in."""
        match = re.search(r"'csrfNonce':\s*\"(\w+)\"", self.get(page).text)
        assert match, f"no CSRF nonce in the page {page}"
        return match.group(1)

    def submit(self, path, data, **kwargs):
        """Send a form or an upload with the CSRF nonce"""
        data = dict(data, nonce=self.nonce())
        return self.request("POST", path, data=data, **kwargs)

    def api(self, method, path, json=None):
        """Call the API as this session and return the data of a success"""
        headers = {"Content-Type": "application/json"}
        if method != "GET":
            headers["CSRF-Token"] = self.nonce()
        response = self.request(method, path, json=json, headers=headers)
        assert response.status_code == 200, (
            f"{method} {path} answered {response.status_code}"
        )
        body = response.json()
        assert body["success"] is True, f"{method} {path} did not succeed"
        return body.get("data")

    def register(self, account):
        return self.submit(
            "/register",
            {
                "name": account.name,
                "email": account.email,
                "password": account.password,
            },
        )

    def login(self, name, password):
        return self.submit("/login", {"name": name, "password": password})

    def logout(self):
        return self.get("/logout")

    @contextmanager
    def events(self):
        """Open the live event stream and close it again in any case"""
        stream = self.open_events()
        try:
            yield stream
        finally:
            stream.close()

    def open_events(self):
        started = time.monotonic()
        response = self.get(
            "/events",
            headers={"Accept": "text/event-stream"},
            stream=True,
            timeout=STREAM_READ_TIMEOUT,
        )
        stream = EventStream(response, started)
        content_type = response.headers.get("Content-Type", "")
        if response.status_code != 200 or "text/event-stream" not in content_type:
            stream.close()
            raise AssertionError(
                f"/events answered {response.status_code} with {content_type!r}"
            )
        return stream


class Event:
    def __init__(self, fields):
        self.type = fields.get("event", "message")
        self.data = fields.get("data", "")
        self.arrived = time.monotonic()


class EventStream:
    """Server-sent events of one open request"""

    def __init__(self, response, started):
        self.response = response
        # When the request for the stream was started
        self.started = started
        # One iterator for the whole stream: a second one would lose data
        self._lines = response.iter_lines(chunk_size=1, decode_unicode=True)
        self._fields = {}

    def close(self):
        self.response.close()

    def wait_for(self, done, what, limit=EVENT_WAIT_LIMIT, since=None):
        """Read events until done(events) is true and return them.

        Every wait has a total limit of `limit` seconds, counted from `since`
        or from now. Pings do not extend it. It is checked at each received
        line, and a silent stream is ended by the read timeout instead.
        """
        deadline = (time.monotonic() if since is None else since) + limit
        events = []
        for line in self._lines:
            if time.monotonic() > deadline:
                self._fail(f"{what} did not arrive within {limit} seconds", events)
            if line:
                field, _, value = line.partition(":")
                self._fields[field] = value.removeprefix(" ")
                continue
            if not self._fields:
                continue
            events.append(Event(self._fields))
            self._fields = {}
            if done(events):
                return events
        self._fail(f"the stream ended before {what} arrived", events)

    def _fail(self, message, events):
        pings = sum(event.type == "ping" for event in events)
        raise AssertionError(
            f"{message}; received {pings} pings and {len(events) - pings} other events"
        )
