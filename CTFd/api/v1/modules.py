from flask import request
from flask_restx import Namespace, Resource
from marshmallow import ValidationError

from CTFd.api.v1.helpers.request import validate_args
from CTFd.cache import clear_accessible_module_ids, clear_challenges
from CTFd.constants import RawEnum
from CTFd.models import (
    Challenges,
    ModuleAudienceAccess,
    ModuleChallenges,
    Modules,
    db,
)
from CTFd.schemas.modules import (
    ModuleAudienceAccessSchema,
    ModuleChallengeSchema,
    ModuleSchema,
)
from CTFd.utils.decorators import admins_only
from CTFd.utils.helpers.models import build_model_filters

modules_namespace = Namespace("modules", description="Endpoint to retrieve Modules")


@modules_namespace.route("")
class ModuleList(Resource):
    @admins_only
    @validate_args(
        {
            "name": (str, None),
            "q": (str, None),
            "field": (
                RawEnum(
                    "ModuleFields",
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
        filters = build_model_filters(model=Modules, query=q, field=field)

        modules = (
            Modules.query.filter_by(**query_args)
            .filter(*filters)
            .order_by(Modules.id.asc())
            .all()
        )
        schema = ModuleSchema(many=True)
        response = schema.dump(modules)
        return {"success": True, "data": response}

    @admins_only
    def post(self):
        req = request.get_json()
        schema = ModuleSchema()
        try:
            response = schema.load(req, session=db.session)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(response)
        db.session.commit()
        response = schema.dump(response)
        db.session.close()
        return {"success": True, "data": response}


@modules_namespace.route("/<int:module_id>")
class Module(Resource):
    @admins_only
    def get(self, module_id):
        module = Modules.query.filter_by(id=module_id).first_or_404()
        schema = ModuleSchema()
        response = schema.dump(module)
        return {"success": True, "data": response}

    @admins_only
    def patch(self, module_id):
        module = Modules.query.filter_by(id=module_id).first_or_404()
        schema = ModuleSchema()
        req = request.get_json()
        try:
            response = schema.load(req, session=db.session, instance=module)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.commit()
        response = schema.dump(response)
        db.session.close()
        clear_challenges()
        return {"success": True, "data": response}

    @admins_only
    def delete(self, module_id):
        module = Modules.query.filter_by(id=module_id).first_or_404()
        db.session.delete(module)
        db.session.commit()
        clear_accessible_module_ids()
        clear_challenges()
        db.session.close()
        return {"success": True}


@modules_namespace.route("/<int:module_id>/challenges")
class ModuleChallengeList(Resource):
    @admins_only
    def get(self, module_id):
        Modules.query.filter_by(id=module_id).first_or_404()
        challenges = Challenges.query.filter(
            Challenges.modules.any(Modules.id == module_id)
        ).all()
        schema = ModuleChallengeSchema(many=True)
        response = schema.dump(challenges)
        return {"success": True, "data": response}

    @admins_only
    def post(self, module_id):
        Modules.query.filter_by(id=module_id).first_or_404()
        req = request.get_json() or {}
        challenge_id = req.get("challenge_id")
        if not challenge_id:
            return {
                "success": False,
                "errors": {"challenge_id": ["challenge_id is required"]},
            }, 400

        challenge = Challenges.query.filter_by(id=challenge_id).first_or_404()
        link = ModuleChallenges.query.filter_by(
            module_id=module_id, challenge_id=challenge.id
        ).first()
        if link is None:
            db.session.add(
                ModuleChallenges(module_id=module_id, challenge_id=challenge.id)
            )
            db.session.commit()
        clear_challenges()

        schema = ModuleChallengeSchema()
        response = schema.dump(challenge)
        db.session.close()
        return {"success": True, "data": response}


@modules_namespace.route("/<int:module_id>/challenges/<int:challenge_id>")
class ModuleChallengeItem(Resource):
    @admins_only
    def delete(self, module_id, challenge_id):
        link = ModuleChallenges.query.filter_by(
            module_id=module_id, challenge_id=challenge_id
        ).first_or_404()
        db.session.delete(link)
        db.session.commit()
        clear_challenges()
        db.session.close()
        return {"success": True}


@modules_namespace.route("/<int:module_id>/audiences")
class ModuleAudienceAccessList(Resource):
    @admins_only
    def get(self, module_id):
        Modules.query.filter_by(id=module_id).first_or_404()
        links = ModuleAudienceAccess.query.filter_by(module_id=module_id).all()
        schema = ModuleAudienceAccessSchema(many=True)
        response = schema.dump(links)
        return {"success": True, "data": response}

    @admins_only
    def post(self, module_id):
        Modules.query.filter_by(id=module_id).first_or_404()
        req = request.get_json() or {}
        req["module_id"] = module_id
        if not req.get("audience_id"):
            return {
                "success": False,
                "errors": {"audience_id": ["audience_id is required"]},
            }, 400

        schema = ModuleAudienceAccessSchema()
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


@modules_namespace.route("/<int:module_id>/audiences/<int:audience_id>")
class ModuleAudienceAccessItem(Resource):
    @admins_only
    def delete(self, module_id, audience_id):
        link = ModuleAudienceAccess.query.filter_by(
            module_id=module_id, audience_id=audience_id
        ).first_or_404()
        db.session.delete(link)
        db.session.commit()
        clear_accessible_module_ids()
        db.session.close()
        return {"success": True}
