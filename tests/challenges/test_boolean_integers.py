#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
`true` and `false` in the whole-number fields of a challenge are stored as 1 and 0
"""

import pytest
from sqlalchemy import select

from CTFd.models import Challenges, db
from CTFd.plugins.challenges.integers import INTEGER_FIELDS, booleans_to_integers
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_challenge,
    login_as_user,
)


@pytest.mark.parametrize("field", INTEGER_FIELDS)
@pytest.mark.parametrize("given, expected", [(True, 1), (False, 0)])
def test_booleans_to_integers_converts_whole_number_fields(field, given, expected):
    # True == 1 in Python, so the type has to be checked too
    result = booleans_to_integers({field: given})
    assert type(result[field]) is int
    assert result == {field: expected}


def test_booleans_to_integers_leaves_everything_else():
    data = {
        "max_attempts": "true",
        "value": None,
        "position": 1.5,
        "next_id": 2,
        "name": True,
        "requirements": {"prerequisites": [True], "anonymize": True},
    }
    result = booleans_to_integers(dict(data))
    assert result == data
    assert result["name"] is True
    assert result["requirements"]["prerequisites"][0] is True
    assert result["requirements"]["anonymize"] is True
    assert booleans_to_integers({}) == {}


def assert_stored(challenge_id, expected):
    challenge = db.session.scalars(
        select(Challenges).filter_by(id=challenge_id).limit(1)
    ).first()
    for field, value in expected.items():
        stored = getattr(challenge, field)
        assert type(stored) is int, field
        assert stored == value, field


def create_challenge(client, **kwargs):
    data = {
        "name": "name",
        "category": "category",
        "description": "description",
        "state": "hidden",
        **kwargs,
    }
    r = client.post("/api/v1/challenges", json=data)
    assert r.status_code == 200
    return r.get_json()["data"]


def change_challenge(client, challenge_id, **kwargs):
    r = client.patch("/api/v1/challenges/{}".format(challenge_id), json=kwargs)
    assert r.status_code == 200
    return r.get_json()["data"]


def test_api_stores_booleans_of_a_standard_challenge():
    app = create_ctfd()
    with app.app_context():
        gen_challenge(app.db)

        with login_as_user(app, name="admin") as client:
            expected = {"max_attempts": 1, "value": 1, "position": 0, "next_id": 1}
            data = create_challenge(
                client,
                type="standard",
                max_attempts=True,
                value=True,
                position=False,
                next_id=True,
            )
            assert data["value"] == 1
            assert data["next_id"] == 1
            assert_stored(data["id"], expected)

            expected = {"max_attempts": 0, "value": 0, "position": 1, "next_id": 1}
            data = change_challenge(
                client,
                data["id"],
                max_attempts=False,
                value=False,
                position=True,
                next_id=True,
            )
            assert data["value"] == 0
            assert data["position"] == 1
            assert_stored(data["id"], expected)
    destroy_ctfd(app)


def test_api_stores_booleans_of_a_standard_challenge_with_decay():
    app = create_ctfd()
    with app.app_context():
        with login_as_user(app, name="admin") as client:
            # The value is calculated from the decay settings, so the submitted
            # value is replaced by the initial value of an unsolved challenge
            data = create_challenge(
                client,
                type="standard",
                function="linear",
                value=False,
                initial=True,
                minimum=False,
                decay=True,
            )
            assert data["value"] == 1
            assert_stored(
                data["id"], {"value": 1, "initial": 1, "minimum": 0, "decay": 1}
            )

            data = change_challenge(
                client,
                data["id"],
                value=True,
                initial=False,
                minimum=False,
                decay=False,
            )
            assert data["value"] == 0
            assert_stored(
                data["id"], {"value": 0, "initial": 0, "minimum": 0, "decay": 0}
            )
    destroy_ctfd(app)


def test_api_stores_booleans_of_a_dynamic_challenge():
    app = create_ctfd(enable_plugins=True)
    with app.app_context():
        gen_challenge(app.db)

        with login_as_user(app, name="admin") as client:
            data = create_challenge(
                client,
                type="dynamic",
                function="linear",
                max_attempts=True,
                value=False,
                position=True,
                next_id=True,
                initial=True,
                minimum=False,
                decay=True,
            )
            assert data["value"] == 1
            assert_stored(
                data["id"],
                {
                    "max_attempts": 1,
                    "value": 1,
                    "position": 1,
                    "next_id": 1,
                    "initial": 1,
                    "minimum": 0,
                    "decay": 1,
                },
            )

            data = change_challenge(
                client,
                data["id"],
                max_attempts=False,
                value=True,
                position=False,
                next_id=True,
                initial=False,
                minimum=False,
                decay=False,
            )
            assert data["value"] == 0
            assert_stored(
                data["id"],
                {
                    "max_attempts": 0,
                    "value": 0,
                    "position": 0,
                    "next_id": 1,
                    "initial": 0,
                    "minimum": 0,
                    "decay": 0,
                },
            )
    destroy_ctfd(app)
