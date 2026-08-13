"""
backend/app/core/db.py — SQLAlchemy engine/session wiring.

Nothing in the codebase previously created an engine or session, so the
models in app/models/database.py were never actually connected to Postgres
despite docker-compose running a `db` service — every API endpoint just
returned in-memory or randomly generated data. This is the first real
DB-backed flow (see app/api/weighbridge.py).
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import settings

engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
