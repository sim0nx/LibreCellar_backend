# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import auth

WINE = {'id': 'w1', 'name': 'Riesling', 'vintage': 2020, 'quantity': 3}


def login(client: TestClient, name: str, password: str | None = None) -> dict[str, str]:
  r = client.post(
    '/api/auth/login',
    json={'username': name, 'password': password or f'{name}-pass'},
  )
  assert r.status_code == 200, r.text
  return {'Authorization': f'Bearer {r.json()["token"]}'}


def test_web_login_logout(client: TestClient) -> None:
  headers = login(client, 'bob')
  me = client.get('/api/me', headers=headers).json()
  assert me['username'] == 'bob'
  assert me['last_activity_at'] is not None
  assert datetime.fromisoformat(me['created_at']).tzinfo is not None  # UTC, with zone
  assert client.post('/api/auth/logout', headers=headers).status_code == 204
  assert client.get('/api/me', headers=headers).status_code == 401
  assert client.post('/api/auth/login', json={'username': 'bob', 'password': 'wrong'}).status_code == 401


def test_web_app_requests_get_no_browser_login_dialog(client: TestClient) -> None:
  assert client.get('/api/me').headers.get('www-authenticate') == 'Basic'
  r = client.get('/api/me', headers={'X-Requested-With': 'XMLHttpRequest'})
  assert r.status_code == 401
  assert 'www-authenticate' not in r.headers


def test_passwords_are_argon2_and_outdated_hashes_upgrade(client: TestClient) -> None:
  from argon2 import PasswordHasher

  from backend.database import SessionLocal
  from backend.models import UserModel

  weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash('old-secret')
  with SessionLocal() as db:
    db.add(UserModel(username='weak', password_hash=weak))
    db.commit()
  assert client.get('/api/me', auth=('weak', 'old-secret')).status_code == 200
  with SessionLocal() as db:
    users = {u.username: u.password_hash or '' for u in db.query(UserModel)}
  assert users['weak'].startswith('$argon2id$')
  assert users['weak'] != weak
  assert not PasswordHasher().check_needs_rehash(users['weak'])
  assert users['alice'].startswith('$argon2id$')


def test_profile_edit_password_and_delete(client: TestClient) -> None:
  r = client.put(
    '/api/me',
    json={'first_name': 'Bob', 'last_name': 'Builder', 'email': 'bob@example.org'},
    auth=auth('bob'),
  )
  assert (r.json()['first_name'], r.json()['email']) == ('Bob', 'bob@example.org')
  assert client.put('/api/me', json={'email': 'not-an-email'}, auth=auth('bob')).status_code == 422

  web = login(client, 'bob')
  r = client.put(
    '/api/me/password',
    json={'current_password': 'bob-pass', 'new_password': 'new-password'},
    headers=web,
  )
  assert r.status_code == 204
  assert client.get('/api/me', headers=web).status_code == 200  # current login stays
  assert client.get('/api/me', auth=auth('bob')).status_code == 401

  client.post('/api/wines', json=WINE, auth=('bob', 'new-password'))
  client.put('/api/shares/alice', json={'permission': 'read'}, auth=('bob', 'new-password'))
  assert (
    client.request(
      'DELETE',
      '/api/me',
      json={'password': 'wrong'},
      auth=('bob', 'new-password'),
    ).status_code
    == 400
  )
  assert (
    client.request(
      'DELETE',
      '/api/me',
      json={'password': 'new-password'},
      auth=('bob', 'new-password'),
    ).status_code
    == 204
  )
  assert client.get('/api/me', auth=('bob', 'new-password')).status_code == 401
  assert client.get('/api/collections', auth=auth('alice')).json() == [{'owner': 'alice', 'permission': 'owner'}]


def test_last_admin_cannot_delete_or_demote_themselves(client: TestClient) -> None:
  assert client.request('DELETE', '/api/me', json={'password': 'alice-pass'}, auth=auth('alice')).status_code == 400
  r = client.put(
    '/api/admin/users/alice',
    json={'is_admin': False, 'is_active': True},
    auth=auth('alice'),
  )
  assert r.status_code == 400
  client.put(
    '/api/admin/users/bob',
    json={'is_admin': True, 'is_active': True},
    auth=auth('alice'),
  )
  r = client.put(
    '/api/admin/users/alice',
    json={'is_admin': False, 'is_active': True},
    auth=auth('alice'),
  )
  assert r.status_code == 200


def test_admin_user_management(client: TestClient) -> None:
  assert client.get('/api/admin/users', auth=auth('bob')).status_code == 403
  r = client.post(
    '/api/admin/users',
    json={
      'username': 'dave',
      'password': 'dave-pass',
      'first_name': 'Dave',
      'email': 'dave@example.org',
    },
    auth=auth('alice'),
  )
  assert r.status_code == 201
  assert r.json()['first_name'] == 'Dave'
  assert (
    client.post(
      '/api/admin/users',
      json={'username': 'dave', 'password': 'dave-pass'},
      auth=auth('alice'),
    ).status_code
    == 409
  )

  client.post(
    '/api/cellar/locations',
    json={'id': 'l1', 'name': 'Rack', 'rows': 2, 'columns': 2},
    auth=auth('dave'),
  )
  client.post('/api/wines', json=WINE, auth=auth('dave'))
  client.post('/api/wines', json={**WINE, 'id': 'w2', 'quantity': 2}, auth=auth('dave'))
  client.post('/api/suppliers', json={'id': 's1', 'name': 'Shop'}, auth=auth('dave'))
  users = {u['username']: u for u in client.get('/api/admin/users', auth=auth('alice')).json()}
  assert users['dave']['stats'] == {
    'wines': 2,
    'bottles': 5,
    'racks': 1,
    'merchants': 1,
  }
  assert users['dave']['last_activity_at'] is not None

  r = client.put(
    '/api/admin/users/dave',
    json={
      'first_name': 'David',
      'last_name': 'D',
      'email': None,
      'is_admin': False,
      'is_active': True,
    },
    auth=auth('alice'),
  )
  assert r.json()['first_name'] == 'David'

  web = login(client, 'dave')
  assert (
    client.put(
      '/api/admin/users/dave/password',
      json={'new_password': 'reset-pass'},
      auth=auth('alice'),
    ).status_code
    == 204
  )
  assert client.get('/api/me', headers=web).status_code == 401  # logins end on reset
  assert client.get('/api/me', auth=('dave', 'reset-pass')).status_code == 200

  client.put(
    '/api/admin/users/dave',
    json={'is_admin': False, 'is_active': False},
    auth=auth('alice'),
  )
  assert client.get('/api/me', auth=('dave', 'reset-pass')).status_code == 401

  assert client.delete('/api/admin/users/alice', auth=auth('alice')).status_code == 400
  assert client.delete('/api/admin/users/dave', auth=auth('alice')).status_code == 204
  assert client.get('/api/admin/users/dave', auth=auth('alice')).status_code == 404


def test_spa_is_served_with_history_fallback(client: TestClient, tmp_path: Path) -> None:
  assert client.get('/wines').status_code == 404  # not built
  dist = tmp_path / 'dist'
  (dist / 'assets').mkdir(parents=True)
  (dist / 'index.html').write_text('<div id=app></div>')
  (dist / 'assets' / 'app.js').write_text('console.log(1)')
  assert client.get('/').text == '<div id=app></div>'
  assert client.get('/cellar/racks').text == '<div id=app></div>'
  assert client.get('/assets/app.js').text == 'console.log(1)'
  assert client.get('/api/nothing').status_code == 404
  assert client.get('/../main.py').text == '<div id=app></div>'


def test_spa_cache_headers(client: TestClient, tmp_path: Path) -> None:
  dist = tmp_path / 'dist'
  (dist / 'assets').mkdir(parents=True)
  (dist / 'index.html').write_text('<div id=app></div>')
  (dist / 'favicon.ico').write_bytes(b'icon')
  (dist / 'assets' / 'index-AbC123.js').write_text('console.log(1)')
  # index.html (also as the fallback for app routes) and unhashed files: always revalidated
  for path in ('/', '/cellar', '/favicon.ico'):
    assert client.get(path).headers['cache-control'] == 'no-cache'
  # Content-hashed build files: cached for good
  assert client.get('/assets/index-AbC123.js').headers['cache-control'] == 'public, max-age=31536000, immutable'


def test_grape_list_defaults_edit_and_reset(client: TestClient) -> None:
  defaults = client.get('/api/me/grapes', auth=auth('bob')).json()
  assert {'name': 'Merlot', 'color': 'RED'} in defaults
  assert {'name': 'Riesling', 'color': 'WHITE'} in defaults

  mine = [
    {'name': ' Pinot Noir ', 'color': 'RED'},
    {'name': 'Auxerrois', 'color': 'WHITE'},
  ]
  r = client.put('/api/me/grapes', json=mine, auth=auth('bob'))
  assert r.status_code == 200, r.text
  assert r.json() == [
    {'name': 'Auxerrois', 'color': 'WHITE'},
    {'name': 'Pinot Noir', 'color': 'RED'},
  ]
  # Per user: others keep the defaults
  assert client.get('/api/me/grapes', auth=auth('carol')).json() == defaults

  dupes = [{'name': 'Gamay', 'color': 'RED'}, {'name': 'gamay', 'color': 'WHITE'}]
  assert client.put('/api/me/grapes', json=dupes, auth=auth('bob')).status_code == 422
  bad = [{'name': 'Gamay', 'color': 'ROSE'}]
  assert client.put('/api/me/grapes', json=bad, auth=auth('bob')).status_code == 422

  assert client.delete('/api/me/grapes', auth=auth('bob')).status_code == 204
  assert client.get('/api/me/grapes', auth=auth('bob')).json() == defaults


def test_grapes_in_use_cannot_be_removed(client: TestClient) -> None:
  wine = {**WINE, 'varietal': 'Merlot, Mondeuse'}
  assert client.post('/api/wines', json=wine, auth=auth('alice')).status_code == 201
  # bob sees alice's wines through a share, so their grapes count for him too
  r = client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice'))
  assert r.status_code == 200, r.text

  merlot = {'name': 'Merlot', 'color': 'RED'}
  own = [
    {'name': 'Mondeuse', 'color': 'RED'},
    {'name': "Pineau d'Aunis", 'color': 'RED'},
    merlot,
  ]
  assert client.put('/api/me/grapes', json=own, auth=auth('bob')).status_code == 200

  r = client.put('/api/me/grapes', json=own[1:], auth=auth('bob'))
  assert r.status_code == 409
  assert 'Mondeuse' in r.json()['detail']
  # Unused ones can go, used ones may change colour
  recolored = [{'name': 'mondeuse', 'color': 'WHITE'}, merlot]
  assert client.put('/api/me/grapes', json=recolored, auth=auth('bob')).status_code == 200

  # Reset keeps own grapes still in use next to the defaults
  assert client.delete('/api/me/grapes', auth=auth('bob')).status_code == 204
  names = [g['name'] for g in client.get('/api/me/grapes', auth=auth('bob')).json()]
  assert 'mondeuse' in names
  assert 'Merlot' in names
  assert "Pineau d'Aunis" not in names

  # Removing a default grape in use is blocked too
  no_merlot = [g for g in client.get('/api/me/grapes', auth=auth('bob')).json() if g['name'] != 'Merlot']
  r = client.put('/api/me/grapes', json=no_merlot, auth=auth('bob'))
  assert r.status_code == 409
  assert 'Merlot' in r.json()['detail']


def test_install_files_of_the_web_app(client: TestClient, tmp_path: Path) -> None:
  dist = tmp_path / 'dist'
  dist.mkdir()
  (dist / 'index.html').write_text('<div id=app></div>')
  # Browsers insist on a JavaScript type for the service worker, and it must never be outdated
  for name, content_type in (('sw.js', 'text/javascript'), ('manifest.webmanifest', 'application/manifest+json')):
    (dist / name).write_text('{}')
    r = client.get(f'/{name}')
    assert r.headers['content-type'].split(';')[0] == content_type
    assert r.headers['cache-control'] == 'no-cache'
