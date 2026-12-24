"""
The API description served at /api/v1/swagger.json: the endpoint paths, their
parameters and answers, and the model names.

swagger.json next to this file is a record of the contract. It is changed only
when the contract is meant to change, never to make this test pass after an
upgrade.

Only the meaning is compared. Titles, descriptions, defaults, operation ids and
the host are left out, because a library may word or arrange them differently.
"""

import json
from pathlib import Path

from tests.helpers import create_ctfd, destroy_ctfd, login_as_user, register_user

RECORD = Path(__file__).with_name("swagger.json")


def reduce_schema(schema, definitions):
    """Keep the names, types, formats, nesting and required fields of a schema"""
    # Older and newer libraries keep the schemas that $ref names in different keys
    definitions = {
        **definitions,
        **schema.get("definitions", {}),
        **schema.get("$defs", {}),
    }
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        return reduce_schema(definitions[name], definitions)

    # "This type or null" is read as the type itself
    for key in ("anyOf", "oneOf", "allOf"):
        choices = [c for c in schema.get(key, []) if c != {"type": "null"}]
        if len(choices) == 1:
            rest = {k: v for k, v in schema.items() if k != key}
            return reduce_schema({**rest, **choices[0]}, definitions)

    reduced = {k: schema[k] for k in ("type", "format") if k in schema}
    for key in ("enum", "required"):
        if schema.get(key):
            reduced[key] = sorted(schema[key])
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema:
            reduced[key] = [reduce_schema(c, definitions) for c in schema[key]]
    if "properties" in schema:
        reduced["properties"] = {
            name: reduce_schema(value, definitions)
            for name, value in schema["properties"].items()
        }
    for key in ("items", "additionalProperties"):
        if isinstance(schema.get(key), dict):
            reduced[key] = reduce_schema(schema[key], definitions)
    return reduced


def reduce_parameter(parameter, definitions):
    if "schema" in parameter:
        reduced = {"schema": reduce_schema(parameter["schema"], definitions)}
    else:
        # A parameter keeps its `required` as a flag, not as a list of names
        schema = {k: v for k, v in parameter.items() if k != "required"}
        reduced = reduce_schema(schema, definitions)
    reduced["required"] = bool(parameter.get("required"))
    return reduced


def reduce_document(document):
    definitions = document["definitions"]
    operations = {}
    for path, item in document["paths"].items():
        shared = item.get("parameters", [])
        for method, operation in item.items():
            if method == "parameters":
                continue
            operations["{} {}".format(method.upper(), path)] = {
                "parameters": {
                    "{} {}".format(p["in"], p["name"]): reduce_parameter(p, definitions)
                    for p in shared + operation.get("parameters", [])
                },
                "answers": {
                    status: answer["schema"]["$ref"].split("/")[-1]
                    if "schema" in answer
                    else None
                    for status, answer in operation["responses"].items()
                },
            }
    return {
        "basePath": document["basePath"],
        "operations": operations,
        "models": {
            name: reduce_schema(schema, definitions)
            for name, schema in definitions.items()
        },
    }


def test_api_description_matches_the_record():
    app = create_ctfd()
    with app.app_context():
        register_user(app)
        record = json.loads(RECORD.read_text())
        clients = {
            "visitor": app.test_client(),
            "player": login_as_user(app),
            "admin": login_as_user(app, name="admin"),
        }
        for role, client in clients.items():
            r = client.get("/api/v1/swagger.json")
            assert r.status_code == 200, role
            live = reduce_document(r.get_json())
            # Each part on its own, so that a failure names what changed
            for part in ("basePath", "operations", "models"):
                assert live[part] == record[part], (role, part)
    destroy_ctfd(app)
