"""`type` of flags, tracking rows, submissions and users changes without warnings.

SQLAlchemy warns when it saves an object whose `type` its class does not
describe. Every warning of this kind is an error here.
"""

import warnings

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SAWarning

from CTFd.models import (
    Admins,
    Discards,
    Fails,
    Flags,
    Solves,
    Submissions,
    Tracking,
    Users,
)
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_challenge,
    gen_fail,
    gen_user,
    login_as_user,
    register_user,
)


@pytest.fixture(autouse=True)
def sqlalchemy_warnings_are_errors():
    with warnings.catch_warnings():
        warnings.simplefilter("error", SAWarning)
        yield


@pytest.mark.parametrize("flag_type", ["static", "regex", "invented"])
def test_flags_of_any_type_are_managed_through_the_api(flag_type):
    app = create_ctfd()
    with app.app_context():
        challenge_id = gen_challenge(app.db).id
        with login_as_user(app, "admin") as client:
            r = client.post(
                "/api/v1/flags",
                json={
                    "challenge_id": challenge_id,
                    "content": "flag",
                    "type": flag_type,
                },
            )
            assert r.status_code == 200
            flag_id = r.get_json()["data"]["id"]

            r = client.patch(f"/api/v1/flags/{flag_id}", json={"content": "new"})
            assert r.status_code == 200
            assert r.get_json()["data"]["type"] == flag_type

            r = client.get("/api/v1/flags")
            assert [(f["type"], f["content"]) for f in r.get_json()["data"]] == [
                (flag_type, "new")
            ]

            r = client.delete(f"/api/v1/flags/{flag_id}", json="")
            assert r.status_code == 200
            assert app.db.session.scalars(select(Flags)).all() == []
    destroy_ctfd(app)


def test_opening_a_challenge_is_tracked_once():
    app = create_ctfd()
    with app.app_context():
        challenge_id = gen_challenge(app.db).id
        register_user(app)
        with login_as_user(app) as client:
            for _ in range(2):
                r = client.get(f"/api/v1/challenges/{challenge_id}")
                assert r.status_code == 200

        opened = app.db.session.scalars(
            select(Tracking).filter_by(type="challenges.open")
        ).all()
        assert [t.target for t in opened] == [challenge_id]
    destroy_ctfd(app)


def test_marking_submissions():
    app = create_ctfd()
    with app.app_context():
        challenge_id = gen_challenge(app.db).id
        user_id = gen_user(app.db).id
        fail_id = gen_fail(app.db, user_id=user_id, challenge_id=challenge_id).id
        # Saved as its own class, which describes the type
        partial = Submissions.get_child("partial")(
            user_id=user_id,
            challenge_id=challenge_id,
            ip="127.0.0.1",
            provided="part",
        )
        app.db.session.add(partial)
        app.db.session.commit()
        partial_id = partial.id

        with login_as_user(app, "admin") as client:
            r = client.patch(f"/api/v1/submissions/{fail_id}", json={"type": "correct"})
            assert r.status_code == 200
            assert r.get_json()["data"]["type"] == "correct"

            r = client.patch(
                f"/api/v1/submissions/{partial_id}", json={"type": "incorrect"}
            )
            assert r.status_code == 200
            assert r.get_json()["data"]["type"] == "incorrect"

        app.db.session.remove()
        solves = app.db.session.scalars(select(Solves)).all()
        assert [s.provided for s in solves] == ["wrongkey"]
        discards = app.db.session.scalars(select(Discards)).all()
        assert [d.id for d in discards] == [fail_id]
        fails = app.db.session.scalars(select(Fails)).all()
        assert [f.id for f in fails] == [partial_id]
    destroy_ctfd(app)


def test_user_is_made_admin_and_user_again():
    app = create_ctfd()
    with app.app_context():
        user_id = gen_user(app.db).id
        with login_as_user(app, "admin") as client:
            for new_type, model, affiliation in [
                ("admin", Admins, "first"),
                ("user", Users, "second"),
            ]:
                r = client.patch(
                    f"/api/v1/users/{user_id}",
                    json={"type": new_type, "affiliation": affiliation},
                )
                assert r.status_code == 200
                data = r.get_json()["data"]
                assert (data["type"], data["affiliation"]) == (new_type, affiliation)

                app.db.session.remove()
                user = app.db.session.get(Users, user_id)
                assert type(user) is model
                assert user.affiliation == affiliation
    destroy_ctfd(app)


def test_refused_request_keeps_the_type():
    app = create_ctfd()
    with app.app_context():
        user_id = gen_user(app.db).id
        with login_as_user(app, "admin") as client:
            r = client.patch(
                f"/api/v1/users/{user_id}",
                json={"type": "admin", "email": "not-an-email"},
            )
            assert r.status_code == 400

        app.db.session.remove()
        assert app.db.session.get(Users, user_id).type == "user"
    destroy_ctfd(app)
