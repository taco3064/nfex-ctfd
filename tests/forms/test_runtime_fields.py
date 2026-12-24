"""
Fields that are attached to a form when it is built: custom user and team
fields, brackets, the registration code and the choice of a team captain.
"""

from sqlalchemy import select

from CTFd.models import (
    Brackets,
    TeamFieldEntries,
    Teams,
    UserFieldEntries,
    Users,
)
from CTFd.utils import set_config
from CTFd.utils.user import clear_user_session
from tests.forms.html import elements, named, page_form
from tests.forms.test_rendered_forms import form_context
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_bracket,
    gen_field,
    gen_team,
    login_as_user,
)

# name, field type, required, stored value
FIELDS = [
    ("Required Text", "text", True, "hello"),
    ("Optional Text", "text", False, "world"),
    ("Required Box", "boolean", True, True),
    ("Optional Box", "boolean", False, False),
]


def gen_fields(db, type):
    ids = []
    for name, field_type, is_required, _ in FIELDS:
        field = gen_field(
            db,
            name=name,
            type=type,
            field_type=field_type,
            required=is_required,
            description=f"About {name}",
        )
        ids.append(field.id)
    return ids


def expected_field(field_id, field_type, is_required, stored=None):
    """stored is None on a form that creates an account"""
    name = f"fields[{field_id}]"
    attrs = {"id": name, "name": name}
    if field_type == "text":
        attrs["type"] = "text"
        attrs["value"] = "" if stored is None else stored
    else:
        attrs["type"] = "checkbox"
        attrs["value"] = "y"
        if stored:
            attrs["checked"] = None
    if is_required:
        attrs["required"] = None
    # A stored True renders a bare data-initial and a stored False renders none
    if stored is True:
        attrs["data-initial"] = None
    elif stored is not None and stored is not False:
        attrs["data-initial"] = stored
    return {"tag": "input", "attrs": attrs}


def check_custom_fields(form, ids, stored):
    extra = {field.name: field for field in form.extra if field.name != "bracket_id"}
    assert set(extra) == {f"fields[{i}]" for i in ids}
    for field_id, (name, field_type, is_required, value) in zip(
        ids, FIELDS, strict=True
    ):
        field = extra[f"fields[{field_id}]"]
        assert field is form._fields[field.name]
        assert field.field_type == field_type, name
        assert field.description == f"About {name}"
        assert field.flags.required is is_required, name
        assert elements(field()) == [
            expected_field(field_id, field_type, is_required, value if stored else None)
        ], name


def test_custom_fields_on_user_and_team_forms():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        user_ids = gen_fields(app.db, "user")
        team_ids = gen_fields(app.db, "team")
        team = gen_team(app.db)
        user_id, team_id = team.captain_id, team.id
        for entries, ids, owner in (
            (UserFieldEntries, user_ids, {"user_id": user_id}),
            (TeamFieldEntries, team_ids, {"team_id": team_id}),
        ):
            for field_id, (_, _, _, value) in zip(ids, FIELDS, strict=True):
                app.db.session.add(entries(field_id=field_id, value=value, **owner))
        app.db.session.commit()

        with form_context(app, user_id=user_id) as Forms:
            user = app.db.session.scalars(
                select(Users).filter_by(id=user_id).limit(1)
            ).first()
            team = app.db.session.scalars(
                select(Teams).filter_by(id=team_id).limit(1)
            ).first()

            for form in (
                Forms.auth.RegistrationForm(),
                Forms.users.UserCreateForm(),
            ):
                check_custom_fields(form, user_ids, stored=False)
            for form in (
                Forms.self.SettingsForm(),
                Forms.users.UserEditForm(obj=user),
            ):
                check_custom_fields(form, user_ids, stored=True)
            for form in (
                Forms.teams.TeamRegisterForm(),
                Forms.teams.TeamCreateForm(),
            ):
                check_custom_fields(form, team_ids, stored=False)
            for form in (
                Forms.teams.TeamSettingsForm(obj=team),
                Forms.teams.TeamEditForm(obj=team),
            ):
                check_custom_fields(form, team_ids, stored=True)
    destroy_ctfd(app)


def test_settings_show_non_editable_fields_until_required_fields_are_filled():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        ids = {}
        for type in ("user", "team"):
            required_id = gen_field(app.db, name="Needed", type=type).id
            locked_id = gen_field(
                app.db, name="Locked", type=type, required=False, editable=False
            ).id
            ids[type] = (f"fields[{required_id}]", f"fields[{locked_id}]")
        team = gen_team(app.db)
        user_id, team_id = team.captain_id, team.id

        def settings_fields():
            with form_context(app, user_id=user_id) as Forms:
                team = app.db.session.scalars(
                    select(Teams).filter_by(id=team_id).limit(1)
                ).first()
                user_form = Forms.self.SettingsForm()
                team_form = Forms.teams.TeamSettingsForm(obj=team)
                return (
                    {field.name for field in user_form.extra},
                    {field.name for field in team_form.extra},
                )

        assert settings_fields() == (set(ids["user"]), set(ids["team"]))

        for entries, type, owner in (
            (UserFieldEntries, "user", {"user_id": user_id}),
            (TeamFieldEntries, "team", {"team_id": team_id}),
        ):
            field_id = int(ids[type][0][len("fields[") : -1])
            app.db.session.add(entries(field_id=field_id, value="x", **owner))
        app.db.session.commit()

        assert settings_fields() == ({ids["user"][0]}, {ids["team"][0]})
    destroy_ctfd(app)


def test_bracket_and_registration_code_fields():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        team = gen_team(app.db)
        user_id, team_id = team.captain_id, team.id

        def build(Forms):
            user = app.db.session.scalars(
                select(Users).filter_by(id=user_id).limit(1)
            ).first()
            team = app.db.session.scalars(
                select(Teams).filter_by(id=team_id).limit(1)
            ).first()
            return {
                "users": [
                    Forms.auth.RegistrationForm(),
                    Forms.self.SettingsForm(),
                    Forms.users.UserCreateForm(),
                    Forms.users.UserEditForm(obj=user),
                ],
                "teams": [
                    Forms.teams.TeamRegisterForm(),
                    Forms.teams.TeamCreateForm(),
                    Forms.teams.TeamEditForm(obj=team),
                ],
            }

        with form_context(app, user_id=user_id) as Forms:
            for form in [f for forms in build(Forms).values() for f in forms]:
                assert "bracket_id" not in form._fields
                assert "registration_code" not in form._fields
                assert form.extra == []

        brackets = {}
        for type, model, owner_id in (
            ("users", Users, user_id),
            ("teams", Teams, team_id),
        ):
            gen_bracket(app.db, name=f"{type} bracket", type=type)
            bracket_id = (
                app.db.session.scalars(select(Brackets).filter_by(type=type)).one().id
            )
            app.db.session.scalars(
                select(model).filter_by(id=owner_id).limit(1)
            ).first().bracket_id = bracket_id
            brackets[type] = bracket_id
        set_config("registration_code", "secret")
        app.db.session.commit()
        # The settings form reads the bracket from a cached copy of the user
        clear_user_session(user_id=user_id)

        with form_context(app, user_id=user_id) as Forms:
            forms = build(Forms)
            for kind, kind_forms in forms.items():
                for form in kind_forms:
                    name = form.__class__.__name__
                    fields = {field.name: field for field in form.extra}
                    field = fields["bracket_id"]
                    assert field.field_type == "select", name
                    assert field.flags.required is True, name
                    control = elements(field())[0]
                    assert control["attrs"] == {
                        "id": "bracket_id",
                        "name": "bracket_id",
                        "required": None,
                    }, name
                    # Only the forms for an existing account have a stored bracket
                    stored = ("_SettingsForm", "_UserEditForm", "_TeamEditForm")
                    selected = str(brackets[kind]) if name in stored else None
                    label = f"{kind} bracket - players who are part of the test"
                    options = [("", ""), (str(brackets[kind]), label)]
                    assert control["options"] == [
                        (value, text, value == selected) for value, text in options
                    ], name

            registration = forms["users"][0]
            field = {f.name: f for f in registration.extra}["registration_code"]
            assert field.field_type == "text"
            assert elements(field()) == [
                {
                    "tag": "input",
                    "attrs": {
                        "id": "registration_code",
                        "name": "registration_code",
                        "type": "text",
                        "value": "",
                        "required": None,
                    },
                }
            ]
    destroy_ctfd(app)


def test_pages_mark_only_optional_fields_as_optional():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        user_ids = gen_fields(app.db, "user")
        team_ids = gen_fields(app.db, "team")
        team = gen_team(app.db)
        member = app.db.session.scalars(
            select(Users).filter_by(id=team.captain_id).limit(1)
        ).first()
        lone = Users(name="lone", email="lone@examplectf.com", password="password")
        app.db.session.add(lone)
        app.db.session.commit()

        pages = [(app.test_client(), "/register", "name", user_ids)]
        client = login_as_user(app, name=member.name)
        pages.append((client, "/settings", "confirm", user_ids))
        client = login_as_user(app, name="lone")
        pages.append((client, "/teams/new", "name", team_ids))

        for client, url, form_field, ids in pages:
            response = client.get(url)
            assert response.status_code == 200, url
            controls = named(page_form(response.get_data(as_text=True), form_field))
            for field_id, (name, _, is_required, _) in zip(ids, FIELDS, strict=True):
                # The marker is written between the previous control and this one
                before = controls[f"fields[{field_id}]"]["before"]
                assert ("(Optional)" in before) is not is_required, (url, name)
    destroy_ctfd(app)


def test_captain_form_lists_the_team_members():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        team = gen_team(app.db, member_count=3)
        members = {(str(member.id), member.name) for member in team.members}
        captain_id = str(team.captain_id)
        captain = app.db.session.scalars(
            select(Users).filter_by(id=team.captain_id).limit(1)
        ).first()

        with login_as_user(app, name=captain.name) as client:
            for _ in range(2):
                page = client.get("/team").get_data(as_text=True)
                control = named(page_form(page, "captain_id"))["captain_id"]
                options = control["options"]
                assert len(options) == len(members)
                assert {(value, label) for value, label, _ in options} == members
                assert [value for value, _, chosen in options if chosen] == [captain_id]
    destroy_ctfd(app)
