import os
import re
from pathlib import Path

from alembic.migration import MigrationContext
from flask import current_app as app
from flask_migrate import Migrate, stamp
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url
from sqlalchemy_utils import create_database as create_database_util
from sqlalchemy_utils import database_exists as database_exists_util
from sqlalchemy_utils import drop_database as drop_database_util

migrations = Migrate()


def get_database_url(url):
    """
    Parse a database URL. A PostgreSQL URL that names no driver selects psycopg2,
    the driver the platform uses, whereas SQLAlchemy would pick psycopg 3 for
    postgresql:// and does not know postgres:// at all.
    """
    url = make_url(url)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg2")
    return url


def create_database():
    url = get_database_url(app.config["SQLALCHEMY_DATABASE_URI"])

    if url.drivername.startswith("mysql"):
        url = url.update_query_dict({"charset": "utf8mb4"})

    # Creates database if the database database does not exist
    if not database_exists_util(url):
        if url.drivername.startswith("mysql"):
            create_database_util(url, encoding="utf8mb4")
        else:
            create_database_util(url)
    return url


def drop_database(url=None):
    url = get_database_url(url or app.config["SQLALCHEMY_DATABASE_URI"])

    # PostgreSQL refuses to drop a database that still has sessions, such as the
    # web server's during an import. SQLAlchemy-Utils no longer ends them itself.
    if url.drivername.startswith("postgresql"):
        engine = create_engine(
            url.set(database="postgres"), isolation_level="AUTOCOMMIT"
        )
        with engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :database AND pid <> pg_backend_pid()"
                ),
                {"database": url.database},
            )
        engine.dispose()

    drop_database_util(url)


def get_current_revision():
    engine = create_engine(app.config.get("SQLALCHEMY_DATABASE_URI"))
    conn = engine.connect()
    context = MigrationContext.configure(conn)
    current_rev = context.get_current_revision()
    return current_rev


def stamp_latest_revision():
    # Get proper migrations directory regardless of cwd
    directory = os.path.join(os.path.dirname(app.root_path), "migrations")
    stamp(directory=directory)


def get_available_revisions():
    revisions = []
    directory = Path(os.path.dirname(app.root_path), "migrations", "versions")
    for f in directory.glob("*.py"):
        with f.open() as migration:
            revision = re.search(r'revision = "(.*?)"', migration.read()).group(1)
            revisions.append(revision)
    return revisions
