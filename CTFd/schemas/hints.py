from marshmallow import fields

from CTFd.models import Hints
from CTFd.schemas.base import BaseSchema
from CTFd.utils import string_types


class HintSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Hints
        include_fk = True
        dump_only = ("id", "type", "html")

    # Read from the model property, which no column or relationship provides
    html = fields.String(dump_only=True)

    views = {
        "locked": ["id", "title", "type", "challenge", "challenge_id", "cost"],
        "unlocked": [
            "id",
            "title",
            "type",
            "challenge",
            "challenge_id",
            "content",
            "html",
            "cost",
        ],
        "admin": [
            "id",
            "title",
            "type",
            "challenge",
            "challenge_id",
            "content",
            "html",
            "cost",
            "requirements",
        ],
    }

    def __init__(self, view=None, *args, **kwargs):
        if view:
            if isinstance(view, string_types):
                kwargs["only"] = self.views[view]
            elif isinstance(view, list):
                # TODO: CTFd 4.0 Passing a list of fields to HintSchema as the view will be removed
                print(
                    "Passing a list of fields to HintSchema will be removed in CTFd 4.0. Please pass a view name instead."
                )
                kwargs["only"] = view

        # `html` renders the content, so it is only dumped when asked for by name
        if kwargs.get("only") is None:
            kwargs["exclude"] = [*kwargs.get("exclude", ()), "html"]

        super(HintSchema, self).__init__(*args, **kwargs)
