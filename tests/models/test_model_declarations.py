import subprocess
import sys

from tests.helpers import create_ctfd, destroy_ctfd, gen_team, gen_user

PLUGIN_STYLE_MODEL = """
from CTFd.models import db
from tests.helpers import create_ctfd, destroy_ctfd, gen_challenge


class PluginNotes(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    note = db.Column(db.String(80))
    challenge_id = db.Column(db.Integer, db.ForeignKey("challenges.id"))
    challenge = db.relationship(
        "Challenges", backref=db.backref("plugin_notes", lazy="dynamic")
    )


app = create_ctfd()
with app.app_context():
    PluginNotes.__table__.create(db.engine, checkfirst=True)
    challenge = gen_challenge(db)
    db.session.add(PluginNotes(note="hello", challenge=challenge))
    db.session.commit()

    saved = PluginNotes.query.filter_by(note="hello").one()
    assert saved.challenge.id == challenge.id
    assert challenge.plugin_notes.count() == 1
destroy_ctfd(app)
"""


def test_plugin_style_model_can_be_saved_and_queried():
    """A model declared with db.Model and db.Column, as plugins do, still works"""
    # A separate interpreter keeps the table and mapping away from other tests
    result = subprocess.run(
        [sys.executable, "-c", PLUGIN_STYLE_MODEL], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_required_fields_are_filled_without_fields_and_brackets():
    """Accounts are not held back when there is nothing for them to fill in"""
    # Callers test `is False`, so any other falsy value lets the account through
    app = create_ctfd()
    with app.app_context():
        user = gen_user(app.db)
        assert user.filled_all_required_fields is not False
    destroy_ctfd(app)

    app = create_ctfd(user_mode="teams")
    with app.app_context():
        team = gen_team(app.db, member_count=1)
        assert team.filled_all_required_fields is not False
        assert team.members[0].filled_all_required_fields is not False
    destroy_ctfd(app)
