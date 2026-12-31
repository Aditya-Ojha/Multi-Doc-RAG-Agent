import os
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=create_engine(os.environ["DATABASE_URL"]))


def get_db():
    with get_session_factory()() as session:
        yield session