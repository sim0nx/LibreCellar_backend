# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alembic environment: runs migrations against the application's database engine."""

from logging.config import fileConfig

from alembic import context

from backend.database import engine
from backend.models import Base

config = context.config

if config.config_file_name is not None:
  # Keep uvicorn's loggers alive when migrations run at application startup
  fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
  """Emit the migration SQL without connecting to the database."""
  context.configure(
    url=str(engine.url),
    target_metadata=target_metadata,
    literal_binds=True,
    dialect_opts={'paramstyle': 'named'},
    render_as_batch=True,
  )
  with context.begin_transaction():
    context.run_migrations()


def run_migrations_online() -> None:
  """Apply the migrations to the database."""
  with engine.connect() as connection:
    context.configure(
      connection=connection,
      target_metadata=target_metadata,
      # SQLite cannot ALTER constraints in place; batch mode recreates the table
      render_as_batch=True,
    )
    with context.begin_transaction():
      context.run_migrations()


if context.is_offline_mode():
  run_migrations_offline()
else:
  run_migrations_online()
