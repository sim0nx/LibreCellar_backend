# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Authentication for both clients.

- The Android app sends HTTP Basic credentials with every request.
- The web app logs in once (POST /api/auth/login) and then sends `Authorization: Bearer <token>`.

Every authenticated request also records the user's last activity (UTC).
"""

import base64
import binascii
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.config import SESSION_DAYS
from backend.database import get_db
from backend.models import (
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
  token_digest,
  verify_password,
)

# Writing the activity timestamp on every request would turn reads into writes
ACTIVITY_RESOLUTION = timedelta(minutes=1)
SESSION_LIFETIME = timedelta(days=SESSION_DAYS)

router = APIRouter(prefix='/api/auth', tags=['auth'])


def _unauthorized(request: Request, detail: str = 'Incorrect username or password') -> HTTPException:
  # Browsers show their own login dialog on a Basic challenge; the web app (which marks its
  # requests with X-Requested-With) handles 401 itself and must not trigger that dialog
  headers = {} if request.headers.get('x-requested-with') else {'WWW-Authenticate': 'Basic'}
  return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers=headers)


def check_credentials(db: Session, username: str, password: str) -> UserModel | None:
  """Return the active user for these credentials, upgrading old password hashes on the way."""
  user = db.scalar(select(UserModel).where(UserModel.username == username))
  if user is not None and credential_cache.check(user.password_hash, password):
    return user if user.is_active else None
  ok = verify_password(password, user.password_hash if user else DUMMY_HASH)
  if user is None or not ok or not user.is_active:
    return None
  if needs_rehash(user.password_hash):
    user.password_hash = hash_password(password)
    db.commit()
  credential_cache.remember(user.password_hash, password)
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


def authenticate(request: Request, db: Annotated[Session, Depends(get_db)]) -> UserModel:
  """FastAPI dependency: the user making this request.

  Accepts a web app session (`Authorization: Bearer <token>`) or HTTP Basic credentials
  (Android app), and records the user's activity.

  Args:
    request: The incoming request.
    db: Database session.

  Returns:
    The authenticated, active user.

  Raises:
    HTTPException: 401 if the credentials or the session are missing or invalid.
  """
  scheme, _, value = request.headers.get('authorization', '').partition(' ')
  user: UserModel | None = None
  if scheme.lower() == 'bearer' and value:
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
  """Log the user out everywhere (except the session making this request)."""
  stmt = delete(UserSessionModel).where(UserSessionModel.user_id == user_id)
  if keep_token:
    stmt = stmt.where(UserSessionModel.token_hash != token_digest(keep_token))
  db.execute(stmt)


def current_token(request: Request) -> str | None:
  """The bearer token of this request, if it uses one."""
  scheme, _, value = request.headers.get('authorization', '').partition(' ')
  return value.strip() if scheme.lower() == 'bearer' and value else None


@router.post('/login')
def login(req: LoginRequest, request: Request, db: Annotated[Session, Depends(get_db)]) -> LoginResponse:
  """Log in to the web app and start a session."""
  user = check_credentials(db, req.username, req.password)
  if user is None:
    raise _unauthorized(request)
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
  """End the web app session making this request."""
  token = current_token(request)
  if token:
    db.execute(delete(UserSessionModel).where(UserSessionModel.token_hash == token_digest(token)))
    db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)
