# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Server settings from environment variables and the optional config.yaml."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

PROJECT_DIR = Path(__file__).resolve().parent.parent

# Optional settings file (see config.yaml_sample); LIBRECELLAR_CONFIG points to another file
CONFIG_FILE = Path(os.getenv('LIBRECELLAR_CONFIG', PROJECT_DIR / 'config.yaml'))


def _load_config(path: Path) -> dict[str, Any]:
  """The settings in `path`; empty when the file does not exist.

  Args:
    path: The settings file.

  Returns:
    The settings by section.

  Raises:
    TypeError: If the file is not a mapping.
  """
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
_origins = _cors.get('allow_origins') or []
if not isinstance(_origins, list) or not all(isinstance(o, str) for o in _origins):
  msg = f"{CONFIG_FILE}: 'cors.allow_origins' must be a list of origins"
  raise ValueError(msg)
CORS_ALLOW_ORIGINS = [str(origin) for origin in _origins]
CORS_ALLOW_CREDENTIALS = bool(_cors.get('allow_credentials', False))


@dataclass(frozen=True)
class OidcSettings:
  """Login through an OpenID Connect provider (section `oidc` of config.yaml).

  Attributes:
    issuer: The provider, exactly as it names itself.
    client_id: Id of this server at the provider.
    client_secret: Secret of this server at the provider.
    redirect_uri: Callback address, registered at the provider.
    scopes: Scopes to ask the provider for; `openid` is always one of them.
    display_name: Name on the login button.
  """

  issuer: str
  client_id: str
  client_secret: str
  redirect_uri: str
  scopes: tuple[str, ...]
  display_name: str


def _https_url(name: str, value: object) -> str:
  """Check an address from the settings: https, or plain http on this machine for development.

  Args:
    name: Name of the setting in the `oidc` section, for the error message.
    value: The configured value.

  Returns:
    The address, unchanged.

  Raises:
    ValueError: If it is anything else.
  """
  url = urlsplit(value) if isinstance(value, str) else None
  if url is None or url.hostname is None or not (url.scheme == 'https' or (url.scheme == 'http' and url.hostname in {'localhost', '127.0.0.1'})):
    msg = f"{CONFIG_FILE}: 'oidc.{name}' must be an https:// address"
    raise ValueError(msg)
  return str(value)


def _oidc_settings(raw: object) -> OidcSettings | None:
  """The `oidc` section, or None when it is missing or not enabled.

  Args:
    raw: The section as read from the file, None if missing.

  Returns:
    The checked settings, or None.

  Raises:
    TypeError: If the section is not a mapping.
    ValueError: If a setting is missing, unknown or not usable.
  """
  if raw is None:
    return None
  if not isinstance(raw, dict):
    msg = f"{CONFIG_FILE}: 'oidc' must be a mapping"
    raise TypeError(msg)
  if unknown := set(raw) - {'enabled', 'issuer', 'client_id', 'client_secret', 'redirect_uri', 'scopes', 'display_name'}:
    msg = f"{CONFIG_FILE}: unknown settings in 'oidc': {', '.join(sorted(map(str, unknown)))}"
    raise ValueError(msg)
  if raw.get('enabled') is not True:
    return None
  secret = os.getenv('LIBRECELLAR_OIDC_CLIENT_SECRET', '')
  if not secret:
    secret = str(raw.get('client_secret') or '')
  if not raw.get('client_id') or not secret:
    msg = f"{CONFIG_FILE}: 'oidc' needs client_id and client_secret (or LIBRECELLAR_OIDC_CLIENT_SECRET)"
    raise ValueError(msg)
  scopes = raw.get('scopes', ['openid', 'email', 'profile'])
  if not isinstance(scopes, list) or 'openid' not in scopes:
    msg = f"{CONFIG_FILE}: 'oidc.scopes' must be a list with openid in it"
    raise ValueError(msg)
  redirect_uri = _https_url('redirect_uri', raw.get('redirect_uri'))
  if urlsplit(redirect_uri).path != OIDC_CALLBACK_PATH:
    msg = f"{CONFIG_FILE}: 'oidc.redirect_uri' must end with {OIDC_CALLBACK_PATH}"
    raise ValueError(msg)
  return OidcSettings(
    issuer=_https_url('issuer', raw.get('issuer')),
    client_id=str(raw['client_id']),
    client_secret=secret,
    redirect_uri=redirect_uri,
    scopes=tuple(map(str, scopes)),
    display_name=str(raw.get('display_name') or 'Single sign-on'),
  )


OIDC_CALLBACK_PATH = '/api/auth/oidc/callback'
# None: only local accounts
OIDC = _oidc_settings(_config.get('oidc'))

# Largest bottle picture accepted by POST /api/images/upload
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# Configurable storage path for bottle pictures; each owner gets a subfolder named by user id
IMAGE_DIR = Path(os.getenv('LIBRECELLAR_IMAGE_DIR', './data/images'))

# Built web app (`npm run build` in frontend/), served at / when present
FRONTEND_DIST = Path(os.getenv('LIBRECELLAR_FRONTEND_DIST', PROJECT_DIR / 'frontend' / 'dist'))

# Lifetime of a web app login; extended while it is being used
SESSION_DAYS = int(os.getenv('LIBRECELLAR_SESSION_DAYS', '14'))
