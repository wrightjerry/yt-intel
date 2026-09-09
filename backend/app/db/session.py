from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        # Supabase transaction pooler (PgBouncer :6543) does not keep prepared
        # statements across checkouts → psycopg "prepared statement does not exist".
        # Disabling prepares is safe for local Postgres too.
        _engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            connect_args={"prepare_threshold": None},
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
