"""
How request values are converted and refused, where the contract tests in
contract/ do not look
"""

from pydantic import BaseModel, model_validator
from sqlalchemy import select

from CTFd.models import Pages, Submissions
from tests.helpers import create_ctfd, destroy_ctfd, gen_challenge, login_as_user


def test_boolean_for_a_text_field_is_stored_as_text():
    app = create_ctfd()
    with app.app_context():
        with login_as_user(app, name="admin") as client:
            r = client.post(
                "/api/v1/pages",
                json={"title": True, "route": "page", "content": "content"},
            )
            assert r.status_code == 200
        assert (
            app.db.session.scalars(select(Pages).filter_by(route="page")).one().title
            == "True"
        )
    destroy_ctfd(app)


def test_fraction_for_an_integer_field_is_cut_to_the_whole_number():
    app = create_ctfd()
    with app.app_context():
        challenge_id = gen_challenge(app.db).id
        with login_as_user(app, name="admin") as client:
            r = client.post(
                "/api/v1/submissions",
                json={
                    "challenge_id": challenge_id + 0.5,
                    "user_id": 1,
                    "type": "correct",
                    "provided": "flag",
                },
            )
            assert r.status_code == 200
        assert (
            app.db.session.scalars(select(Submissions)).one().challenge_id
            == challenge_id
        )
    destroy_ctfd(app)


def test_value_that_is_not_a_whole_number_answers_400_and_names_the_field():
    app = create_ctfd()
    with app.app_context():
        with login_as_user(app, name="admin") as client:
            for value in ("5.0", "", [1], {"a": 1}):
                r = client.post(
                    "/api/v1/submissions",
                    json={"challenge_id": value, "user_id": 1, "type": "correct"},
                )
                assert r.status_code == 400, value
                assert list(r.get_json()["errors"]) == ["challenge_id"], value

            r = client.get("/api/v1/submissions?challenge_id=5.0")
            assert r.status_code == 400
            assert list(r.get_json()["errors"]) == ["challenge_id"]
    destroy_ctfd(app)


def test_parameter_with_a_default_other_than_none_refuses_null():
    app = create_ctfd()
    with app.app_context():
        from CTFd.api.v1.helpers.request import validate_args

        @validate_args({"id": (int, 0), "name": (str, "x")}, location="json")
        def endpoint(data):
            return data

        with app.test_request_context(json={"id": None, "name": None}):
            body, status = endpoint()
            assert status == 400
            assert sorted(body["errors"]) == ["id", "name"]
        with app.test_request_context(json={}):
            assert endpoint() == {}
    destroy_ctfd(app)


def test_error_about_the_whole_request_is_reported_under_root():
    class Refused(BaseModel):
        @model_validator(mode="after")
        def refuse(self):
            raise ValueError("refused")

    app = create_ctfd()
    with app.app_context():
        from CTFd.api.v1.helpers.request import validate_args

        @validate_args(Refused, location="json")
        def endpoint(data):
            return data

        with app.test_request_context(json={}):
            body, status = endpoint()
            assert status == 400
            assert list(body["errors"]) == ["__root__"]
    destroy_ctfd(app)


def _values(node):
    """Yield every key with its value, at any depth"""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key, value
            yield from _values(value)
    elif isinstance(node, list):
        for value in node:
            yield from _values(value)


def test_api_description_has_no_null_types_or_null_defaults():
    app = create_ctfd()
    with app.app_context():
        with login_as_user(app, name="admin") as client:
            document = client.get("/api/v1/swagger.json").get_json()
        for key, value in _values(document):
            assert key != "$defs"
            assert (key, value) != ("type", "null")
            assert not (key == "default" and value is None)
    destroy_ctfd(app)
