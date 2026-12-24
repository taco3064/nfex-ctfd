from typing import List

from flask import request
from flask_restx import Namespace, Resource
from marshmallow import ValidationError
from sqlalchemy import select

from CTFd.api.v1.helpers.request import validate_args
from CTFd.api.v1.helpers.schemas import sqlalchemy_to_pydantic
from CTFd.api.v1.schemas import APIDetailedSuccessResponse, APIListSuccessResponse
from CTFd.cache import clear_challenges, clear_config, clear_standings
from CTFd.constants import RawEnum
from CTFd.models import Configs, Fields, db
from CTFd.schemas.config import ConfigSchema
from CTFd.schemas.fields import FieldSchema
from CTFd.utils import set_config
from CTFd.utils.decorators import admins_only
from CTFd.utils.helpers.models import build_model_filters

configs_namespace = Namespace("configs", description="Endpoint to retrieve Configs")

ConfigModel = sqlalchemy_to_pydantic(Configs)


class ConfigDetailedSuccessResponse(APIDetailedSuccessResponse):
    data: ConfigModel


class ConfigListSuccessResponse(APIListSuccessResponse):
    data: List[ConfigModel]


configs_namespace.schema_model(
    "ConfigDetailedSuccessResponse", ConfigDetailedSuccessResponse.apidoc()
)

configs_namespace.schema_model(
    "ConfigListSuccessResponse", ConfigListSuccessResponse.apidoc()
)


@configs_namespace.route("")
class ConfigList(Resource):
    @admins_only
    @configs_namespace.doc(
        description="Endpoint to get Config objects in bulk",
        responses={
            200: ("Success", "ConfigListSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    @validate_args(
        {
            "key": (str, None),
            "value": (str, None),
            "q": (str, None),
            "field": (RawEnum("ConfigFields", {"key": "key", "value": "value"}), None),
        },
        location="query",
    )
    def get(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Configs, query=q, field=field)

        configs = db.session.scalars(
            select(Configs).filter_by(**query_args).where(*filters)
        ).all()
        schema = ConfigSchema(many=True)
        response = schema.dump(configs)

        return {"success": True, "data": response}

    @admins_only
    @configs_namespace.doc(
        description="Endpoint to get create a Config object",
        responses={
            200: ("Success", "ConfigDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def post(self):
        req = request.get_json()
        schema = ConfigSchema()
        try:
            response = schema.load(req)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        clear_config()
        clear_standings()
        clear_challenges()

        return {"success": True, "data": response}

    @admins_only
    @configs_namespace.doc(
        description="Endpoint to get patch Config objects in bulk",
        responses={200: ("Success", "APISimpleSuccessResponse")},
    )
    def patch(self):
        req = request.get_json()
        schema = ConfigSchema()

        for key, value in req.items():
            try:
                schema.load({"key": key, "value": value})
            except ValidationError as err:
                return {"success": False, "errors": err.messages}, 400
            set_config(key=key, value=value)

        clear_config()
        clear_standings()
        clear_challenges()

        return {"success": True}


@configs_namespace.route("/<config_key>")
class Config(Resource):
    @admins_only
    @configs_namespace.doc(
        description="Endpoint to get a specific Config object",
        responses={
            200: ("Success", "ConfigDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def get(self, config_key):
        config = db.first_or_404(select(Configs).filter_by(key=config_key))
        schema = ConfigSchema()
        response = schema.dump(config)
        return {"success": True, "data": response}

    @admins_only
    @configs_namespace.doc(
        description="Endpoint to edit a specific Config object",
        responses={
            200: ("Success", "ConfigDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def patch(self, config_key):
        config = db.session.scalars(
            select(Configs).filter_by(key=config_key).limit(1)
        ).first()
        data = request.get_json()
        if config:
            schema = ConfigSchema(instance=config, partial=True)
        else:
            schema = ConfigSchema()
            data["key"] = config_key

        try:
            response = schema.load(data)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        clear_config()
        clear_standings()
        clear_challenges()

        return {"success": True, "data": response}

    @admins_only
    @configs_namespace.doc(
        description="Endpoint to delete a Config object",
        responses={200: ("Success", "APISimpleSuccessResponse")},
    )
    def delete(self, config_key):
        config = db.first_or_404(select(Configs).filter_by(key=config_key))

        db.session.delete(config)
        db.session.commit()
        db.session.close()

        clear_config()
        clear_standings()
        clear_challenges()

        return {"success": True}


@configs_namespace.route("/fields")
class FieldList(Resource):
    @admins_only
    @validate_args(
        {
            "type": (str, None),
            "q": (str, None),
            "field": (RawEnum("FieldFields", {"description": "description"}), None),
        },
        location="query",
    )
    def get(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Fields, query=q, field=field)

        fields = db.session.scalars(
            select(Fields).filter_by(**query_args).where(*filters)
        ).all()
        schema = FieldSchema(many=True)

        response = schema.dump(fields)

        return {"success": True, "data": response}

    @admins_only
    def post(self):
        req = request.get_json()
        schema = FieldSchema()
        try:
            response = schema.load(req, session=db.session)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        return {"success": True, "data": response}


@configs_namespace.route("/fields/<field_id>")
class Field(Resource):
    @admins_only
    def get(self, field_id):
        field = db.first_or_404(select(Fields).filter_by(id=field_id))
        schema = FieldSchema()

        response = schema.dump(field)

        return {"success": True, "data": response}

    @admins_only
    def patch(self, field_id):
        field = db.first_or_404(select(Fields).filter_by(id=field_id))
        schema = FieldSchema()

        req = request.get_json()

        try:
            response = schema.load(req, session=db.session, instance=field)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.commit()

        response = schema.dump(response)
        db.session.close()

        return {"success": True, "data": response}

    @admins_only
    def delete(self, field_id):
        field = db.first_or_404(select(Fields).filter_by(id=field_id))
        db.session.delete(field)
        db.session.commit()
        db.session.close()

        return {"success": True}
