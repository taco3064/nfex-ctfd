"""
Whole answers of the main list and detail endpoints, for a visitor, a player and
an admin, in users mode and in teams mode.

Every value stands for its JSON type, so a field that appears, disappears or
changes its type fails here. A list holds each different shape of its elements
once. A number in place of a shape is the status of a role that gets no answer.
The expected shapes are written by hand. They are the recorded contract and are
changed only when the contract is meant to change.
"""

from unittest.mock import patch

from CTFd.plugins.challenges import CHALLENGE_CLASSES
from CTFd.utils import set_config
from tests.api.v1.contract.shapes import create_contract_ctfd, normalized, shape
from tests.helpers import destroy_ctfd, gen_challenge, gen_solution, gen_solve

STR, INT, BOOL, NULL = "string", "integer", "boolean", "null"
# Schema output ends in +00:00 and hand-built answers end in ZULU
UTC, ZULU = "time+00:00", "timeZ"

REF = {"id": INT, "name": STR}
FIELD = {"field_id": INT, "name": STR, "description": STR, "type": STR, "value": STR}
TEMPLATES = {"create": STR, "update": STR, "view": STR}
PAGINATION = {
    "page": INT,
    "next": NULL,
    "prev": NULL,
    "pages": INT,
    "per_page": INT,
    "total": INT,
}


def ok(data=None, **extra):
    body = {"success": BOOL, **extra}
    if data is not None:
        body["data"] = data
    return body


def paged(data):
    return ok(data, meta={"pagination": PAGINATION})


def counted(data):
    return ok(data, meta={"count": INT})


def everyone(answer):
    return (answer, answer, answer)


def signed_in(player, admin=None):
    return (302, player, player if admin is None else admin)


def admins(answer):
    return (302, 302, answer)


def profile(value):
    """Account columns that are either all filled or all empty"""
    filled = value != NULL
    return {
        "website": value,
        "affiliation": value,
        "country": value,
        "bracket_id": INT if filled else NULL,
        "bracket_name": value,
        "fields": [FIELD] if filled else [],
    }


def answers(teams):
    """(url, (visitor, player, admin)) for the given mode"""
    team_id = INT if teams else NULL
    team_ref = REF if teams else NULL

    # Challenges
    listed = {
        "id": INT,
        "type": STR,
        "name": STR,
        "value": INT,
        "position": INT,
        "solves": INT,
        "solved_by_me": BOOL,
        "category": STR,
        "modules": [],
        "tags": [],
        "template": STR,
        "script": STR,
    }
    tagged = {**listed, "tags": [{"value": STR}]}
    in_module = {**listed, "modules": [REF]}
    anonymized = {k: v for k, v in listed.items() if k not in ("position", "modules")}
    anonymized["solves"] = NULL
    challenge = {
        "id": INT,
        "name": STR,
        "value": INT,
        "description": STR,
        "attribution": STR,
        "connection_info": STR,
        "next_id": INT,
        "category": STR,
        "state": STR,
        "max_attempts": INT,
        "position": INT,
        "logic": STR,
        "initial": NULL,
        "decay": NULL,
        "minimum": NULL,
        "function": STR,
        # Unlike the other times, this one says nothing about its time zone
        "scheduled_at": "time",
        "type": STR,
        "type_data": {
            "id": STR,
            "name": STR,
            "templates": TEMPLATES,
            "scripts": TEMPLATES,
        },
        "solves": INT,
        "solved_by_me": BOOL,
        "attempts": INT,
        "files": [STR],
        "tags": [STR],
        "hints": [
            {"id": INT, "cost": INT, "title": STR},
            {"id": INT, "cost": INT, "title": NULL},
        ],
        "modules": [],
        "rating": NULL,
        "ratings": {"up": INT, "down": INT, "count": INT},
        "solution_id": INT,
        "solution_state": STR,
        "view": STR,
    }
    player_challenge = {
        **challenge,
        "rating": {"value": INT, "review": STR},
        "hints": [
            {"id": INT, "cost": INT, "title": STR, "content": STR},
            {"id": INT, "cost": INT, "title": NULL},
        ],
    }
    empty_challenge = {
        **challenge,
        "attribution": NULL,
        "connection_info": NULL,
        "next_id": NULL,
        "scheduled_at": NULL,
        "files": [],
        "tags": [],
        "hints": [],
        "solution_id": NULL,
    }
    hidden_challenge = {
        **{k: v for k, v in anonymized.items() if k != "tags"},
        "tags": [],
        "logic": NULL,
        "solution_id": NULL,
    }

    # Hints
    locked_hint = {
        "id": INT,
        "title": STR,
        "type": STR,
        "challenge": INT,
        "challenge_id": INT,
        "cost": INT,
    }
    costly_hint = {**locked_hint, "title": NULL}
    open_hint = {**locked_hint, "content": STR, "html": STR}
    preview_hint = {**open_hint, "title": NULL, "requirements": NULL}
    admin_hint = {**locked_hint, "content": STR, "requirements": {}}
    flag = {
        "id": INT,
        "challenge": INT,
        "challenge_id": INT,
        "type": STR,
        "content": STR,
        "data": STR,
    }
    flags = [flag, {**flag, "data": NULL}]
    flag_type = {"name": STR, "templates": {"create": STR, "update": STR}}

    # Awards: the lists under an account have no `type`
    award = {
        "id": INT,
        "user": INT,
        "user_id": INT,
        "team": team_id,
        "team_id": team_id,
        "type": STR,
        "name": STR,
        "description": STR,
        "date": UTC,
        "value": INT,
        "category": STR,
        "icon": STR,
        "requirements": {},
    }
    empty_award = dict.fromkeys(
        ("description", "category", "icon", "requirements"), NULL
    )
    # The admin's own award has no team in either mode
    awards = [
        award,
        {**award, **empty_award},
        {**award, **empty_award, "team": NULL, "team_id": NULL},
    ]
    account_award = {k: v for k, v in award.items() if k != "type"}
    player_award = {k: v for k, v in account_award.items() if k != "requirements"}
    admin_own_award = {**account_award, **empty_award, "team": NULL, "team_id": NULL}

    # Submissions
    solve = {
        "id": INT,
        "challenge": {"id": INT, "name": STR, "category": STR, "value": INT},
        "challenge_id": INT,
        "user": REF,
        "team": team_ref,
        "date": UTC,
        "type": STR,
    }
    admin_solve = {**solve, "ip": STR, "provided": STR}
    submission = {**admin_solve, "user_id": INT, "team_id": team_id}
    submissions = [submission] + (
        [{**submission, "team": NULL, "team_id": NULL}] * teams
    )

    # Accounts
    user = {"id": INT, "oauth_id": INT, "name": STR, "team_id": team_id, **profile(STR)}
    plain_user = {**user, "oauth_id": NULL, **profile(NULL)}
    # The hidden admin, who has a profile, and the hidden and banned users have no team
    users = [user, plain_user]
    all_users = users + [
        {**user, "team_id": NULL},
        {**plain_user, "team_id": NULL},
    ]
    score = {"place": STR, "score": INT}
    private_columns = {
        "created": UTC,
        "email": STR,
        "language": STR,
        "banned": BOOL,
        "hidden": BOOL,
        "verified": BOOL,
        "change_password": BOOL,
        "type": STR,
        "secret": STR,
    }
    admin_user = {**user, **private_columns, **score}
    admin_plain_user = {
        **plain_user,
        **private_columns,
        **score,
        "language": NULL,
        "secret": NULL,
    }
    me = {**user, "email": STR, "language": STR, **score}

    notification = {
        "id": INT,
        "title": STR,
        "content": STR,
        "html": STR,
        "date": UTC,
        "user": NULL,
        "user_id": NULL,
        "team": NULL,
        "team_id": NULL,
    }
    notifications = [
        notification,
        {
            **notification,
            "user": INT,
            "user_id": INT,
            "team": team_id,
            "team_id": team_id,
        },
    ]
    config = {"id": INT, "key": STR, "value": STR}
    field = {
        "id": INT,
        "name": STR,
        "type": STR,
        "field_type": STR,
        "description": STR,
        "required": BOOL,
        "public": BOOL,
        "editable": BOOL,
    }
    page = {
        "id": INT,
        "title": STR,
        "route": STR,
        "draft": BOOL,
        "hidden": BOOL,
        "auth_required": BOOL,
        "format": STR,
        "link_target": STR,
        "files": [INT],
    }
    # The page that the setup creates
    index_page = {
        **page,
        "hidden": NULL,
        "auth_required": NULL,
        "link_target": NULL,
        "files": [],
    }
    token = {
        "id": INT,
        "type": STR,
        "created": UTC,
        "expiration": UTC,
        "description": STR,
    }
    admin_token = {**token, "user_id": INT, "value": STR}
    token_list = ok([{"id": INT, "type": STR, "expiration": UTC}])
    comment = {
        "id": INT,
        "type": STR,
        "content": STR,
        "html": STR,
        "date": UTC,
        "author_id": INT,
        "author": {"name": STR},
    }
    bracket = {"id": INT, "name": STR, "description": STR, "type": STR}
    solution = {"id": INT, "challenge_id": INT, "state": STR}
    audience = {
        "id": INT,
        "name": STR,
        "type": STR,
        "description": STR,
        "members": [INT],
        "modules": [INT],
    }
    module = {
        "id": INT,
        "name": STR,
        "description": STR,
        "audiences": [INT],
        "challenges": [INT],
    }

    # Scores
    standing = {
        "pos": INT,
        "account_id": INT,
        "account_url": STR,
        "account_type": STR,
        "oauth_id": INT,
        "name": STR,
        "score": INT,
        "bracket_id": INT,
        "bracket_name": STR,
    }
    plain_standing = {
        **standing,
        "oauth_id": NULL,
        "bracket_id": NULL,
        "bracket_name": NULL,
    }
    if teams:
        member = {
            "id": INT,
            "oauth_id": INT,
            "name": STR,
            "score": INT,
            "bracket_id": INT,
            "bracket_name": STR,
        }
        standing["members"] = [member]
        plain_standing["members"] = [
            {**member, "oauth_id": NULL, "bracket_id": NULL, "bracket_name": NULL}
        ]
    event = {
        "challenge_id": INT,
        "account_id": INT,
        "team_id": team_id,
        "user_id": INT,
        "value": INT,
        "date": ZULU,
    }
    award_event = {**event, "challenge_id": NULL}
    top = {
        "id": INT,
        "account_url": STR,
        "name": STR,
        "score": INT,
        "bracket_id": INT,
        "bracket_name": STR,
        "solves": [event, award_event],
    }
    plain_top = {
        **top,
        "bracket_id": NULL,
        "bracket_name": NULL,
        "solves": [award_event],
    }
    matrix_row = {
        "id": INT,
        "name": STR,
        "score": INT,
        "place": INT,
        "url": STR,
        "bracket_id": INT,
        "bracket_name": STR,
        "solves": [INT],
        "attempts": [INT],
        "opens": [INT],
    }
    matrix = {
        "scoreboard": [
            matrix_row,
            {
                **matrix_row,
                "bracket_id": NULL,
                "bracket_name": NULL,
                "solves": [],
                "attempts": [],
                "opens": [],
            },
        ],
        "challenges": [
            {
                "id": INT,
                "name": STR,
                "value": INT,
                "position": INT,
                "category": STR,
                "url": STR,
            }
        ],
        "brackets": [bracket],
    }

    if not teams:
        # The hidden admin has a score, so has a row, but the matrix counts none
        # of the hidden account's solves, attempts or opened challenges
        matrix["scoreboard"].append(
            {**matrix_row, "solves": [], "attempts": [], "opens": []}
        )

    table = [
        (
            "challenges",
            signed_in(
                ok([tagged, in_module, anonymized]),
                ok([tagged, anonymized]),
            ),
        ),
        (
            "challenges?view=admin",
            signed_in(
                ok([tagged, in_module, anonymized]),
                ok([listed, tagged, in_module]),
            ),
        ),
        (
            "challenges/types",
            admins(
                ok(
                    {
                        "standard": {
                            "id": STR,
                            "name": STR,
                            "templates": TEMPLATES,
                            "scripts": TEMPLATES,
                            "create": STR,
                        }
                    }
                )
            ),
        ),
        (
            "challenges/{challenge}",
            signed_in(ok(player_challenge), ok(challenge)),
        ),
        # The one challenge that is in a module
        (
            "challenges/{unsolved}",
            signed_in(ok({**empty_challenge, "modules": [REF]})),
        ),
        (
            "challenges/{locked}",
            signed_in(ok(hidden_challenge), ok(empty_challenge)),
        ),
        (
            "challenges/{challenge}/solves",
            signed_in(
                ok([{"account_id": INT, "name": STR, "date": ZULU, "account_url": STR}])
            ),
        ),
        (
            "challenges/{challenge}/solution",
            signed_in(ok({"id": INT, "state": STR})),
        ),
        ("challenges/{unsolved}/solution", signed_in(ok({"id": NULL, "state": STR}))),
        (
            "challenges/{challenge}/files",
            admins(ok([{"id": INT, "type": STR, "location": STR, "sha1sum": STR}])),
        ),
        (
            "challenges/{challenge}/tags",
            admins(ok([{"id": INT, "challenge_id": INT, "value": STR}])),
        ),
        (
            "challenges/{challenge}/topics",
            admins(
                ok([{"id": INT, "challenge_id": INT, "topic_id": INT, "value": STR}])
            ),
        ),
        (
            "challenges/{challenge}/hints",
            admins(
                ok([admin_hint, {**admin_hint, "title": NULL, "requirements": NULL}])
            ),
        ),
        ("challenges/{challenge}/flags", admins(ok(flags))),
        ("challenges/{challenge}/requirements", admins(ok() | {"data": NULL})),
        (
            "challenges/{locked}/requirements",
            admins(ok({"prerequisites": [INT], "anonymize": BOOL})),
        ),
        (
            "challenges/{challenge}/ratings",
            admins(
                ok(
                    [
                        {
                            "id": INT,
                            "user_id": INT,
                            "user": REF,
                            "challenge_id": INT,
                            "challenge": {"id": INT, "name": STR, "category": STR},
                            "value": INT,
                            "review": STR,
                            "date": UTC,
                        }
                    ],
                    meta={
                        "pagination": PAGINATION,
                        "summary": {"up": INT, "down": INT, "count": INT},
                    },
                )
            ),
        ),
        (
            "tags",
            admins(
                ok([{"id": INT, "challenge": INT, "challenge_id": INT, "value": STR}])
            ),
        ),
        (
            "tags/{tag}",
            admins(
                ok({"id": INT, "challenge": INT, "challenge_id": INT, "value": STR})
            ),
        ),
        ("topics", admins(ok([{"id": INT, "value": STR}]))),
        ("topics/{topic}", admins(ok({"id": INT, "value": STR}))),
        ("awards", admins(ok(awards))),
        ("awards/{award}", admins(ok(award))),
        ("hints", admins(ok([locked_hint, costly_hint]))),
        ("hints/{hint}", signed_in(ok(open_hint), ok(locked_hint))),
        ("hints/{costly_hint}", signed_in(ok(costly_hint))),
        (
            "hints/{costly_hint}?preview=true",
            signed_in(ok(costly_hint), ok(preview_hint)),
        ),
        ("flags", admins(ok(flags))),
        (
            "flags/{flag}",
            admins(ok({**flag, "templates": {"create": STR, "update": STR}})),
        ),
        ("flags/types", admins(ok({"static": flag_type, "regex": flag_type}))),
        ("flags/types/static", admins(ok(flag_type))),
        ("submissions", admins(paged(submissions))),
        ("submissions/{solve}", admins(ok(submission))),
        ("submissions/{fail}", admins(ok(submission))),
        # Admins get only the public fields in the user list, with or without
        # ?view=admin, which only adds the hidden and banned accounts
        ("users", everyone(paged(users))),
        (
            "users?view=admin",
            (paged(users), paged(users), paged(all_users if teams else users)),
        ),
        (
            "users/{player}",
            (ok({**user, **score}), ok({**user, **score}), ok(admin_user)),
        ),
        (
            "users/{plain}",
            (
                ok({**plain_user, **score}),
                ok({**plain_user, **score}),
                ok(admin_plain_user),
            ),
        ),
        # The admin is hidden, so has no place, and is in no team
        ("users/me", signed_in(ok(me), ok({**me, "place": NULL, "team_id": NULL}))),
        (
            "users/{player}/solves",
            (counted([solve]), counted([solve]), counted([admin_solve])),
        ),
        (
            "users/{player}/fails",
            (counted([]), counted([]), counted([admin_solve])),
        ),
        (
            "users/{player}/awards",
            (
                counted([player_award]),
                counted([player_award]),
                counted([account_award]),
            ),
        ),
        (
            "users/me/solves",
            signed_in(counted([solve]), counted([{**admin_solve, "team": NULL}])),
        ),
        (
            "users/me/fails",
            signed_in(counted([]), counted([{**admin_solve, "team": NULL}])),
        ),
        (
            "users/me/awards",
            signed_in(counted([player_award]), counted([admin_own_award])),
        ),
        ("users/me/submissions", signed_in(403)),
        (
            "files",
            admins(
                ok(
                    [
                        {"id": INT, "type": STR, "location": STR, "sha1sum": STR},
                        {"id": INT, "type": STR, "location": STR, "sha1sum": NULL},
                    ]
                )
            ),
        ),
        (
            "files/{file}",
            admins(ok({"id": INT, "type": STR, "location": STR, "sha1sum": STR})),
        ),
        ("notifications", everyone(ok(notifications))),
        ("notifications/{notification}", everyone(ok(notifications[1]))),
        ("configs", admins(ok([config, {**config, "value": NULL}]))),
        ("configs/ctf_name", admins(ok(config))),
        ("configs/fields", admins(ok([field]))),
        ("configs/fields/{field}", admins(ok(field))),
        ("pages", admins(ok([page, index_page]))),
        ("pages/{page}", admins(ok({**page, "content": STR}))),
        ("tokens", signed_in(token_list)),
        ("tokens/{player_token}", signed_in(ok(token), ok(admin_token))),
        (
            "tokens/{admin_token}",
            signed_in(404, ok({**admin_token, "description": NULL})),
        ),
        ("comments", admins(paged([comment]))),
        ("brackets", everyone(ok([bracket]))),
        ("solutions", admins(ok([{**solution, "challenge": INT, "content": STR}]))),
        (
            "solutions/{solution}",
            signed_in(ok(solution), ok({**solution, "content": STR, "html": STR})),
        ),
        # The list answers an empty object, not the unlocks
        ("unlocks", admins(ok({}))),
        ("audiences", admins(ok([audience]))),
        ("audiences/{audience}", admins(ok(audience))),
        (
            "audiences/{audience}/members",
            admins(
                ok(
                    [
                        {
                            "id": INT,
                            "audience_id": INT,
                            "user_id": INT,
                            "team_id": team_id,
                        }
                    ]
                )
            ),
        ),
        ("modules", admins(ok([module]))),
        ("modules/{module}", admins(ok(module))),
        (
            "modules/{module}/challenges",
            admins(ok([{"id": INT, "name": STR, "category": STR}])),
        ),
        (
            "modules/{module}/audiences",
            admins(ok([{"id": INT, "module_id": INT, "audience_id": INT}])),
        ),
        ("scoreboard", everyone(ok([standing, plain_standing]))),
        # The keys are the places of the two accounts that have a score
        ("scoreboard/top/10", everyone(ok({"1": top, "2": plain_top}))),
        (
            "statistics/challenges/category",
            admins(ok({"chal_category": INT, "other": INT})),
        ),
        (
            "statistics/challenges/solves",
            admins(ok([{"id": INT, "name": STR, "solves": INT}])),
        ),
        (
            "statistics/challenges/solves/percentages",
            admins(ok([{"id": INT, "name": STR, "percentage": "number"}])),
        ),
        ("statistics/progression/matrix", admins(ok(matrix))),
        (
            "statistics/scores/distribution",
            admins(ok({"brackets": {"100": INT, "200": INT}})),
        ),
        (
            "statistics/submissions/type",
            admins(ok({"correct": INT, "incorrect": INT})),
        ),
        ("statistics/teams", admins(ok({"registered": INT}))),
        ("statistics/users", admins(ok({"registered": INT, "confirmed": INT}))),
        ("statistics/users/type", admins(ok({"admin": INT, "user": INT}))),
    ]
    return table + (team_answers() if teams else no_team_answers())


def no_team_answers():
    missing = everyone(404)
    return [
        (url, missing)
        for url in (
            "teams",
            "teams?view=admin",
            "teams/1",
            "teams/me",
            "teams/1/solves",
        )
    ]


def team_answers():
    team = {"id": INT, "oauth_id": INT, "name": STR, "captain_id": INT, **profile(STR)}
    plain_team = {**team, "oauth_id": NULL, "captain_id": NULL, **profile(NULL)}
    admin_columns = {
        "created": UTC,
        "email": STR,
        "banned": BOOL,
        "hidden": BOOL,
        "secret": STR,
    }
    admin_team = {**team, **admin_columns}
    admin_plain_team = {**plain_team, **admin_columns, "email": NULL, "secret": NULL}
    detail = {"members": [INT], "place": STR, "score": INT}
    solve = {
        "id": INT,
        "challenge": {"id": INT, "name": STR, "category": STR, "value": INT},
        "challenge_id": INT,
        "user": REF,
        "team": REF,
        "date": UTC,
        "type": STR,
    }
    admin_solve = {**solve, "ip": STR, "provided": STR}
    # Unlike the lists under a user, players also get `requirements` and `type`
    award = {
        "id": INT,
        "user": INT,
        "user_id": INT,
        "team": INT,
        "team_id": INT,
        "type": STR,
        "name": STR,
        "description": STR,
        "date": UTC,
        "value": INT,
        "category": STR,
        "icon": STR,
        "requirements": {},
    }

    def own(answer):
        # The admin is in no team, and is redirected like a visitor
        return (302, answer, 302)

    public = paged([team, plain_team])
    private = paged([admin_team, admin_plain_team])
    return [
        # The team list, unlike the user list, chooses the fields by the role
        ("teams", (public, public, private)),
        ("teams?view=admin", (public, public, private)),
        (
            "teams/{team}",
            (
                ok({**team, **detail}),
                ok({**team, **detail}),
                ok({**admin_team, **detail}),
            ),
        ),
        (
            "teams/{plain_team}",
            (
                ok({**plain_team, **detail}),
                ok({**plain_team, **detail}),
                ok({**admin_plain_team, **detail}),
            ),
        ),
        ("teams/me", own(ok({**team, **detail, "email": STR}))),
        (
            "teams/{team}/solves",
            (counted([solve]), counted([solve]), counted([admin_solve])),
        ),
        ("teams/{team}/fails", (counted([]), counted([]), counted([admin_solve]))),
        ("teams/{team}/awards", everyone(counted([award]))),
        ("teams/me/solves", own(counted([solve]))),
        ("teams/me/fails", own(counted([]))),
        ("teams/me/awards", own(counted([award]))),
        ("teams/{team}/members", admins(ok([INT]))),
    ]


def get_answers(ids, clients, table):
    expected, actual = {}, {}
    for url, per_role in table:
        path = "/api/v1/" + url.format(**ids)
        for role, answer in zip(("visitor", "player", "admin"), per_role):
            r = clients[role].get(path)
            key = "{} GET {}".format(role, url)
            if isinstance(answer, int):
                expected[key], actual[key] = answer, r.status_code
            else:
                expected[key] = (200, normalized(answer))
                body = shape(r.get_json()) if r.status_code == 200 else None
                actual[key] = (r.status_code, body)
    return expected, actual


def field_names(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from field_names(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from field_names(item)


def assert_answers(user_mode):
    app, ids, clients = create_contract_ctfd(user_mode)
    # The challenge types live in a dict shared by the whole process, and loading
    # plugins in an earlier test adds to it. These apps load no plugins.
    standard_only = patch.dict(
        CHALLENGE_CLASSES, {"standard": CHALLENGE_CLASSES["standard"]}, clear=True
    )
    with app.app_context(), standard_only:
        # One comparison, so that a run shows every endpoint that changed
        expected, actual = get_answers(ids, clients, answers(user_mode == "teams"))
        assert actual == expected
        assert "password" not in set(field_names(list(actual.values())))

        # A JSON request without the needed role is refused, not redirected
        for role, url in (
            ("visitor", "users/me"),
            ("visitor", "challenges"),
            ("visitor", "statistics/users"),
            ("player", "configs"),
            ("player", "submissions"),
        ):
            r = clients[role].get("/api/v1/" + url, json="")
            assert r.status_code == 403, (role, url)

        assert_admin_view_rows(ids, clients, "users", "user")
        if user_mode == "teams":
            assert_admin_view_rows(ids, clients, "teams", "team")
    destroy_ctfd(app)


def assert_admin_view_rows(ids, clients, resource, kind):
    """Hidden and banned accounts are listed only for an admin with ?view=admin"""
    unlisted = {ids["hidden_" + kind], ids["banned_" + kind]}
    if kind == "user":
        # The account that the setup creates is hidden
        unlisted.add(ids["admin"])
    for role in ("visitor", "player", "admin"):
        plain, view = (
            {
                row["id"]
                for row in clients[role]
                .get("/api/v1/" + resource + query)
                .get_json()["data"]
            }
            for query in ("", "?view=admin")
        )
        assert not plain & unlisted, (role, resource)
        expected = plain | unlisted if role == "admin" else plain
        assert view == expected, (role, resource)


def test_answers_in_users_mode():
    assert_answers("users")


def test_answers_in_teams_mode():
    assert_answers("teams")


def test_solution_appears_once_the_player_has_solved_the_challenge():
    app, ids, clients = create_contract_ctfd("users")
    with app.app_context():
        challenge = gen_challenge(app.db, name="to_solve")
        gen_solution(app.db, challenge.id, state="solved")
        url = "/api/v1/challenges/{}/solution".format(challenge.id)
        challenge_id = challenge.id

        before = clients["player"].get(url).get_json()
        assert shape(before) == ok({"id": NULL, "state": STR})
        gen_solve(app.db, user_id=ids["player"], challenge_id=challenge_id)
        after = clients["player"].get(url).get_json()
        assert shape(after) == ok({"id": INT, "state": STR})

        # With public challenges, a visitor reads them without signing in
        set_config("challenge_visibility", "public")
        visitor = clients["visitor"]
        # They get the fields that the admin gets, without the admin's own solve
        table = dict(answers(teams=False))
        admin_detail = table["challenges/{challenge}"][2]
        listed = visitor.get("/api/v1/challenges").get_json()
        admin_listed = clients["admin"].get("/api/v1/challenges").get_json()
        assert shape(listed) == shape(admin_listed)
        detail = visitor.get("/api/v1/challenges/{}".format(ids["challenge"]))
        assert shape(detail.get_json()) == normalized(
            ok({**admin_detail["data"], "solution_id": NULL})
        )
        r = visitor.get("/api/v1/hints/{}".format(ids["hint"]), json="")
        assert r.status_code == 403
        assert shape(r.get_json()) == {"success": BOOL, "errors": {"cost": [STR]}}
    destroy_ctfd(app)
