from marshmallow import fields

from CTFd.models import Comments
from CTFd.schemas.base import BaseSchema
from CTFd.schemas.users import UserSchema


class CommentSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Comments
        include_fk = True
        dump_only = ("id", "date", "html", "author", "author_id", "type")

    author = fields.Nested(UserSchema(only=("name",)))
    html = fields.String()
