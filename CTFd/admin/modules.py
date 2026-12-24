from flask import render_template, request
from sqlalchemy import select

from CTFd.admin import admin
from CTFd.models import Audiences, Challenges, Modules, db
from CTFd.utils.decorators import admins_only


@admin.route("/admin/modules")
@admins_only
def modules_listing():
    q = request.args.get("q")
    field = request.args.get("field")
    filters = []
    if q and field and Modules.__mapper__.has_property(field):
        filters.append(getattr(Modules, field).like("%{}%".format(q)))

    modules = db.session.scalars(
        select(Modules).where(*filters).order_by(Modules.id.asc())
    ).all()
    return render_template(
        "admin/modules/modules.html", modules=modules, q=q, field=field
    )


@admin.route("/admin/modules/new")
@admins_only
def modules_new():
    return render_template("admin/modules/new.html")


@admin.route("/admin/modules/<int:module_id>")
@admins_only
def modules_detail(module_id):
    module = db.first_or_404(select(Modules).filter_by(id=module_id))

    audiences = db.session.scalars(
        select(Audiences).order_by(Audiences.name.asc())
    ).all()

    challenges = db.session.scalars(
        select(Challenges).order_by(Challenges.category.asc(), Challenges.name.asc())
    ).all()
    challenges.sort(key=lambda c: c not in module.challenges)

    return render_template(
        "admin/modules/module.html",
        module=module,
        audiences=audiences,
        challenges=challenges,
    )
