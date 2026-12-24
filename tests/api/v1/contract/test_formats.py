"""The pagination metadata of the paged lists and the exact form of times"""

from datetime import datetime

from sqlalchemy import select

from CTFd.cache import clear_challenges, clear_ratings, clear_standings
from CTFd.models import Solves, db
from tests.api.v1.contract.shapes import create_contract_ctfd
from tests.helpers import destroy_ctfd, gen_fail, gen_rating, gen_solve


def pagination(page, next, prev, pages, per_page, total):
    return {
        "page": page,
        "next": next,
        "prev": prev,
        "pages": pages,
        "per_page": per_page,
        "total": total,
    }


def meta(client, url):
    r = client.get("/api/v1/" + url)
    assert r.status_code == 200, url
    return r.get_json()["meta"]


def test_pagination():
    app, ids, clients = create_contract_ctfd("users")
    with app.app_context():
        # The data holds four submissions, and a fifth leaves the last page short
        gen_fail(app.db, user_id=ids["plain"], challenge_id=ids["challenge"])
        admin = clients["admin"]

        pages = {
            "1": pagination(1, 2, None, 3, 2, 5),
            "2": pagination(2, 3, 1, 3, 2, 5),
            "3": pagination(3, None, 2, 3, 2, 5),
            "9": pagination(9, None, 8, 3, 2, 5),
            "a": pagination(1, 2, None, 3, 2, 5),
        }
        for page, expected in pages.items():
            url = "submissions?per_page=2&page=" + page
            assert meta(admin, url) == {"pagination": expected}, url
        assert meta(admin, "submissions") == {
            "pagination": pagination(1, None, None, 1, 20, 5)
        }
        assert meta(admin, "comments") == {
            "pagination": pagination(1, None, None, 1, 20, 1)
        }

        # The account lists have a fixed page size that the query does not change.
        # Only the player and the other scorer are listed.
        assert meta(clients["visitor"], "users?per_page=1") == {
            "pagination": pagination(1, None, None, 1, 50, 2)
        }

        # The ratings list adds a summary of all ratings to the pagination
        gen_rating(app.db, ids["plain"], ids["challenge"], value=-1)
        url = "challenges/{}/ratings".format(ids["challenge"])
        summary = {"up": 1, "down": 1, "count": 2}
        assert meta(admin, url) == {
            "pagination": pagination(1, None, None, 1, 20, 2),
            "summary": summary,
        }
        assert meta(admin, url + "?per_page=1&page=2") == {
            "pagination": pagination(2, None, 1, 2, 1, 2),
            "summary": summary,
        }
    destroy_ctfd(app)


def test_account_list_page_size_in_teams_mode():
    app, ids, clients = create_contract_ctfd("teams")
    with app.app_context():
        assert meta(clients["visitor"], "teams?per_page=1") == {
            "pagination": pagination(1, None, None, 1, 50, 2)
        }
    destroy_ctfd(app)


def test_time_formats():
    app, ids, clients = create_contract_ctfd("users")
    with app.app_context():
        admin, player = clients["admin"], clients["player"]
        other = gen_solve(
            app.db, user_id=ids["plain"], challenge_id=ids["challenge"]
        ).id
        stored = {
            ids["solve"]: datetime(2017, 10, 5, 3, 4, 5),
            other: datetime(2017, 10, 5, 3, 4, 6, 123456),
        }
        for solve_id, date in stored.items():
            db.session.scalars(
                select(Solves).filter_by(id=solve_id).limit(1)
            ).first().date = date
        db.session.commit()
        clear_standings()
        clear_challenges()

        # Schema output names the zone as an offset, and microseconds appear only
        # when they are not zero
        for solve_id, date in (
            (ids["solve"], "2017-10-05T03:04:05+00:00"),
            (other, "2017-10-05T03:04:06.123456+00:00"),
        ):
            data = admin.get("/api/v1/submissions/{}".format(solve_id)).get_json()
            assert data["data"]["date"] == date

        # Hand-built answers name the same times with a Z
        url = "/api/v1/challenges/{}/solves".format(ids["challenge"])
        data = player.get(url).get_json()["data"]
        assert [solve["date"] for solve in data] == [
            "2017-10-05T03:04:05Z",
            "2017-10-05T03:04:06.123456Z",
        ]
        data = player.get("/api/v1/scoreboard/top/10").get_json()["data"]
        dates = {
            solve["date"]
            for account in data.values()
            for solve in account["solves"]
            if solve["challenge_id"] is not None
        }
        assert dates == {"2017-10-05T03:04:05Z", "2017-10-05T03:04:06.123456Z"}

        # A present difference from the documented format of UTC ISO 8601: the
        # scheduled time of a challenge says nothing about its time zone
        url = "/api/v1/challenges/{}".format(ids["challenge"])
        data = admin.get(url).get_json()["data"]
        assert data["scheduled_at"] == "2017-01-02T03:04:05"

        # The same rating time has both forms
        clear_ratings()
        url = "/api/v1/challenges/{}/ratings".format(ids["challenge"])
        r = player.put(url, json={"value": 1, "review": "review"})
        assert r.status_code == 200
        written = r.get_json()["data"]
        listed = {row["id"]: row for row in admin.get(url).get_json()["data"]}
        assert written["date"].endswith("Z")
        assert listed[written["id"]]["date"] == written["date"][:-1] + "+00:00"
    destroy_ctfd(app)
