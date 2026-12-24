from flask_restx import Resource
from sqlalchemy import func, select

from CTFd.api.v1.statistics import statistics_namespace
from CTFd.models import Users, db
from CTFd.utils.decorators import admins_only


@statistics_namespace.route("/users")
class UserStatistics(Resource):
    @admins_only
    def get(self):
        registered = db.session.scalar(select(func.count()).select_from(Users))
        confirmed = db.session.scalar(
            select(func.count()).select_from(Users).filter_by(verified=True)
        )
        data = {"registered": registered, "confirmed": confirmed}
        return {"success": True, "data": data}


@statistics_namespace.route("/users/<column>")
class UserPropertyCounts(Resource):
    @admins_only
    def get(self, column):
        if column in Users.__table__.columns.keys():
            prop = getattr(Users, column)
            data = db.session.execute(
                select(prop, func.count(prop)).group_by(prop)
            ).all()
            return {"success": True, "data": dict(data)}
        else:
            return {"success": False, "message": "That could not be found"}, 404
