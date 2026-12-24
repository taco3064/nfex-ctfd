"""Live events. The platform sends a ping when a stream opens, after 5 seconds
without a message, and right after each message.
"""

import json
import time
import uuid

# Seconds the first ping of a new stream may take
FIRST_PING_LIMIT = 2
OPEN_STREAMS = 50


def count_pings(events):
    return sum(event.type == "ping" for event in events)


def wait_for_start(stream):
    """The first event of a stream is a ping and comes at once"""
    first = stream.wait_for(lambda events: True, "the first ping")[0]
    assert first.type == "ping"
    assert first.arrived - stream.started <= FIRST_PING_LIMIT
    return first


def is_notification(event, notification_id):
    return (
        event.type == "notification"
        and json.loads(event.data).get("id") == notification_id
    )


def check_delivery_once(stream, admin):
    """A new notification arrives on the open stream exactly one time"""
    sent = time.monotonic()
    notification = admin.api(
        "POST",
        "/api/v1/notifications",
        {"title": f"notice-{uuid.uuid4().hex[:12]}", "content": "end-to-end"},
    )

    def arrived(events):
        return is_notification(events[-1], notification["id"])

    before = stream.wait_for(arrived, "the notification", since=sent)
    # One ping follows the message at once and one after the interval, so a
    # second copy would have shown up by then
    after = stream.wait_for(
        lambda events: count_pings(events) >= 2, "two pings after the notification"
    )
    copies = [e for e in before + after if is_notification(e, notification["id"])]
    assert len(copies) == 1


def test_stream_starts_at_once_and_pings_in_rhythm(player):
    client, _ = player
    with client.events() as stream:
        first = wait_for_start(stream)
        later = stream.wait_for(
            lambda events: len(events) >= 3, "three more pings", limit=30
        )

    events = [first, *later]
    assert [event.type for event in events] == ["ping"] * 4
    gaps = [b.arrived - a.arrived for a, b in zip(events, events[1:])]
    assert all(3 <= gap <= 8 for gap in gaps), f"gaps between pings: {gaps}"


def test_notification_arrives_once_also_after_reconnecting(admin, player):
    client, _ = player
    for _connection in range(2):
        with client.events() as stream:
            wait_for_start(stream)
            check_delivery_once(stream, admin)


def test_pages_answer_while_many_streams_are_open(player):
    client, _ = player
    streams = []
    try:
        for _ in range(OPEN_STREAMS):
            # A call returns once the first ping of its stream has been sent
            streams.append(client.open_events())
            wait_for_start(streams[-1])

        for page in ("/", "/challenges", "/scoreboard", "/api/v1/challenges"):
            started = time.monotonic()
            response = client.get(page, timeout=10)
            assert response.status_code == 200, page
            assert time.monotonic() - started <= 10, page

        # All streams share one limit for their next ping
        since = time.monotonic()
        for stream in streams:
            stream.wait_for(
                lambda events: count_pings(events) >= 1,
                "a further ping on every stream",
                limit=30,
                since=since,
            )
    finally:
        for stream in streams:
            stream.close()
