"""Shared FastAPI database dependencies."""

from __future__ import annotations

import os
from collections.abc import Generator

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import create_db_engine, create_session_factory

_engine = None
_session_factory = None


def get_database_url() -> str:
    return os.getenv("DATABASE_URL", "sqlite:///./data/skills.db")


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_db_engine(get_database_url())
    return _engine


def get_session_factory():
    global _session_factory
    if _session_factory is None:
        _session_factory = create_session_factory(get_engine())
    return _session_factory


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()
