from flask import request
from flask_restx import Namespace, Resource
from marshmallow import ValidationError
from sqlalchemy import select

from CTFd.api.v1.helpers.request import validate_args
from CTFd.cache import clear_accessible_module_ids
from CTFd.constants import RawEnum
from CTFd.models import AudienceMembers, Audiences, db
from CTFd.schemas.audiences import AudienceMemberSchema, AudienceSchema
from CTFd.utils.decorators import admins_only
from CTFd.utils.helpers.models import build_model_filters

audiences_namespace = Namespace(
    "audiences", description="Endpoint to retrieve Audiences"
)


@audiences_namespace.route("")
class AudienceList(Resource):
    @admins_only
    @validate_args(
        {
            "name": (str, None),
            "type": (str, None),
            "q": (str, None),
            "field": (
                RawEnum(
                    "AudienceFields",
                    {"name": "name", "description": "description"},
                ),
                None,
            ),
        },
        location="query",
    )
    def get(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Audiences, query=q, field=field)

        audiences = db.session.scalars(
            select(Audiences)
            .filter_by(**query_args)
            .where(*filters)
            .order_by(Audiences.id.asc())
        ).all()
        schema = AudienceSchema(many=True)
        response = schema.dump(audiences)
        return {"success": True, "data": response}

    @admins_only
    def post(self):
        req = request.get_json()
        schema = AudienceSchema()
        try:
            response = schema.load(req, session=db.session)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        return {"success": True, "data": response}


@audiences_namespace.route("/<int:audience_id>")
class Audience(Resource):
    @admins_only
    def get(self, audience_id):
        audience = db.first_or_404(select(Audiences).filter_by(id=audience_id))
        schema = AudienceSchema()
        response = schema.dump(audience)
        return {"success": True, "data": response}

    @admins_only
    def patch(self, audience_id):
        audience = db.first_or_404(select(Audiences).filter_by(id=audience_id))
        schema = AudienceSchema()

        req = request.get_json()
        try:
            response = schema.load(req, session=db.session, instance=audience)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.commit()
        response = schema.dump(response)
        db.session.close()
        return {"success": True, "data": response}

    @admins_only
    def delete(self, audience_id):
        audience = db.first_or_404(select(Audiences).filter_by(id=audience_id))
        db.session.delete(audience)
        db.session.commit()
        clear_accessible_module_ids()
        db.session.close()
        return {"success": True}


@audiences_namespace.route("/<int:audience_id>/members")
class AudienceMemberList(Resource):
    @admins_only
    def get(self, audience_id):
        db.first_or_404(select(Audiences).filter_by(id=audience_id))
        members = db.session.scalars(
            select(AudienceMembers).filter_by(audience_id=audience_id)
        ).all()
        schema = AudienceMemberSchema(many=True)
        response = schema.dump(members)
        return {"success": True, "data": response}

    @admins_only
    def post(self, audience_id):
        db.first_or_404(select(Audiences).filter_by(id=audience_id))
        req = request.get_json() or {}
        req["audience_id"] = audience_id
        if not req.get("user_id") and not req.get("team_id"):
            return {
                "success": False,
                "errors": {"": ["Either user_id or team_id is required"]},
            }, 400

        member = db.session.scalars(
            select(AudienceMembers)
            .filter_by(
                audience_id=audience_id,
                user_id=req.get("user_id"),
                team_id=req.get("team_id"),
            )
            .limit(1)
        ).first()
        if member:
            return {
                "success": False,
                "errors": {
                    "": ["This user or team is already a member of this audience"]
                },
            }, 400

        schema = AudienceMemberSchema()
        try:
            response = schema.load(req, session=db.session)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()
        clear_accessible_module_ids()
        response = schema.dump(response)
        db.session.close()
        return {"success": True, "data": response}


@audiences_namespace.route("/<int:audience_id>/members/<int:member_id>")
class AudienceMember(Resource):
    @admins_only
    def delete(self, audience_id, member_id):
        member = db.first_or_404(
            select(AudienceMembers).filter_by(id=member_id, audience_id=audience_id)
        )
        db.session.delete(member)
        db.session.commit()
        clear_accessible_module_ids()
        db.session.close()
        return {"success": True}
