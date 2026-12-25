from CTFd.models import Files
from CTFd.schemas.base import BaseSchema


class FileSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Files
        include_fk = True
        dump_only = ("id", "type", "location")

    def __init__(self, view=None, *args, **kwargs):
        if view:
            if isinstance(view, str):
                kwargs["only"] = self.views[view]
            elif isinstance(view, list):
                # TODO: CTFd 4.0 Passing a list of fields to FileSchema as the view will be removed
                print(
                    "Passing a list of fields to FileSchema will be removed in CTFd 4.0. Please pass a view name instead."
                )
                kwargs["only"] = view

        super().__init__(*args, **kwargs)
