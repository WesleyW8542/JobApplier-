"""Database engine and per-request session dependency."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


def build_engine(database_url: str) -> Engine:
    return create_engine(database_url, pool_pre_ping=True)


def build_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    """One session per request.

    Services commit explicitly when their unit of work is done. Anything left
    uncommitted (e.g. after an exception) is rolled back when the session closes.
    """
    db: Session = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()
