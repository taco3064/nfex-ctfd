from CTFd.models import AudienceMembers, Audiences
from CTFd.schemas.base import BaseSchema


class AudienceSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Audiences
        include_fk = True
        dump_only = ("id",)


class AudienceMemberSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = AudienceMembers
        include_fk = True
        dump_only = ("id",)
        exclude = ("user", "team", "audience")
