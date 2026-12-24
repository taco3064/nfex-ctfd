"""
What a request may contain, and what the answer to an invalid one looks like.

The text of a validation message is not compared, because much of it comes from
the libraries. Only the status, the names of the invalid fields and whether each
error is a text or a list of texts are part of the contract.
"""

from tests.api.v1.contract.shapes import create_contract_ctfd, shape
from tests.helpers import destroy_ctfd, gen_challenge

# The two forms of an error: from the query and Pydantic, and from marshmallow
TEXT, TEXTS = "string", ["string"]


def send(clients, role, method, url, body=None):
    client = clients[role]
    return client.open("/api/v1/" + url, method=method, json=body)


def test_invalid_input_answers_400_and_names_the_fields():
    app, ids, clients = create_contract_ctfd("users")
    with app.app_context():
        challenge = ids["challenge"]
        cases = [
            # Errors in the query string
            (
                "GET",
                "submissions?challenge_id=a&user_id=b",
                None,
                {"challenge_id": TEXT, "user_id": TEXT},
            ),
            ("GET", "awards?user_id=a&value=b", None, {"user_id": TEXT, "value": TEXT}),
            ("GET", "users?field=password&q=a", None, {"field": TEXT}),
            # Errors in a body that Pydantic checks
            (
                "POST",
                "pages",
                {"title": "t", "draft": "perhaps", "hidden": "perhaps"},
                {"draft": TEXT, "hidden": TEXT},
            ),
            (
                "POST",
                "submissions",
                {"challenge_id": "a", "user_id": "b", "type": "correct"},
                {"challenge_id": TEXT, "user_id": TEXT},
            ),
            # Errors from marshmallow: a missing value
            ("POST", "users", {}, {"name": TEXTS, "password": TEXTS}),
            ("POST", "configs", {}, {"key": TEXTS, "value": TEXTS}),
            # A null where a value is needed
            (
                "POST",
                "users",
                {"name": None, "email": None, "password": None},
                {"name": TEXTS, "email": TEXTS, "password": TEXTS},
            ),
            (
                "PATCH",
                "challenges/{}".format(challenge),
                {"max_attempts": None},
                {"max_attempts": TEXTS},
            ),
            # A value of the wrong type
            (
                "POST",
                "awards",
                {"user_id": ids["player"], "name": 5, "value": "a"},
                {"name": TEXTS, "value": TEXTS},
            ),
            (
                "POST",
                "challenges",
                {"name": 5, "value": "a", "category": 5},
                {"name": TEXTS, "value": TEXTS, "category": TEXTS},
            ),
            ("POST", "brackets", {"name": 5}, {"name": TEXTS}),
            # A value of the right type that is not allowed
            (
                "POST",
                "users",
                {
                    "name": "new",
                    "password": "password",
                    "email": "not-an-email",
                    "website": "ftp://example.com",
                    "country": "not-a-country",
                },
                {"email": TEXTS, "website": TEXTS, "country": TEXTS},
            ),
            (
                "PATCH",
                "challenges/{}".format(challenge),
                {"name": "a" * 81, "position": -1},
                {"name": TEXTS, "position": TEXTS},
            ),
        ]
        for method, url, body, fields in cases:
            r = send(clients, "admin", method, url, body)
            assert r.status_code == 400, (method, url, body)
            answer = r.get_json()
            assert answer["success"] is False, (method, url, body)
            errors = {name: shape(error) for name, error in answer["errors"].items()}
            assert errors == fields, (method, url, body)
    destroy_ctfd(app)


def assert_accepted(clients, cases):
    """Every case answers 200, and its data holds the expected stored values"""
    for role, method, url, body, stored in cases:
        r = send(clients, role, method, url, body)
        assert r.status_code == 200, (method, url, body, r.get_json())
        data = r.get_json().get("data", {})
        assert {key: data.get(key) for key in stored} == stored, (method, url, body)


def test_unknown_fields_are_ignored():
    app, ids, clients = create_contract_ctfd("users")
    with app.app_context():
        challenge = ids["challenge"]
        other = gen_challenge(app.db, name="other").id
        bodies = [
            (
                "users",
                {"name": "new", "email": "new@examplectf.com", "password": "password"},
                {"name": "new"},
            ),
            ("awards", {"user_id": ids["player"], "name": "a", "value": 1}, {}),
            ("tags", {"challenge_id": challenge, "value": "v"}, {"value": "v"}),
            (
                "flags",
                {"challenge_id": challenge, "content": "c", "type": "static"},
                {"content": "c"},
            ),
            ("hints", {"challenge_id": challenge, "content": "c"}, {"content": "c"}),
            ("notifications", {"title": "t", "content": "c"}, {"title": "t"}),
            ("pages", {"title": "t", "route": "new", "content": "c"}, {"route": "new"}),
            (
                "submissions",
                {
                    "challenge_id": other,
                    "user_id": ids["player"],
                    "ip": "127.0.0.1",
                    "provided": "p",
                    "type": "incorrect",
                },
                {"provided": "p"},
            ),
            ("brackets", {"name": "b", "type": "users"}, {"name": "b"}),
            (
                "topics",
                {"challenge_id": challenge, "value": "new", "type": "challenge"},
                {"challenge_id": challenge},
            ),
            ("tokens", {"description": "d"}, {"description": "d"}),
            ("audiences", {"name": "a"}, {"name": "a"}),
            ("modules", {"name": "m"}, {"name": "m"}),
            ("solutions", {"challenge_id": other, "content": "c"}, {"content": "c"}),
        ]
        cases = [
            ("admin", "POST", url, {**body, "unknown": "x"}, stored)
            for url, body, stored in bodies
        ]
        cases += [
            (
                "player",
                "PATCH",
                "users/me",
                {"affiliation": "new", "unknown": "x"},
                {"affiliation": "new"},
            ),
            (
                "admin",
                "PATCH",
                "challenges/{}".format(challenge),
                {"category": "new", "unknown": "x"},
                {"category": "new"},
            ),
            (
                "admin",
                "PATCH",
                "solutions/{}".format(ids["solution"]),
                {"content": "new", "unknown": "x"},
                {"content": "new"},
            ),
            (
                "player",
                "POST",
                "challenges/attempt",
                {"challenge_id": other, "submission": "wrong", "unknown": "x"},
                {"status": "incorrect"},
            ),
            ("admin", "GET", "awards?unknown=x", None, {}),
            ("admin", "GET", "submissions?unknown=x", None, {}),
            ("visitor", "GET", "users?unknown=x", None, {}),
        ]
        # The lists have no single object to look a stored value up in
        for role, method, url, body, stored in cases:
            r = send(clients, role, method, url, body)
            assert r.status_code == 200, (method, url, r.get_json())
            if stored:
                data = r.get_json()["data"]
                assert {key: data[key] for key in stored} == stored, (method, url)
    destroy_ctfd(app)


def test_explicit_nulls_are_accepted():
    app, ids, clients = create_contract_ctfd("users")
    with app.app_context():
        challenge = ids["challenge"]
        other = gen_challenge(app.db, name="other").id
        cases = [
            (
                "admin",
                "POST",
                "users",
                {
                    "name": "new",
                    "email": "new@examplectf.com",
                    "password": "password",
                    "website": None,
                    "affiliation": None,
                },
                {"website": None, "affiliation": None},
            ),
            (
                "player",
                "PATCH",
                "users/me",
                {"website": None, "affiliation": None},
                {"website": None, "affiliation": None},
            ),
            (
                "admin",
                "PATCH",
                "challenges/{}".format(challenge),
                {"connection_info": None},
                {"connection_info": None},
            ),
            (
                "admin",
                "POST",
                "awards",
                {
                    "user_id": ids["player"],
                    "name": "a",
                    "value": 1,
                    "description": None,
                },
                {"description": None},
            ),
            (
                "admin",
                "POST",
                "brackets",
                {"name": "b", "type": "users", "description": None},
                {"description": None},
            ),
            (
                "admin",
                "POST",
                "modules",
                {"name": "m", "description": None},
                {"description": None},
            ),
            (
                "admin",
                "POST",
                "tokens",
                {"description": None},
                {"description": None},
            ),
            (
                "admin",
                "POST",
                "hints",
                {
                    "challenge_id": challenge,
                    "content": "c",
                    "cost": None,
                    "title": None,
                },
                {"cost": 0, "title": None},
            ),
            (
                "admin",
                "POST",
                "tags",
                {"challenge_id": challenge, "value": None},
                {"value": None},
            ),
            (
                "admin",
                "POST",
                "pages",
                {"title": None, "route": "new", "content": "c", "hidden": None},
                {"title": None, "hidden": None},
            ),
            (
                "admin",
                "POST",
                "solutions",
                {"challenge_id": other, "content": None},
                {"content": None},
            ),
            (
                "admin",
                "POST",
                "comments",
                {"challenge_id": challenge, "content": None},
                {"content": None},
            ),
        ]
        assert_accepted(clients, cases)
    destroy_ctfd(app)


def test_loosely_typed_values():
    app, ids, clients = create_contract_ctfd("users")
    with app.app_context():
        challenge = ids["challenge"]
        cases = [
            # Numbers sent for text fields come back as text
            (
                "admin",
                "POST",
                "pages",
                {"title": 1, "route": 2, "content": 3},
                {"title": "1", "route": "2", "content": "3"},
            ),
            (
                "admin",
                "POST",
                "submissions",
                {
                    "challenge_id": challenge,
                    "user_id": ids["plain"],
                    "ip": "127.0.0.1",
                    "provided": 5,
                    "type": "incorrect",
                },
                {"provided": "5"},
            ),
            (
                "admin",
                "POST",
                "comments",
                {"challenge_id": challenge, "content": 5},
                {"content": "5"},
            ),
            ("admin", "POST", "tokens", {"description": 5}, {"description": "5"}),
            # Numbers sent as text for integer fields
            (
                "admin",
                "POST",
                "awards",
                {"user_id": str(ids["player"]), "name": "a", "value": "10"},
                {"user_id": ids["player"], "value": 10},
            ),
            (
                "admin",
                "PATCH",
                "challenges/{}".format(challenge),
                {"value": "10"},
                {"value": 10},
            ),
            # Loose booleans
            (
                "admin",
                "POST",
                "pages",
                {"title": "t", "route": "yes", "content": "c", "draft": "yes"},
                {"draft": True},
            ),
            (
                "admin",
                "POST",
                "pages",
                {"title": "t", "route": "one", "content": "c", "hidden": 1},
                {"hidden": True},
            ),
        ]
        assert_accepted(clients, cases)

        # Endpoints that only marshmallow checks refuse a number for a text field
        for url, body in (
            ("challenges", {"name": 5, "value": 1, "category": "c"}),
            ("awards", {"user_id": ids["player"], "name": 5, "value": 1}),
            ("brackets", {"name": 5, "type": "users"}),
        ):
            r = send(clients, "admin", "POST", url, body)
            assert r.status_code == 400, url
            assert set(r.get_json()["errors"]) == {"name"}, url
    destroy_ctfd(app)
