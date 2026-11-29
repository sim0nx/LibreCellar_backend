# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later

import importlib
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
  monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "test.db"}')
  monkeypatch.setenv('LIBRECELLAR_IMAGE_DIR', str(tmp_path / 'images'))
  monkeypatch.setenv('LIBRECELLAR_FRONTEND_DIST', str(tmp_path / 'dist'))
  # Ignore a developer's config.yaml unless a test provides its own
  if 'LIBRECELLAR_CONFIG' not in os.environ:
    monkeypatch.setenv('LIBRECELLAR_CONFIG', str(tmp_path / 'no-config.yaml'))
  # Re-import so the engine and image dir pick up the per-test environment
  for mod in [m for m in sys.modules if m == 'main' or m.startswith('backend')]:
    sys.modules.pop(mod, None)
  main = importlib.import_module('main')
  from backend.database import SessionLocal
  from backend.models import UserModel
  from backend.security import hash_password

  with TestClient(main.app) as c:
    with SessionLocal() as db:
      for name, admin in (
        ('alice', True),
        ('bob', False),
        ('bobby', False),
        ('carol', False),
      ):
        db.add(
          UserModel(
            username=name,
            password_hash=hash_password(f'{name}-pass'),
            is_admin=admin,
          )
        )
      db.commit()
    yield c


def auth(name: str) -> tuple[str, str]:
  return (name, f'{name}-pass')
