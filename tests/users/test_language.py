"""Which language a visitor's page is shown in.

Page requests are made outside any open application context, unlike in most other
tests here: newer Flask-Babel versions keep the chosen language on `g`, which
requests share while an outer context is open, so the first language would stick.
An application context is opened only around direct calls into CTFd.
"""

import re
from contextlib import contextmanager
from html import unescape

import pytest

from CTFd.utils import set_config
from CTFd.utils.plugins import override_template
from tests.helpers import create_ctfd, destroy_ctfd, login_as_user, register_user

# The heading is translated while the page renders, the form label is a lazy string
LOGIN_TEXTS = {
    "de": ("Anmelden", "Benutzername oder E-Mail"),
    "es": ("Inicio de sesión", "Nombre de usuario o correo electrónico"),
    "fr": ("S'identifier", "Nom d'utilisateur ou adresse e-mail"),
}


@contextmanager
def ctfd(**kwargs):
    app = create_ctfd(**kwargs)
    try:
        yield app
    finally:
        destroy_ctfd(app)


def set_default_locale(app, language):
    with app.app_context():
        set_config("default_locale", language)


def set_language_cookie(client, language):
    client.set_cookie("localhost", "language", language)


def get_page(client, url, browser_language=None):
    headers = {}
    if browser_language:
        headers["Accept-Language"] = browser_language
    r = client.get(url, headers=headers)
    assert r.status_code == 200
    return unescape(r.get_data(as_text=True))


def assert_login_page_language(client, language, browser_language):
    page = get_page(client, "/login", browser_language)
    heading = re.search(r"<h1>\s*(.*?)\s*</h1>", page, re.DOTALL)
    label = re.search(
        r'<label[^>]*for="name"[^>]*>\s*(.*?)\s*</label>', page, re.DOTALL
    )
    assert (heading.group(1), label.group(1)) == LOGIN_TEXTS[language]


def test_anonymous_visitor_language_order():
    """The cookie wins over the admin's default, which wins over the browser"""
    with ctfd() as app:
        client = app.test_client()
        assert_login_page_language(client, "fr", browser_language="fr")

        set_default_locale(app, "es")
        assert_login_page_language(client, "es", browser_language="fr")

        set_language_cookie(client, "de")
        assert_login_page_language(client, "de", browser_language="fr")


def test_user_language_wins_over_cookie_default_and_browser():
    """A signed in user's own language wins over every other choice"""
    with ctfd() as app:
        register_user(app)
        set_default_locale(app, "es")
        client = login_as_user(app)
        set_language_cookie(client, "de")
        assert_login_page_language(client, "de", browser_language="pl")

        # Changed through the API, as a player does, so cached user data is cleared
        r = client.patch("/api/v1/users/me", json={"language": "fr"})
        assert r.status_code == 200
        assert_login_page_language(client, "fr", browser_language="pl")


# "fa" has compiled translations but is not an offered language
@pytest.mark.parametrize("cookie_language", ["xx", "fa"])
def test_unknown_cookie_language_is_ignored(cookie_language):
    with ctfd() as app:
        client = app.test_client()
        set_language_cookie(client, cookie_language)
        assert_login_page_language(client, "fr", browser_language="fr")

        set_default_locale(app, "es")
        assert_login_page_language(client, "es", browser_language="fr")


@pytest.mark.parametrize(
    "user_mode, singular, plural",
    [("users", "Utilisateur", "utilisateurs"), ("teams", "Équipe", "équipes")],
)
def test_mode_name_is_translated(user_mode, singular, plural):
    """The user or team mode name is translated, in the singular and the plural"""
    with ctfd(user_mode=user_mode) as app:
        client = app.test_client()
        set_language_cookie(client, "fr")

        page = get_page(client, "/scoreboard")
        assert re.search(rf"<th[^>]*>\s*{singular}\s*</th>", page)

        # No shipped page shows the plural, but themes and plugins can ask for it.
        # login.html has not been rendered by this app, so no cached copy is used.
        with app.app_context():
            override_template("login.html", "{{ get_mode_as_word(plural=True) }}")
        assert get_page(client, "/login") == plural
