"""Database engine and request-scoped SQLAlchemy session dependency."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.config import settings


engine = None
SessionLocal = None


def get_engine():
    global engine, SessionLocal
    if engine is None:
        engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine


def get_sessionmaker():
    get_engine()
    return SessionLocal


def get_db():
    session_factory = get_sessionmaker()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
