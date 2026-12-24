from flask import render_template
from sqlalchemy import select

from CTFd.admin import admin
from CTFd.models import Notifications, db
from CTFd.utils.decorators import admins_only


@admin.route("/admin/notifications")
@admins_only
def notifications():
    notifs = db.session.scalars(
        select(Notifications).order_by(Notifications.id.desc())
    ).all()
    return render_template("admin/notifications.html", notifications=notifs)
