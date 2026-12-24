from typing import Annotated, Any, Container, Dict, Optional, Type

from pydantic import BaseModel, BeforeValidator, create_model
from pydantic.json_schema import GenerateJsonSchema
from sqlalchemy.inspection import inspect
from sqlalchemy.orm.properties import ColumnProperty
from sqlalchemy.types import JSON


def _number_to_str(value: Any) -> Any:
    # API clients may send a number or a boolean for a text field
    if isinstance(value, (int, float)):
        return str(value)
    return value


def _to_int(value: Any) -> int:
    # API clients may send a fraction, which is cut to the whole number. Text
    # must spell a whole number. Pydantic only turns a ValueError into a
    # validation error, so a list or an object must not end in a TypeError
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("value is not a valid integer") from None


_CONVERTED_TYPES = {
    str: Annotated[str, BeforeValidator(_number_to_str)],
    int: Annotated[int, BeforeValidator(_to_int)],
}


def field_definition(python_type: Any, default: Any) -> tuple:
    """
    Turn a type and a default into a field of a request model. A default of None
    means that the field may be left out or sent as null.
    """
    annotation = _CONVERTED_TYPES.get(python_type, python_type)
    if default is None:
        # Null is allowed outside of the Annotated type, so it is not converted
        annotation = Optional[annotation]
    return annotation, default


class APIGenerateJsonSchema(GenerateJsonSchema):
    """
    Describe optional fields by their type alone in the API description, without
    a null type or a null default
    """

    def nullable_schema(self, schema):
        return self.generate_inner(schema["schema"])

    def default_schema(self, schema):
        if "default" in schema and schema["default"] is None:
            return self.generate_inner(schema["schema"])
        return super().default_schema(schema)

    def dict_schema(self, schema):
        json_schema = super().dict_schema(schema)
        if json_schema.get("additionalProperties") is True:
            del json_schema["additionalProperties"]
        return json_schema


def sqlalchemy_to_pydantic(
    db_model: Type, *, include: Dict[str, type] = None, exclude: Container[str] = None
) -> Type[BaseModel]:
    """
    Mostly copied from https://github.com/tiangolo/pydantic-sqlalchemy
    """
    if exclude is None:
        exclude = []
    mapper = inspect(db_model)
    fields = {}
    for attr in mapper.attrs:
        if isinstance(attr, ColumnProperty):
            if attr.columns:
                column = attr.columns[0]
                # SQLAlchemy reports object for a JSON column. The API takes and
                # describes these fields as objects only
                if isinstance(column.type, JSON):
                    python_type = dict
                else:
                    python_type = column.type.python_type
                name = attr.key
                if name in exclude:
                    continue
                default = None
                if column.default is None and not column.nullable:
                    default = ...
                fields[name] = field_definition(python_type, default)
    if bool(include):
        for name, python_type in include.items():
            fields[name] = field_definition(python_type, None)
    pydantic_model = create_model(db_model.__name__, **fields)  # type: ignore
    return pydantic_model
