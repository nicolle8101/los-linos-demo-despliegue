"""Base de datos. SQLite sin DATABASE_URL; PostgreSQL cuando se configura explícitamente."""
from __future__ import annotations
import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

class Base(DeclarativeBase):
    pass

def get_database_url() -> str:
    return os.getenv("DATABASE_URL") or "sqlite:///./los_linos_local.db"

def create_db_engine(url: str):
    # La ausencia de DATABASE_URL selecciona SQLite; NO ocultar una caída de PostgreSQL.
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite:"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite:"):
        @event.listens_for(engine, "connect")
        def enable_fk(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine

def get_session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
