from flask_restx import Resource
from sqlalchemy import func, select

from CTFd.api.v1.statistics import statistics_namespace
from CTFd.models import Teams, db
from CTFd.utils.decorators import admins_only


@statistics_namespace.route("/teams")
class TeamStatistics(Resource):
    @admins_only
    def get(self):
        registered = db.session.scalar(select(func.count()).select_from(Teams))
        data = {"registered": registered}
        return {"success": True, "data": data}
