from marshmallow import ValidationError, fields, validate, validates
from marshmallow_sqlalchemy import auto_field
from sqlalchemy import select

from CTFd.models import Challenges, Modules, db
from CTFd.schemas.base import BaseSchema, Integer


class ChallengeRequirementsValidator(validate.Validator):
    default_message = "Error parsing challenge requirements"

    def __init__(self, error=None):
        self.error = error or self.default_message

    def __call__(self, value):
        if isinstance(value, dict) is False:
            raise ValidationError(self.default_message)

        prereqs = value.get("prerequisites", [])
        if all(prereqs) is False:
            raise ValidationError(
                "Challenge requirements cannot have a null prerequisite"
            )

        return value


class ChallengeSchema(BaseSchema):
    class Meta(BaseSchema.Meta):
        model = Challenges
        include_fk = True
        dump_only = ("id",)

    name = auto_field(
        validate=[
            validate.Length(
                min=0,
                max=80,
                error="Challenge could not be saved. Challenge name too long",
            )
        ],
    )

    category = auto_field(
        validate=[
            validate.Length(
                min=0,
                max=80,
                error="Challenge could not be saved. Challenge category too long",
            )
        ],
    )

    description = auto_field(
        allow_none=True,
        validate=[
            validate.Length(
                min=0,
                max=65535,
                error="Challenge could not be saved. Challenge description too long",
            )
        ],
    )

    position = auto_field(
        validate=[
            validate.Range(
                min=0,
                max=32767,
                error="Challenge could not be saved. Challenge position is invalid",
            )
        ],
    )

    max_attempts = auto_field(
        allow_none=False,
        error_messages={
            "null": "Challenge could not be saved. Max attempts cannot be null, use 0 for unlimited attempts"
        },
        validate=[
            validate.Range(
                min=0,
                error="Challenge could not be saved. Max attempts cannot be negative, use 0 for unlimited attempts",
            )
        ],
    )

    requirements = auto_field(validate=[ChallengeRequirementsValidator()])

    module_ids = fields.List(Integer(), allow_none=True)

    @validates("module_ids")
    def validate_module_ids(self, value, **kwargs):
        ids = {i for i in (value or []) if isinstance(i, int)}
        if not ids:
            return

        found = set(
            db.session.scalars(select(Modules.id).where(Modules.id.in_(ids))).all()
        )
        missing = sorted(ids - found)
        if missing:
            raise ValidationError(
                "Invalid module id(s): {}".format(", ".join(map(str, missing)))
            )
