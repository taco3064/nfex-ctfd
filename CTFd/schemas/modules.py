from CTFd.models import Challenges, ModuleAudienceAccess, Modules
from CTFd.schemas.base import BaseSchema


class ModuleSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Modules
        include_fk = True
        dump_only = ("id",)

    views = {"user": ["id", "name"]}

    def __init__(self, view=None, *args, **kwargs):
        if view:
            kwargs["only"] = self.views[view]
        super(ModuleSchema, self).__init__(*args, **kwargs)


class ModuleChallengeSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Challenges
        fields = ("id", "name", "category")
        dump_only = ("id",)


class ModuleAudienceAccessSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = ModuleAudienceAccess
        include_fk = True
        dump_only = ("id",)
        exclude = ("module", "audience")
