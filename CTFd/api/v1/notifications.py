from typing import List

from flask import current_app, make_response, request
from flask_restx import Namespace, Resource
from marshmallow import ValidationError
from sqlalchemy import func, select

from CTFd.api.v1.helpers.request import validate_args
from CTFd.api.v1.helpers.schemas import sqlalchemy_to_pydantic
from CTFd.api.v1.schemas import APIDetailedSuccessResponse, APIListSuccessResponse
from CTFd.constants import RawEnum
from CTFd.models import Notifications, db
from CTFd.schemas.notifications import NotificationSchema
from CTFd.utils.decorators import admins_only
from CTFd.utils.helpers.models import build_model_filters

notifications_namespace = Namespace(
    "notifications", description="Endpoint to retrieve Notifications"
)

NotificationModel = sqlalchemy_to_pydantic(Notifications)
TransientNotificationModel = sqlalchemy_to_pydantic(Notifications, exclude=["id"])


class NotificationDetailedSuccessResponse(APIDetailedSuccessResponse):
    data: NotificationModel


class NotificationListSuccessResponse(APIListSuccessResponse):
    data: List[NotificationModel]


notifications_namespace.schema_model(
    "NotificationDetailedSuccessResponse", NotificationDetailedSuccessResponse.apidoc()
)

notifications_namespace.schema_model(
    "NotificationListSuccessResponse", NotificationListSuccessResponse.apidoc()
)


@notifications_namespace.route("")
class NotificantionList(Resource):
    @notifications_namespace.doc(
        description="Endpoint to get notification objects in bulk",
        responses={
            200: ("Success", "NotificationListSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    @validate_args(
        {
            "title": (str, None),
            "content": (str, None),
            "user_id": (int, None),
            "team_id": (int, None),
            "q": (str, None),
            "field": (
                RawEnum("NotificationFields", {"title": "title", "content": "content"}),
                None,
            ),
            "since_id": (int, None),
        },
        location="query",
    )
    def get(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Notifications, query=q, field=field)

        since_id = query_args.pop("since_id", None)
        if since_id:
            filters.append((Notifications.id > since_id))

        notifications = db.session.scalars(
            select(Notifications).filter_by(**query_args).where(*filters)
        ).all()
        schema = NotificationSchema(many=True)
        result = schema.dump(notifications)
        return {"success": True, "data": result}

    @notifications_namespace.doc(
        description="Endpoint to get statistics for notification objects in bulk",
        responses={200: ("Success", "APISimpleSuccessResponse")},
    )
    @validate_args(
        {
            "title": (str, None),
            "content": (str, None),
            "user_id": (int, None),
            "team_id": (int, None),
            "q": (str, None),
            "field": (
                RawEnum("NotificationFields", {"title": "title", "content": "content"}),
                None,
            ),
            "since_id": (int, None),
        },
        location="query",
    )
    def head(self, query_args):
        q = query_args.pop("q", None)
        field = str(query_args.pop("field", None))
        filters = build_model_filters(model=Notifications, query=q, field=field)

        since_id = query_args.pop("since_id", None)
        if since_id:
            filters.append((Notifications.id > since_id))

        notification_count = db.session.scalar(
            select(func.count())
            .select_from(Notifications)
            .filter_by(**query_args)
            .where(*filters)
        )
        response = make_response()
        response.headers["Result-Count"] = notification_count
        return response

    @admins_only
    @notifications_namespace.doc(
        description="Endpoint to create a notification object",
        responses={
            200: ("Success", "NotificationDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def post(self):
        req = request.get_json()

        schema = NotificationSchema()
        try:
            result = schema.load(req)
        except ValidationError as err:
            return {"success": False, "errors": err.messages}, 400

        db.session.add(result)
        db.session.commit()

        response = schema.dump(result)

        # Grab additional settings
        notif_type = req.get("type", "alert")
        notif_sound = req.get("sound", True)
        response["type"] = notif_type
        response["sound"] = notif_sound

        current_app.events_manager.publish(data=response, type="notification")

        return {"success": True, "data": response}


@notifications_namespace.route("/<notification_id>")
@notifications_namespace.param("notification_id", "A Notification ID")
class Notification(Resource):
    @notifications_namespace.doc(
        description="Endpoint to get a specific notification object",
        responses={
            200: ("Success", "NotificationDetailedSuccessResponse"),
            400: (
                "An error occured processing the provided or stored data",
                "APISimpleErrorResponse",
            ),
        },
    )
    def get(self, notification_id):
        notif = db.first_or_404(select(Notifications).filter_by(id=notification_id))
        schema = NotificationSchema()
        response = schema.dump(notif)

        return {"success": True, "data": response}

    @admins_only
    @notifications_namespace.doc(
        description="Endpoint to delete a notification object",
        responses={200: ("Success", "APISimpleSuccessResponse")},
    )
    def delete(self, notification_id):
        notif = db.first_or_404(select(Notifications).filter_by(id=notification_id))
        db.session.delete(notif)
        db.session.commit()
        db.session.close()

        return {"success": True}
