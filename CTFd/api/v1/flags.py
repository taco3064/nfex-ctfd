from typing import List

from flask import request
from flask_restx import Namespace, Resource
from marshmallow import ValidationError
from sqlalchemy import select

from CTFd.api.v1.helpers.request import validate_args
from CTFd.api.v1.helpers.schemas import sqlalchemy_to_pydantic
from CTFd.api.v1.schemas import APIDetailedSuccessResponse, APIListSuccessResponse
from CTFd.constants import RawEnum
from CTFd.models import Flags, db
from CTFd.plugins.flags import FLAG_CLASSES, get_flag_class
from CTFd.schemas.flags import FlagSchema
from CTFd.utils.decorators import admins_only
from CTFd.utils.helpers.models import build_model_filters

flags_namespace = Namespace("flags", description="Endpoint to retrieve Flags")

FlagModel = sqlalchemy_to_pydantic(Flags)


class FlagDetailedSuccessResponse(APIDetailedSuccessResponse):
    data: FlagModel


class FlagListSuccessResponse(APIListSuccessResponse):
    data: List[FlagModel]


flags_namespace.schema_model(
    "FlagDetailedSuccessResponse", FlagDetailedSuccessResponse.apidoc()
)

flags_namespace.schema_model(
    "FlagListSuccessResponse", FlagListSuccessResponse.apidoc()
)


@flags_namespace.route("")
class FlagList(Resource):
    @admins_only
    @flags_namespace.doc(
        description="Endpoint to list Flag objects in bulk",
        responses={
            200: ("Success", "FlagListSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    @validate_args(
        {
            "challenge_id": (int, None),
            "type": (str, None),
            "content": (str, None),
            "data": (str, None),
            "q": (str, None),
            "field": (
                RawEnum(
                    "FlagFields", {"type": "type", "content": "content", "data": "data"}
                ),
                None,
            ),
        },
        location="query",
    )
    def get(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Flags, query=q, field=field)

        flags = db.session.scalars(
            select(Flags).filter_by(**query_args).where(*filters)
        ).all()
        schema = FlagSchema(many=True)
        response = schema.dump(flags)

        return {"success": True, "data": response}

    @admins_only
    @flags_namespace.doc(
        description="Endpoint to create a Flag object",
        responses={
            200: ("Success", "FlagDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def post(self):
        req = request.get_json()
        schema = FlagSchema()
        try:
            response = schema.load(req, session=db.session)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        # We only want to operate on flag types where are have
        # high confidence a leading/trailing space was not intentional
        if response.type in ("static", "regex"):
            response.content = response.content.strip()

        db.session.add(response)
        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        return {"success": True, "data": response}


@flags_namespace.route("/types")
class FlagTypes(Resource):
    @admins_only
    def get(self):
        response = {}
        for class_id in FLAG_CLASSES:
            flag_class = FLAG_CLASSES.get(class_id)
            response[class_id] = {
                "name": flag_class.name,
                "templates": flag_class.templates,
            }
        return {"success": True, "data": response}


@flags_namespace.route("/types/<type_name>")
class FlagType(Resource):
    @admins_only
    def get(self, type_name):
        flag_class = get_flag_class(type_name)
        response = {"name": flag_class.name, "templates": flag_class.templates}
        return {"success": True, "data": response}


@flags_namespace.route("/<flag_id>")
class Flag(Resource):
    @admins_only
    @flags_namespace.doc(
        description="Endpoint to get a specific Flag object",
        responses={
            200: ("Success", "FlagDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def get(self, flag_id):
        flag = db.first_or_404(select(Flags).filter_by(id=flag_id))
        schema = FlagSchema()
        response = schema.dump(flag)

        response["templates"] = get_flag_class(flag.type).templates

        return {"success": True, "data": response}

    @admins_only
    @flags_namespace.doc(
        description="Endpoint to delete a specific Flag object",
        responses={200: ("Success", "APISimpleSuccessResponse")},
    )
    def delete(self, flag_id):
        flag = db.first_or_404(select(Flags).filter_by(id=flag_id))

        db.session.delete(flag)
        db.session.commit()
        db.session.close()

        return {"success": True}

    @admins_only
    @flags_namespace.doc(
        description="Endpoint to edit a specific Flag object",
        responses={
            200: ("Success", "FlagDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def patch(self, flag_id):
        flag = db.first_or_404(select(Flags).filter_by(id=flag_id))
        schema = FlagSchema()
        req = request.get_json()

        # We only want to operate on flag types where are have
        # high confidence a leading/trailing space was not intentional
        if flag.type in ("static", "regex") and req.get("content"):
            req["content"] = req["content"].strip()

        try:
            response = schema.load(req, session=db.session, instance=flag, partial=True)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        return {"success": True, "data": response}
