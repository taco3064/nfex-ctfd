import re

from sqlalchemy import func, select

from CTFd.models import Users
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_challenge,
    gen_fail,
    gen_solve,
    gen_team,
    gen_tracking,
    gen_user,
    login_as_user,
)


def get_statistic(page, label):
    """Returns the number shown next to a label on the statistics page"""
    match = re.search(
        r'<b>(\d+)</b> <small class="text-muted">{}</small>'.format(label), page
    )
    return int(match.group(1))


def test_admin_statistics_numbers_in_users_mode():
    """The statistics page counts accounts, submissions, points and addresses"""
    app = create_ctfd()
    with app.app_context():
        first = gen_user(app.db, name="first", email="first@examplectf.com")
        second = gen_user(app.db, name="second", email="second@examplectf.com")
        visible = gen_challenge(app.db, name="visible_chal", value=100)
        other = gen_challenge(app.db, name="other_chal", value=50)
        gen_challenge(app.db, name="hidden_chal", value=1000, state="hidden")

        gen_solve(app.db, user_id=first.id, challenge_id=visible.id)
        gen_solve(app.db, user_id=second.id, challenge_id=visible.id)
        gen_solve(app.db, user_id=first.id, challenge_id=other.id)
        gen_fail(app.db, user_id=second.id, challenge_id=other.id)

        # Submissions of hidden accounts are not counted
        hidden = gen_user(
            app.db, name="ghost", email="ghost@examplectf.com", hidden=True
        )
        gen_solve(app.db, user_id=hidden.id, challenge_id=visible.id)
        gen_fail(app.db, user_id=hidden.id, challenge_id=visible.id)

        first_id, second_id = first.id, second.id
        admin = login_as_user(app, name="admin", password="password")

        gen_tracking(app.db, user_id=first_id, ip="10.0.0.1")
        gen_tracking(app.db, user_id=second_id, ip="10.0.0.1")
        gen_tracking(app.db, user_id=second_id, ip="10.0.0.2")
        # An address that was not recorded counts as one more distinct value
        gen_tracking(app.db, user_id=first_id, ip=None)

        r = admin.get("/admin/statistics")
        assert r.status_code == 200
        page = r.get_data(as_text=True)

        # The admin, two players and the hidden player
        assert (
            get_statistic(page, "users")
            == app.db.session.scalar(select(func.count()).select_from(Users))
            == 4
        )
        # 10.0.0.1, 10.0.0.2, the missing address and the admin's own address
        assert get_statistic(page, "IPs") == 4
        assert get_statistic(page, "points") == 150
        assert get_statistic(page, "challenges") == 3
        assert "Most Solved: <b>visible_chal</b> (2)" in page
        assert "Least Solved: <b>other_chal</b> (1)" in page
        assert "<b>3</b> right submissions" in page
        assert "<b>1</b> wrong submissions" in page
    destroy_ctfd(app)


def test_admin_statistics_without_challenges():
    """The statistics page shows zero points when there are no challenges"""
    app = create_ctfd()
    with app.app_context():
        admin = login_as_user(app, name="admin", password="password")
        page = admin.get("/admin/statistics").get_data(as_text=True)
        assert get_statistic(page, "points") == 0
        assert get_statistic(page, "challenges") == 0
    destroy_ctfd(app)


def test_admin_statistics_counts_teams():
    """The statistics page counts every team, hidden ones included"""
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        gen_team(app.db, name="one", email="one@examplectf.com")
        gen_team(app.db, name="two", email="two@examplectf.com", hidden=True)

        admin = login_as_user(app, name="admin", password="password")
        page = admin.get("/admin/statistics").get_data(as_text=True)
        assert get_statistic(page, "teams") == 2
    destroy_ctfd(app)
