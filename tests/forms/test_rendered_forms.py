"""
What every form in CTFd/forms renders. Themes provide their own templates, so
they depend on the name, type, choices, default and attributes of each field.
"""

import inspect
from contextlib import contextmanager
from types import SimpleNamespace

from flask import session
from wtforms import Form

from CTFd.constants.email import (
    DEFAULT_PASSWORD_CHANGE_ALERT_BODY,
    DEFAULT_PASSWORD_CHANGE_ALERT_SUBJECT,
    DEFAULT_PASSWORD_RESET_BODY,
    DEFAULT_PASSWORD_RESET_SUBJECT,
    DEFAULT_SUCCESSFUL_REGISTRATION_EMAIL_BODY,
    DEFAULT_SUCCESSFUL_REGISTRATION_EMAIL_SUBJECT,
    DEFAULT_USER_CREATION_EMAIL_BODY,
    DEFAULT_USER_CREATION_EMAIL_SUBJECT,
    DEFAULT_VERIFICATION_EMAIL_BODY,
    DEFAULT_VERIFICATION_EMAIL_SUBJECT,
)
from CTFd.constants.languages import LANGUAGE_NAMES, SELECT_LANGUAGE_LIST
from CTFd.utils.countries import SELECT_COUNTRIES_LIST
from CTFd.utils.social import BASE_TEMPLATE
from tests.forms.html import elements
from tests.helpers import create_ctfd, destroy_ctfd, gen_team

# Each helper describes the controls one field renders. The "name" and "id"
# attributes are filled in from the field's name by expected_controls().


def inp(type, value="", **attrs):
    attrs["type"] = type
    if value is not None:
        attrs["value"] = value
    return {"tag": "input", "attrs": attrs}


def required(type, value="", **attrs):
    return inp(type, value, required=None, **attrs)


def number(value="", **attrs):
    return inp("number", value, **attrs)


def checkbox(**attrs):
    return inp("checkbox", "y", **attrs)


def file(**attrs):
    return inp("file", None, **attrs)


def submit(label):
    return inp("submit", label)


def area(text="", **attrs):
    return {"tag": "textarea", "attrs": attrs, "text": text}


def select(choices, default=None, **attrs):
    options = [(value, label, value == default) for value, label in choices]
    return {"tag": "select", "attrs": attrs, "options": options}


def radio(choices, default=None, flag=False):
    # "flag" is field.flags.required: the radio inputs carry no "required"
    return {"radio": choices, "default": default, "flag": flag}


def pairs(*values):
    return [(value, value) for value in values]


ENABLED = [("true", "Enabled"), ("false", "Disabled")]
LANGUAGES = [(value, str(label)) for value, label in SELECT_LANGUAGE_LIST]
COUNTRIES = [(value, str(label)) for value, label in SELECT_COUNTRIES_LIST]
SEARCH_PUBLIC = [
    ("name", "Name"),
    ("affiliation", "Affiliation"),
    ("website", "Website"),
]
CHALLENGE_VISIBILITY = [
    ("public", "Public"),
    ("private", "Private"),
    ("admins", "Admins Only"),
]
ACCOUNT_VISIBILITY = CHALLENGE_VISIBILITY
SCORE_VISIBILITY = [
    ("public", "Public"),
    ("private", "Private"),
    ("hidden", "Hidden"),
    ("admins", "Admins Only"),
]
REGISTRATION_VISIBILITY = [
    ("public", "Public"),
    ("private", "Private"),
    ("mlc", "MajorLeagueCyber Only"),
]
# Compared as a set of options, because the order follows the themes directory
THEMES = select(
    [("core", "core"), ("core-deprecated", "core-deprecated")], "core", required=None
)
# Every CSV export and core table. Also checked apart: plugins may add more tables
TABLES = select(
    pairs(
        "scoreboard",
        "scoreboard-admin",
        "users+fields",
        "users+teams+fields",
        "teams+fields",
        "teams+members+fields",
        "notifications",
        "pages",
        "challenges",
        "hints",
        "awards",
        "tags",
        "topics",
        "challenge_topics",
        "solutions",
        "files",
        "flags",
        "users",
        "teams",
        "submissions",
        "solves",
        "unlocks",
        "tracking",
        "config",
        "tokens",
        "comments",
        "fields",
        "field_entries",
        "brackets",
        "audiences",
        "audience_members",
        "modules",
        "module_audience_access",
        "module_challenges",
        "ratings",
    )
)
ICONS = [
    ("", "None"),
    ("shield", "Shield"),
    ("bug", "Bug"),
    ("crown", "Crown"),
    ("crosshairs", "Crosshairs"),
    ("ban", "Ban"),
    ("lightning", "Lightning"),
    ("skull", "Skull"),
    ("brain", "Brain"),
    ("code", "Code"),
    ("cowboy", "Cowboy"),
    ("angry", "Angry"),
]

USER_BASE = {
    "name": required("text"),
    "email": required("email"),
    "language": select(LANGUAGES),
    "password": inp("password"),
    "website": inp("text"),
    "affiliation": inp("text"),
    "country": select(COUNTRIES),
    "type": select([("user", "User"), ("admin", "Admin")]),
    "verified": checkbox(),
    "hidden": checkbox(),
    "banned": checkbox(),
    "change_password": checkbox(),
    "submit": submit("Submit"),
}
TEAM_BASE = {
    "name": required("text"),
    "email": inp("email"),
    "password": inp("password"),
    "website": inp("url"),
    "affiliation": inp("text"),
    "country": select(COUNTRIES),
    "hidden": checkbox(),
    "banned": checkbox(),
    "submit": submit("Submit"),
}

# Every form also has the hidden "nonce" field
FORMS = {
    "auth.RegistrationForm": {
        "name": required("text", autofocus=None),
        "email": required("email"),
        "password": required("password"),
        "submit": submit("Submit"),
    },
    "auth.LoginForm": {
        "name": required("text", autofocus=None),
        "password": required("password"),
        "submit": submit("Submit"),
    },
    "auth.ConfirmForm": {"submit": submit("Send Confirmation Email")},
    "auth.ResetPasswordRequestForm": {
        "email": required("email", autofocus=None),
        "submit": submit("Submit"),
    },
    "auth.ResetPasswordForm": {
        "password": required("password", autofocus=None),
        "submit": submit("Submit"),
    },
    "self.SettingsForm": {
        "name": inp("text"),
        "email": inp("text"),
        "language": select(LANGUAGES),
        "password": inp("password"),
        "confirm": inp("password"),
        "affiliation": inp("text"),
        "website": inp("url"),
        "country": select(COUNTRIES),
        "submit": submit("Submit"),
    },
    "self.TokensForm": {
        "expiration": inp("date"),
        "description": area(),
        "submit": submit("Generate"),
    },
    "teams.TeamJoinForm": {
        "name": required("text"),
        "password": required("password"),
        "submit": submit("Join"),
    },
    "teams.TeamRegisterForm": {
        "name": required("text"),
        "password": required("password"),
        "submit": submit("Create"),
    },
    "teams.TeamSettingsForm": {
        "name": inp("text"),
        "password": inp("password"),
        "confirm": inp("password"),
        "affiliation": inp("text"),
        "website": inp("url"),
        "country": select(COUNTRIES),
        "submit": submit("Submit"),
    },
    "teams.TeamCaptainForm": {
        "captain_id": select([], required=None),
        "submit": submit("Submit"),
    },
    "teams.TeamSearchForm": {
        "field": select(
            [("name", "Name"), ("id", "ID")] + SEARCH_PUBLIC[1:],
            "name",
            required=None,
        ),
        "q": required("text"),
        "submit": submit("Search"),
    },
    "teams.PublicTeamSearchForm": {
        "field": select(SEARCH_PUBLIC, "name", required=None),
        "q": required("text"),
        "submit": submit("Search"),
    },
    "teams.TeamBaseForm": TEAM_BASE,
    "teams.TeamCreateForm": TEAM_BASE,
    "teams.TeamEditForm": TEAM_BASE,
    "teams.TeamInviteForm": {"link": inp("url")},
    "teams.TeamInviteJoinForm": {"submit": submit("Join")},
    "setup.SetupForm": {
        "ctf_name": inp("text"),
        "ctf_description": area(),
        "user_mode": radio(
            [("teams", "Team Mode"), ("users", "User Mode")], "teams", flag=True
        ),
        "name": required("text"),
        "email": required("email"),
        "password": required("password"),
        "ctf_logo": file(),
        "ctf_banner": file(),
        "ctf_small_icon": file(),
        "ctf_theme": THEMES,
        "theme_color": inp("hidden"),
        "verify_emails": select(ENABLED, "false"),
        "team_size": number(min="0"),
        "challenge_visibility": select(CHALLENGE_VISIBILITY, "private"),
        "account_visibility": select(ACCOUNT_VISIBILITY, "public"),
        "score_visibility": select(SCORE_VISIBILITY, "public"),
        "registration_visibility": select(REGISTRATION_VISIBILITY, "public"),
        "start": inp("text"),
        "end": inp("text"),
        "social_shares": select(ENABLED, "true"),
        "submit": submit("Finish"),
    },
    "submissions.SubmissionSearchForm": {
        "field": select(
            [
                ("provided", "Provided"),
                ("id", "ID"),
                ("account_id", "Account ID"),
                ("challenge_id", "Challenge ID"),
                ("challenge_name", "Challenge Name"),
            ],
            "provided",
            required=None,
        ),
        "q": required("text"),
        "submit": submit("Search"),
    },
    "users.UserSearchForm": {
        "field": select(
            [
                ("name", "Name"),
                ("id", "ID"),
                ("email", "Email"),
                ("affiliation", "Affiliation"),
                ("website", "Website"),
                ("ip", "IP Address"),
            ],
            "name",
            required=None,
        ),
        "q": required("text"),
        "submit": submit("Search"),
    },
    "users.PublicUserSearchForm": {
        "field": select(SEARCH_PUBLIC, "name", required=None),
        "q": required("text"),
        "submit": submit("Search"),
    },
    "users.UserBaseForm": USER_BASE,
    "users.UserEditForm": USER_BASE,
    "users.UserCreateForm": {**USER_BASE, "notify": checkbox(checked=None)},
    "challenges.ChallengeSearchForm": {
        "field": select(
            [
                ("name", "Name"),
                ("id", "ID"),
                ("category", "Category"),
                ("type", "Type"),
            ],
            "name",
            required=None,
        ),
        "q": required("text"),
        "submit": submit("Search"),
    },
    "challenges.ChallengeFilesUploadForm": {
        "file": file(multiple=None, required=None),
        "submit": submit("Upload"),
    },
    "language.LanguageForm": {
        "language": radio([(v, str(label)) for v, label in LANGUAGE_NAMES.items()])
    },
    "notifications.NotificationForm": {
        "title": inp("text"),
        "content": area(),
        "type": radio(
            [("toast", "Toast"), ("alert", "Alert"), ("background", "Background")],
            "toast",
            flag=True,
        ),
        "sound": checkbox(checked=None),
        "submit": submit("Submit"),
    },
    "config.ResetInstanceForm": {
        "accounts": checkbox(),
        "submissions": checkbox(),
        "challenges": checkbox(),
        "pages": checkbox(),
        "notifications": checkbox(),
        "submit": submit("Reset CTF"),
    },
    "config.AccountSettingsForm": {
        "domain_whitelist": inp("text"),
        "domain_blacklist": inp("text"),
        "team_creation": select(ENABLED, "true"),
        "team_size": number(min="0"),
        "num_teams": number(min="0"),
        "num_users": number(min="0"),
        "password_min_length": number(min="0"),
        "verify_emails": select(ENABLED, "false"),
        "team_disbanding": select(
            [("inactive_only", "Enabled for Inactive Teams"), ("disabled", "Disabled")],
            "inactive_only",
        ),
        "name_changes": select(ENABLED, "true"),
        "incorrect_submissions_per_min": number(min="1"),
        "submit": submit("Update"),
    },
    "config.ExportCSVForm": {"table": TABLES, "submit": submit("Download CSV")},
    "config.ImportCSVForm": {
        "csv_type": select(
            [
                ("users", "Users"),
                ("teams", "Teams"),
                ("users+teams", "Users with Teams"),
                ("challenges", "Challenges"),
            ]
        ),
        "csv_file": file(),
    },
    "config.SocialSettingsForm": {
        "social_shares": select(ENABLED, "true"),
        "social_share_solve_template": area(BASE_TEMPLATE),
        "submit": submit("Update"),
    },
    "config.LegalSettingsForm": {
        "tos_url": inp("url"),
        "tos_text": area(),
        "privacy_url": inp("url"),
        "privacy_text": area(),
        "submit": submit("Update"),
    },
    "config.ChallengeSettingsForm": {
        "view_self_submissions": select(ENABLED, "false"),
        "max_attempts_behavior": select(pairs("lockout", "timeout"), "lockout"),
        "max_attempts_timeout": number("300"),
        "hints_free_public_access": select(ENABLED, "false"),
        "challenge_ratings": select(
            [
                (
                    "public",
                    "Public (users can submit ratings and see aggregated ratings)",
                ),
                (
                    "private",
                    "Private (users can submit ratings but cannot see aggregated ratings)",
                ),
                (
                    "disabled",
                    "Disabled (users cannot submit ratings or see aggregated ratings)",
                ),
            ],
            "public",
        ),
    },
    "config.VisibilitySettingsForm": {
        "challenge_visibility": select(CHALLENGE_VISIBILITY, "private"),
        "account_visibility": select(ACCOUNT_VISIBILITY, "public"),
        "score_visibility": select(SCORE_VISIBILITY, "public"),
        "registration_visibility": select(REGISTRATION_VISIBILITY, "public"),
    },
    "config.LocalizationForm": {"default_locale": select(LANGUAGES)},
    "config.EmailSettingsForm": {
        "mailfrom_addr": inp("text"),
        "mail_server": inp("text"),
        "mail_port": number(min="1", max="65535"),
        "mail_useauth": checkbox(),
        "mail_username": inp("text"),
        "mail_password": inp("text"),
        "mail_ssl": checkbox(),
        "mail_tls": checkbox(),
        "mailgun_base_url": inp("text"),
        "mailgun_api_key": inp("text"),
        "successful_registration_email_subject": inp(
            "text", DEFAULT_SUCCESSFUL_REGISTRATION_EMAIL_SUBJECT
        ),
        "successful_registration_email_body": area(
            DEFAULT_SUCCESSFUL_REGISTRATION_EMAIL_BODY
        ),
        "verification_email_subject": inp("text", DEFAULT_VERIFICATION_EMAIL_SUBJECT),
        "verification_email_body": area(DEFAULT_VERIFICATION_EMAIL_BODY),
        "user_creation_email_subject": inp("text", DEFAULT_USER_CREATION_EMAIL_SUBJECT),
        "user_creation_email_body": area(DEFAULT_USER_CREATION_EMAIL_BODY),
        "password_reset_subject": inp("text", DEFAULT_PASSWORD_RESET_SUBJECT),
        "password_reset_body": area(DEFAULT_PASSWORD_RESET_BODY),
        "password_change_alert_subject": inp(
            "text", DEFAULT_PASSWORD_CHANGE_ALERT_SUBJECT
        ),
        "password_change_alert_body": area(DEFAULT_PASSWORD_CHANGE_ALERT_BODY),
        "submit": submit("Update"),
    },
    "pages.PageEditForm": {
        "title": inp("text"),
        "route": inp("text"),
        "draft": checkbox(),
        "hidden": checkbox(),
        "auth_required": checkbox(),
        "content": area(),
        "format": select(
            [("markdown", "Markdown"), ("html", "HTML")], "markdown", required=None
        ),
        "link_target": select([("", "Current Page"), ("_blank", "New Tab")], ""),
    },
    "pages.PageFilesUploadForm": {
        "file": file(multiple=None, required=None),
        "type": required("hidden", "page"),
    },
    "awards.AwardCreationForm": {
        "name": inp("text"),
        "value": number(),
        "category": inp("text"),
        "description": area(),
        "submit": submit("Create"),
        "icon": radio(ICONS),
    },
    "email.SendEmailForm": {
        "subject": required("text", "Message from {ctf_name}"),
        "text": area(required=None),
        "submit": submit("Send"),
    },
}


def expected_controls(field, spec):
    if "radio" in spec:
        controls = []
        for index, (value, label) in enumerate(spec["radio"]):
            attrs = {"id": f"{field}-{index}", "name": field}
            attrs.update(type="radio", value=value)
            if value == spec["default"]:
                attrs["checked"] = None
            controls.append({"tag": "input", "attrs": attrs, "label": label})
        return controls
    name = "_submit" if field == "submit" else field
    return [{**spec, "attrs": {"id": name, "name": name, **spec["attrs"]}}]


@contextmanager
def form_context(app, user_id=None, **kwargs):
    """A request with a known nonce, in which CTFd.forms can be imported"""
    with app.test_request_context("/", **kwargs):
        if user_id:
            session["id"] = user_id
        session["nonce"] = "NONCE"
        from CTFd.forms import Forms

        yield Forms


def find_form(Forms, key):
    module, name = key.split(".")
    return getattr(getattr(Forms, module), name)


def check_form(key, form):
    expected = {**FORMS[key], "nonce": inp("hidden", "NONCE")}
    assert set(form._fields) == set(expected), f"{key} has other fields"
    for field_name, spec in expected.items():
        field = form._fields[field_name]
        message = f"{key}.{field_name}"
        controls = elements(field())
        wanted = expected_controls(field_name, spec)
        if spec is THEMES or spec is TABLES:
            options = controls[0]["options"]
            assert all(value == label for value, label, _ in options), message
            if spec is THEMES:
                assert "admin" not in [value for value, _, _ in options], message
            # Other themes and plugin tables may be installed next to these
            assert set(wanted[0]["options"]) <= set(options), message
            selected = [o for o in options if o[2]]
            assert selected == [o for o in wanted[0]["options"] if o[2]], message
            controls = [{**controls[0], "options": None}]
            wanted = [{**wanted[0], "options": None}]
        assert controls == wanted, message
        if "radio" in spec:
            flag = spec["flag"]
        else:
            flag = "required" in spec["attrs"]
        # "is": themes test for False to mark a field as optional
        assert field.flags.required is flag, message


def test_every_form_renders_the_same_fields():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        team = gen_team(app.db)
        with form_context(app, user_id=team.captain_id) as Forms:
            defined = set()
            for module_name, module in vars(Forms).items():
                for name, obj in vars(module).items():
                    if getattr(obj, "__module__", None) != module.__name__:
                        continue
                    is_class = inspect.isclass(obj) and issubclass(obj, Form)
                    is_factory = inspect.isfunction(obj) and name.endswith("Form")
                    if is_class or is_factory:
                        defined.add(f"{module_name}.{name}")
            assert defined == set(FORMS)

            for key in FORMS:
                check_form(key, find_form(Forms, key)())
    destroy_ctfd(app)


def test_radio_fields_render_the_same_when_iterated():
    """The setup page iterates over a radio field and renders each choice"""
    app = create_ctfd()
    with app.app_context(), form_context(app) as Forms:
        for key, fields in FORMS.items():
            for field_name, spec in fields.items():
                if "radio" not in spec:
                    continue
                field = find_form(Forms, key)()._fields[field_name]
                wanted = expected_controls(field_name, spec)
                options = list(field)
                assert len(options) == len(wanted), key
                for option, control in zip(options, wanted, strict=True):
                    assert option.data == control["attrs"]["value"], key
                    assert str(option.label.text) == control["label"], key
                    rendered = elements(option(class_="card-radio"))[0]
                    assert rendered["attrs"] == {
                        **control["attrs"],
                        "class": "card-radio",
                    }, key
    destroy_ctfd(app)


def test_language_form_checks_the_preferred_language():
    app = create_ctfd()
    with app.app_context():
        with form_context(app, headers={"Cookie": "language=de"}) as Forms:
            controls = elements(Forms.language.LanguageForm().language())
            checked = [c["attrs"]["value"] for c in controls if "checked" in c["attrs"]]
            assert checked == ["de"]
    destroy_ctfd(app)


def test_passed_values_are_rendered():
    app = create_ctfd()
    with app.app_context(), form_context(app) as Forms:
        form = Forms.config.AccountSettingsForm(
            domain_whitelist="example.com", num_users=5, team_creation="false"
        )
        assert elements(form.domain_whitelist())[0]["attrs"]["value"] == "example.com"
        assert elements(form.num_users())[0]["attrs"]["value"] == "5"
        assert elements(form.team_creation())[0]["options"] == [
            ("true", "Enabled", False),
            ("false", "Disabled", True),
        ]

        page = SimpleNamespace(title="Rules", content="Be nice", draft=True)
        form = Forms.pages.PageEditForm(obj=page)
        assert elements(form.title())[0]["attrs"]["value"] == "Rules"
        assert elements(form.content())[0]["text"] == "Be nice"
        assert "checked" in elements(form.draft())[0]["attrs"]
        assert "checked" not in elements(form.hidden())[0]["attrs"]

        form = Forms.notifications.NotificationForm(type="alert", sound=False)
        checked = [c for c in elements(form.type()) if "checked" in c["attrs"]]
        assert [c["attrs"]["value"] for c in checked] == ["alert"]
        assert "checked" not in elements(form.sound())[0]["attrs"]
    destroy_ctfd(app)


def test_custom_submit_field():
    """A control named "submit" would hide form.submit() from scripts"""
    app = create_ctfd()
    with app.app_context(), form_context(app):
        from CTFd.forms import BaseForm
        from CTFd.forms.fields import SubmitField

        class DefaultName(BaseForm):
            submit = SubmitField("Send")

        class CustomName(BaseForm):
            submit = SubmitField("Send", name="save")

        for form_class, name in ((DefaultName, "_submit"), (CustomName, "save")):
            form = form_class()
            assert (form.submit.id, form.submit.name) == (name, name)
            assert elements(form.submit()) == [
                {
                    "tag": "input",
                    "attrs": {
                        "id": name,
                        "name": name,
                        "type": "submit",
                        "value": "Send",
                    },
                }
            ]
    destroy_ctfd(app)
