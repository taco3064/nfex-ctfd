import datetime
from collections import defaultdict
from typing import Any, Optional

from flask_marshmallow import Marshmallow
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, select
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    column_property,
    mapped_column,
    relationship,
    validates,
)

from CTFd.cache import cache


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)
ma = Marshmallow()

# Bound when this module loads, so that a frozen clock does not change the date
# of a saved record. S3 link signing freezes the clock of the whole process, and
# a solve saved at that moment must still get the real time
_real_now = datetime.datetime.now


def _column_now():
    # The database stores UTC times without a zone
    return _real_now(datetime.UTC).replace(tzinfo=None)


def _token_expiration():
    # Unlike the other date defaults, this one follows a frozen clock
    from CTFd.utils.dates import utcnow

    return utcnow() + datetime.timedelta(days=30)


def get_class_by_tablename(tablename):
    """Return class reference mapped to table.
    https://stackoverflow.com/a/66666783

    :param tablename: String with name of table.
    :return: Class reference or None.
    """
    classes = []
    for m in db.Model.registry.mappers:
        c = m.class_
        if hasattr(c, "__tablename__") and c.__tablename__ == tablename:
            classes.append(c)

    # We didn't find this class
    if len(classes) == 0:
        return None
    # This is a class where we have only one possible candidate.
    # It's either a top level class or a polymorphic class with a specific hardcoded table name
    elif len(classes) == 1:
        return classes[0]
    # In this case we are dealing with a polymorphic table where all of the tables have the same table name.
    # However for us to identify the parent class we can look for the class that defines the polymorphic_on arg
    else:
        for c in classes:
            mapper_args = dict(c.__mapper_args__)
            if mapper_args.get("polymorphic_on") is not None:
                return c


@compiles(db.DateTime, "mysql")
def compile_datetime_mysql(_type, _compiler, **kw):
    """
    This decorator makes the default db.DateTime class always enable fsp to enable millisecond precision
    https://dev.mysql.com/doc/refman/5.7/en/fractional-seconds.html
    https://docs.sqlalchemy.org/en/21/core/custom_types.html#overriding-type-compilation
    """
    return "DATETIME(6)"


class Notifications(db.Model):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    title: Mapped[Optional[str]] = mapped_column(db.Text)
    content: Mapped[Optional[str]] = mapped_column(db.Text)
    date: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id")
    )
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id")
    )

    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Notifications.user_id", lazy="select"
    )
    team: Mapped[Optional["Teams"]] = relationship(
        foreign_keys="Notifications.team_id", lazy="select"
    )

    @property
    def html(self):
        from CTFd.utils.config.pages import build_markdown
        from CTFd.utils.helpers import markup

        return markup(build_markdown(self.content))

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)


class Pages(db.Model):
    __tablename__ = "pages"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    title: Mapped[Optional[str]] = mapped_column(db.String(80))
    route: Mapped[Optional[str]] = mapped_column(db.String(128), unique=True)
    content: Mapped[Optional[str]] = mapped_column(db.Text)
    draft: Mapped[Optional[bool]] = mapped_column(db.Boolean)
    hidden: Mapped[Optional[bool]] = mapped_column(db.Boolean)
    auth_required: Mapped[Optional[bool]] = mapped_column(db.Boolean)
    format: Mapped[Optional[str]] = mapped_column(db.String(80), default="markdown")
    link_target: Mapped[Optional[str]] = mapped_column(db.String(80))

    files: Mapped[list["PageFiles"]] = relationship(back_populates="page")

    @property
    def html(self):
        from CTFd.utils.config.pages import build_html, build_markdown

        if self.format == "markdown":
            return build_markdown(self.content)
        elif self.format == "html":
            return build_html(self.content)
        else:
            return build_markdown(self.content)

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Pages {0}>".format(self.route)


class Challenges(db.Model):
    __tablename__ = "challenges"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    name: Mapped[Optional[str]] = mapped_column(db.String(80))
    description: Mapped[Optional[str]] = mapped_column(db.Text)
    attribution: Mapped[Optional[str]] = mapped_column(db.Text)
    connection_info: Mapped[Optional[str]] = mapped_column(db.Text)
    next_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="SET NULL")
    )
    max_attempts: Mapped[Optional[int]] = mapped_column(db.Integer, default=0)
    value: Mapped[Optional[int]] = mapped_column(db.Integer)
    category: Mapped[Optional[str]] = mapped_column(db.String(80))
    type: Mapped[Optional[str]] = mapped_column(db.String(80))
    state: Mapped[str] = mapped_column(db.String(80), default="visible")
    logic: Mapped[str] = mapped_column(db.String(80), default="any")
    initial: Mapped[Optional[int]] = mapped_column(db.Integer)
    minimum: Mapped[Optional[int]] = mapped_column(db.Integer)
    decay: Mapped[Optional[int]] = mapped_column(db.Integer)
    position: Mapped[int] = mapped_column(db.Integer, default=0)
    function: Mapped[Optional[str]] = mapped_column(db.String(32), default="static")
    scheduled_at: Mapped[Optional[datetime.datetime]] = mapped_column(db.DateTime)

    requirements: Mapped[Optional[Any]] = mapped_column(db.JSON)

    modules: Mapped[list["Modules"]] = relationship(
        secondary="module_challenges",
        order_by="Modules.id",
        lazy="selectin",
        back_populates="challenges",
    )
    files: Mapped[list["ChallengeFiles"]] = relationship(back_populates="challenge")
    tags: Mapped[list["Tags"]] = relationship(back_populates="challenge")
    hints: Mapped[list["Hints"]] = relationship(back_populates="challenge")
    flags: Mapped[list["Flags"]] = relationship(back_populates="challenge")
    comments: Mapped[list["ChallengeComments"]] = relationship(
        back_populates="challenge"
    )
    topics: Mapped[list["ChallengeTopics"]] = relationship(back_populates="challenge")
    solution: Mapped[Optional["Solutions"]] = relationship(back_populates="challenge")
    ratings: Mapped[list["Ratings"]] = relationship(back_populates="challenge")

    class alt_defaultdict(defaultdict):
        """
        This slightly modified defaultdict is intended to allow SQLAlchemy to
        not fail when querying Challenges that contain a missing challenge type.

        e.g. Challenges.query.all() should not fail if `type` is `a_missing_type`
        """

        def __missing__(self, key):
            return self["standard"]

    __mapper_args__ = {
        "polymorphic_identity": "standard",
        "polymorphic_on": type,
        "_polymorphic_map": alt_defaultdict(),
    }

    @property
    def byline(self):
        from CTFd.utils.config.pages import build_markdown
        from CTFd.utils.helpers import markup

        return markup(build_markdown(self.attribution))

    @property
    def html(self):
        from CTFd.utils.config.pages import build_markdown
        from CTFd.utils.helpers import markup

        return markup(build_markdown(self.description))

    @property
    def solution_id(self):
        if self.solution:
            return self.solution.id
        return None

    @property
    def plugin_class(self):
        from CTFd.plugins.challenges import get_chal_class

        return get_chal_class(self.type)

    @property
    def module_ids(self):
        return [m.id for m in self.modules]

    @module_ids.setter
    def module_ids(self, ids):
        if not ids:
            self.modules = []
            return
        self.modules = db.session.scalars(
            select(Modules).where(Modules.id.in_(set(ids)))
        ).all()

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Challenge %r>" % self.name


class Hints(db.Model):
    __tablename__ = "hints"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    title: Mapped[Optional[str]] = mapped_column(db.String(80))
    type: Mapped[Optional[str]] = mapped_column(db.String(80), default="standard")
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )
    content: Mapped[Optional[str]] = mapped_column(db.Text)
    cost: Mapped[Optional[int]] = mapped_column(db.Integer, default=0)
    requirements: Mapped[Optional[Any]] = mapped_column(db.JSON)

    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="hints")

    __mapper_args__ = {"polymorphic_identity": "standard", "polymorphic_on": type}

    @property
    def name(self):
        return "Hint {id}".format(id=self.id)

    @property
    def category(self):
        return self.__tablename__

    @property
    def description(self):
        return "Hint for {name}".format(name=self.challenge.name)

    @property
    def html(self):
        from CTFd.utils.config.pages import build_markdown
        from CTFd.utils.helpers import markup

        return markup(build_markdown(self.content))

    @property
    def prerequisites(self):
        if self.requirements:
            return self.requirements.get("prerequisites", [])
        return []

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Hint %r>" % self.content


class Awards(db.Model):
    __tablename__ = "awards"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE")
    )
    type: Mapped[Optional[str]] = mapped_column(db.String(80), default="standard")
    name: Mapped[Optional[str]] = mapped_column(db.String(80))
    description: Mapped[Optional[str]] = mapped_column(db.Text)
    date: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )
    value: Mapped[Optional[int]] = mapped_column(db.Integer)
    category: Mapped[Optional[str]] = mapped_column(db.String(80))
    icon: Mapped[Optional[str]] = mapped_column(db.Text)
    requirements: Mapped[Optional[Any]] = mapped_column(db.JSON)

    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Awards.user_id", lazy="select"
    )
    team: Mapped[Optional["Teams"]] = relationship(
        foreign_keys="Awards.team_id", lazy="select"
    )

    __mapper_args__ = {"polymorphic_identity": "standard", "polymorphic_on": type}

    @hybrid_property
    def account_id(self):
        from CTFd.utils import get_config

        user_mode = get_config("user_mode")
        if user_mode == "teams":
            return self.team_id
        elif user_mode == "users":
            return self.user_id

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Award %r>" % self.name


class Tags(db.Model):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )
    value: Mapped[Optional[str]] = mapped_column(db.String(80))

    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="tags")

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)


class Topics(db.Model):
    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    value: Mapped[Optional[str]] = mapped_column(db.String(255), unique=True)

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)


class ChallengeTopics(db.Model):
    __tablename__ = "challenge_topics"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )
    topic_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("topics.id", ondelete="CASCADE")
    )

    topic: Mapped[Optional["Topics"]] = relationship(
        foreign_keys="ChallengeTopics.topic_id", lazy="select"
    )
    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="topics")

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)


class Solutions(db.Model):
    __tablename__ = "solutions"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE"), unique=True
    )
    content: Mapped[Optional[str]] = mapped_column(db.Text)
    state: Mapped[str] = mapped_column(db.String(80), default="hidden")

    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="solution")

    @property
    def html(self):
        from CTFd.utils.config.pages import build_markdown
        from CTFd.utils.helpers import markup

        return markup(build_markdown(self.content))

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Solution %r>" % self.id


class Files(db.Model):
    __tablename__ = "files"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    type: Mapped[Optional[str]] = mapped_column(db.String(80), default="standard")
    location: Mapped[Optional[str]] = mapped_column(db.Text)
    sha1sum: Mapped[Optional[str]] = mapped_column(db.String(40))

    __mapper_args__ = {"polymorphic_identity": "standard", "polymorphic_on": type}

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<File type={type} location={location}>".format(
            type=self.type, location=self.location
        )


class ChallengeFiles(Files):
    __mapper_args__ = {"polymorphic_identity": "challenge"}
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )

    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="files")

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)


class PageFiles(Files):
    __mapper_args__ = {"polymorphic_identity": "page"}
    page_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("pages.id")
    )

    page: Mapped[Optional["Pages"]] = relationship(back_populates="files")

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)


class SolutionFiles(Files):
    __mapper_args__ = {"polymorphic_identity": "solution"}
    solution_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("solutions.id", ondelete="CASCADE")
    )


class Flags(db.Model):
    __tablename__ = "flags"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )
    # Free text, not a discriminator that picks a class: plugins may add values
    type: Mapped[Optional[str]] = mapped_column(db.String(80))
    content: Mapped[Optional[str]] = mapped_column(db.Text)
    data: Mapped[Optional[str]] = mapped_column(db.Text)

    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="flags")

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Flag {0} for challenge {1}>".format(self.content, self.challenge_id)


class Users(db.Model):
    __tablename__ = "users"
    __table_args__ = (db.UniqueConstraint("id", "oauth_id"), {})
    # Core attributes
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    oauth_id: Mapped[Optional[int]] = mapped_column(db.Integer, unique=True)
    # User names are not constrained to be unique to allow for official/unofficial teams.
    name: Mapped[Optional[str]] = mapped_column(db.String(128))
    password: Mapped[Optional[str]] = mapped_column(db.String(128))
    email: Mapped[Optional[str]] = mapped_column(db.String(128), unique=True)
    type: Mapped[Optional[str]] = mapped_column(db.String(80))
    secret: Mapped[Optional[str]] = mapped_column(db.String(128))

    # Supplementary attributes
    website: Mapped[Optional[str]] = mapped_column(db.String(128))
    affiliation: Mapped[Optional[str]] = mapped_column(db.String(128))
    country: Mapped[Optional[str]] = mapped_column(db.String(32))
    bracket_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("brackets.id", ondelete="SET NULL")
    )
    hidden: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)
    banned: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)
    verified: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)
    language: Mapped[Optional[str]] = mapped_column(db.String(32), default=None)
    change_password: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)

    # Relationship for Teams
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id")
    )
    team: Mapped[Optional["Teams"]] = relationship(
        foreign_keys="Users.team_id", back_populates="members"
    )

    # Relationship for Brackets
    bracket: Mapped[Optional["Brackets"]] = relationship(
        foreign_keys=[bracket_id], lazy="joined"
    )

    field_entries: Mapped[list["UserFieldEntries"]] = relationship(
        foreign_keys="UserFieldEntries.user_id", lazy="joined", back_populates="user"
    )

    created: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )

    __mapper_args__ = {"polymorphic_identity": "user", "polymorphic_on": type}

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    @validates("password")
    def validate_password(self, key, plaintext):
        from CTFd.utils.crypto import hash_password

        return hash_password(str(plaintext))

    @hybrid_property
    def account_id(self):
        from CTFd.utils import get_config

        user_mode = get_config("user_mode")
        if user_mode == "teams":
            return self.team_id
        elif user_mode == "users":
            return self.id

    @hybrid_property
    def account(self):
        from CTFd.utils import get_config

        user_mode = get_config("user_mode")
        if user_mode == "teams":
            return self.team
        elif user_mode == "users":
            return self

    @property
    def fields(self):
        return self.get_fields(admin=False)

    @property
    def solves(self):
        return self.get_solves(admin=False)

    @property
    def fails(self):
        return self.get_fails(admin=False)

    @property
    def awards(self):
        return self.get_awards(admin=False)

    @property
    def score(self):
        from CTFd.utils.config.visibility import scores_visible

        if scores_visible():
            return self.get_score(admin=False)
        else:
            return None

    @property
    def place(self):
        from CTFd.utils.config.visibility import scores_visible

        if scores_visible():
            return self.get_place(admin=False)
        else:
            return None

    @property
    def filled_all_required_fields(self):
        required_user_fields = set(
            db.session.scalars(select(UserFields.id).filter_by(required=True))
        )
        submitted_user_fields = set(
            db.session.scalars(
                select(UserFieldEntries.field_id).filter_by(user_id=self.id)
            )
        )
        # Require that users select a bracket
        # Count the brackets instead of testing that one exists: with none, the
        # result is the number 0, which callers testing `is False` let through
        missing_bracket = (
            db.session.scalar(
                select(func.count())
                .select_from(Brackets)
                .where(Brackets.type == "users")
            )
            and self.bracket_id is not None
        )
        return required_user_fields.issubset(submitted_user_fields) and missing_bracket

    def get_fields(self, admin=False):
        if admin:
            return self.field_entries

        return [
            entry for entry in self.field_entries if entry.field.public and entry.value
        ]

    def get_solves(self, admin=False):
        from CTFd.utils import get_config
        from CTFd.utils.dates import unix_time_to_utc

        solves = (
            select(Solves).where(Solves.user_id == self.id).order_by(Solves.date.desc())
        )
        freeze = get_config("freeze")
        if freeze and admin is False:
            dt = unix_time_to_utc(freeze)
            solves = solves.where(Solves.date < dt)
        return db.session.scalars(solves).all()

    def get_fails(self, admin=False):
        from CTFd.utils import get_config
        from CTFd.utils.dates import unix_time_to_utc

        fails = (
            select(Fails).where(Fails.user_id == self.id).order_by(Fails.date.desc())
        )
        freeze = get_config("freeze")
        if freeze and admin is False:
            dt = unix_time_to_utc(freeze)
            fails = fails.where(Fails.date < dt)
        return db.session.scalars(fails).all()

    def get_awards(self, admin=False):
        from CTFd.utils import get_config
        from CTFd.utils.dates import unix_time_to_utc

        awards = (
            select(Awards).where(Awards.user_id == self.id).order_by(Awards.date.desc())
        )
        freeze = get_config("freeze")
        if freeze and admin is False:
            dt = unix_time_to_utc(freeze)
            awards = awards.where(Awards.date < dt)
        return db.session.scalars(awards).all()

    @cache.memoize()
    def get_score(self, admin=False):
        from CTFd.utils.dates import unix_time_to_utc

        score = db.func.sum(Challenges.value).label("score")
        user = (
            select(Solves.user_id, score)
            .select_from(Solves)
            .join(Users, Solves.user_id == Users.id)
            .join(Challenges, Solves.challenge_id == Challenges.id)
            .where(Users.id == self.id)
        )

        award_score = db.func.sum(Awards.value).label("award_score")
        award = select(award_score).where(Awards.user_id == self.id)

        if not admin:
            freeze = db.session.scalars(
                select(Configs).filter_by(key="freeze").limit(1)
            ).first()
            if freeze and freeze.value:
                freeze = int(freeze.value)
                freeze = unix_time_to_utc(freeze)
                user = user.where(Solves.date < freeze)
                award = award.where(Awards.date < freeze)

        user = db.session.execute(user.group_by(Solves.user_id)).first()
        award = db.session.execute(award).first()

        if user and award:
            return int(user.score or 0) + int(award.award_score or 0)
        elif user:
            return int(user.score or 0)
        elif award:
            return int(award.award_score or 0)
        else:
            return 0

    @cache.memoize()
    def get_place(self, admin=False, numeric=False):
        """
        This method is generally a clone of CTFd.scoreboard.get_standings.
        The point being that models.py must be self-reliant and have little
        to no imports within the CTFd application as importing from the
        application itself will result in a circular import.
        """
        from CTFd.utils.humanize.numbers import ordinalize
        from CTFd.utils.scores import get_user_standings

        standings = get_user_standings(admin=admin)

        for i, user in enumerate(standings):
            if user.user_id == self.id:
                n = i + 1
                if numeric:
                    return n
                return ordinalize(n)
        else:
            return None


class Admins(Users):
    __tablename__ = "admins"
    __mapper_args__ = {"polymorphic_identity": "admin"}


class Teams(db.Model):
    __tablename__ = "teams"
    __table_args__ = (db.UniqueConstraint("id", "oauth_id"), {})
    # Core attributes
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    oauth_id: Mapped[Optional[int]] = mapped_column(db.Integer, unique=True)
    # Team names are not constrained to be unique to allow for official/unofficial teams.
    name: Mapped[Optional[str]] = mapped_column(db.String(128))
    email: Mapped[Optional[str]] = mapped_column(db.String(128), unique=True)
    password: Mapped[Optional[str]] = mapped_column(db.String(128))
    secret: Mapped[Optional[str]] = mapped_column(db.String(128))

    members: Mapped[list["Users"]] = relationship(
        back_populates="team", foreign_keys="Users.team_id", lazy="joined"
    )

    # Supplementary attributes
    website: Mapped[Optional[str]] = mapped_column(db.String(128))
    affiliation: Mapped[Optional[str]] = mapped_column(db.String(128))
    country: Mapped[Optional[str]] = mapped_column(db.String(32))
    bracket_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("brackets.id", ondelete="SET NULL")
    )
    hidden: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)
    banned: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)

    # Relationship for Users
    captain_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL")
    )
    captain: Mapped[Optional["Users"]] = relationship(foreign_keys=[captain_id])

    # Relationship for Brackets
    bracket: Mapped[Optional["Brackets"]] = relationship(
        foreign_keys=[bracket_id], lazy="joined"
    )

    field_entries: Mapped[list["TeamFieldEntries"]] = relationship(
        foreign_keys="TeamFieldEntries.team_id", lazy="joined", back_populates="team"
    )

    created: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    @validates("password")
    def validate_password(self, key, plaintext):
        from CTFd.utils.crypto import hash_password

        return hash_password(str(plaintext))

    @property
    def fields(self):
        return self.get_fields(admin=False)

    @property
    def solves(self):
        return self.get_solves(admin=False)

    @property
    def fails(self):
        return self.get_fails(admin=False)

    @property
    def awards(self):
        return self.get_awards(admin=False)

    @property
    def score(self):
        from CTFd.utils.config.visibility import scores_visible

        if scores_visible():
            return self.get_score(admin=False)
        else:
            return None

    @property
    def place(self):
        from CTFd.utils.config.visibility import scores_visible

        if scores_visible():
            return self.get_place(admin=False)
        else:
            return None

    @property
    def filled_all_required_fields(self):
        required_team_fields = set(
            db.session.scalars(select(TeamFields.id).filter_by(required=True))
        )
        submitted_team_fields = set(
            db.session.scalars(
                select(TeamFieldEntries.field_id).filter_by(team_id=self.id)
            )
        )
        # Count the brackets instead of testing that one exists: with none, the
        # result is the number 0, which callers testing `is False` let through
        missing_bracket = (
            db.session.scalar(
                select(func.count())
                .select_from(Brackets)
                .where(Brackets.type == "teams")
            )
            and self.bracket_id is not None
        )
        return required_team_fields.issubset(submitted_team_fields) and missing_bracket

    def get_fields(self, admin=False):
        if admin:
            return self.field_entries

        return [
            entry for entry in self.field_entries if entry.field.public and entry.value
        ]

    def get_invite_code(self):
        from flask import current_app  # noqa: I001

        from CTFd.utils.security.signing import hmac, serialize

        secret_key = current_app.config["SECRET_KEY"]
        if isinstance(secret_key, str):
            secret_key = secret_key.encode("utf-8")

        verification_secret = secret_key
        if self.password:
            team_password_key = self.password.encode("utf-8")
            verification_secret += team_password_key

        invite_object = {
            "id": self.id,
            "v": hmac(str(self.id), secret=verification_secret),
        }
        code = serialize(data=invite_object, secret=secret_key)
        return code

    @classmethod
    def load_invite_code(cls, code):
        from flask import current_app  # noqa: I001

        from CTFd.exceptions import TeamTokenExpiredException, TeamTokenInvalidException
        from CTFd.utils.security.signing import (
            BadSignature,
            BadTimeSignature,
            hmac,
            unserialize,
        )

        secret_key = current_app.config["SECRET_KEY"]
        if isinstance(secret_key, str):
            secret_key = secret_key.encode("utf-8")

        # Unserialize the invite code
        try:
            # Links expire after 1 day
            invite_object = unserialize(code, max_age=86400)
        except BadTimeSignature:
            raise TeamTokenExpiredException
        except BadSignature:
            raise TeamTokenInvalidException

        # Load the team by the ID in the invite
        team_id = invite_object["id"]
        team = db.get_or_404(cls, team_id)

        # Create the team specific secret
        verification_secret = secret_key
        if team.password:
            team_password_key = team.password.encode("utf-8")
            verification_secret += team_password_key

        # Verify the team verficiation code
        verified = hmac(str(team.id), secret=verification_secret) == invite_object["v"]
        if verified is False:
            raise TeamTokenInvalidException
        return team

    def get_solves(self, admin=False):
        from CTFd.utils import get_config
        from CTFd.utils.dates import unix_time_to_utc

        member_ids = [member.id for member in self.members]

        solves = (
            select(Solves)
            .where(Solves.user_id.in_(member_ids))
            .order_by(Solves.date.desc())
        )

        freeze = get_config("freeze")
        if freeze and admin is False:
            dt = unix_time_to_utc(freeze)
            solves = solves.where(Solves.date < dt)

        return db.session.scalars(solves).all()

    def get_fails(self, admin=False):
        from CTFd.utils import get_config
        from CTFd.utils.dates import unix_time_to_utc

        member_ids = [member.id for member in self.members]

        fails = (
            select(Fails)
            .where(Fails.user_id.in_(member_ids))
            .order_by(Fails.date.desc())
        )

        freeze = get_config("freeze")
        if freeze and admin is False:
            dt = unix_time_to_utc(freeze)
            fails = fails.where(Fails.date < dt)

        return db.session.scalars(fails).all()

    def get_awards(self, admin=False):
        from CTFd.utils import get_config
        from CTFd.utils.dates import unix_time_to_utc

        member_ids = [member.id for member in self.members]

        awards = (
            select(Awards)
            .where(Awards.user_id.in_(member_ids))
            .order_by(Awards.date.desc())
        )

        freeze = get_config("freeze")
        if freeze and admin is False:
            dt = unix_time_to_utc(freeze)
            awards = awards.where(Awards.date < dt)

        return db.session.scalars(awards).all()

    @cache.memoize()
    def get_score(self, admin=False):
        score = 0
        for member in self.members:
            score += member.get_score(admin=admin)
        return score

    @cache.memoize()
    def get_place(self, admin=False, numeric=False):
        """
        This method is generally a clone of CTFd.scoreboard.get_standings.
        The point being that models.py must be self-reliant and have little
        to no imports within the CTFd application as importing from the
        application itself will result in a circular import.
        """
        from CTFd.utils.humanize.numbers import ordinalize
        from CTFd.utils.scores import get_team_standings  # noqa: I001

        standings = get_team_standings(admin=admin)

        for i, team in enumerate(standings):
            if team.team_id == self.id:
                n = i + 1
                if numeric:
                    return n
                return ordinalize(n)
        else:
            return None


class Submissions(db.Model):
    __tablename__ = "submissions"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE")
    )
    ip: Mapped[Optional[str]] = mapped_column(db.String(46))
    provided: Mapped[Optional[str]] = mapped_column(db.Text)
    type: Mapped[Optional[str]] = mapped_column(db.String(32))
    date: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )

    # Relationships
    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Submissions.user_id", lazy="select"
    )
    team: Mapped[Optional["Teams"]] = relationship(
        foreign_keys="Submissions.team_id", lazy="select"
    )
    challenge: Mapped[Optional["Challenges"]] = relationship(
        foreign_keys="Submissions.challenge_id", lazy="select"
    )

    __mapper_args__ = {"polymorphic_on": type}

    @hybrid_property
    def account_id(self):
        from CTFd.utils import get_config

        user_mode = get_config("user_mode")
        if user_mode == "teams":
            return self.team_id
        elif user_mode == "users":
            return self.user_id

    @hybrid_property
    def account(self):
        from CTFd.utils import get_config

        user_mode = get_config("user_mode")
        if user_mode == "teams":
            return self.team
        elif user_mode == "users":
            return self.user

    @staticmethod
    def get_child(type):
        child_classes = {
            x.polymorphic_identity: x.class_
            for x in Submissions.__mapper__.self_and_descendants
        }
        return child_classes[type]

    def __repr__(self):
        return f"<Submission id={self.id}, challenge_id={self.challenge_id}, ip={self.ip}, provided={self.provided}>"


class Solves(Submissions):
    __tablename__ = "solves"
    __table_args__ = (
        db.UniqueConstraint("challenge_id", "user_id"),
        db.UniqueConstraint("challenge_id", "team_id"),
        {},
    )
    id: Mapped[int] = mapped_column(
        db.ForeignKey("submissions.id", ondelete="CASCADE"), primary_key=True
    )
    challenge_id: Mapped[Optional[int]] = column_property(
        mapped_column(db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")),
        Submissions.challenge_id,
    )
    user_id: Mapped[Optional[int]] = column_property(
        mapped_column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")),
        Submissions.user_id,
    )
    team_id: Mapped[Optional[int]] = column_property(
        mapped_column(db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE")),
        Submissions.team_id,
    )

    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Solves.user_id", lazy="select"
    )
    team: Mapped[Optional["Teams"]] = relationship(
        foreign_keys="Solves.team_id", lazy="select"
    )
    challenge: Mapped[Optional["Challenges"]] = relationship(
        foreign_keys="Solves.challenge_id", lazy="select"
    )

    __mapper_args__ = {"polymorphic_identity": "correct"}


class Fails(Submissions):
    __mapper_args__ = {"polymorphic_identity": "incorrect"}


class Partials(Submissions):
    __mapper_args__ = {"polymorphic_identity": "partial"}


class Discards(Submissions):
    __mapper_args__ = {"polymorphic_identity": "discard"}


class Ratelimiteds(Submissions):
    __mapper_args__ = {"polymorphic_identity": "ratelimited"}


class Unlocks(db.Model):
    __tablename__ = "unlocks"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE")
    )
    ip: Mapped[Optional[str]] = mapped_column(db.String(46))
    target: Mapped[Optional[int]] = mapped_column(db.Integer)
    date: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )
    type: Mapped[Optional[str]] = mapped_column(db.String(32))

    __mapper_args__ = {"polymorphic_on": type}

    @hybrid_property
    def account_id(self):
        from CTFd.utils import get_config

        user_mode = get_config("user_mode")
        if user_mode == "teams":
            return self.team_id
        elif user_mode == "users":
            return self.user_id

    def __repr__(self):
        return "<Unlock %r>" % self.id


class HintUnlocks(Unlocks):
    __mapper_args__ = {"polymorphic_identity": "hints"}


class SolutionUnlocks(Unlocks):
    __mapper_args__ = {"polymorphic_identity": "solutions"}


class Tracking(db.Model):
    __tablename__ = "tracking"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    # Free text, not a discriminator that picks a class: plugins may add values
    type: Mapped[Optional[str]] = mapped_column(db.String(32))
    ip: Mapped[Optional[str]] = mapped_column(db.String(46))
    user_agent: Mapped[Optional[str]] = mapped_column(db.String(256))
    target: Mapped[Optional[int]] = mapped_column(db.Integer)
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    date: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )

    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Tracking.user_id", lazy="select"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Tracking %r>" % self.ip


class Configs(db.Model):
    __tablename__ = "config"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    key: Mapped[Optional[str]] = mapped_column(db.Text)
    value: Mapped[Optional[str]] = mapped_column(db.Text)

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)


class Tokens(db.Model):
    __tablename__ = "tokens"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    type: Mapped[Optional[str]] = mapped_column(db.String(32))
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    created: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )
    expiration: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime,
        default=_token_expiration,
    )
    description: Mapped[Optional[str]] = mapped_column(db.Text)
    value: Mapped[Optional[str]] = mapped_column(db.String(128), unique=True)

    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Tokens.user_id", lazy="select"
    )

    __mapper_args__ = {"polymorphic_on": type}

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Token %r>" % self.id


class UserTokens(Tokens):
    __mapper_args__ = {"polymorphic_identity": "user"}


class Comments(db.Model):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    type: Mapped[Optional[str]] = mapped_column(db.String(80), default="standard")
    content: Mapped[Optional[str]] = mapped_column(db.Text)
    date: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )
    author_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    author: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Comments.author_id", lazy="select"
    )

    @property
    def html(self):
        from CTFd.utils.config.pages import build_markdown
        from CTFd.utils.helpers import markup

        return markup(build_markdown(self.content, sanitize=True))

    __mapper_args__ = {"polymorphic_identity": "standard", "polymorphic_on": type}


class ChallengeComments(Comments):
    __mapper_args__ = {"polymorphic_identity": "challenge"}
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )

    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="comments")


class UserComments(Comments):
    __mapper_args__ = {"polymorphic_identity": "user"}
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )


class TeamComments(Comments):
    __mapper_args__ = {"polymorphic_identity": "team"}
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE")
    )


class PageComments(Comments):
    __mapper_args__ = {"polymorphic_identity": "page"}
    page_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("pages.id", ondelete="CASCADE")
    )


class Fields(db.Model):
    __tablename__ = "fields"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    name: Mapped[Optional[str]] = mapped_column(db.Text)
    type: Mapped[Optional[str]] = mapped_column(db.String(80), default="standard")
    field_type: Mapped[Optional[str]] = mapped_column(db.String(80))
    description: Mapped[Optional[str]] = mapped_column(db.Text)
    required: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)
    public: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)
    editable: Mapped[Optional[bool]] = mapped_column(db.Boolean, default=False)

    __mapper_args__ = {"polymorphic_identity": "standard", "polymorphic_on": type}


class UserFields(Fields):
    __mapper_args__ = {"polymorphic_identity": "user"}


class TeamFields(Fields):
    __mapper_args__ = {"polymorphic_identity": "team"}


class FieldEntries(db.Model):
    __tablename__ = "field_entries"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    type: Mapped[Optional[str]] = mapped_column(db.String(80), default="standard")
    value: Mapped[Optional[Any]] = mapped_column(db.JSON)
    field_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("fields.id", ondelete="CASCADE")
    )

    field: Mapped[Optional["Fields"]] = relationship(
        foreign_keys="FieldEntries.field_id", lazy="joined"
    )

    __mapper_args__ = {"polymorphic_identity": "standard", "polymorphic_on": type}

    @hybrid_property
    def name(self):
        return self.field.name

    @hybrid_property
    def description(self):
        return self.field.description


class UserFieldEntries(FieldEntries):
    __mapper_args__ = {"polymorphic_identity": "user"}
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="UserFieldEntries.user_id", back_populates="field_entries"
    )


class TeamFieldEntries(FieldEntries):
    __mapper_args__ = {"polymorphic_identity": "team"}
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE")
    )
    team: Mapped[Optional["Teams"]] = relationship(
        foreign_keys="TeamFieldEntries.team_id", back_populates="field_entries"
    )


class Brackets(db.Model):
    __tablename__ = "brackets"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    name: Mapped[Optional[str]] = mapped_column(db.String(255))
    description: Mapped[Optional[str]] = mapped_column(db.Text)
    type: Mapped[Optional[str]] = mapped_column(db.String(80))


class Audiences(db.Model):
    __tablename__ = "audiences"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    name: Mapped[str] = mapped_column(db.String(80))
    description: Mapped[Optional[str]] = mapped_column(db.Text)
    # Discriminator reserved so a future v2 can fold brackets into audiences
    # (e.g. type="bracket") without a schema migration.
    type: Mapped[str] = mapped_column(db.String(80), default="standard")

    modules: Mapped[list["Modules"]] = relationship(
        secondary="module_audience_access",
        lazy="select",
        viewonly=True,
        back_populates="audiences",
    )
    members: Mapped[list["AudienceMembers"]] = relationship(
        lazy="select",
        back_populates="audience",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __mapper_args__ = {"polymorphic_identity": "standard", "polymorphic_on": type}

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    @property
    def size(self):
        return db.session.scalar(
            select(func.count())
            .select_from(AudienceMembers)
            .where(AudienceMembers.audience_id == self.id)
        )

    def __repr__(self):
        return "<Audience %r>" % self.name


class AudienceMembers(db.Model):
    __tablename__ = "audience_members"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    audience_id: Mapped[int] = mapped_column(
        db.Integer, db.ForeignKey("audiences.id", ondelete="CASCADE")
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    team_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("teams.id", ondelete="CASCADE")
    )

    audience: Mapped[Optional["Audiences"]] = relationship(
        foreign_keys=[audience_id], lazy="select", back_populates="members"
    )
    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys=[user_id], lazy="select"
    )
    team: Mapped[Optional["Teams"]] = relationship(
        foreign_keys=[team_id], lazy="select"
    )

    @hybrid_property
    def account_id(self):
        from CTFd.utils import get_config

        user_mode = get_config("user_mode")
        if user_mode == "teams":
            return self.team_id
        elif user_mode == "users":
            return self.user_id

    __table_args__ = (
        db.UniqueConstraint("audience_id", "user_id", name="uq_audience_user"),
        db.UniqueConstraint("audience_id", "team_id", name="uq_audience_team"),
    )


class Modules(db.Model):
    __tablename__ = "modules"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    name: Mapped[str] = mapped_column(db.String(80))
    description: Mapped[Optional[str]] = mapped_column(db.Text)

    challenges: Mapped[list["Challenges"]] = relationship(
        secondary="module_challenges", lazy="select", back_populates="modules"
    )
    audiences: Mapped[list["Audiences"]] = relationship(
        secondary="module_audience_access",
        lazy="select",
        viewonly=True,
        back_populates="modules",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Module %r>" % self.name


class ModuleAudienceAccess(db.Model):
    __tablename__ = "module_audience_access"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    module_id: Mapped[int] = mapped_column(
        db.Integer, db.ForeignKey("modules.id", ondelete="CASCADE")
    )
    audience_id: Mapped[int] = mapped_column(
        db.Integer, db.ForeignKey("audiences.id", ondelete="CASCADE")
    )

    module: Mapped[Optional["Modules"]] = relationship(
        foreign_keys=[module_id], lazy="select"
    )
    audience: Mapped[Optional["Audiences"]] = relationship(
        foreign_keys=[audience_id], lazy="select"
    )

    __table_args__ = (
        db.UniqueConstraint("module_id", "audience_id", name="uq_module_audience"),
    )


class ModuleChallenges(db.Model):
    __tablename__ = "module_challenges"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    module_id: Mapped[int] = mapped_column(
        db.Integer, db.ForeignKey("modules.id", ondelete="CASCADE")
    )
    challenge_id: Mapped[int] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )

    __table_args__ = (
        db.UniqueConstraint("module_id", "challenge_id", name="uq_module_challenge"),
    )


class Ratings(db.Model):
    __tablename__ = "ratings"
    id: Mapped[int] = mapped_column(db.Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE")
    )
    challenge_id: Mapped[Optional[int]] = mapped_column(
        db.Integer, db.ForeignKey("challenges.id", ondelete="CASCADE")
    )
    value: Mapped[Optional[int]] = mapped_column(db.Integer)
    review: Mapped[Optional[str]] = mapped_column(db.String(2000))
    date: Mapped[Optional[datetime.datetime]] = mapped_column(
        db.DateTime, default=_column_now
    )

    user: Mapped[Optional["Users"]] = relationship(
        foreign_keys="Ratings.user_id", lazy="select"
    )
    challenge: Mapped[Optional["Challenges"]] = relationship(back_populates="ratings")

    # Ensure one rating per user per challenge
    __table_args__ = (db.UniqueConstraint("user_id", "challenge_id"),)

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)

    def __repr__(self):
        return "<Rating user_id={} challenge_id={} value={}>".format(
            self.user_id, self.challenge_id, self.value
        )
