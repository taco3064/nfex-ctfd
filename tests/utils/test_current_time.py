import datetime

from freezegun import freeze_time

from CTFd.models import Notifications, UserTokens
from CTFd.utils.dates import utcnow
from tests.helpers import create_ctfd, destroy_ctfd, gen_user


def real_utc():
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)


def test_utcnow_is_utc_without_a_zone():
    before = real_utc()
    now = utcnow()
    assert now.tzinfo is None
    assert before <= now <= real_utc()


def test_utcnow_follows_a_frozen_clock():
    with freeze_time("2017-10-05 12:34:56"):
        assert utcnow() == datetime.datetime(2017, 10, 5, 12, 34, 56)


def test_template_utcnow_can_be_compared_with_a_stored_date():
    app = create_ctfd()
    with app.app_context():
        user = gen_user(app.db, name="user1", email="user1@examplectf.com")
        template_utcnow = app.jinja_env.globals["utcnow"]
        assert user.created <= template_utcnow()
    destroy_ctfd(app)


def test_default_date_does_not_follow_a_frozen_clock():
    app = create_ctfd()
    with app.app_context():
        # Databases may drop the fraction of a second or round it up
        margin = datetime.timedelta(seconds=1)
        before = real_utc() - margin
        with freeze_time("2017-10-05 12:34:56"):
            app.db.session.add(Notifications(title="title", content="content"))
            app.db.session.commit()
        saved = app.db.session.scalars(app.db.select(Notifications)).one()
        assert saved.date.tzinfo is None
        assert before <= saved.date <= real_utc() + margin
    destroy_ctfd(app)


def test_new_token_expires_30_days_after_a_frozen_time():
    app = create_ctfd()
    with app.app_context():
        user = gen_user(app.db, name="user1", email="user1@examplectf.com")
        with freeze_time("2017-10-05 12:34:56"):
            app.db.session.add(UserTokens(user_id=user.id, value="value"))
            app.db.session.commit()
        token = app.db.session.scalars(app.db.select(UserTokens)).one()
        assert token.expiration == datetime.datetime(2017, 11, 4, 12, 34, 56)
    destroy_ctfd(app)


def test_names_that_plugins_import_stay_importable():
    from CTFd.utils import binary_type, string_types, text_type

    assert string_types == (str,)
    assert text_type is str
    assert binary_type is bytes
