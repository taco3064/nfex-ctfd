from typing import List

from flask import request
from flask_restx import Namespace, Resource
from marshmallow import ValidationError
from sqlalchemy import select

from CTFd.api.v1.helpers.request import validate_args
from CTFd.api.v1.helpers.schemas import sqlalchemy_to_pydantic
from CTFd.api.v1.schemas import APIDetailedSuccessResponse, APIListSuccessResponse
from CTFd.cache import clear_challenges
from CTFd.constants import RawEnum
from CTFd.models import Tags, db
from CTFd.schemas.tags import TagSchema
from CTFd.utils.decorators import admins_only
from CTFd.utils.helpers.models import build_model_filters

tags_namespace = Namespace("tags", description="Endpoint to retrieve Tags")

TagModel = sqlalchemy_to_pydantic(Tags)


class TagDetailedSuccessResponse(APIDetailedSuccessResponse):
    data: TagModel


class TagListSuccessResponse(APIListSuccessResponse):
    data: List[TagModel]


tags_namespace.schema_model(
    "TagDetailedSuccessResponse", TagDetailedSuccessResponse.apidoc()
)

tags_namespace.schema_model("TagListSuccessResponse", TagListSuccessResponse.apidoc())


@tags_namespace.route("")
class TagList(Resource):
    @admins_only
    @tags_namespace.doc(
        description="Endpoint to list Tag objects in bulk",
        responses={
            200: ("Success", "TagListSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    @validate_args(
        {
            "challenge_id": (int, None),
            "value": (str, None),
            "q": (str, None),
            "field": (
                RawEnum(
                    "TagFields", {"challenge_id": "challenge_id", "value": "value"}
                ),
                None,
            ),
        },
        location="query",
    )
    def get(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Tags, query=q, field=field)

        tags = db.session.scalars(
            select(Tags).filter_by(**query_args).where(*filters)
        ).all()
        schema = TagSchema(many=True)
        response = schema.dump(tags)

        return {"success": True, "data": response}

    @admins_only
    @tags_namespace.doc(
        description="Endpoint to create a Tag object",
        responses={
            200: ("Success", "TagDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def post(self):
        req = request.get_json()
        schema = TagSchema()
        try:
            response = schema.load(req, session=db.session)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        clear_challenges()

        return {"success": True, "data": response}


@tags_namespace.route("/<tag_id>")
@tags_namespace.param("tag_id", "A Tag ID")
class Tag(Resource):
    @admins_only
    @tags_namespace.doc(
        description="Endpoint to get a specific Tag object",
        responses={
            200: ("Success", "TagDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def get(self, tag_id):
        tag = db.first_or_404(select(Tags).filter_by(id=tag_id))

        response = TagSchema().dump(tag)

        return {"success": True, "data": response}

    @admins_only
    @tags_namespace.doc(
        description="Endpoint to edit a specific Tag object",
        responses={
            200: ("Success", "TagDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def patch(self, tag_id):
        tag = db.first_or_404(select(Tags).filter_by(id=tag_id))
        schema = TagSchema()
        req = request.get_json()

        try:
            response = schema.load(req, session=db.session, instance=tag)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        clear_challenges()

        return {"success": True, "data": response}

    @admins_only
    @tags_namespace.doc(
        description="Endpoint to delete a specific Tag object",
        responses={200: ("Success", "APISimpleSuccessResponse")},
    )
    def delete(self, tag_id):
        tag = db.first_or_404(select(Tags).filter_by(id=tag_id))
        db.session.delete(tag)
        db.session.commit()
        db.session.close()

        clear_challenges()

        return {"success": True}
