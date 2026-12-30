# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later

import base64
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx2
import pytest
from fastapi.testclient import TestClient
from joserfc import jwk

from tests.conftest import auth
from tests.fake_idp import CLIENT_ID, CLIENT_SECRET, ISSUER, FakeProvider

URL = 'https://cellar.example'
CONFIG = f"""
oidc:
  enabled: true
  issuer: {ISSUER}
  client_id: {CLIENT_ID}
  client_secret: {CLIENT_SECRET}
  redirect_uri: {URL}/api/auth/oidc/callback
  display_name: Home login
"""
XHR = {'X-Requested-With': 'XMLHttpRequest'}
DORA = {'sub': 'd-1', 'email': 'dora@example.org', 'email_verified': True, 'preferred_username': 'dora', 'given_name': 'Dora', 'family_name': 'Doe'}


@pytest.fixture
def provider() -> FakeProvider:
  return FakeProvider()


@pytest.fixture
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, provider: FakeProvider) -> TestClient:
  """The server with OIDC, as seen by one browser."""
  config = tmp_path / 'config.yaml'
  config.write_text(CONFIG)
  monkeypatch.setenv('LIBRECELLAR_CONFIG', str(config))
  client = request.getfixturevalue('client')
  assert isinstance(client, TestClient)
  client.base_url = httpx2.URL(URL)
  client.follow_redirects = False
  from backend.oidc import oidc_client

  assert oidc_client is not None
  oidc_client.app.client_kwargs['transport'] = httpx2.MockTransport(provider.handle)
  return client


def callback(web: TestClient, provider: FakeProvider, claims: dict[str, Any]) -> dict[str, str]:
  """Log in at the provider and come back; the query of the login page the browser ends up on."""
  start = web.get('/api/auth/oidc/login')
  assert start.status_code == 302
  r = web.get('/api/auth/oidc/callback', params=provider.authorize(start.headers['location'], claims))
  assert r.status_code == 303
  target = urlsplit(r.headers['location'])
  assert (target.netloc, target.path) == ('', '/login')
  return dict(parse_qsl(target.query))


def login(web: TestClient, provider: FakeProvider, claims: dict[str, Any]) -> dict[str, Any]:
  assert callback(web, provider, claims) == {'oidc': '1'}
  r = web.post('/api/auth/oidc/finish', headers=XHR)
  assert r.status_code == 200, r.text
  result: dict[str, Any] = r.json()
  return result


def bearer(result: dict[str, Any]) -> dict[str, str]:
  return {'Authorization': f'Bearer {result["login"]["token"]}'}


def set_email(web: TestClient, name: str, email: str) -> None:
  assert web.put('/api/me', json={'first_name': None, 'last_name': None, 'email': email}, auth=auth(name)).status_code == 200


def test_off_by_default(client: TestClient) -> None:
  assert client.get('/api/auth/methods').json() == {'oidc': None}
  assert client.get('/api/auth/oidc/login').status_code == 404
  assert client.post('/api/auth/oidc/finish', headers=XHR).status_code == 404
  assert not client.cookies


def test_new_account_is_blocked_until_an_admin_enables_it(web: TestClient, provider: FakeProvider) -> None:
  assert web.get('/api/auth/methods').json() == {'oidc': {'name': 'Home login'}}
  assert login(web, provider, DORA) == {'status': 'pending', 'login': None, 'email': None}
  # Trying again neither lets them in nor creates another account
  assert login(web, provider, DORA)['status'] == 'pending'
  users = {u['username']: u for u in web.get('/api/admin/users', auth=auth('alice')).json()}
  dora = users['dora']
  assert (dora['is_active'], dora['awaiting_approval'], dora['is_admin'], dora['has_password'], dora['oidc_connected']) == (False, True, False, False, True)
  assert (dora['email'], dora['first_name'], dora['last_name']) == ('dora@example.org', 'Dora', 'Doe')
  assert len(users) == 5

  fields = {k: dora[k] for k in ('first_name', 'last_name', 'email', 'is_admin')}
  r = web.put('/api/admin/users/dora', json={**fields, 'is_active': True}, auth=auth('alice'))
  assert (r.json()['is_active'], r.json()['awaiting_approval']) == (True, False)
  result = login(web, provider, DORA)
  assert result['status'] == 'ok'
  me = web.get('/api/me', headers=bearer(result)).json()
  assert (me['username'], me['has_password'], me['oidc_connected']) == ('dora', False, True)

  # Blocked later on: "disabled", not "waiting for approval"
  web.put('/api/admin/users/dora', json={**fields, 'is_active': False}, auth=auth('alice'))
  assert web.get('/api/me', headers=bearer(result)).status_code == 401
  assert login(web, provider, DORA)['status'] == 'disabled'


def test_known_email_is_connected_once_with_the_password(web: TestClient, provider: FakeProvider) -> None:
  set_email(web, 'bob', 'Bob@Example.org')
  claims = {'sub': 'b-1', 'email': 'bob@example.org', 'email_verified': True}
  result = login(web, provider, claims)
  assert result == {'status': 'link', 'login': None, 'email': 'bob@example.org'}
  assert web.post('/api/auth/oidc/link', json={'password': 'wrong'}, headers=XHR).status_code == 400
  r = web.post('/api/auth/oidc/link', json={'password': 'bob-pass'}, headers=XHR).json()
  assert (r['status'], r['login']['user']['username'], r['login']['user']['has_password']) == ('ok', 'bob', True)
  # From now on without a question, also after either address changes
  set_email(web, 'bob', 'other@example.org')
  assert login(web, provider, {**claims, 'email': 'new@example.org'})['status'] == 'ok'
  # The local password keeps working
  assert web.get('/api/me', auth=auth('bob')).status_code == 200


def test_claiming_somebody_elses_address_gains_nothing(web: TestClient, provider: FakeProvider) -> None:
  # Bob enters Alice's address, hoping for her login
  set_email(web, 'alice', 'alice@example.org')
  set_email(web, 'bob', 'alice@example.org')
  claims = {'sub': 'a-1', 'email': 'alice@example.org', 'email_verified': True}
  assert login(web, provider, claims)['status'] == 'link'
  r = web.post('/api/auth/oidc/link', json={'password': 'alice-pass'}, headers=XHR).json()
  assert r['login']['user']['username'] == 'alice'

  # Dora has no local account: she does not end up in Bob's either
  set_email(web, 'bob', 'dora@example.org')
  assert login(web, provider, DORA)['status'] == 'link'
  assert web.post('/api/auth/oidc/new-account', headers=XHR).json()['status'] == 'pending'
  assert web.get('/api/admin/users/bob', auth=auth('alice')).json()['oidc_connected'] is False


def test_unverified_email_never_connects(web: TestClient, provider: FakeProvider) -> None:
  set_email(web, 'bob', 'bob@example.org')
  for sub, extra in (('x-1', {}), ('x-2', {'email_verified': False}), ('x-3', {'email_verified': 'false'})):
    assert login(web, provider, {'sub': sub, 'email': 'bob@example.org', 'preferred_username': 'bob', **extra})['status'] == 'pending'
  users = {u['username']: u for u in web.get('/api/admin/users', auth=auth('alice')).json()}
  # Names already taken get a number; an unverified address is not shown as if it were theirs
  assert {'bob-2', 'bob-3', 'bob-4'} <= set(users)
  assert users['bob-2']['email'] is None


def test_password_attempts_are_limited(web: TestClient, provider: FakeProvider) -> None:
  set_email(web, 'bob', 'bob@example.org')
  login(web, provider, {'sub': 'b-1', 'email': 'bob@example.org', 'email_verified': True})
  codes = [web.post('/api/auth/oidc/link', json={'password': 'wrong'}, headers=XHR).status_code for _ in range(6)]
  assert codes == [400] * 5 + [429]
  assert web.post('/api/auth/oidc/link', json={'password': 'bob-pass'}, headers=XHR).status_code == 429


def test_callback_belongs_to_the_browser_that_started(web: TestClient, provider: FakeProvider) -> None:
  start = web.get('/api/auth/oidc/login')
  cookie = start.headers['set-cookie']
  assert cookie.startswith('__Host-')
  assert all(flag in cookie.lower() for flag in ('httponly', 'secure', 'samesite=lax', 'path=/;'))
  answer = provider.authorize(start.headers['location'], DORA)
  # Somebody else's browser, e.g. through a link sent by an attacker
  web.cookies.clear()
  r = web.get('/api/auth/oidc/callback', params=answer)
  assert r.headers['location'] == '/login?oidc_error=invalid_state'
  # Refused at the provider
  state = dict(parse_qsl(urlsplit(web.get('/api/auth/oidc/login').headers['location']).query))['state']
  r = web.get('/api/auth/oidc/callback', params={'state': state, 'error': 'access_denied'})
  assert r.headers['location'] == '/login?oidc_error=provider_denied'


def test_login_cookie_is_signed_and_works_once(web: TestClient, provider: FakeProvider) -> None:
  name = '__Host-librecellar_login'
  answer = provider.authorize(web.get('/api/auth/oidc/login').headers['location'], DORA)
  cookie = web.cookies[name]
  payload, _, signature = cookie.partition('.')
  web.cookies.clear()
  web.cookies.set(name, f'{payload[:-4]}AAAA.{signature}', domain='cellar.example')
  assert web.get('/api/auth/oidc/callback', params=answer).headers['location'] == '/login?oidc_error=invalid_state'
  web.cookies.clear()
  web.cookies.set(name, cookie, domain='cellar.example')
  assert web.get('/api/auth/oidc/callback', params={**answer, 'state': 'other'}).headers['location'] == '/login?oidc_error=invalid_state'
  # The attempt is over, and the cookie gone
  assert name not in web.cookies
  assert web.get('/api/auth/oidc/callback', params=answer).headers['location'] == '/login?oidc_error=invalid_state'


@pytest.mark.parametrize('issuer', ['https://evil.example', f'{ISSUER}/', None])
def test_provider_must_be_the_configured_one(web: TestClient, provider: FakeProvider, issuer: str | None) -> None:
  provider.issuer = issuer
  assert web.get('/api/auth/oidc/login').headers['location'] == '/login?oidc_error=provider_error'


def test_ticket_is_single_use_expires_and_needs_the_web_app(web: TestClient, provider: FakeProvider) -> None:
  callback(web, provider, DORA)
  ticket = web.cookies['__Host-librecellar_ticket']
  # Without the header other sites cannot send
  assert web.post('/api/auth/oidc/finish').status_code == 410
  assert web.post('/api/auth/oidc/finish', headers=XHR).status_code == 200
  web.cookies.set('__Host-librecellar_ticket', ticket, domain='cellar.example')
  assert web.post('/api/auth/oidc/finish', headers=XHR).status_code == 410
  web.cookies.clear()

  callback(web, provider, DORA)
  from backend.database import SessionLocal
  from backend.models import OidcTicketModel

  with SessionLocal() as db:
    for row in db.query(OidcTicketModel):
      row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
  assert web.post('/api/auth/oidc/finish', headers=XHR).status_code == 410


@pytest.mark.parametrize(
  ('claims', 'header'),
  [
    ({'iss': 'https://evil.example'}, {}),
    ({'aud': 'other-app'}, {}),
    ({'aud': [CLIENT_ID, 'other-app']}, {}),
    ({'azp': 'other-app'}, {}),
    ({'exp': 1}, {}),
    ({'exp': None}, {}),
    ({'nonce': 'other'}, {}),
    ({'nonce': None}, {}),
    ({'sub': ''}, {}),
    ({}, {'alg': 'none'}),
  ],
)
def test_invalid_id_tokens(web: TestClient, provider: FakeProvider, claims: dict[str, Any], header: dict[str, Any]) -> None:
  provider.token_claims, provider.header = claims, {**provider.header, **header}
  assert callback(web, provider, DORA) == {'oidc_error': 'invalid_token'}
  assert len(web.get('/api/admin/users', auth=auth('alice')).json()) == 4


def test_foreign_and_shared_secret_signatures(web: TestClient, provider: FakeProvider) -> None:
  provider.signing_key = jwk.RSAKey.generate_key(2048, parameters={'kid': 'k1'})
  assert callback(web, provider, DORA) == {'oidc_error': 'invalid_token'}
  # Signed with the client secret, which other applications of the provider might know
  secret = base64.urlsafe_b64encode(CLIENT_SECRET.encode()).decode().rstrip('=')
  provider.signing_key, provider.header = jwk.OctKey.import_key({'kty': 'oct', 'k': secret}), {'alg': 'HS256', 'kid': 'k1'}
  assert callback(web, provider, DORA) == {'oidc_error': 'invalid_token'}


def test_new_provider_keys_are_fetched(web: TestClient, provider: FakeProvider) -> None:
  callback(web, provider, DORA)
  provider.key = provider.signing_key = jwk.RSAKey.generate_key(2048, parameters={'kid': 'k2'})
  provider.header = {'alg': 'RS256', 'kid': 'k2'}
  assert callback(web, provider, DORA) == {'oidc': '1'}
  assert provider.jwks_requests == 2


def test_email_from_userinfo(web: TestClient, provider: FakeProvider) -> None:
  set_email(web, 'bob', 'bob@example.org')
  provider.userinfo = {'sub': 'b-1', 'email': 'bob@example.org', 'email_verified': True}
  assert login(web, provider, {'sub': 'b-1'})['status'] == 'link'
  provider.userinfo['sub'] = 'somebody-else'
  assert callback(web, provider, {'sub': 'b-1'}) == {'oidc_error': 'invalid_token'}


def test_provider_down(web: TestClient, provider: FakeProvider) -> None:
  provider.down = True
  assert web.get('/api/auth/oidc/login').headers['location'] == '/login?oidc_error=provider_unavailable'
  # Local logins do not depend on it
  assert web.get('/api/me', auth=auth('bob')).status_code == 200


def test_accounts_without_password(web: TestClient, provider: FakeProvider) -> None:
  login(web, provider, DORA)
  web.put('/api/admin/users/dora', json={'first_name': None, 'last_name': None, 'is_admin': False, 'is_active': True}, auth=auth('alice'))
  for password in ('', 'None', '!'):
    assert web.get('/api/me', auth=('dora', password)).status_code == 401
  headers = bearer(login(web, provider, DORA))
  # The only way to log in cannot be removed
  assert web.delete('/api/me/oidc', headers=headers).status_code == 409

  from backend.database import SessionLocal
  from backend.models import UserSessionModel

  def age_sessions(minutes: int) -> None:
    with SessionLocal() as db:
      for row in db.query(UserSessionModel):
        row.created_at = datetime.now(UTC) - timedelta(minutes=minutes)
      db.commit()

  # A session left open is not enough to set a password or delete the account
  age_sessions(11)
  assert web.put('/api/me/password', json={'new_password': 'dora-secret'}, headers=headers).status_code == 403
  assert web.request('DELETE', '/api/me', json={}, headers=headers).status_code == 403
  age_sessions(1)
  assert web.put('/api/me/password', json={'new_password': 'dora-secret'}, headers=headers).status_code == 204
  assert web.get('/api/me', auth=('dora', 'dora-secret')).json()['has_password'] is True
  # Now there is a password: it is asked for
  assert web.put('/api/me/password', json={'new_password': 'other-secret'}, headers=headers).status_code == 400
  assert web.delete('/api/me/oidc', headers=headers).status_code == 204
  assert web.get('/api/me', headers=headers).json()['oidc_connected'] is False


def test_deleted_user_leaves_no_logins_behind(web: TestClient, provider: FakeProvider) -> None:
  login(web, provider, DORA)
  assert web.delete('/api/admin/users/dora', auth=auth('alice')).status_code == 204
  # A later user may get the same id in SQLite; Dora's login must not lead into that account
  web.post('/api/admin/users', json={'username': 'erik', 'password': 'erik-secret'}, auth=auth('alice'))
  assert login(web, provider, DORA)['status'] == 'pending'
  assert web.get('/api/admin/users/erik', auth=auth('alice')).json()['oidc_connected'] is False


@pytest.mark.parametrize(
  'change',
  [
    ('issuer: https://idp.example', 'issuer: http://idp.example'),
    ('/api/auth/oidc/callback', '/somewhere/else'),
    ('  client_id: librecellar\n', ''),
    ('  client_secret: idp-client-secret\n', ''),
    ('display_name', 'dispaly_name'),
    ('enabled: true', 'enabled: true\n  scopes: [email]'),
  ],
)
def test_wrong_settings_stop_the_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, change: tuple[str, str]) -> None:
  assert change[0] in CONFIG
  config = tmp_path / 'config.yaml'
  config.write_text(CONFIG.replace(*change))
  monkeypatch.setenv('LIBRECELLAR_CONFIG', str(config))
  with pytest.raises(ValueError, match='oidc'):
    request.getfixturevalue('client')
