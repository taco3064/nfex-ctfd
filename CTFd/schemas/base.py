"""
The base class of CTFd's model schemas.

It keeps API behaviour that marshmallow and marshmallow-sqlalchemy do not give
by default: unknown input fields are ignored, times without a zone are written as
UTC, and `true`/`false` are accepted as integers.
"""

import datetime

from marshmallow import EXCLUDE, fields

from CTFd.models import db, ma


class DateTime(fields.DateTime):
    """
    Times are stored in UTC without a zone, but are written with `+00:00`
    """

    def _serialize(self, value, attr, obj, **kwargs):
        if value is not None:
            if value.tzinfo is None:
                value = value.replace(tzinfo=datetime.timezone.utc)
            else:
                value = value.astimezone(datetime.timezone.utc)
        return super()._serialize(value, attr, obj, **kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        # Only text is accepted as input, not an already parsed datetime object
        if not isinstance(value, str):
            raise self.make_error("invalid", input=value, obj_type=self.OBJ_TYPE)
        return super()._deserialize(value, attr, data, **kwargs)


class Integer(fields.Integer):
    """
    An integer that also accepts `true` and `false`, as 1 and 0
    """

    def _validated(self, value):
        if isinstance(value, bool):
            value = int(value)
        return super()._validated(value)


class BaseSchema(ma.SQLAlchemyAutoSchema):
    """
    Schemas must extend this class and their `Meta` must extend `BaseSchema.Meta`,
    otherwise the options below do not apply to them.
    """

    # Used for the fields generated from the model, including those declared with
    # `auto_field`. `field_for`, which a plugin may still use, does not read it,
    # so it needs `field_class` when a field needs one of these classes
    TYPE_MAPPING = {
        **ma.SQLAlchemyAutoSchema.TYPE_MAPPING,
        datetime.datetime: DateTime,
        int: Integer,
    }

    class Meta:
        load_instance = True
        include_relationships = True
        unknown = EXCLUDE
        # Set here because a session is otherwise filled in when the class is
        # created, which can be before the database is attached to the app
        sqla_session = db.session
