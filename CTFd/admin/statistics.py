from flask import render_template
from sqlalchemy import func, select

from CTFd.admin import admin
from CTFd.models import Challenges, Fails, Solves, Teams, Tracking, Users, db
from CTFd.utils.decorators import admins_only
from CTFd.utils.modes import get_model
from CTFd.utils.updates import update_check


@admin.route("/admin/statistics", methods=["GET"])
@admins_only
def statistics():
    update_check()

    Model = get_model()

    teams_registered = db.session.scalar(select(func.count()).select_from(Teams))
    users_registered = db.session.scalar(select(func.count()).select_from(Users))

    wrong_count = db.session.scalar(
        select(func.count())
        .select_from(Fails)
        .join(Model, Fails.account_id == Model.id)
        .where(Model.banned == False, Model.hidden == False)
    )

    solve_count = db.session.scalar(
        select(func.count())
        .select_from(Solves)
        .join(Model, Solves.account_id == Model.id)
        .where(Model.banned == False, Model.hidden == False)
    )

    challenge_count = db.session.scalar(select(func.count()).select_from(Challenges))

    total_points = (
        db.session.scalar(
            select(func.sum(Challenges.value)).where(Challenges.state == "visible")
        )
        or 0
    )

    ip_count = db.session.scalar(
        select(func.count()).select_from(select(Tracking.ip).distinct().subquery())
    )

    solves_sub = (
        select(Solves.challenge_id, func.count(Solves.challenge_id).label("solves_cnt"))
        .join(Model, Solves.account_id == Model.id)
        .where(Model.banned == False, Model.hidden == False)
        .group_by(Solves.challenge_id)
        .subquery()
    )

    solves = db.session.execute(
        select(
            solves_sub.columns.challenge_id,
            solves_sub.columns.solves_cnt,
            Challenges.name,
        ).join(Challenges, solves_sub.columns.challenge_id == Challenges.id)
    ).all()

    solve_data = {}
    for _chal, count, name in solves:
        solve_data[name] = count

    most_solved = None
    least_solved = None
    if len(solve_data):
        most_solved = max(solve_data, key=solve_data.get)
        least_solved = min(solve_data, key=solve_data.get)

    db.session.close()

    return render_template(
        "admin/statistics.html",
        user_count=users_registered,
        team_count=teams_registered,
        ip_count=ip_count,
        wrong_count=wrong_count,
        solve_count=solve_count,
        challenge_count=challenge_count,
        total_points=total_points,
        solve_data=solve_data,
        most_solved=most_solved,
        least_solved=least_solved,
    )
