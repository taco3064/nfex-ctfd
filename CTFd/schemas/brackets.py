from CTFd.models import Brackets
from CTFd.schemas.base import BaseSchema


class BracketSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Brackets
        include_fk = True
        dump_only = ("id",)
