"""Scoreboard order, ties, freeze time, brackets, and hidden and banned accounts"""

import datetime
import re

import pytest

from CTFd.cache import clear_standings
from CTFd.models import Brackets
from CTFd.utils import set_config
from CTFd.utils.scores import get_standings, get_team_standings
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_award,
    gen_challenge,
    gen_solve,
    gen_team,
    gen_user,
    get_scores,
    login_as_user,
)


def at(hour):
    return datetime.datetime(2020, 1, 1, hour)


# 2020-01-01 04:00 UTC as a timestamp
FREEZE = int(at(4).replace(tzinfo=datetime.timezone.utc).timestamp())

# In the order they are stored, which breaks ties between equal times
SOLVES = [
    ("alice", 100, 1),
    ("carol", 100, 1),
    ("erin", 100, 1),
    ("dave", 100, 1),
    ("frank", 100, 1),
    ("bob", 100, 2),
    ("bob", 50, 4),
    ("alice", 50, 5),
    ("bob", 0, 7),
]
AWARDS = [
    ("hidden", 200, 1),
    ("banned", 200, 1),
    ("frank", -10, 2),
    ("carol", 50, 6),
]
NAMES = ["bob", "alice", "carol", "dave", "erin", "frank", "hidden", "banned"]

PLAYERS_SEE = [
    ("bob", 150),
    ("alice", 150),
    ("carol", 150),
    ("erin", 100),
    ("dave", 100),
    ("frank", 90),
]
ADMINS_SEE = [("hidden", 200), ("banned", 200)] + PLAYERS_SEE
FROZEN = [
    ("alice", 100),
    ("carol", 100),
    ("erin", 100),
    ("dave", 100),
    ("bob", 100),
    ("frank", 90),
]


def populate(app, teams_mode):
    """
    Create the accounts and what they scored. In teams mode every account is a
    team, and bob's team has two members who share its solves.
    """
    db = app.db
    bracket = Brackets(name="Students", type="teams" if teams_mode else "users")
    db.session.add(bracket)
    db.session.commit()

    scorers = {}
    accounts = {}
    for name in NAMES:
        kwargs = {
            "hidden": name == "hidden",
            "banned": name == "banned",
            "bracket_id": bracket.id if name in ("bob", "erin") else None,
        }
        email = f"{name}@fixture.example"
        if teams_mode:
            team = gen_team(db, name=name, email=email, member_count=0, **kwargs)
            members = [f"{name}-1", f"{name}-2"] if name == "bob" else [f"{name}-1"]
            users = [
                gen_user(db, name=m, email=f"{m}@fixture.example", team_id=team.id)
                for m in members
            ]
            accounts[name] = team.id
            scorers[name] = [(user.id, team.id) for user in users]
        else:
            user = gen_user(db, name=name, email=email, **kwargs)
            accounts[name] = user.id
            scorers[name] = [(user.id, None)]

    challenges = {
        value: gen_challenge(db, name=f"worth {value}", value=value).id
        for value in (100, 50, 0)
    }
    for name, value, hour in SOLVES:
        # bob-2 solves the 50 point challenge in teams mode
        user_id, team_id = scorers[name][-1 if value == 50 else 0]
        solve = gen_solve(
            db, user_id=user_id, team_id=team_id, challenge_id=challenges[value]
        )
        solve.date = at(hour)
        db.session.commit()
    for name, value, hour in AWARDS:
        user_id, team_id = scorers[name][0]
        award = gen_award(db, user_id=user_id, team_id=team_id, value=value)
        award.date = at(hour)
        db.session.commit()
    clear_standings()
    return bracket.id, accounts


def names_and_scores(entries):
    return [(entry.name, int(entry.score)) for entry in entries]


def assert_scoreboard(app, mode, bracket_id, accounts, public, admins, bracket):
    """What players get from the API and what admins get from the admin panel"""
    player = login_as_user(
        app, name="alice-1" if mode == "teams" else "alice", password="password"
    )
    scores = get_scores(player)
    assert [(e["name"], e["score"]) for e in scores] == public
    assert [e["pos"] for e in scores] == list(range(1, len(public) + 1))

    r = player.get(f"/api/v1/scoreboard/top/10?bracket_id={bracket_id}")
    top = r.get_json()["data"]
    assert [
        (top[str(i)]["name"], top[str(i)]["score"]) for i in range(1, len(top) + 1)
    ] == bracket

    assert names_and_scores(get_standings(admin=True)) == admins
    admin = login_as_user(app, name="admin", password="password")
    page = admin.get("/admin/scoreboard").get_data(as_text=True)
    # Teams mode adds a second table, of users
    table = page.split('id="user-standings"')[0]
    listed = [int(i) for i in re.findall(r'data-account-id="(\d+)"', table)]
    assert listed == [accounts[name] for name, _ in admins]
    return scores


@pytest.mark.parametrize("mode", ["users", "teams"])
def test_standings_order_ties_freeze_and_brackets(mode):
    app = create_ctfd(user_mode=mode)
    try:
        with app.app_context():
            bracket_id, accounts = populate(app, teams_mode=mode == "teams")

            scores = assert_scoreboard(
                app,
                mode,
                bracket_id,
                accounts,
                public=PLAYERS_SEE,
                admins=ADMINS_SEE,
                bracket=[("bob", 150), ("erin", 100)],
            )
            if mode == "teams":
                assert names_and_scores(get_team_standings()) == PLAYERS_SEE
                assert names_and_scores(get_team_standings(admin=True)) == ADMINS_SEE
                members = {
                    member["name"]: member["score"]
                    for entry in scores
                    for member in entry["members"]
                }
                assert members == {
                    "bob-1": 100,
                    "bob-2": 50,
                    "alice-1": 150,
                    "carol-1": 150,
                    "erin-1": 100,
                    "dave-1": 100,
                    "frank-1": 90,
                }

            set_config("freeze", FREEZE)
            clear_standings()
            # A solve at the freeze time itself does not count
            assert_scoreboard(
                app,
                mode,
                bracket_id,
                accounts,
                public=FROZEN,
                admins=ADMINS_SEE,
                bracket=[("erin", 100), ("bob", 100)],
            )
            if mode == "teams":
                assert names_and_scores(get_team_standings()) == FROZEN
    finally:
        destroy_ctfd(app)
