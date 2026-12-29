# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import auth

WINE = {'id': 'w1', 'name': 'Riesling', 'vintage': 2020, 'quantity': 3}


def create(client: TestClient, name: str = 'alice', **fields: Any) -> dict[str, Any]:
  r = client.post('/api/me/api-keys', json={'name': 'Script', **fields}, auth=auth(name))
  assert r.status_code == 201, r.text
  result: dict[str, Any] = r.json()
  return result


def bearer(key: dict[str, Any]) -> dict[str, str]:
  return {'Authorization': f'Bearer {key["key"]}'}


def test_read_only_and_read_write(client: TestClient) -> None:
  client.post('/api/wines', json=WINE, auth=auth('alice'))
  reader, writer = create(client), create(client, name='alice', can_write=True)
  assert reader['can_write'] is False
  assert client.get('/api/wines', headers=bearer(reader)).json()[0]['name'] == 'Riesling'
  assert client.get('/api/me', headers=bearer(reader)).json()['username'] == 'alice'
  r = client.post('/api/wines/w1/decrement', headers=bearer(reader))
  assert (r.status_code, r.json()['detail']) == (403, 'This API key is read-only')
  assert client.put('/api/wines/w1', json=WINE, headers=bearer(reader)).status_code == 403
  assert client.delete('/api/wines/w1', headers=bearer(reader)).status_code == 403
  assert client.post('/api/wines/w1/decrement', headers=bearer(writer)).status_code == 200
  # Only what the user may do
  assert client.get('/api/wines/w1', headers=bearer(create(client, 'bob'))).status_code == 404


def test_the_key_is_shown_once_and_stored_hashed(client: TestClient) -> None:
  key = create(client)
  assert key['key'].startswith(f'lck_{key["key_id"]}_')
  listed = client.get('/api/me/api-keys', auth=auth('alice')).json()
  assert 'key' not in listed[0]
  assert listed[0]['last_used_at'] is None
  client.get('/api/wines', headers=bearer(key))
  assert client.get('/api/me/api-keys', auth=auth('alice')).json()[0]['last_used_at'] is not None
  from backend.database import SessionLocal
  from backend.models import ApiKeyModel

  with SessionLocal() as db:
    stored = db.query(ApiKeyModel).one()
    assert key['key'].rpartition('_')[2] not in (stored.secret_hash, stored.key_id)


def test_keys_reach_nothing_but_cellar_data(client: TestClient) -> None:
  """Every API route is listed here on purpose: a new one that accepts keys has to be added."""
  key = bearer(create(client, can_write=True))
  open_routes = {'/api/health', '/api/auth/methods', '/api/auth/login', '/api/auth/logout'}
  data = ('/api/wines', '/api/cellar', '/api/suppliers', '/api/images', '/api/me/grapes')
  accepted = set()
  for path, methods in client.get('/openapi.json').json()['paths'].items():
    if path in open_routes or path.startswith('/api/auth/oidc'):
      continue
    for method in methods:
      url = path.format(id='x', username='x', owner='x', barcode='x', wine_id='x', filename='x', key_id='x')
      r = client.request(method, url, headers=key, params={'q': 'x'} if 'search' in path else None)
      if not (r.status_code == 403 and r.json()['detail'] == 'API keys cannot be used for this'):
        accepted.add((method, path))
  assert {(m, p) for m, p in accepted if not p.startswith(data)} == {('get', '/api/me'), ('get', '/api/collections')}
  assert ('get', '/api/wines') in accepted


def test_invalid_keys(client: TestClient) -> None:
  key = create(client)['key']
  other = create(client)['key']
  for bad in ('lck_', key[:-1], key + 'x', key[:-1] + ('a' if key[-1] != 'a' else 'b'), key[:16] + other[16:], key.replace('lck_', 'lck_x')):
    assert client.get('/api/wines', headers={'Authorization': f'Bearer {bad}'}).status_code == 401
  # Not as a password either
  assert client.get('/api/wines', auth=('alice', key)).status_code == 401


def test_expiry_and_deletion(client: TestClient) -> None:
  past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
  assert client.post('/api/me/api-keys', json={'name': 'x', 'expires_at': past}, auth=auth('alice')).status_code == 422
  key = create(client, expires_at=(datetime.now(UTC) + timedelta(days=1)).isoformat())
  assert client.get('/api/wines', headers=bearer(key)).status_code == 200
  from backend.database import SessionLocal
  from backend.models import ApiKeyModel

  with SessionLocal() as db:
    db.query(ApiKeyModel).one().expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
  assert client.get('/api/wines', headers=bearer(key)).status_code == 401

  key = create(client)
  assert client.delete(f'/api/me/api-keys/{key["key_id"]}', auth=auth('bob')).status_code == 404
  assert client.delete(f'/api/me/api-keys/{key["key_id"]}', auth=auth('alice')).status_code == 204
  assert client.get('/api/wines', headers=bearer(key)).status_code == 401


@pytest.mark.parametrize('action', ['disable', 'reset', 'delete'])
def test_admin_actions_end_keys(client: TestClient, action: str) -> None:
  key = bearer(create(client, 'bob', can_write=True))
  assert client.get('/api/wines', headers=key).status_code == 200
  if action == 'disable':
    client.put('/api/admin/users/bob', json={'first_name': None, 'last_name': None, 'is_admin': False, 'is_active': False}, auth=auth('alice'))
  elif action == 'reset':
    client.put('/api/admin/users/bob/password', json={'new_password': 'new-secret'}, auth=auth('alice'))
  else:
    client.delete('/api/admin/users/bob', auth=auth('alice'))
  assert client.get('/api/wines', headers=key).status_code == 401
