from typing import Any, Dict, List, Optional

from pydantic import BaseModel

from CTFd.api.v1.helpers.schemas import APIGenerateJsonSchema


class APISimpleSuccessResponse(BaseModel):
    success: bool = True


class APIDetailedSuccessResponse(APISimpleSuccessResponse):
    data: Optional[Any] = None

    @classmethod
    def apidoc(cls):
        """
        Helper to inline references from the generated schema
        """
        schema = cls.model_json_schema(schema_generator=APIGenerateJsonSchema)

        try:
            key = schema["properties"]["data"]["$ref"]
            ref = key.split("/").pop()
            definition = schema["$defs"][ref]
            schema["properties"]["data"] = definition
            del schema["$defs"][ref]
            if bool(schema["$defs"]) is False:
                del schema["$defs"]
        except KeyError:
            pass

        return schema


class APIListSuccessResponse(APIDetailedSuccessResponse):
    data: Optional[List[Any]] = None

    @classmethod
    def apidoc(cls):
        """
        Helper to inline references from the generated schema
        """
        schema = cls.model_json_schema(schema_generator=APIGenerateJsonSchema)

        try:
            key = schema["properties"]["data"]["items"]["$ref"]
            ref = key.split("/").pop()
            definition = schema["$defs"][ref]
            schema["properties"]["data"]["items"] = definition
            del schema["$defs"][ref]
            if bool(schema["$defs"]) is False:
                del schema["$defs"]
        except KeyError:
            pass

        return schema


class PaginatedAPIListSuccessResponse(APIListSuccessResponse):
    meta: Dict[str, Any]

    @classmethod
    def apidoc(cls):
        """
        Helper to inline references from the generated schema
        """
        schema = cls.model_json_schema(schema_generator=APIGenerateJsonSchema)

        schema["properties"]["meta"] = {
            "title": "Meta",
            "type": "object",
            "properties": {
                "pagination": {
                    "title": "Pagination",
                    "type": "object",
                    "properties": {
                        "page": {"title": "Page", "type": "integer"},
                        "next": {"title": "Next", "type": "integer"},
                        "prev": {"title": "Prev", "type": "integer"},
                        "pages": {"title": "Pages", "type": "integer"},
                        "per_page": {"title": "Per Page", "type": "integer"},
                        "total": {"title": "Total", "type": "integer"},
                    },
                    "required": ["page", "next", "prev", "pages", "per_page", "total"],
                }
            },
            "required": ["pagination"],
        }

        try:
            key = schema["properties"]["data"]["items"]["$ref"]
            ref = key.split("/").pop()
            definition = schema["$defs"][ref]
            schema["properties"]["data"]["items"] = definition
            del schema["$defs"][ref]
            if bool(schema["$defs"]) is False:
                del schema["$defs"]
        except KeyError:
            pass

        return schema


class APISimpleErrorResponse(BaseModel):
    success: bool = False
    errors: Optional[List[str]] = None
