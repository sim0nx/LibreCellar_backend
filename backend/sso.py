# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Login through the OIDC provider: the round trip, connecting local accounts, new accounts.

1. `GET /api/auth/oidc/login` sends the browser to the provider; a signed cookie keeps the
   unfinished login, which leaves nothing in the database.
2. `GET /api/auth/oidc/callback` checks the provider's answer, stores who it was as a short-lived
   ticket (the browser gets it as an HttpOnly cookie) and returns to the web app's login page.
3. The web app asks `POST /api/auth/oidc/finish` for the outcome:

   - a known identity logs in;
   - a verified e-mail address that local accounts have too: the password of one of them connects
     it, once. The password is needed because users enter their address themselves: without it,
     entering somebody else's address would be enough to receive their login;
   - otherwise a new account is created, blocked until an admin enables it.
"""

import logging
import re
import secrets
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.auth import start_session
from backend.config import OIDC
from backend.database import get_db
from backend.models import (
  LoginMethods,
  OidcIdentityModel,
  OidcLinkRequest,
  OidcProviderInfo,
  OidcResult,
  OidcTicketModel,
  UserModel,
  as_utc,
)
from backend.oidc import COOKIE_PREFIX, LOGIN_SECONDS, SECURE, OidcClaims, OidcClient, OidcError, oidc_client
from backend.security import token_digest, verify_password

logger = logging.getLogger(__name__)

router = APIRouter(prefix='/api/auth', tags=['auth'])

LIFETIME = timedelta(seconds=LOGIN_SECONDS)
MAX_ATTEMPTS = 5
TICKET_COOKIE = f'{COOKIE_PREFIX}_ticket'


def _client() -> OidcClient:
  if oidc_client is None:
    raise HTTPException(status_code=404, detail='Single sign-on is not set up')
  return oidc_client


Client = Annotated[OidcClient, Depends(_client)]


def _to_login_page(**query: str) -> RedirectResponse:
  return RedirectResponse(f'/login?{urlencode(query)}', status_code=303)


@router.get('/methods')
def login_methods() -> LoginMethods:
  """Ways to log in besides username and password (public).

  Returns:
    The OIDC provider's name for the login button, if one is set up.
  """
  return LoginMethods(oidc=OidcProviderInfo(name=OIDC.display_name) if OIDC else None)


@router.get('/oidc/login', status_code=302, response_class=RedirectResponse)
async def oidc_login(request: Request, client: Client) -> RedirectResponse:
  """Send the browser to the provider's login page.

  Args:
    request: The current request.
    client: The configured OIDC provider.

  Returns:
    A redirect to the provider, or back to the login page if that fails.
  """
  try:
    return await client.redirect_to_provider(request)
  except OidcError as err:
    logger.warning('OIDC login could not start: %s', err)
    return _to_login_page(oidc_error=err.code)


def _new_ticket(db: Session, claims: OidcClaims) -> str:
  now = datetime.now(UTC)
  db.execute(delete(OidcTicketModel).where(OidcTicketModel.expires_at < now))
  ticket = secrets.token_urlsafe(32)
  db.add(OidcTicketModel(token_hash=token_digest(ticket), expires_at=now + LIFETIME, **asdict(claims)))
  db.commit()
  return ticket


@router.get('/oidc/callback', status_code=303, response_class=RedirectResponse)
async def oidc_callback(request: Request, client: Client, db: Annotated[Session, Depends(get_db)]) -> RedirectResponse:
  """The provider's answer: check it, keep it as a ticket and go back to the web app.

  Args:
    request: The current request.
    client: The configured OIDC provider.
    db: Database session.

  Returns:
    A redirect to the web app's login page, with the ticket cookie or an error code.
  """
  try:
    claims = await client.finish(request)
  except OidcError as err:
    logger.warning('OIDC login failed: %s', err)
    return _to_login_page(oidc_error=err.code)
  finally:
    # Whatever happened, this login attempt is over
    request.session.clear()
  ticket = await run_in_threadpool(_new_ticket, db, claims)
  response = _to_login_page(oidc='1')
  response.set_cookie(TICKET_COOKIE, ticket, max_age=LOGIN_SECONDS, path='/', secure=SECURE, httponly=True, samesite='lax')
  return response


def _ticket(
  request: Request,
  _client: Client,
  db: Annotated[Session, Depends(get_db)],
  value: Annotated[str, Cookie(alias=TICKET_COOKIE)] = '',
) -> OidcTicketModel:
  """The confirmed login this browser holds the ticket of.

  Args:
    request: The current request.
    _client: Not used; makes the request fail with 404 when OIDC is not set up.
    db: Database session.
    value: The ticket, from the cookie.

  Returns:
    The unexpired login of that ticket.

  Raises:
    HTTPException: 410 without a valid ticket, or if the request does not come from the web app.
  """
  # Other sites cannot set this header; together with SameSite it rules out forged requests
  ticket = None
  if value and request.headers.get('x-requested-with', ''):
    ticket = db.get(OidcTicketModel, token_digest(value))
  if ticket is None or as_utc(ticket.expires_at) < datetime.now(UTC):
    raise HTTPException(status_code=410, detail='The login took too long, please start again')
  return ticket


Ticket = Annotated[OidcTicketModel, Depends(_ticket)]


def _identity_user(db: Session, ticket: OidcTicketModel) -> UserModel | None:
  return db.scalar(
    select(UserModel)
    .join(OidcIdentityModel, OidcIdentityModel.user_id == UserModel.id)
    .where(OidcIdentityModel.issuer == ticket.issuer, OidcIdentityModel.subject == ticket.subject)
  )


def _link_candidates(db: Session, ticket: OidcTicketModel) -> list[UserModel]:
  """Local accounts with the verified address that can still be connected, by their password.

  Args:
    db: Database session.
    ticket: The login the provider confirmed.

  Returns:
    The accounts: active, with a password, not connected with this provider yet.
  """
  if ticket.email is None:
    return []
  connected = select(OidcIdentityModel.user_id).where(OidcIdentityModel.issuer == ticket.issuer)
  return list(
    db.scalars(
      select(UserModel).where(
        func.lower(UserModel.email) == ticket.email.lower(),
        UserModel.is_active.is_(True),
        UserModel.password_hash.is_not(None),
        UserModel.id.not_in(connected),
      )
    )
  )


def _connect(db: Session, ticket: OidcTicketModel, user: UserModel) -> None:
  try:
    # A new user gets its id only now
    db.flush()
    db.add(OidcIdentityModel(user_id=user.id, issuer=ticket.issuer, subject=ticket.subject))
    db.flush()
  except IntegrityError as err:
    db.rollback()
    raise HTTPException(status_code=409, detail='This login was just connected, please start again') from err


def _outcome(db: Session, ticket: OidcTicketModel, user: UserModel, response: Response) -> OidcResult:
  """Use up the ticket and log the user in, if the account is enabled.

  Args:
    db: Database session.
    ticket: The login the provider confirmed.
    user: The user the login belongs to; may be disabled.
    response: The response, for its cookies.

  Returns:
    "ok" with a new session, "pending" or "disabled".

  Raises:
    HTTPException: 410 if another request used the ticket first.
  """
  # Only one request can delete it, which makes the ticket single use, also with two requests at the same time
  used = delete(OidcTicketModel).where(OidcTicketModel.token_hash == ticket.token_hash).returning(OidcTicketModel.token_hash)
  if db.scalar(used.execution_options(synchronize_session=False)) is None:
    db.rollback()
    raise HTTPException(status_code=410, detail='The login took too long, please start again')
  db.commit()
  response.delete_cookie(TICKET_COOKIE, path='/', secure=SECURE, httponly=True, samesite='lax')
  if not user.is_active:
    return OidcResult(status='pending' if user.awaiting_approval else 'disabled')
  return OidcResult(status='ok', login=start_session(db, user))


def _free_username(db: Session, ticket: OidcTicketModel) -> str:
  wanted = ticket.username or (ticket.email or '').partition('@')[0]
  base = re.sub(r'[^A-Za-z0-9_.@-]+', '.', wanted)[:56].strip('.') or 'user'
  name, number = base, 1
  # Also not the same name in other capitals: too easy to confuse when sharing a collection
  while db.scalar(select(UserModel.id).where(func.lower(UserModel.username) == name.lower())) is not None:
    number += 1
    name = f'{base}-{number}'
  return name


def _create_blocked(db: Session, ticket: OidcTicketModel) -> UserModel:
  user = UserModel(
    username=_free_username(db, ticket),
    password_hash=None,
    is_active=False,
    awaiting_approval=True,
    email=ticket.email,
    first_name=ticket.first_name,
    last_name=ticket.last_name,
  )
  db.add(user)
  _connect(db, ticket, user)
  logger.warning('New account %s from an OIDC login, waiting for an admin', user.username)
  return user


@router.post('/oidc/finish')
def oidc_finish(ticket: Ticket, response: Response, db: Annotated[Session, Depends(get_db)]) -> OidcResult:
  """Outcome of the login at the provider; may ask to connect a local account first.

  Args:
    ticket: The login the provider confirmed.
    response: The response, for its cookies.
    db: Database session.

  Returns:
    The outcome; after "link" the ticket stays valid for the next step.
  """
  user = _identity_user(db, ticket)
  if user is None:
    if _link_candidates(db, ticket):
      return OidcResult(status='link', email=ticket.email)
    user = _create_blocked(db, ticket)
  return _outcome(db, ticket, user, response)


@router.post('/oidc/link')
def oidc_link(req: OidcLinkRequest, ticket: Ticket, response: Response, db: Annotated[Session, Depends(get_db)]) -> OidcResult:
  """Connect the local account with the same e-mail address, confirmed with its password.

  Args:
    req: The local account's password.
    ticket: The login the provider confirmed.
    response: The response, for its cookies.
    db: Database session.

  Returns:
    The outcome; never "link".
  """
  # Counted before the check, so parallel requests get no extra attempts
  counted = db.scalar(
    update(OidcTicketModel)
    .where(OidcTicketModel.token_hash == ticket.token_hash, OidcTicketModel.attempts < MAX_ATTEMPTS)
    .values(attempts=OidcTicketModel.attempts + 1)
    .returning(OidcTicketModel.attempts)
    .execution_options(synchronize_session=False)
  )
  db.commit()
  if counted is None:
    raise HTTPException(status_code=429, detail='Too many wrong passwords, please log in again')
  # Several accounts may claim the address; the password tells whose it is
  user = None
  for candidate in _link_candidates(db, ticket):
    if candidate.password_hash is not None and verify_password(req.password, candidate.password_hash):
      user = candidate
      break
  if user is None:
    raise HTTPException(status_code=400, detail='Wrong password')
  _connect(db, ticket, user)
  logger.warning('Connected the OIDC login %s with the account %s', ticket.subject, user.username)
  return _outcome(db, ticket, user, response)


@router.post('/oidc/new-account')
def oidc_new_account(ticket: Ticket, response: Response, db: Annotated[Session, Depends(get_db)]) -> OidcResult:
  """Create a new account instead of connecting a local one; it waits for an admin.

  Args:
    ticket: The login the provider confirmed.
    response: The response, for its cookies.
    db: Database session.

  Returns:
    The outcome; "pending" for a new account.
  """
  user = _identity_user(db, ticket) or _create_blocked(db, ticket)
  return _outcome(db, ticket, user, response)
