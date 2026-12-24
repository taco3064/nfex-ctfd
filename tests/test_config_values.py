"""
How a start reads yes/no and extra settings from the environment and config.ini.
"""

import configparser
import importlib.util
import os
from unittest.mock import patch

import pytest

import CTFd.config

TRUE_WORDS = ["y", "yes", "t", "true", "on"]
FALSE_WORDS = ["n", "no", "f", "false", "off"]


def both_cases(words):
    return [spelling for word in words for spelling in (word, word.upper())]


def load_config(env=None, ini=""):
    """
    Read the settings as a fresh start would, with only the given environment
    variables and with `ini` laid over the shipped config.ini.

    A separate copy of the settings module is executed, so the module that the
    rest of the test run uses is left alone.
    """
    original_read = configparser.ConfigParser.read

    def read(parser, *args, **kwargs):
        result = original_read(parser, *args, **kwargs)
        parser.read_string(ini)
        return result

    spec = importlib.util.spec_from_file_location(
        "ctfd_config_under_test", CTFd.config.__file__
    )
    module = importlib.util.module_from_spec(spec)
    # A secret key in the environment keeps the load from writing a key file
    environ = {"SECRET_KEY": "test-secret-key", **(env or {})}
    with (
        patch.dict(os.environ, environ, clear=True),
        patch.object(configparser.ConfigParser, "read", read),
    ):
        spec.loader.exec_module(module)
    return module.Config


def optional(key, value):
    return f"[optional]\n{key} = {value}\n"


# The two settings have opposite defaults, so an ignored value cannot pass
@pytest.mark.parametrize("key", ["UPDATE_CHECK", "SWAGGER_UI"])
@pytest.mark.parametrize(
    "value,expected",
    [(v, True) for v in both_cases(TRUE_WORDS + ["1"])]
    + [(v, False) for v in both_cases(FALSE_WORDS + ["0"])],
)
def test_yes_and_no_spellings_from_config_ini(key, value, expected):
    config = load_config(ini=optional(key, value))
    assert getattr(config, key) is expected


@pytest.mark.parametrize("key", ["UPDATE_CHECK", "SWAGGER_UI"])
@pytest.mark.parametrize(
    "value,expected",
    [(v, True) for v in both_cases(TRUE_WORDS)]
    + [(v, False) for v in both_cases(FALSE_WORDS)],
)
def test_yes_and_no_spellings_from_environment(key, value, expected):
    config = load_config(env={key: value})
    assert getattr(config, key) is expected


@pytest.mark.parametrize(
    "key", ["UPDATE_CHECK", "SWAGGER_UI", "MAIL_TLS", "RATELIMIT_DISABLE"]
)
@pytest.mark.parametrize("value", ["1", "0", "2"])
def test_numbers_from_environment_refuse_the_start(key, value):
    # The refusal is the behaviour. Which exception reports it is incidental
    with pytest.raises((AttributeError, ValueError)):
        load_config(env={key: value})


@pytest.mark.parametrize(
    "section,key",
    [
        ("optional", "UPDATE_CHECK"),
        ("optional", "SWAGGER_UI"),
        ("email", "MAIL_TLS"),
        ("ratelimits", "RATELIMIT_DISABLE"),
    ],
)
@pytest.mark.parametrize("value", ["maybe", "2", "yess", "enabled"])
def test_invalid_values_from_config_ini_refuse_the_start(section, key, value):
    with pytest.raises(ValueError):
        load_config(ini=f"[{section}]\n{key} = {value}\n")


@pytest.mark.parametrize(
    "key", ["UPDATE_CHECK", "SWAGGER_UI", "MAIL_TLS", "RATELIMIT_DISABLE"]
)
@pytest.mark.parametrize("value", ["maybe", "yess", "enabled", " yes "])
def test_invalid_values_from_environment_refuse_the_start(key, value):
    with pytest.raises(ValueError):
        load_config(env={key: value})


@pytest.mark.parametrize("key", ["UPDATE_CHECK", "SWAGGER_UI"])
def test_config_ini_strips_spaces_around_a_word(key):
    config = load_config(ini=optional(key, "  yes  "))
    assert getattr(config, key) is True


@pytest.mark.parametrize(
    "key,default",
    [
        ("UPDATE_CHECK", True),
        ("SWAGGER_UI", False),
        ("RATELIMIT_DISABLE", False),
        ("MAIL_TLS", None),
    ],
)
@pytest.mark.parametrize("env_is_set", [True, False])
def test_empty_values_give_the_default(key, default, env_is_set):
    config = load_config(env={key: ""} if env_is_set else {})
    assert getattr(config, key) is default


@pytest.mark.parametrize(
    "key,file_value,env_value,expected",
    [
        ("UPDATE_CHECK", "no", "yes", False),
        ("SWAGGER_UI", "yes", "no", True),
        ("UPDATE_CHECK", "no", "maybe", False),
    ],
)
def test_config_ini_wins_over_environment(key, file_value, env_value, expected):
    config = load_config(env={key: env_value}, ini=optional(key, file_value))
    assert getattr(config, key) is expected


@pytest.mark.parametrize(
    "value,expected",
    [(v, True) for v in both_cases(["1", "yes", "true", "on"])]
    + [(v, False) for v in both_cases(["0", "no", "false", "off"])],
)
def test_session_cookie_httponly_spellings(value, expected):
    config = load_config(ini=f"[security]\nSESSION_COOKIE_HTTPONLY = {value}\n")
    assert config.SESSION_COOKIE_HTTPONLY is expected


@pytest.mark.parametrize("value", both_cases(["y", "t", "n", "f"]))
def test_session_cookie_httponly_refuses_short_words(value):
    with pytest.raises(ValueError):
        load_config(ini=f"[security]\nSESSION_COOKIE_HTTPONLY = {value}\n")


EMPTY_EXTRA = "[extra]\nEXTRA_VALUE =\n"


def assert_same_value_and_type(actual, expected):
    # 1 == True and 5 == 5.0, so comparing the values alone is not enough
    assert type(actual) is type(expected)
    assert actual == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("5", 5),
        ("007", 7),
        ("1", 1),
        ("0", 0),
        ("1.5", 1.5),
        ("5.", 5.0),
        (".5", 0.5),
        ("yes", True),
        ("T", True),
        ("OFF", False),
        ("-5", "-5"),
        ("1e3", "1e3"),
        ("1.2.3", "1.2.3"),
        ("hello", "hello"),
        ("", ""),
    ],
)
def test_extra_setting_from_environment_is_converted(value, expected):
    config = load_config(env={"EXTRA_VALUE": value}, ini=EMPTY_EXTRA)
    assert_same_value_and_type(config.EXTRA_VALUE, expected)


def forced(value_type):
    return {"EXTRA_CONFIGS_FORCE_TYPES": f"EXTRA_VALUE={value_type}"}


@pytest.mark.parametrize(
    "value_type,value,expected",
    [
        ("str", "007", "007"),
        ("int", "-5", -5),
        ("float", "1e3", 1000.0),
        ("bool", "1", True),
        ("bool", "0", False),
    ],
)
def test_extra_setting_with_a_forced_type(value_type, value, expected):
    env = {"EXTRA_VALUE": value, **forced(value_type)}
    config = load_config(env=env, ini=EMPTY_EXTRA)
    assert_same_value_and_type(config.EXTRA_VALUE, expected)


@pytest.mark.parametrize(
    "value_type,value",
    [
        ("int", "hello"),
        ("int", "1.5"),
        ("float", "hello"),
        ("bool", "maybe"),
        ("bool", "2"),
    ],
)
def test_extra_setting_that_does_not_fit_its_forced_type(value_type, value):
    env = {"EXTRA_VALUE": value, **forced(value_type)}
    with pytest.raises(ValueError):
        load_config(env=env, ini=EMPTY_EXTRA)


@pytest.mark.parametrize("env", [{}, forced("int"), forced("bool")])
@pytest.mark.parametrize("value", ["5", "yes"])
def test_extra_setting_written_in_config_ini_stays_text(env, value):
    config = load_config(env=env, ini=f"[extra]\nEXTRA_VALUE = {value}\n")
    assert_same_value_and_type(config.EXTRA_VALUE, value)
