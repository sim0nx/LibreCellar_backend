import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./librecellar.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
    if DATABASE_URL.startswith("sqlite")
    else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def alembic_config():
    """Alembic settings: a local alembic.ini if present, else the shipped alembic.ini_sample."""
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    ini = root / "alembic.ini"
    return Config(str(ini if ini.is_file() else root / "alembic.ini_sample"))


def run_migrations() -> None:
    """Upgrade the database schema to the latest Alembic revision."""
    from alembic import command

    command.upgrade(alembic_config(), "head")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
