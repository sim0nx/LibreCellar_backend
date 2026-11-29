# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Server settings from environment variables and the optional config.yaml."""

import os
from pathlib import Path
from typing import Any

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent

# Optional settings file (see config.yaml_sample); LIBRECELLAR_CONFIG points to another file
CONFIG_FILE = Path(os.getenv('LIBRECELLAR_CONFIG', PROJECT_DIR / 'config.yaml'))


def _load_config(path: Path) -> dict[str, Any]:
  """The settings in `path`, or none when the file does not exist."""
  if not path.is_file():
    return {}
  with path.open(encoding='utf-8') as f:
    data = yaml.safe_load(f) or {}
  if not isinstance(data, dict):
    msg = f'{path}: expected a mapping of settings'
    raise TypeError(msg)
  return data


_config = _load_config(CONFIG_FILE)
_cors = _config.get('cors') or {}
if not isinstance(_cors, dict):
  msg = f"{CONFIG_FILE}: 'cors' must be a mapping"
  raise TypeError(msg)

# Browser origins allowed to call the API from another site (CORS); none by default, so only
# the web app served by this server can. The Android app does not need CORS.
CORS_ALLOW_ORIGINS: list[str] = _cors.get('allow_origins') or []
if not isinstance(CORS_ALLOW_ORIGINS, list) or not all(isinstance(o, str) for o in CORS_ALLOW_ORIGINS):
  msg = f"{CONFIG_FILE}: 'cors.allow_origins' must be a list of origins"
  raise ValueError(msg)
CORS_ALLOW_CREDENTIALS = bool(_cors.get('allow_credentials', False))

# Largest bottle picture accepted by POST /api/images/upload
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# Configurable storage path for bottle pictures; each owner gets a subfolder named by user id
IMAGE_DIR = Path(os.getenv('LIBRECELLAR_IMAGE_DIR', './data/images'))

# Built web app (`npm run build` in frontend/), served at / when present
FRONTEND_DIST = Path(os.getenv('LIBRECELLAR_FRONTEND_DIST', PROJECT_DIR / 'frontend' / 'dist'))

# Lifetime of a web app login; extended while it is being used
SESSION_DAYS = int(os.getenv('LIBRECELLAR_SESSION_DAYS', '14'))
