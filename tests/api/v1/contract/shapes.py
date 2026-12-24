"""
What the REST API contract tests share: a function that reduces a JSON answer to
its field names and types, and the data the answers are built from.

The data fills the nullable columns that appear in answers, so that their real
type is recorded and not only null.
"""

import datetime
import json
import re

from sqlalchemy import select

from CTFd.cache import (
    clear_challenges,
    clear_config,
    clear_pages,
    clear_ratings,
    clear_standings,
)
from CTFd.models import (
    Brackets,
    Notifications,
    TeamFieldEntries,
    Tracking,
    UserFieldEntries,
    Users,
    db,
)
from CTFd.utils.security.auth import generate_user_token
from tests.helpers import (
    create_ctfd,
    gen_audience,
    gen_audience_member,
    gen_award,
    gen_bracket,
    gen_challenge,
    gen_comment,
    gen_fail,
    gen_field,
    gen_file,
    gen_flag,
    gen_hint,
    gen_module,
    gen_module_audience_access,
    gen_notification,
    gen_page,
    gen_rating,
    gen_solution,
    gen_solve,
    gen_tag,
    gen_team,
    gen_topic,
    gen_unlock,
    gen_user,
    login_as_user,
)

TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(?P<suffix>\+00:00|Z)?")


def distinct(shapes):
    """The different shapes of a list, in an order that does not depend on the rows"""
    by_text = {json.dumps(s, sort_keys=True): s for s in shapes}
    return [by_text[text] for text in sorted(by_text)]


def shape(value):
    """Replace every value of decoded JSON with the name of its JSON type"""
    if isinstance(value, dict):
        return {key: shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return distinct(shape(item) for item in value)
    if value is None:
        return "null"
    # bool is a subclass of int, so it has to be tested first
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    time = TIME.fullmatch(value)
    if time:
        return "time" + (time.group("suffix") or "")
    return "string"


def normalized(expected):
    """Put the lists of a hand-written shape in the order that shape() produces"""
    if isinstance(expected, dict):
        return {key: normalized(item) for key, item in expected.items()}
    if isinstance(expected, list):
        return distinct(normalized(item) for item in expected)
    return expected


def _save(*rows):
    db.session.add_all(rows)
    db.session.commit()


def create_contract_ctfd(user_mode):
    """
    Create an app in the given mode and fill it. Returns the app, the ids of the
    rows and one client each for a visitor, a player and an admin.
    """
    app = create_ctfd(user_mode=user_mode)
    with app.app_context():
        ids = _fill(app, user_mode)
    clients = {
        "visitor": app.test_client(),
        "player": login_as_user(app, name="player"),
        "admin": login_as_user(app, name="admin"),
    }
    return app, ids, clients


def _fill(app, user_mode):
    teams = user_mode == "teams"
    ids = {}

    gen_bracket(app.db, type=user_mode)
    bracket_id = db.session.scalars(select(Brackets)).one().id
    ids["bracket"] = bracket_id
    profile = {
        "website": "https://example.com",
        "affiliation": "affiliation",
        "country": "US",
    }
    field = gen_field(app.db, required=False)
    ids["field"] = field.id

    admin = db.session.scalars(select(Users).filter_by(name="admin").limit(1)).first()
    player = gen_user(
        app.db,
        name="player",
        email="player@examplectf.com",
        bracket_id=bracket_id,
        language="en",
        **profile,
    )
    for user in (admin, player):
        for key, value in profile.items():
            setattr(user, key, value)
        user.language = "en"
        user.bracket_id = bracket_id
        user.secret = "secret-" + user.name
        _save(UserFieldEntries(user_id=user.id, value="value", field_id=field.id))
    admin.oauth_id, player.oauth_id = 1, 2
    plain = gen_user(app.db, name="plain", email="plain@examplectf.com")
    hidden = gen_user(app.db, name="hidden", email="h@examplectf.com", hidden=True)
    banned = gen_user(app.db, name="banned", email="b@examplectf.com", banned=True)
    ids.update(admin=admin.id, player=player.id, plain=plain.id)
    ids.update(hidden_user=hidden.id, banned_user=banned.id)

    team_id = plain_team_id = None
    if teams:
        team = gen_team(app.db, member_count=0, bracket_id=bracket_id, **profile)
        other = gen_team(app.db, name="plain_team", email=None, member_count=0)
        hidden_team = gen_team(
            app.db, name="hidden_team", email=None, member_count=0, hidden=True
        )
        banned_team = gen_team(
            app.db, name="banned_team", email=None, member_count=0, banned=True
        )
        team_id, plain_team_id = team.id, other.id
        team.oauth_id = 3
        team.secret = "secret"
        player.team_id = team.id
        team.captain_id = player.id
        plain.team_id = other.id
        team_field = gen_field(app.db, type="team", required=False)
        _save(TeamFieldEntries(team_id=team.id, value="value", field_id=team_field.id))
        ids.update(team=team_id, plain_team=plain_team_id)
        ids.update(hidden_team=hidden_team.id, banned_team=banned_team.id)

    solved = gen_challenge(
        app.db,
        attribution="attribution",
        connection_info="connection_info",
        scheduled_at=datetime.datetime(2017, 1, 2, 3, 4, 5),
    )
    unsolved = gen_challenge(app.db, name="unsolved", category="other")
    locked = gen_challenge(
        app.db,
        name="locked_by_prerequisite",
        requirements={"prerequisites": [unsolved.id], "anonymize": True},
    )
    solved.next_id = unsolved.id
    _save(solved)
    ids.update(challenge=solved.id, unsolved=unsolved.id, locked=locked.id)

    ids["tag"] = gen_tag(app.db, solved.id).id
    ids["topic"] = gen_topic(app.db, solved.id).topic_id
    challenge_file = gen_file(app.db, "a/challenge.txt", challenge_id=solved.id)
    challenge_file.sha1sum = "0" * 40
    _save(challenge_file)
    ids["file"] = challenge_file.id

    page = gen_page(
        app.db, "title", "route", "content", link_target="_blank", hidden=False
    )
    ids["page"] = page.id
    gen_file(app.db, "b/page.txt", page_id=page.id)

    ids["flag"] = gen_flag(app.db, solved.id, data="case_insensitive").id
    gen_flag(app.db, solved.id, content="other")
    hint = gen_hint(app.db, solved.id, title="title", requirements={})
    costly = gen_hint(app.db, solved.id, cost=10)
    ids.update(hint=hint.id, costly_hint=costly.id)

    solution = gen_solution(app.db, solved.id, state="solved")
    ids["solution"] = solution.id

    solve = gen_solve(
        app.db, user_id=player.id, team_id=team_id, challenge_id=solved.id
    )
    fail = gen_fail(app.db, user_id=player.id, team_id=team_id, challenge_id=solved.id)
    ids.update(solve=solve.id, fail=fail.id)
    ids["unlock"] = gen_unlock(
        app.db, user_id=player.id, team_id=team_id, target=hint.id
    ).id
    gen_rating(app.db, user_id=player.id, challenge_id=solved.id)

    award = gen_award(app.db, user_id=player.id, team_id=team_id)
    award.description = "description"
    award.category = "category"
    award.icon = "shield"
    award.requirements = {}
    _save(award)
    ids["award"] = award.id
    # The admin is hidden, so these show only in the admin's own lists
    gen_solve(app.db, user_id=admin.id, challenge_id=solved.id)
    gen_fail(app.db, user_id=admin.id, challenge_id=solved.id)
    gen_award(app.db, user_id=admin.id)
    # A second scorer whose nullable award and account columns stay empty
    gen_award(app.db, user_id=plain.id, team_id=plain_team_id, value=1)

    gen_notification(app.db)
    targeted = Notifications(
        title="title", content="content", user_id=player.id, team_id=team_id
    )
    _save(targeted)
    ids["notification"] = targeted.id

    player_token = generate_user_token(player, description="description")
    admin_token = generate_user_token(admin)
    ids.update(player_token=player_token.id, admin_token=admin_token.id)

    ids["comment"] = gen_comment(app.db, author_id=admin.id, challenge_id=solved.id).id

    audience = gen_audience(app.db, description="description")
    module = gen_module(app.db, description="description")
    gen_audience_member(app.db, audience.id, user_id=player.id, team_id=team_id)
    gen_module_audience_access(app.db, module.id, audience.id)
    # Visitors are in no audience and cannot read a challenge in a module. The module
    # goes on the unsolved challenge, so that a visitor can still read the solved one.
    unsolved.modules.append(module)
    _save(unsolved)
    ids.update(audience=audience.id, module=module.id)

    # The progression matrix lists the challenges an account has opened
    _save(
        Tracking(
            type="challenges.open",
            ip="127.0.0.1",
            user_id=player.id,
            target=solved.id,
        )
    )

    clear_config()
    clear_pages()
    clear_standings()
    clear_challenges()
    clear_ratings()
    return ids
