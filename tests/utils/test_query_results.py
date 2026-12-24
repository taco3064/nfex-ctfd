"""Results of queries whose rows a joined collection could repeat or change"""

import csv

from sqlalchemy import select

from CTFd.models import Challenges, TeamFieldEntries, Teams, UserFieldEntries, Users
from CTFd.utils.csv import dump_csv
from CTFd.utils.modules import filter_challenges_by_module_access
from CTFd.utils.scores import get_standings, get_team_standings, get_user_standings
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_audience,
    gen_audience_member,
    gen_challenge,
    gen_field,
    gen_module,
    gen_module_audience_access,
    gen_solve,
    gen_team,
    gen_user,
)


def gen_accounts_with_fields(db):
    """Two teams of three members, where every account has two field entries"""
    user_fields = [gen_field(db, name=f"user{i}", type="user") for i in range(2)]
    team_fields = [gen_field(db, name=f"team{i}", type="team") for i in range(2)]
    teams = [
        gen_team(db, name=name, email=f"{name}@examplectf.com", member_count=3)
        for name in ("first", "second")
    ]
    for team in teams:
        for field in team_fields:
            db.session.add(
                TeamFieldEntries(field_id=field.id, team_id=team.id, value="t")
            )
        for member in team.members:
            for field in user_fields:
                db.session.add(
                    UserFieldEntries(field_id=field.id, user_id=member.id, value="u")
                )
    db.session.commit()
    return teams


def read_csv(name):
    return list(csv.reader(dump_csv(name).getvalue().decode("utf-8").splitlines()))


def test_csv_exports_list_each_account_once():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        teams = gen_accounts_with_fields(app.db)
        team_ids = sorted(str(team.id) for team in teams)
        member_ids = sorted(str(m.id) for team in teams for m in team.members)
        # The admin is a user without a team
        user_ids = sorted(str(user_id) for user_id, in app.db.session.query(Users.id))

        for name, expected in (
            ("users", user_ids),
            ("users+fields", user_ids),
            ("users+teams+fields", user_ids),
            ("teams", team_ids),
            ("teams+fields", team_ids),
        ):
            header, *rows = read_csv(name)
            column = header.index("id")
            assert sorted(row[column] for row in rows) == expected, name

        header, *rows = read_csv("teams+members+fields")
        team_column = header.index("id")
        member_column = header.index("member_id")
        assert sorted(row[team_column] for row in rows if row[team_column]) == team_ids
        members = [
            row[member_column]
            for row in rows
            if len(row) > member_column and row[member_column]
        ]
        assert sorted(members) == member_ids
    destroy_ctfd(app)


def test_standings_accept_columns_and_models_as_extra_fields():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        first, second = gen_accounts_with_fields(app.db)
        low = gen_challenge(app.db, value=100).id
        high = gen_challenge(app.db, value=200).id
        low_solver = first.members[0]
        high_solver = second.members[0]
        gen_solve(app.db, low_solver.id, team_id=first.id, challenge_id=low)
        gen_solve(app.db, high_solver.id, team_id=second.id, challenge_id=high)

        for function, model, expected in (
            (get_standings, Teams, [second, first]),
            (get_team_standings, Teams, [second, first]),
            (get_user_standings, Users, [high_solver, low_solver]),
        ):
            rows = function(fields=[model.email, model])
            name = function.__name__
            assert [row.name for row in rows] == [a.name for a in expected], name
            assert [row.email for row in rows] == [a.email for a in expected], name
            assert [getattr(row, model.__name__).id for row in rows] == [
                a.id for a in expected
            ], name
    destroy_ctfd(app)


def test_module_access_filters_old_and_new_style_queries():
    app = create_ctfd()
    with app.app_context():
        member = gen_user(app.db, name="member", email="member@examplectf.com")
        outsider = gen_user(app.db, name="outsider", email="outsider@examplectf.com")
        audience = gen_audience(app.db)
        gen_audience_member(app.db, audience.id, user_id=member.id)
        module = gen_module(app.db)
        gen_module_audience_access(app.db, module.id, audience.id)
        gen_challenge(app.db, name="open")
        restricted = gen_challenge(app.db, name="restricted")
        restricted.modules = [module]
        app.db.session.commit()

        for user, expected in (
            (member, ["open", "restricted"]),
            (outsider, ["open"]),
        ):
            old = filter_challenges_by_module_access(Challenges.query, user)
            new = filter_challenges_by_module_access(select(Challenges), user)
            assert sorted(c.name for c in old.all()) == expected
            assert sorted(c.name for c in app.db.session.scalars(new)) == expected
    destroy_ctfd(app)
