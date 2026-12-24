"""
What the setup, registration, login, settings and admin configuration pages
accept and store. Each test fills in the values parsed from the rendered form.
"""

import datetime

from sqlalchemy import select

from CTFd.models import Admins, Brackets, Tokens, UserFieldEntries, Users
from CTFd.utils import get_config, set_config
from CTFd.utils.crypto import verify_password
from tests.forms.html import named, page_form, submitted
from tests.forms.test_rendered_forms import FORMS
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_bracket,
    gen_field,
    login_as_user,
    register_user,
)


def load_form(client, url, field):
    response = client.get(url)
    assert response.status_code == 200, url
    return page_form(response.get_data(as_text=True), field)


def fill(values, **changes):
    """Type into fields that the form has"""
    assert set(changes) <= set(values), set(changes) - set(values)
    values.update(changes)
    return values


def holds(key, value):
    stored = get_config(key)
    if isinstance(value, bool):
        # Databases store a boolean differently, so only its truth counts.
        # A setting that was never stored is not a stored False.
        return stored is not None and bool(stored) is value
    return stored == value


def check_config(expected):
    for key, value in expected.items():
        assert holds(key, value), (key, get_config(key))


def run_setup(changes, expected, radio_mode=None):
    app = create_ctfd(setup=False)
    with app.app_context():
        with app.test_client() as client:
            values = submitted(load_form(client, "/setup", "ctf_name"))
            fill(
                values,
                ctf_name="Forms CTF",
                ctf_description="About the forms",
                name="boss",
                email="boss@examplectf.com",
                password="hunter22",
                **changes,
            )
            r = client.post("/setup", data=values)
            assert r.status_code == 302

        check_config(
            {"ctf_name": "Forms CTF", "ctf_description": "About the forms", **expected}
        )
        admin = app.db.session.scalars(
            select(Admins).filter_by(name="boss").limit(1)
        ).first()
        assert admin.email == "boss@examplectf.com"
        assert admin.type == "admin"
        assert admin.hidden is True
        assert verify_password("hunter22", admin.password)
    destroy_ctfd(app)


def test_setup_stores_the_defaults():
    run_setup(
        {},
        {
            "user_mode": "teams",
            "ctf_theme": "core",
            "challenge_visibility": "private",
            "account_visibility": "public",
            "score_visibility": "public",
            "registration_visibility": "public",
            "verify_emails": False,
            "social_shares": True,
            "team_size": None,
            "start": None,
            "end": None,
            "theme_header": None,
        },
    )


def test_setup_stores_chosen_values():
    chosen = {
        "user_mode": "users",
        "ctf_theme": "core-deprecated",
        "challenge_visibility": "admins",
        "account_visibility": "private",
        "score_visibility": "hidden",
        "registration_visibility": "private",
    }
    run_setup(
        {
            **chosen,
            "verify_emails": "true",
            "social_shares": "false",
            "team_size": "4",
            "start": "1700000000",
            "end": "1800000000",
            # The page's colour picker writes into this hidden field
            "theme_color": "#ff0000",
        },
        {
            **chosen,
            "verify_emails": True,
            "social_shares": False,
            "team_size": 4,
            "start": 1700000000,
            "end": 1800000000,
            "theme_header": (
                '<style id="theme-color">\n'
                ":root {--theme-color: #ff0000;}\n"
                ".navbar{background-color: var(--theme-color) !important;}\n"
                ".jumbotron{background-color: var(--theme-color) !important;}\n"
                "</style>\n"
            ),
        },
    )


def test_registration_stores_the_account_and_its_fields():
    app = create_ctfd()
    with app.app_context():
        text_id = gen_field(app.db, name="Text").id
        box_id = gen_field(app.db, name="Box", field_type="boolean", required=False).id
        gen_bracket(app.db, type="users")
        bracket_id = app.db.session.scalars(select(Brackets)).one().id
        set_config("registration_code", "secret")

        typed = {
            "name": "newcomer",
            "email": "newcomer@examplectf.com",
            "password": "hunter22",
            f"fields[{text_id}]": "typed text",
            "bracket_id": str(bracket_id),
        }
        with app.test_client() as client:
            form = load_form(client, "/register", "name")
            values = fill(submitted(form), registration_code="wrong", **typed)
            r = client.post("/register", data=values)
            assert r.status_code == 200
            assert (
                app.db.session.scalars(
                    select(Users).filter_by(name="newcomer").limit(1)
                ).first()
                is None
            )
            again = submitted(page_form(r.get_data(as_text=True), "name"))
            assert again["name"] == "newcomer"
            assert again["email"] == "newcomer@examplectf.com"

            values = fill(submitted(form), registration_code="secret", **typed)
            # A checkbox is only sent once it is ticked
            values[f"fields[{box_id}]"] = "y"
            r = client.post("/register", data=values)
            assert r.status_code == 302

        user = app.db.session.scalars(
            select(Users).filter_by(name="newcomer").limit(1)
        ).first()
        assert user.email == "newcomer@examplectf.com"
        assert verify_password("hunter22", user.password)
        assert user.bracket_id == bracket_id
        entries = app.db.session.scalars(
            select(UserFieldEntries).filter_by(user_id=user.id)
        ).all()
        assert {e.field_id: e.value for e in entries} == {
            text_id: "typed text",
            box_id: True,
        }
    destroy_ctfd(app)


def test_login_by_name_or_email():
    app = create_ctfd()
    with app.app_context():
        register_user(app)
        for name, password, accepted in (
            ("user", "password", True),
            ("user@examplectf.com", "password", True),
            ("user", "wrong password", False),
        ):
            with app.test_client() as client:
                values = submitted(load_form(client, "/login", "name"))
                fill(values, name=name, password=password)
                r = client.post("/login", data=values)
                assert r.status_code == (302 if accepted else 200), name
                with client.session_transaction() as sess:
                    assert bool(sess.get("id")) is accepted, name
    destroy_ctfd(app)


def test_settings_store_the_profile_and_create_tokens():
    app = create_ctfd()
    with app.app_context():
        text_id = gen_field(app.db, name="Text").id
        box_id = gen_field(app.db, name="Box", field_type="boolean", required=False).id
        user = Users(name="user", email="user@examplectf.com", password="password")
        app.db.session.add(user)
        app.db.session.commit()
        user_id = user.id
        gen_bracket(app.db, type="users")
        bracket_id = app.db.session.scalars(select(Brackets)).one().id

        profile = {
            "name": "renamed",
            "email": "renamed@examplectf.com",
            "affiliation": "Somewhere",
            "website": "https://example.com",
            "country": "TW",
            "language": "de",
        }
        # The page asks for the current password to change the email or password
        passwords = {"password": "new password", "confirm": "password"}
        with login_as_user(app) as client:
            form = load_form(client, "/settings", "confirm")
            custom = {f"fields[{text_id}]", f"fields[{box_id}]"}
            assert {*profile, *passwords, *custom, "bracket_id"} <= set(named(form))
            # The page's script sends the changed values as JSON
            r = client.patch(
                "/api/v1/users/me",
                json={
                    **profile,
                    **passwords,
                    "bracket_id": str(bracket_id),
                    "fields": [
                        {"field_id": text_id, "value": "typed text"},
                        {"field_id": box_id, "value": True},
                    ],
                },
            )
            assert r.status_code == 200, r.get_json()

            user = app.db.session.scalars(
                select(Users).filter_by(id=user_id).limit(1)
            ).first()
            assert {key: getattr(user, key) for key in profile} == profile
            assert verify_password("new password", user.password)
            assert user.bracket_id == bracket_id
            entries = app.db.session.scalars(
                select(UserFieldEntries).filter_by(user_id=user_id)
            ).all()
            assert {e.field_id: e.value for e in entries} == {
                text_id: "typed text",
                box_id: True,
            }

            values = submitted(load_form(client, "/settings", "confirm"))
            assert {key: values[key] for key in profile} == profile
            assert values["bracket_id"] == str(bracket_id)
            assert values[f"fields[{text_id}]"] == "typed text"
            assert values[f"fields[{box_id}]"] == "y"

            values = submitted(load_form(client, "/settings", "expiration"))
            fill(values, expiration="2999-01-31", description="for a script")
            r = client.post("/api/v1/tokens", json=values)
            assert r.status_code == 200, r.get_json()

        token = app.db.session.scalars(select(Tokens).filter_by(user_id=user_id)).one()
        assert token.expiration == datetime.datetime(2999, 1, 31)
        assert token.description == "for a script"
    destroy_ctfd(app)


def config_values(form):
    """The JSON that the configuration page's script builds from a form"""
    values = submitted(form)
    for control in form:
        if control["attrs"].get("type") == "checkbox":
            name = control["attrs"]["name"]
            values[name] = "checked" in control["attrs"]
    for name in ("mail_username", "mail_password"):
        if values.get("mail_useauth") is False:
            values[name] = None
        elif values.get(name) == "":
            del values[name]
    words = {"true": True, "false": False}
    return {
        key: words.get(value, value) if isinstance(value, str) else value
        for key, value in values.items()
    }


# A field that picks out each form, and what an admin changes in it
CONFIG_FORMS = [
    (
        "domain_whitelist",
        {
            "domain_whitelist": "example.com",
            "domain_blacklist": "bad.example.com",
            "password_min_length": "8",
            "verify_emails": True,
            "num_users": "100",
            "incorrect_submissions_per_min": "5",
            "name_changes": False,
            "team_creation": False,
            "team_size": "4",
            "num_teams": "20",
            "team_disbanding": "disabled",
        },
    ),
    (
        "view_self_submissions",
        {
            "view_self_submissions": True,
            "max_attempts_behavior": "timeout",
            "max_attempts_timeout": "600",
            "hints_free_public_access": True,
            "challenge_ratings": "disabled",
        },
    ),
    (
        "challenge_visibility",
        {
            "challenge_visibility": "admins",
            "account_visibility": "private",
            "score_visibility": "hidden",
            "registration_visibility": "mlc",
        },
    ),
    ("default_locale", {"default_locale": "fr"}),
    (
        "tos_url",
        {
            "tos_url": "https://example.com/tos",
            "tos_text": "Play fair",
            "privacy_url": "https://example.com/privacy",
            "privacy_text": "We keep your name",
        },
    ),
    (
        "social_share_solve_template",
        {"social_shares": False, "social_share_solve_template": "<p>Solved</p>"},
    ),
    (
        "mail_server",
        {
            "mailfrom_addr": "ctf@examplectf.com",
            "mail_server": "mail.example.com",
            "mail_port": "587",
            "mail_useauth": True,
            "mail_username": "mailer",
            "mail_password": "mail password",
            "mail_ssl": True,
            "mail_tls": True,
            "mailgun_base_url": "https://mailgun.example.com/v3/mg",
            "mailgun_api_key": "mailgun key",
            "successful_registration_email_subject": "Welcome",
            "successful_registration_email_body": "Welcome to {ctf_name}",
            "verification_email_subject": "Verify",
            "verification_email_body": "Verify it at {url}",
            "user_creation_email_subject": "Your account",
            "user_creation_email_body": "Sign in as {name} with {password}",
            "password_reset_subject": "Reset",
            "password_reset_body": "Reset it at {url}",
            "password_change_alert_subject": "Password changed",
            "password_change_alert_body": "The password for {ctf_name} changed",
        },
    ),
]


def test_admin_configuration_stores_each_form():
    app = create_ctfd()
    with app.app_context():
        with login_as_user(app, name="admin") as client:
            email = config_values(load_form(client, "/admin/config", "mail_server"))
            # Nothing is stored yet, so the page shows the default of every email
            for key, spec in FORMS["config.EmailSettingsForm"].items():
                if key.endswith(("_subject", "_body")):
                    default = spec.get("text", spec["attrs"].get("value"))
                    assert email[key] == default, key

            for field, changes in CONFIG_FORMS:
                form = load_form(client, "/admin/config", field)
                assert set(changes) <= set(named(form)), field
                expected = {
                    key: int(value)
                    if isinstance(value, str) and value.isdigit()
                    else value
                    for key, value in changes.items()
                }
                # A value that is already stored would hide a submit that drops it
                assert not [k for k, v in expected.items() if holds(k, v)], field
                values = {**config_values(form), **changes}
                r = client.patch("/api/v1/configs", json=values)
                assert r.status_code == 200, (field, r.get_json())

                check_config(expected)
                reloaded = config_values(load_form(client, "/admin/config", field))
                # The page never shows a stored mail username or password
                shown = {
                    key: value
                    for key, value in changes.items()
                    if key not in ("mail_username", "mail_password")
                }
                assert {key: reloaded[key] for key in shown} == shown, field
    destroy_ctfd(app)
