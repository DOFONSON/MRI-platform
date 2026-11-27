from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session

from .config import DATABASE_URL, WORK_DIR

WORK_DIR.mkdir(parents=True, exist_ok=True)
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=10000")


class Base(DeclarativeBase):
    pass


def new_id():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def timestamp(value):
    return value.isoformat(timespec="milliseconds") + "Z" if value else None


@contextmanager
def transaction():
    with Session(engine, expire_on_commit=False) as db, db.begin():
        yield db


def database():
    with transaction() as db:
        yield db

