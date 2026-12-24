from marshmallow import pre_load, validate
from marshmallow_sqlalchemy import auto_field

from CTFd.models import Pages
from CTFd.schemas.base import BaseSchema
from CTFd.utils import string_types


class PageSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Pages
        include_fk = True
        dump_only = ("id",)

    title = auto_field(
        validate=[
            validate.Length(
                min=0,
                max=80,
                error="Page could not be saved. Your title is too long.",
            )
        ],
    )

    route = auto_field(
        allow_none=True,
        validate=[
            validate.Length(
                min=0,
                max=128,
                error="Page could not be saved. Your route is too long.",
            )
        ],
    )

    content = auto_field(
        allow_none=True,
        validate=[
            validate.Length(
                min=0,
                max=65535,
                error="Page could not be saved. Your content is too long.",
            )
        ],
    )

    link_target = auto_field(
        allow_none=True,
        validate=[
            validate.OneOf(
                choices=[None, "_self", "_blank"],
                error="Invalid link target",
            )
        ],
    )

    @pre_load
    def validate_route(self, data, **kwargs):
        route = data.get("route")
        if route and route.startswith("/"):
            data["route"] = route.strip("/")
        return data

    def __init__(self, view=None, *args, **kwargs):
        if view:
            if isinstance(view, string_types):
                kwargs["only"] = self.views[view]
            elif isinstance(view, list):
                # TODO: CTFd 4.0 Passing a list of fields to PageSchema as the view will be removed
                print(
                    "Passing a list of fields to PageSchema will be removed in CTFd 4.0. Please pass a view name instead."
                )
                kwargs["only"] = view

        super(PageSchema, self).__init__(*args, **kwargs)
