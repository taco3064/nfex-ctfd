import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url
from sqlalchemy_utils import database_exists

from CTFd.utils.migrations import create_database, drop_database
from tests.helpers import create_ctfd, destroy_ctfd


def test_drop_database_with_open_connection():
    """A PostgreSQL database is dropped even while another session is connected"""
    app = create_ctfd()
    url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
    if not url.drivername.startswith("postgres"):
        destroy_ctfd(app)
        pytest.skip("Only PostgreSQL refuses to drop a database that is in use")

    with app.app_context():
        engine = create_engine(app.db.engine.url)
        conn = engine.connect()
        try:
            conn.execute(text("SELECT 1"))
            drop_database()
            assert not database_exists(app.db.engine.url)
        finally:
            conn.invalidate()
            conn.close()
            engine.dispose()
        create_database()
    destroy_ctfd(app)
