# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenID Connect login, done by Authlib: discovery, PKCE, state, nonce, code exchange, ID token checks.

What a login means for local accounts is decided in backend.sso.
"""

import enum
import hashlib
import hmac
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx2
from authlib.integrations.base_client.errors import InvalidIDTokenError, InvalidUserInfoError, MismatchingStateError, OAuthError
from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from backend.config import OIDC, OidcSettings

LOGIN_SECONDS = 600
# With the prefix __Host- browsers accept a cookie from exactly this host only; it needs https
SECURE = OIDC is not None and urlsplit(OIDC.redirect_uri).scheme == 'https'
COOKIE_PREFIX = '__Host-librecellar' if SECURE else 'librecellar'


class ErrorCode(enum.StrEnum):
  """What went wrong with a login, for the web app's message; it says nothing about the setup.

  Attributes:
    UNAVAILABLE: The provider cannot be reached.
    PROVIDER: The provider gave an unexpected answer.
    INVALID: The ID token or the userinfo answer is not valid.
    DENIED: Cancelled or refused at the provider.
    STATE: Not a login this browser started, or it took too long.
  """

  UNAVAILABLE = 'provider_unavailable'
  PROVIDER = 'provider_error'
  INVALID = 'invalid_token'
  DENIED = 'provider_denied'
  STATE = 'invalid_state'


class OidcError(Exception):
  """The login failed.

  Args:
    code: The reason, safe to show to the user.
    message: Details, for the log only.
  """

  def __init__(self, code: ErrorCode, message: str) -> None:
    super().__init__(message)
    self.code = code


@dataclass(frozen=True)
class OidcClaims:
  """Who logged in at the provider. `email` is only set when the provider has verified it.

  Attributes:
    issuer: The provider's issuer address, as configured.
    subject: The user's id at the provider; never changes.
    email: E-mail address, only if the provider has verified it.
    username: Username at the provider, if it sends one.
    first_name: First name, if the provider sends it.
    last_name: Last name, if the provider sends it.
  """

  issuer: str
  subject: str
  email: str | None
  username: str | None
  first_name: str | None
  last_name: str | None


def _error(err: Exception) -> OidcError:
  match err:
    case MismatchingStateError():
      code = ErrorCode.STATE
    case InvalidIDTokenError() | InvalidUserInfoError():
      code = ErrorCode.INVALID
    case httpx2.TransportError():
      code = ErrorCode.UNAVAILABLE
    case _:
      code = ErrorCode.PROVIDER
  return OidcError(code, repr(err))


# Authlib's own errors, HTTP errors, and answers that are not what they should be
_FAILURES = (OAuthError, httpx2.HTTPError, ValueError, KeyError, TypeError, RuntimeError)


def _text(claims: dict[str, Any], name: str, max_length: int) -> str | None:
  value = claims.get(name)
  if not isinstance(value, str):
    return None
  # PostgreSQL rejects NUL in text
  text = str(value).replace('\x00', '').strip()[:max_length]
  return text or None


class OidcClient:
  """The connection to an OpenID Connect provider.

  Args:
    settings: Settings of the provider.
  """

  def __init__(self, settings: OidcSettings) -> None:
    self.settings = settings
    self.app = OAuth().register(
      'librecellar',
      client_cls=StarletteOAuth2App,
      client_id=settings.client_id,
      client_secret=settings.client_secret,
      server_metadata_url=f'{settings.issuer.rstrip("/")}/.well-known/openid-configuration',
      # Authlib refuses a provider that calls itself anything else
      issuer=settings.issuer,
      client_kwargs={'scope': ' '.join(settings.scopes), 'code_challenge_method': 'S256', 'timeout': 10},
    )

  async def redirect_to_provider(self, request: Request) -> RedirectResponse:
    """Start a login; the session cookie keeps state, nonce and PKCE verifier.

    Args:
      request: The current request.

    Returns:
      The redirect to the provider's login page.

    Raises:
      OidcError: If the provider cannot be reached or its answer is not usable.
    """
    try:
      return await self.app.authorize_redirect(request, self.settings.redirect_uri)
    except _FAILURES as err:
      raise _error(err) from err

  async def finish(self, request: Request) -> OidcClaims:
    """Check the provider's answer in the callback.

    Args:
      request: The callback request, from the browser that started the login.

    Returns:
      The checked identity.

    Raises:
      OidcError: If anything about the answer is not right.
    """
    error = request.query_params.get('error', '')
    if error:
      raise OidcError(ErrorCode.DENIED, f'refused by the provider: {error[:200]!r}')
    try:
      token = await self.app.authorize_access_token(request, leeway=60)
      claims: dict[str, Any] = dict(token['userinfo'])
      # Some providers send the e-mail address only from the userinfo endpoint
      if not claims.get('email') and self.app.server_metadata.get('userinfo_endpoint') and token.get('access_token'):
        claims = {**await self.app.userinfo(token=token), **claims}
    except _FAILURES as err:
      raise _error(err) from err
    subject = claims['sub']
    if not isinstance(subject, str) or not 0 < len(subject) <= 255:
      raise OidcError(ErrorCode.INVALID, 'ID token: unusable subject')
    # Some providers send the flag as text
    verified = claims.get('email_verified') in (True, 'true')
    return OidcClaims(
      issuer=self.settings.issuer,
      subject=subject,
      email=_text(claims, 'email', 255) if verified else None,
      username=_text(claims, 'preferred_username', 64),
      first_name=_text(claims, 'given_name', 100),
      last_name=_text(claims, 'family_name', 100),
    )


# None: only local accounts
oidc_client = OidcClient(OIDC) if OIDC else None


def add_login_cookie(app: FastAPI) -> None:
  """Give `app` the signed cookie Authlib keeps an unfinished login in; only if OIDC is set up.

  Args:
    app: The application.
  """
  if OIDC is None:
    return
  app.add_middleware(
    SessionMiddleware,
    # A key of its own, without one more secret to configure
    secret_key=hmac.new(OIDC.client_secret.encode(), b'librecellar login cookie', hashlib.sha256).hexdigest(),
    session_cookie=f'{COOKIE_PREFIX}_login',
    max_age=LOGIN_SECONDS,
    # Not strict: the way back from the provider comes from another site
    same_site='lax',
    https_only=SECURE,
  )
