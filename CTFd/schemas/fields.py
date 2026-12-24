from marshmallow import fields

from CTFd.models import Fields, TeamFieldEntries, UserFieldEntries
from CTFd.schemas.base import BaseSchema


class FieldSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Fields
        include_fk = True
        dump_only = ("id",)


class UserFieldEntriesSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = UserFieldEntries
        include_fk = True
        load_only = ("id",)
        exclude = ("field", "user", "user_id")
        dump_only = ("user_id", "name", "description", "type")

    name = fields.Pluck(FieldSchema, "name", attribute="field")
    description = fields.Pluck(FieldSchema, "description", attribute="field")
    type = fields.Pluck(FieldSchema, "field_type", attribute="field")


class TeamFieldEntriesSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = TeamFieldEntries
        include_fk = True
        load_only = ("id",)
        exclude = ("field", "team", "team_id")
        dump_only = ("team_id", "name", "description", "type")

    name = fields.Pluck(FieldSchema, "name", attribute="field")
    description = fields.Pluck(FieldSchema, "description", attribute="field")
    type = fields.Pluck(FieldSchema, "field_type", attribute="field")
