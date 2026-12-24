"""
The API accepts `true` and `false` for the whole-number fields of a challenge.
They have to be stored as 1 and 0 because some databases, such as PostgreSQL,
refuse a boolean in an integer column.
"""

INTEGER_FIELDS = (
    "max_attempts",
    "value",
    "position",
    "next_id",
    "initial",
    "minimum",
    "decay",
)


def booleans_to_integers(data):
    """
    Replace `true` and `false` in the whole-number fields of challenge request data.

    Other keys and other kinds of value are left as they are.

    :param data: A dict of request data, which is changed in place
    :return: The same dict
    """
    for field in INTEGER_FIELDS:
        if isinstance(data.get(field), bool):
            data[field] = int(data[field])
    return data
