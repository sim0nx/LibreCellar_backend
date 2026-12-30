# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Database engine, sessions and schema migrations."""

import os
from collections.abc import Iterator
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///./librecellar.db')

engine = create_engine(
  DATABASE_URL,
  connect_args={'check_same_thread': False} if DATABASE_URL.startswith('sqlite') else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def alembic_config() -> Config:
  """Alembic settings: a local alembic.ini if present, else the shipped alembic.ini_sample.

  Returns:
    The settings.
  """
  root = Path(__file__).resolve().parent.parent
  ini = root / 'alembic.ini'
  return Config(str(ini if ini.is_file() else root / 'alembic.ini_sample'))


def run_migrations() -> None:
  """Upgrade the database schema to the latest Alembic revision."""
  command.upgrade(alembic_config(), 'head')


def get_db() -> Iterator[Session]:
  """FastAPI dependency: a database session, closed after the request.

  Yields:
    The session for this request.
  """
  db = SessionLocal()
  try:
    yield db
  finally:
    db.close()
