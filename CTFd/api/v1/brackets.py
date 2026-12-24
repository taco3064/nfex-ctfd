from flask import request
from flask_restx import Namespace, Resource
from marshmallow import ValidationError
from sqlalchemy import select

from CTFd.api.v1.helpers.request import validate_args
from CTFd.constants import RawEnum
from CTFd.models import Brackets, db
from CTFd.schemas.brackets import BracketSchema
from CTFd.utils.decorators import admins_only
from CTFd.utils.helpers.models import build_model_filters

brackets_namespace = Namespace("brackets", description="Endpoint to retrieve Brackets")


@brackets_namespace.route("")
class BracketList(Resource):
    @validate_args(
        {
            "name": (str, None),
            "description": (str, None),
            "type": (str, None),
            "q": (str, None),
            "field": (
                RawEnum(
                    "BracketFields",
                    {"name": "name", "description": "description", "type": "type"},
                ),
                None,
            ),
        },
        location="query",
    )
    def get(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Brackets, query=q, field=field)

        brackets = db.session.scalars(
            select(Brackets).filter_by(**query_args).where(*filters)
        ).all()
        schema = BracketSchema(many=True)
        response = schema.dump(brackets)
        return {"success": True, "data": response}

    @admins_only
    def post(self):
        req = request.get_json()
        schema = BracketSchema()
        try:
            response = schema.load(req, session=db.session)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        return {"success": True, "data": response}


@brackets_namespace.route("/<int:bracket_id>")
class Bracket(Resource):
    @admins_only
    def patch(self, bracket_id):
        bracket = db.first_or_404(select(Brackets).filter_by(id=bracket_id))
        schema = BracketSchema()

        req = request.get_json()

        try:
            response = schema.load(req, session=db.session, instance=bracket)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        return {"success": True, "data": response}

    @admins_only
    def delete(self, bracket_id):
        bracket = db.first_or_404(select(Brackets).filter_by(id=bracket_id))
        db.session.delete(bracket)
        db.session.commit()
        db.session.close()

        return {"success": True}
