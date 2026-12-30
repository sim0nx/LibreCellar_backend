# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Authentication for both clients.

- The apps log in once (POST /api/auth/login, or through the OIDC provider, see backend.sso) and
  then send `Authorization: Bearer <token>`. HTTP Basic credentials work too.
- Scripts can use an API key: `Authorization: Bearer lck_...`. Keys only reach endpoints that ask
  for `authenticate_data`; everything else depends on `authenticate`, which refuses them. So a new
  endpoint is closed to keys unless it is opened on purpose.

Every authenticated request also records the user's last activity (UTC).
"""

import base64
import binascii
import hmac
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.config import SESSION_DAYS
from backend.database import get_db
from backend.models import (
  ApiKeyModel,
  LoginRequest,
  LoginResponse,
  UserModel,
  UserSessionModel,
  as_utc,
)
from backend.security import (
  DUMMY_HASH,
  credential_cache,
  hash_password,
  needs_rehash,
  new_session_token,
  parse_api_key,
  token_digest,
  verify_password,
)

# Writing the activity timestamp on every request would turn reads into writes
ACTIVITY_RESOLUTION = timedelta(minutes=1)
SESSION_LIFETIME = timedelta(days=SESSION_DAYS)
API_KEY_PREFIX = 'lck_'
# How recent the login of an account without a password must be for sensitive changes
FRESH_LOGIN = timedelta(minutes=10)

router = APIRouter(prefix='/api/auth', tags=['auth'])


def _unauthorized(request: Request, detail: str = 'Incorrect username or password') -> HTTPException:
  # Browsers show their own login dialog on a Basic challenge; the web app (which marks its
  # requests with X-Requested-With) handles 401 itself and must not trigger that dialog
  headers = {'WWW-Authenticate': 'Basic'}
  if request.headers.get('x-requested-with', ''):
    headers = {}
  return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers=headers)


def check_credentials(db: Session, username: str, password: str) -> UserModel | None:
  """Return the active user for these credentials, upgrading old password hashes on the way.

  Args:
    db: Database session.
    username: The username.
    password: The plain-text password.

  Returns:
    The user, or None if the credentials are wrong or the account is disabled.
  """
  user = db.scalar(select(UserModel).where(UserModel.username == username))
  # Accounts without a password (OIDC only) take as long to refuse as unknown ones
  password_hash = user.password_hash if user else None
  if user is not None and password_hash is not None and credential_cache.check(password_hash, password):
    return user if user.is_active else None
  ok = verify_password(password, password_hash or DUMMY_HASH)
  if user is None or password_hash is None or not ok or not user.is_active:
    return None
  if needs_rehash(password_hash):
    password_hash = user.password_hash = hash_password(password)
    db.commit()
  credential_cache.remember(password_hash, password)
  return user


def _touch(db: Session, user: UserModel) -> None:
  now = datetime.now(UTC)
  last = as_utc(user.last_activity_at)
  if last is None or now - last >= ACTIVITY_RESOLUTION:
    user.last_activity_at = now
    db.commit()


def _bearer_user(db: Session, token: str) -> UserModel | None:
  session = db.scalar(select(UserSessionModel).where(UserSessionModel.token_hash == token_digest(token)))
  now = datetime.now(UTC)
  if session is None or as_utc(session.expires_at) < now:
    return None
  user = db.get(UserModel, session.user_id)
  if user is None or not user.is_active:
    return None
  # Sliding expiry: a login stays valid while it is in use
  if as_utc(session.expires_at) - now < SESSION_LIFETIME - ACTIVITY_RESOLUTION:
    session.expires_at = now + SESSION_LIFETIME
    db.commit()
  return user


def _api_key_user(request: Request, db: Session, token: str) -> UserModel:
  """The user of an API key, if the key is valid and allows this request.

  Args:
    request: The current request.
    db: Database session.
    token: The whole key.

  Returns:
    The active user the key belongs to.

  Raises:
    HTTPException: 401 if the key is invalid or expired or its user is disabled, 403 if it is read-only and the request is not.
  """
  parsed = parse_api_key(token)
  key = db.scalar(select(ApiKeyModel).where(ApiKeyModel.key_id == parsed[0])) if parsed else None
  now = datetime.now(UTC)
  if parsed is None or key is None or not hmac.compare_digest(key.secret_hash, parsed[1]) or (key.expires_at is not None and as_utc(key.expires_at) <= now):
    raise _unauthorized(request, 'Invalid or expired API key')
  user = db.get(UserModel, key.user_id)
  if user is None or not user.is_active:
    raise _unauthorized(request, 'Invalid or expired API key')
  if not key.can_write and request.method not in {'GET', 'HEAD'}:
    raise HTTPException(status_code=403, detail='This API key is read-only')
  last = as_utc(key.last_used_at)
  if last is None or now - last >= ACTIVITY_RESOLUTION:
    key.last_used_at = now
    db.commit()
  return user


def authenticate_data(request: Request, db: Annotated[Session, Depends(get_db)]) -> UserModel:
  """FastAPI dependency for cellar data: like `authenticate`, but API keys are welcome too.

  Args:
    request: The incoming request.
    db: Database session.

  Returns:
    The authenticated, active user.
  """
  token = current_token(request)
  if token is None or not token.startswith(API_KEY_PREFIX):
    return authenticate(request, db)
  user = _api_key_user(request, db, token)
  _touch(db, user)
  return user


def authenticate(request: Request, db: Annotated[Session, Depends(get_db)]) -> UserModel:
  """FastAPI dependency: the user making this request.

  Accepts an app login (`Authorization: Bearer <token>`) or HTTP Basic credentials
  and records the user's activity. API keys are refused, see `authenticate_data`.

  Args:
    request: The incoming request.
    db: Database session.

  Returns:
    The authenticated, active user.

  Raises:
    HTTPException: 401 if the credentials or the session are missing or invalid, 403 for API keys.
  """
  scheme, _, value = request.headers.get('authorization', '').partition(' ')
  user: UserModel | None = None
  if scheme.lower() == 'bearer' and value:
    if value.strip().startswith(API_KEY_PREFIX):
      raise HTTPException(status_code=403, detail='API keys cannot be used for this')
    user = _bearer_user(db, value.strip())
    if user is None:
      raise _unauthorized(request, 'Session expired, please log in again')
  elif scheme.lower() == 'basic' and value:
    try:
      username, _, password = base64.b64decode(value).decode().partition(':')
    except (binascii.Error, UnicodeDecodeError):
      raise _unauthorized(request) from None
    user = check_credentials(db, username, password)
  if user is None:
    raise _unauthorized(request)
  _touch(db, user)
  return user


def require_admin(user: Annotated[UserModel, Depends(authenticate)]) -> UserModel:
  """FastAPI dependency: the user making this request, who must be an admin.

  Args:
    user: The authenticated user.

  Returns:
    The user.

  Raises:
    HTTPException: 403 if the user is not an admin.
  """
  if not user.is_admin:
    raise HTTPException(status_code=403, detail='Admin privileges required')
  return user


def revoke_sessions(db: Session, user_id: int, keep_token: str | None = None) -> None:
  """End the user's logins, all but the one with `keep_token`; the caller commits.

  Args:
    db: Database session.
    user_id: Id of the user.
    keep_token: Token of the login to keep; None or an API key ends all of them.
  """
  stmt = delete(UserSessionModel).where(UserSessionModel.user_id == user_id)
  if keep_token is not None:
    stmt = stmt.where(UserSessionModel.token_hash != token_digest(keep_token))
  db.execute(stmt)


def current_token(request: Request) -> str | None:
  """The bearer token of this request (session token or API key), if it uses one.

  Args:
    request: The current request.

  Returns:
    The token, or None.
  """
  scheme, _, value = request.headers.get('authorization', '').partition(' ')
  return value.strip() if scheme.lower() == 'bearer' and value else None


def confirm_identity(request: Request, db: Session, user: UserModel, password: str | None, wrong: str) -> None:
  """Make sure a sensitive change really comes from the user, not from a stolen session.

  Args:
    request: The incoming request.
    db: Database session.
    user: The authenticated user.
    password: The password the user entered, if any.
    wrong: Error message for a wrong password.

  Raises:
    HTTPException: 400 for a wrong password; 403 if the account has none and the login is not recent.
  """
  if user.password_hash is not None:
    if password is None or not verify_password(password, user.password_hash):
      raise HTTPException(status_code=400, detail=wrong)
    return
  token = current_token(request)
  session = None
  if token is not None:
    session = db.scalar(select(UserSessionModel).where(UserSessionModel.token_hash == token_digest(token)))
  if session is None or datetime.now(UTC) - as_utc(session.created_at) > FRESH_LOGIN:
    raise HTTPException(status_code=403, detail='Please log out and in again first, to confirm it is you')


@router.post('/login')
def login(req: LoginRequest, request: Request, db: Annotated[Session, Depends(get_db)]) -> LoginResponse:
  """Log in with username and password and start a session (web and Android app).

  Args:
    req: Username and password.
    request: The current request.
    db: Database session.

  Returns:
    The session token, its expiry and the user's profile.
  """
  user = check_credentials(db, req.username, req.password)
  if user is None:
    raise _unauthorized(request)
  return start_session(db, user)


def start_session(db: Session, user: UserModel) -> LoginResponse:
  """Log an active user in to the web app or the Android app.

  Args:
    db: Database session.
    user: The user, whose identity has been checked.

  Returns:
    The session token, its expiry and the user's profile.
  """
  token = new_session_token()
  now = datetime.now(UTC)
  session = UserSessionModel(
    user_id=user.id,
    token_hash=token_digest(token),
    expires_at=now + SESSION_LIFETIME,
  )
  db.add(session)
  # Housekeeping: forget this user's expired logins
  db.execute(delete(UserSessionModel).where(UserSessionModel.user_id == user.id, UserSessionModel.expires_at < now))
  user.last_activity_at = now
  db.commit()

  from backend.users import profile_of  # noqa: PLC0415  # avoids a circular import

  return LoginResponse(token=token, expires_at=session.expires_at, user=profile_of(db, user))


@router.post('/logout', status_code=204)
def logout(request: Request, db: Annotated[Session, Depends(get_db)]) -> Response:
  """End the session making this request; does nothing without one.

  Args:
    request: The current request.
    db: Database session.

  Returns:
    An empty response.
  """
  token = current_token(request)
  if token is not None:
    db.execute(delete(UserSessionModel).where(UserSessionModel.token_hash == token_digest(token)))
    db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)
