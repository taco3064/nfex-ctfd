import re

import pytest
from sqlalchemy import func, select

from CTFd.models import Teams, Users
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_audience,
    gen_challenge,
    gen_fail,
    gen_module,
    gen_solve,
    gen_team,
    gen_tracking,
    gen_user,
    login_as_user,
)


def get_names(page, prefix):
    """Returns the numbered account names found in a page, in the order shown"""
    rows = "".join(re.findall(r"<tbody>.*?</tbody>", page, re.S))
    return list(dict.fromkeys(re.findall(prefix + r"-\d{3}", rows)))


def get_page_numbers(page):
    """Returns the page numbers offered by the page selector"""
    selector = re.search(r'<select class="page-select">(.*?)</select>', page, re.S)
    return [int(n) for n in re.findall(r">(\d+)</option>", selector.group(1))]


def check_pages(client, url, prefix, total, page_two):
    """Checks a search over more than 50 accounts, page by page"""
    r = client.get(url + "&page=2")
    assert r.status_code == 200
    page = r.get_data(as_text=True)
    assert "Page 2 of {} results".format(total) in page
    assert get_page_numbers(page) == [1, 2]
    assert get_names(page, prefix) == page_two

    r = client.get(url + "&page=3")
    assert r.status_code == 200
    page = r.get_data(as_text=True)
    assert "Page 3 of {} results".format(total) in page
    assert get_names(page, prefix) == []


def test_long_user_lists_are_paged():
    """Admins and players page through more than 50 users"""
    app = create_ctfd()
    with app.app_context():
        for i in range(55):
            gen_user(
                app.db,
                name="player-{:03d}".format(i),
                email="user{}@examplectf.com".format(i),
            )
        gen_user(app.db, name="player-900", email="hidden@examplectf.com", hidden=True)
        gen_user(app.db, name="player-901", email="banned@examplectf.com", banned=True)

        admin = login_as_user(app, name="admin", password="password")
        # Admins also see the hidden and the banned user
        check_pages(
            admin,
            "/admin/users?field=name&q=player",
            "player",
            57,
            ["player-{:03d}".format(i) for i in range(50, 55)]
            + ["player-900", "player-901"],
        )

        player = login_as_user(app, name="player-000", password="password")
        check_pages(
            player,
            "/users?field=name&q=player",
            "player",
            55,
            ["player-{:03d}".format(i) for i in range(50, 55)],
        )
    destroy_ctfd(app)


def test_long_team_lists_are_paged():
    """Admins and players page through more than 50 teams"""
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        for i in range(55):
            gen_team(
                app.db,
                name="squad-{:03d}".format(i),
                email="team{}@examplectf.com".format(i),
                member_count=1,
            )
        gen_team(
            app.db,
            name="squad-900",
            email="hidden@examplectf.com",
            member_count=1,
            hidden=True,
        )
        assert app.db.session.scalar(select(func.count()).select_from(Teams)) == 56

        admin = login_as_user(app, name="admin", password="password")
        check_pages(
            admin,
            "/admin/teams?field=name&q=squad",
            "squad",
            56,
            ["squad-{:03d}".format(i) for i in range(50, 55)] + ["squad-900"],
        )
        member = app.db.session.scalars(
            select(Users).filter_by(team_id=1).limit(1)
        ).first()
        player = login_as_user(app, name=member.name, password="password")
        check_pages(
            player,
            "/teams?field=name&q=squad",
            "squad",
            55,
            ["squad-{:03d}".format(i) for i in range(50, 55)],
        )
    destroy_ctfd(app)


def test_admin_user_search_by_ip():
    """A user with two matching addresses is listed once but counted twice"""
    app = create_ctfd()
    with app.app_context():
        user = gen_user(app.db, name="player-000", email="user@examplectf.com")
        gen_tracking(app.db, user_id=user.id, ip="10.1.1.1")
        gen_tracking(app.db, user_id=user.id, ip="10.1.1.2")

        admin = login_as_user(app, name="admin", password="password")
        r = admin.get("/admin/users?field=ip&q=10.1.1")
        assert r.status_code == 200
        page = r.get_data(as_text=True)
        assert "Page 1 of 2 results" in page
        assert page.count('data-href="/admin/users/') == 1
        assert get_names(page, "player") == ["player-000"]
    destroy_ctfd(app)


def test_admin_submissions_by_type_and_challenge_name():
    """The submissions list combines the type with a search by challenge name"""
    app = create_ctfd()
    with app.app_context():
        wanted = gen_challenge(app.db, name="wanted_chal")
        other = gen_challenge(app.db, name="other_chal")
        user = gen_user(app.db, name="player-000", email="user@examplectf.com")
        gen_solve(
            app.db, user_id=user.id, challenge_id=wanted.id, provided="right_wanted"
        )
        gen_fail(
            app.db, user_id=user.id, challenge_id=wanted.id, provided="wrong_wanted"
        )
        gen_solve(
            app.db, user_id=user.id, challenge_id=other.id, provided="right_other"
        )

        admin = login_as_user(app, name="admin", password="password")
        r = admin.get("/admin/submissions/correct?field=challenge_name&q=wanted")
        assert r.status_code == 200
        page = r.get_data(as_text=True)
        assert "Page 1 of 1 results" in page
        assert "right_wanted" in page
        assert "wrong_wanted" not in page
        assert "right_other" not in page
    destroy_ctfd(app)


@pytest.mark.parametrize("user_mode", ["users", "teams"])
def test_admin_detail_pages_of_unknown_ids(user_mode):
    """An unknown id on an admin detail page gives 404"""
    app = create_ctfd(user_mode=user_mode)
    with app.app_context():
        gen_challenge(app.db)
        gen_audience(app.db)
        gen_module(app.db)

        admin = login_as_user(app, name="admin", password="password")
        names = ["users", "challenges", "modules", "audiences", "pages"]
        if user_mode == "teams":
            names.append("teams")
        for name in names:
            assert admin.get("/admin/{}/999".format(name)).status_code == 404, name
    destroy_ctfd(app)
