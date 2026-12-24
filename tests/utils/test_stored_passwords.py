"""
Accounts created by earlier releases must still be able to sign in, so the
password hashes those releases stored have to keep being accepted when the
hashing libraries change.
"""

import re

import pytest
from sqlalchemy import select, update

from CTFd.models import Teams, Users
from CTFd.utils.crypto import hash_password, verify_password
from tests.helpers import create_ctfd, destroy_ctfd, gen_team, gen_user, login_as_user

# Two passwords longer than 72 bytes that differ only after byte 72, where plain
# bcrypt stops reading its input
LONG_A = "a" * 72 + "A"
LONG_B = "a" * 72 + "B"

# Fixed hashes of invented passwords in each form that earlier releases stored.
# They are literals so that the library under test never generates its own input.
STORED = {
    # passlib before 1.7
    "2a": {
        "asdf": "$bcrypt-sha256$2a,12$4QUVuP1o0vTAyO01MNA7Ze$nvMz9D0kSqtmpTFlh4Zi390H7UkFaTy",
        "": "$bcrypt-sha256$2a,12$kJIaeHSrkVOuc3BpgeKyH.$1YV83TnHQ/KXmMnIOnNb6hFqyX9NJiq",
        "pässwörd-密碼-🔑": "$bcrypt-sha256$2a,12$/fsFwVnahz4L/JN3fM0yHe$0.vOiTIBem87kcjMPA/cHbNgRhNlKvO",
        LONG_A: "$bcrypt-sha256$2a,12$31N/1YZ86QhNlA.PHFKh.e$WAOY1sQF1JGt1YCX1KJMsrFa.5dUHUG",
        LONG_B: "$bcrypt-sha256$2a,12$XUyQaIymarJxgFOvrWVRPe$2jCAALEOFEU/EmdwrgsNt0pfMxQRFLG",
    },
    # passlib 1.7.1 and 1.7.2
    "2b": {
        "asdf": "$bcrypt-sha256$2b,12$MNgaUNO6CCN.dFt5WtA.s.$qxrfZ6SYAROOF05H0UL9a6FHIROlBPG",
        "": "$bcrypt-sha256$2b,12$s.UJCh.VbwPNP5/oTPMige$8HCA78NjAqWg6ZFtb2MvHFT6rs3LVeq",
        "pässwörd-密碼-🔑": "$bcrypt-sha256$2b,12$SBmv0i8NEfMSmI6OT3AvGu$yCcyMvgGrgt4w.2MYXOHh.5fB7w/sB.",
        LONG_A: "$bcrypt-sha256$2b,12$hvQKqy8fvKE0L2YTkOQqA.$T5Q8J9MHfKLvO4USZrRASk4pjc6Qj8.",
        LONG_B: "$bcrypt-sha256$2b,12$RFWRRYMRjXLsABBS/mOpqu$0PAtGUUFQfnz1.cKs26wLVP6WLWICri",
    },
    # passlib 1.7.4
    "v2": {
        "asdf": "$bcrypt-sha256$v=2,t=2b,r=12$MtbscM4XRxoIBKQfGRglQ.$570QFJ2vMJiJGbxKr0ne6Pt9eK2kCF6",
        "": "$bcrypt-sha256$v=2,t=2b,r=12$ZSXFules4X1eGu0xOgMw2e$OVsu.KTQFqEEbNSZqq0jQkv97bsQaMm",
        "pässwörd-密碼-🔑": "$bcrypt-sha256$v=2,t=2b,r=12$X535s37VD9p.3gyNwNrKa.$iWo6CrGA8e28dOgeIYJ45mf.TLowmnm",
        LONG_A: "$bcrypt-sha256$v=2,t=2b,r=12$Dg1ux1fykPGkW2QLpyhzuu$n/PDrogOMWop796cV7qPDcNnkJnmega",
        LONG_B: "$bcrypt-sha256$v=2,t=2b,r=12$6Nn0oeGGYTIrCNaBeKFW1.$BwMFRzmQ7yC/IyEfrUQ/sU860tzev0e",
    },
}

MALFORMED = [
    "",
    "asdf",
    # A plain bcrypt hash of "asdf"
    "$2b$12$6cxdNwK9NqfNRbKGIX11COsuj7mHGbws9nEYdIJRZPg/sSavqJDMW",
    # No digest
    "$bcrypt-sha256$v=2,t=2b,r=12$MtbscM4XRxoIBKQfGRglQ.",
    # Digest one character short
    "$bcrypt-sha256$v=2,t=2b,r=12$MtbscM4XRxoIBKQfGRglQ.$570QFJ2vMJiJGbxKr0ne6Pt9eK2kCF",
    # Unknown version
    "$bcrypt-sha256$v=3,t=2b,r=12$MtbscM4XRxoIBKQfGRglQ.$570QFJ2vMJiJGbxKr0ne6Pt9eK2kCF6",
]


@pytest.mark.parametrize("form", STORED)
def test_verify_stored_hashes(form):
    for password, stored in STORED[form].items():
        assert verify_password(password, stored) is True
        assert verify_password("wrong", stored) is False


@pytest.mark.parametrize("form", STORED)
def test_stored_hashes_of_long_passwords_are_not_cut_off(form):
    hashes = STORED[form]
    assert verify_password(LONG_B, hashes[LONG_A]) is False
    assert verify_password("a" * 72, hashes[LONG_A]) is False
    assert verify_password(LONG_A, hashes[LONG_B]) is False


def test_new_hash_has_present_format_and_work_factor():
    first = hash_password("asdf")
    second = hash_password("asdf")
    pattern = r"\$bcrypt-sha256\$v=2,t=2b,r=12\$[./A-Za-z0-9]{22}\$[./A-Za-z0-9]{31}"
    assert re.fullmatch(pattern, first)
    assert re.fullmatch(pattern, second)
    assert first != second


def test_new_hash_of_long_password_is_not_cut_off():
    hashed = hash_password(LONG_A)
    assert verify_password(LONG_A, hashed) is True
    assert verify_password(LONG_B, hashed) is False
    assert verify_password("a" * 72, hashed) is False


def test_verify_missing_hash():
    with pytest.raises(TypeError):
        verify_password("asdf", None)


@pytest.mark.parametrize("stored", MALFORMED)
def test_verify_malformed_hash(stored):
    with pytest.raises(ValueError):
        verify_password("asdf", stored)


def store_hash(db, model, object_id, stored):
    """
    Store a hash as it is. Assigning to the password attribute would hash it
    again, while a bulk update skips the model's validator.
    """
    db.session.execute(
        update(model).filter_by(id=object_id).values({"password": stored})
    )
    db.session.commit()
    assert db.session.scalar(select(model.password).filter_by(id=object_id)) == stored
    db.session.close()


def post_form(client, url, **data):
    client.get(url)
    with client.session_transaction() as sess:
        data["nonce"] = sess.get("nonce")
    return client.post(url, data=data)


def is_signed_in(client):
    with client.session_transaction() as sess:
        return "id" in sess


def get_team_id(db, user_id):
    team_id = db.session.scalar(select(Users.team_id).filter_by(id=user_id))
    db.session.close()
    return team_id


def test_login_with_stored_hashes():
    app = create_ctfd()
    with app.app_context():
        for form, hashes in STORED.items():
            name = "user-" + form
            user = gen_user(app.db, name=name, email=form + "@examplectf.com")
            store_hash(app.db, Users, user.id, hashes["asdf"])

            client = login_as_user(app, name, "wrong", raise_for_error=False)
            assert not is_signed_in(client)

            client = login_as_user(app, name, "asdf")
            assert client.get("/settings").status_code == 200
    destroy_ctfd(app)


def test_join_team_with_stored_hashes():
    app = create_ctfd(user_mode="teams")
    with app.app_context():
        for form, hashes in STORED.items():
            # A user can only join one team, so each form gets its own user
            name = "user-" + form
            user_id = gen_user(app.db, name=name, email=form + "@examplectf.com").id
            team_name = "team-" + form
            team_id = gen_team(
                app.db,
                name=team_name,
                email=team_name + "@examplectf.com",
                member_count=0,
            ).id
            store_hash(app.db, Teams, team_id, hashes["asdf"])
            client = login_as_user(app, name)

            post_form(client, "/teams/join", name=team_name, password="wrong")
            assert get_team_id(app.db, user_id) is None

            r = post_form(client, "/teams/join", name=team_name, password="asdf")
            assert r.status_code == 302
            assert get_team_id(app.db, user_id) == team_id
    destroy_ctfd(app)


def test_login_and_join_team_with_missing_or_malformed_hash():
    """
    Record what happens today. The 500 answers are present behaviour and not a
    desired result.
    """
    app = create_ctfd(user_mode="teams")
    # Let the client receive the 500 answer instead of the exception
    app.config["PROPAGATE_EXCEPTIONS"] = False
    with app.app_context():
        missing_id = gen_user(app.db, name="missing", email="missing@ctf.com").id
        store_hash(app.db, Users, missing_id, None)
        malformed_id = gen_user(app.db, name="malformed", email="malformed@ctf.com").id
        store_hash(app.db, Users, malformed_id, "asdf")

        client = app.test_client()
        r = post_form(client, "/login", name="missing", password="asdf")
        assert r.status_code == 200
        assert "3rd party authentication provider" in r.get_data(as_text=True)
        assert not is_signed_in(client)

        client = app.test_client()
        r = post_form(client, "/login", name="malformed", password="asdf")
        assert r.status_code == 500
        assert not is_signed_in(client)

        user_id = gen_user(app.db).id
        client = login_as_user(app, "user_name")
        for name, stored in [("missing", None), ("malformed", "asdf")]:
            team_id = gen_team(
                app.db, name=name, email=name + "@team.com", member_count=0
            ).id
            store_hash(app.db, Teams, team_id, stored)

            r = post_form(client, "/teams/join", name=name, password="asdf")
            assert r.status_code == 500
            assert get_team_id(app.db, user_id) is None
    destroy_ctfd(app)
