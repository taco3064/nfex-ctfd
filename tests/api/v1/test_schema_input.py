#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
How the API treats input and output that depends on the model schemas
"""

from sqlalchemy import select

from CTFd.models import Awards, Challenges, Teams, Users
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_bracket,
    gen_challenge,
    gen_field,
    gen_hint,
    gen_team,
    gen_user,
    login_as_user,
    register_user,
)


def assert_error_on(response, field):
    assert response.status_code == 400
    errors = response.get_json()["errors"]
    assert list(errors) == [field]


def test_schema_hook_errors_name_their_field():
    """Errors found while preparing a player's input are answered under the field"""
    app = create_ctfd()
    with app.app_context():
        register_user(app)
        gen_user(app.db, name="other", email="other@examplectf.com")
        gen_field(app.db, name="Required", required=True)
        gen_bracket(app.db, type="teams")

        with login_as_user(app) as client:
            r = client.patch("/api/v1/users/me", json={"name": "other"})
            assert_error_on(r, "name")

            r = client.patch(
                "/api/v1/users/me",
                json={"email": "other@examplectf.com", "confirm": "password"},
            )
            assert_error_on(r, "email")

            r = client.patch("/api/v1/users/me", json={"password": "new_password"})
            assert_error_on(r, "confirm")

            # The bracket exists, but it is not a bracket for users
            r = client.patch("/api/v1/users/me", json={"bracket_id": 1})
            assert_error_on(r, "bracket_id")

            r = client.patch(
                "/api/v1/users/me", json={"fields": [{"field_id": 1, "value": " "}]}
            )
            assert_error_on(r, "fields")
    destroy_ctfd(app)


def test_schema_ignores_unknown_keys_in_custom_field_entries():
    app = create_ctfd()
    with app.app_context():
        register_user(app)
        gen_field(app.db)

        with login_as_user(app) as client:
            r = client.patch(
                "/api/v1/users/me",
                json={"fields": [{"field_id": 1, "value": "answer", "unknown": "x"}]},
            )
            assert r.status_code == 200
            assert r.get_json()["data"]["fields"][0]["value"] == "answer"
    destroy_ctfd(app)


def test_schema_accepts_true_as_an_integer():
    app = create_ctfd()
    with app.app_context():
        register_user(app)
        user_id = (
            app.db.session.scalars(select(Users).filter_by(name="user").limit(1))
            .first()
            .id
        )

        with login_as_user(app, name="admin") as client:
            r = client.post(
                "/api/v1/awards",
                json={"name": "award", "user_id": user_id, "value": True},
            )
            assert r.status_code == 200
            assert r.get_json()["data"]["value"] == 1
            assert app.db.session.scalars(select(Awards).limit(1)).first().value == 1
    destroy_ctfd(app)


def test_schema_team_website_can_be_cleared_but_must_be_http():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        gen_team(app.db)
        team = app.db.session.scalars(select(Teams).limit(1)).first()
        team_id = team.id
        team.website = "https://examplectf.com"
        app.db.session.commit()

        with login_as_user(app, name="admin") as client:
            url = "/api/v1/teams/{}".format(team_id)
            r = client.patch(url, json={"website": "ftp://examplectf.com"})
            assert_error_on(r, "website")

            r = client.patch(url, json={"website": ""})
            assert r.status_code == 200
            assert r.get_json()["data"]["website"] == ""
    destroy_ctfd(app)


def test_schema_accepts_true_as_max_attempts():
    app = create_ctfd()
    with app.app_context():
        gen_challenge(app.db)

        with login_as_user(app, name="admin") as client:
            r = client.patch("/api/v1/challenges/1", json={"max_attempts": True})
            assert r.status_code == 200
            assert (
                app.db.session.scalars(select(Challenges).limit(1)).first().max_attempts
                == 1
            )
    destroy_ctfd(app)


def test_schema_refuses_date_of_a_new_submission():
    app = create_ctfd()
    with app.app_context():
        register_user(app)
        gen_challenge(app.db)
        user_id = (
            app.db.session.scalars(select(Users).filter_by(name="user").limit(1))
            .first()
            .id
        )

        with login_as_user(app, name="admin") as client:
            r = client.post(
                "/api/v1/submissions",
                json={
                    "provided": "flag",
                    "user_id": user_id,
                    "challenge_id": 1,
                    "type": "incorrect",
                    "date": "2020-01-01T00:00:00",
                },
            )
            assert_error_on(r, "date")
    destroy_ctfd(app)


def test_schema_hint_html_only_in_a_single_hint():
    app = create_ctfd()
    with app.app_context():
        gen_challenge(app.db)
        gen_hint(app.db, challenge_id=1)

        with login_as_user(app, name="admin") as client:
            r = client.get("/api/v1/challenges/1/hints", json="")
            assert r.status_code == 200
            assert "html" not in r.get_json()["data"][0]

            r = client.get("/api/v1/hints/1?preview=true", json="")
            assert r.status_code == 200
            assert "html" in r.get_json()["data"]
    destroy_ctfd(app)
