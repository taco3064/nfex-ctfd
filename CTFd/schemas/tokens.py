from CTFd.models import Tokens
from CTFd.schemas.base import BaseSchema


class TokenSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Tokens
        include_fk = True
        dump_only = ("id", "expiration", "type")

    views = {
        "admin": [
            "id",
            "type",
            "user_id",
            "created",
            "expiration",
            "description",
            "value",
        ],
        "user": ["id", "type", "created", "expiration", "description"],
    }

    def __init__(self, view=None, *args, **kwargs):
        if view:
            if isinstance(view, str):
                kwargs["only"] = self.views[view]
            elif isinstance(view, list):
                # TODO: CTFd 4.0 Passing a list of fields to TokenSchema as the view will be removed
                print(
                    "Passing a list of fields to TokenSchema will be removed in CTFd 4.0. Please pass a view name instead."
                )
                kwargs["only"] = view

        super().__init__(*args, **kwargs)
