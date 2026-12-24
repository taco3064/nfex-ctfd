"""
The order of version numbers, for the cases the startup and update check tests
do not reach.
"""

import pytest

from CTFd.utils.versions import parse_version


@pytest.mark.parametrize(
    "older,newer",
    [
        ("3.10.0a1", "3.10.0b1"),
        ("3.10.0b2", "3.10.0b10"),
        ("3.9", "3.10"),
    ],
)
def test_older_version_sorts_before_newer(older, newer):
    assert parse_version(older) < parse_version(newer)


def test_missing_third_number_counts_as_zero():
    assert parse_version("3.10") == parse_version("3.10.0")


@pytest.mark.parametrize(
    "value",
    ["", "3", "3.10.", "3.10.0b", "3.10.0rc1", " 3.10", "3.10 ", "3.１0"],
)
def test_other_text_is_refused(value):
    with pytest.raises(ValueError):
        parse_version(value)
