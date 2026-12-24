import re

# "$" rather than a full match: a single trailing line break is accepted
_VERSION = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?(?:([ab])(\d+))?$", re.ASCII)
_STAGES = {"a": 0, "b": 1, None: 2}


def parse_version(value):
    """
    Turns a version such as "3.8", "3.8.6" or "3.8.6b2" into a tuple that sorts
    in release order: alphas, then betas, then the final release. A missing
    third number counts as 0. Any other text raises ValueError.
    """
    match = _VERSION.match(value)
    if match is None:
        raise ValueError(f"Invalid version number: {value!r}")
    major, minor, patch, stage, stage_number = match.groups()
    return (
        int(major),
        int(minor),
        int(patch or 0),
        _STAGES[stage],
        int(stage_number or 0),
    )
