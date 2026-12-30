# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later

from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient

from tests.conftest import auth

WINE = {'id': 'w1', 'name': 'Riesling', 'vintage': 2020}
LOC = {'id': 'l1', 'name': 'Rack A', 'rows': 4, 'columns': 6}


def test_requires_valid_credentials(client: TestClient) -> None:
  assert client.get('/api/wines').status_code == 401
  assert client.get('/api/wines', auth=('alice', 'wrong')).status_code == 401
  assert client.get('/api/wines', auth=('nobody', 'x')).status_code == 401
  me = client.get('/api/me', auth=auth('bob')).json()
  assert (me['username'], me['is_admin'], me['default_collection']) == (
    'bob',
    False,
    'bob',
  )


def test_collections_are_isolated(client: TestClient) -> None:
  assert client.post('/api/wines', json=WINE, auth=auth('alice')).status_code == 201
  assert [w['id'] for w in client.get('/api/wines', auth=auth('alice')).json()] == ['w1']
  assert client.get('/api/wines', auth=auth('bob')).json() == []
  assert client.get('/api/wines/w1', auth=auth('bob')).status_code == 404
  assert client.put('/api/wines/w1', json=WINE, auth=auth('bob')).status_code == 404
  assert client.delete('/api/wines/w1', auth=auth('bob')).status_code == 404
  assert client.get('/api/wines', params={'owner': 'alice'}, auth=auth('bob')).status_code == 404
  # Same id in another collection cannot hijack alice's wine
  assert client.post('/api/wines', json=WINE, auth=auth('bob')).status_code == 409
  assert client.get('/api/wines/w1', auth=auth('alice')).json()['name'] == 'Riesling'


def ids(resp: httpx2.Response) -> list[str]:
  return sorted(w['id'] for w in resp.json())


def test_read_only_share_is_merged_and_marked(client: TestClient) -> None:
  client.post('/api/wines', json=WINE, auth=auth('alice'))
  client.post('/api/wines', json={**WINE, 'id': 'b1'}, auth=auth('bob'))
  r = client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice'))
  assert r.status_code == 200
  assert r.json()['permission'] == 'read'

  assert client.get('/api/collections', auth=auth('bob')).json() == [
    {'owner': 'bob', 'permission': 'owner'},
    {'owner': 'alice', 'permission': 'read'},
  ]
  # Bob sees both collections without selecting anything, each entry marked
  wines = {w['id']: w for w in client.get('/api/wines', auth=auth('bob')).json()}
  assert (wines['w1']['owner'], wines['w1']['access']) == ('alice', 'read')
  assert (wines['b1']['owner'], wines['b1']['access']) == ('bob', 'owner')
  # Alice still only sees her own
  assert ids(client.get('/api/wines', auth=auth('alice'))) == ['w1']
  # Explicit owner narrows the view
  assert ids(client.get('/api/wines', params={'owner': 'alice'}, auth=auth('bob'))) == ['w1']

  assert client.put('/api/wines/w1', json=WINE, auth=auth('bob')).status_code == 403
  assert client.post('/api/wines', json=WINE, auth=auth('bob')).status_code == 403
  assert client.post('/api/wines/w1/decrement', auth=auth('bob')).status_code == 403
  assert client.delete('/api/wines/w1', auth=auth('bob')).status_code == 403
  new = {**WINE, 'id': 'w2'}
  assert client.post('/api/wines', json=new, params={'owner': 'alice'}, auth=auth('bob')).status_code == 403
  # A read-only collection cannot be chosen as default
  r = client.put('/api/me/default-collection', json={'owner': 'alice'}, auth=auth('bob'))
  assert r.status_code == 403


def test_household_write_share(client: TestClient) -> None:
  """Bob works on alice's shared collection as if it were his own."""
  client.put('/api/shares/bob', json={'permission': 'write'}, auth=auth('alice'))
  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  r = client.put('/api/me/default-collection', json={'owner': 'alice'}, auth=auth('bob'))
  assert r.json()['default_collection'] == 'alice'

  # New entries go to the default (household) collection without any owner parameter
  r = client.post('/api/wines', json=WINE, auth=auth('bob'))
  assert r.status_code == 201
  assert (r.json()['owner'], r.json()['access']) == (
    'alice',
    'write',
  )
  r = client.post('/api/suppliers', json={'id': 's1', 'name': 'Shop'}, auth=auth('bob'))
  assert r.json()['owner'] == 'alice'
  assert ids(client.get('/api/wines', auth=auth('alice'))) == ['w1']
  assert [w['access'] for w in client.get('/api/wines', auth=auth('alice')).json()] == ['owner']

  # Edits, upserts and slot assignment work on shared entries
  assert client.put('/api/wines/w1', json={**WINE, 'name': 'Edited'}, auth=auth('bob')).status_code == 200
  assert client.post('/api/wines', json={**WINE, 'quantity': 5}, auth=auth('bob')).json()['quantity'] == 5
  r = client.post(
    '/api/cellar/locations/l1/assign-slot',
    json={'wine_id': 'w1', 'location_id': 'l1', 'slot_row': 0, 'slot_column': 2},
    auth=auth('bob'),
  )
  assert r.json()['slot_label'] == 'Row 1, Slot 3'

  # Downgrading to read-only makes new entries fall back to bob's own collection
  client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice'))
  assert client.get('/api/me', auth=auth('bob')).json()['default_collection'] == 'bob'
  assert client.post('/api/wines', json={**WINE, 'id': 'b1'}, auth=auth('bob')).json()['owner'] == 'bob'

  assert client.delete('/api/shares/bob', auth=auth('alice')).status_code == 204
  assert client.get('/api/wines/w1', auth=auth('bob')).status_code == 404


def test_wine_placed_in_shared_rack_joins_its_collection(client: TestClient) -> None:
  client.put('/api/shares/bob', json={'permission': 'write'}, auth=auth('alice'))
  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  # Bob's default is his own collection, but the rack decides
  r = client.post('/api/wines', json={**WINE, 'location_id': 'l1'}, auth=auth('bob'))
  assert r.status_code == 201
  assert r.json()['owner'] == 'alice'


def test_picture_follows_wine_into_shared_collection(client: TestClient) -> None:
  client.put('/api/shares/bob', json={'permission': 'write'}, auth=auth('alice'))
  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  up = client.post(
    '/api/images/upload',
    files={'file': ('x.jpg', b'img', 'image/jpeg')},
    auth=auth('bob'),
  )
  filename = up.json()['filename']
  r = client.post(
    '/api/wines',
    json={**WINE, 'location_id': 'l1', 'photo_url': filename},
    auth=auth('bob'),
  )
  assert r.json()['owner'] == 'alice'
  # Alice (and anyone she shares with) can see the picture
  assert client.get(f'/api/images/{filename}', auth=auth('alice')).content == b'img'
  client.put('/api/shares/carol', json={'permission': 'read'}, auth=auth('alice'))
  assert client.get(f'/api/images/{filename}', auth=auth('carol')).content == b'img'


def test_barcode_prefers_own_bottle(client: TestClient) -> None:
  client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice'))
  client.post('/api/wines', json={**WINE, 'barcode': '123'}, auth=auth('alice'))
  assert client.get('/api/wines/barcode/123', auth=auth('bob')).json()['owner'] == 'alice'
  client.post('/api/wines', json={**WINE, 'id': 'b1', 'barcode': '123'}, auth=auth('bob'))
  assert client.get('/api/wines/barcode/123', auth=auth('bob')).json()['id'] == 'b1'


def test_cannot_place_wine_in_foreign_location(client: TestClient) -> None:
  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  r = client.post('/api/wines', json={**WINE, 'location_id': 'l1'}, auth=auth('bob'))
  assert r.status_code == 404


def test_leave_collection(client: TestClient) -> None:
  client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice'))
  assert client.delete('/api/collections/alice', auth=auth('bob')).status_code == 204
  assert client.get('/api/shares', auth=auth('alice')).json() == []


def test_share_validation(client: TestClient) -> None:
  assert client.put('/api/shares/alice', json={'permission': 'read'}, auth=auth('alice')).status_code == 400
  assert client.put('/api/shares/ghost', json={'permission': 'read'}, auth=auth('alice')).status_code == 404
  assert client.put('/api/shares/bob', json={'permission': 'admin'}, auth=auth('alice')).status_code == 422


def test_username_autocomplete(client: TestClient) -> None:
  assert client.get('/api/users/search', params={'q': 'bo'}, auth=auth('alice')).json() == ['bob', 'bobby']
  assert client.get('/api/users/search', params={'q': 'BOB'}, auth=auth('alice')).json() == ['bob', 'bobby']
  # Never suggests yourself, and LIKE wildcards are matched literally
  assert client.get('/api/users/search', params={'q': 'bob'}, auth=auth('bob')).json() == ['bobby']
  assert client.get('/api/users/search', params={'q': '%'}, auth=auth('alice')).json() == []


def test_images_follow_collection_access(client: TestClient) -> None:
  r = client.post(
    '/api/images/upload',
    files={'file': ('x.jpg', b'jpegdata', 'image/jpeg')},
    auth=auth('alice'),
  )
  assert r.status_code == 200
  filename = r.json()['filename']
  assert filename.endswith('.jpg')
  assert filename[14] == '7'

  assert client.get(f'/api/images/{filename}', auth=auth('alice')).content == b'jpegdata'
  assert client.get(f'/api/images/{filename}', auth=auth('bob')).status_code == 404
  client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice'))
  assert client.get(f'/api/images/{filename}', auth=auth('bob')).content == b'jpegdata'
  assert client.delete(f'/api/images/{filename}', auth=auth('bob')).status_code == 403
  assert client.delete(f'/api/images/{filename}', auth=auth('alice')).status_code == 204
  assert client.get(f'/api/images/{filename}', auth=auth('alice')).status_code == 404


def test_write_share_makes_it_default_for_users_without_data(client: TestClient) -> None:
  # carol has nothing yet: the shared collection becomes her default
  client.put('/api/shares/carol', json={'permission': 'write'}, auth=auth('alice'))
  assert client.get('/api/me', auth=auth('carol')).json()['default_collection'] == 'alice'
  assert client.post('/api/wines', json=WINE, auth=auth('carol')).json()['owner'] == 'alice'
  # ...and she can switch back to her own collection
  client.put('/api/me/default-collection', json={'owner': None}, auth=auth('carol'))
  assert client.get('/api/me', auth=auth('carol')).json()['default_collection'] == 'carol'

  # bob already has wines: his default stays his own collection
  client.post('/api/wines', json={**WINE, 'id': 'b1'}, auth=auth('bob'))
  client.put('/api/shares/bob', json={'permission': 'write'}, auth=auth('alice'))
  assert client.get('/api/me', auth=auth('bob')).json()['default_collection'] == 'bob'

  # read-only shares never become the default
  client.put('/api/shares/bobby', json={'permission': 'read'}, auth=auth('alice'))
  assert client.get('/api/me', auth=auth('bobby')).json()['default_collection'] == 'bobby'


def test_decrement_frees_slot_of_last_bottle(client: TestClient) -> None:
  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  wine = {**WINE, 'quantity': 2, 'location_id': 'l1', 'slot_row': 0, 'slot_column': 0}
  client.post('/api/wines', json=wine, auth=auth('alice'))
  r = client.post('/api/wines/w1/decrement', auth=auth('alice')).json()
  assert (r['previous_quantity'], r['remaining_quantity']) == (2, 1)
  assert client.get('/api/wines/w1', auth=auth('alice')).json()['location_id'] == 'l1'
  client.post('/api/wines/w1/decrement', auth=auth('alice'))
  w = client.get('/api/wines/w1', auth=auth('alice')).json()
  assert (w['quantity'], w['location_id'], w['slot_row']) == (0, None, None)


def test_server_manages_slots_and_stock(client: TestClient) -> None:
  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  placed = {'location_id': 'l1', 'slot_row': 3, 'slot_column': 5}
  client.post('/api/wines', json={**WINE, **placed}, auth=auth('alice'))
  client.post(
    '/api/wines',
    json={**WINE, 'id': 'w2', 'location_id': 'l1', 'slot_row': 0, 'slot_column': 0},
    auth=auth('alice'),
  )

  assert client.post('/api/wines/w1/increment', auth=auth('alice')).json()['remaining_quantity'] == 2

  # Shrinking the rack frees slots that no longer exist, but keeps the bottle in the rack
  client.put(
    '/api/cellar/locations/l1',
    json={**LOC, 'rows': 2, 'columns': 2},
    auth=auth('alice'),
  )
  w1 = client.get('/api/wines/w1', auth=auth('alice')).json()
  assert (w1['location_id'], w1['slot_row'], w1['slot_label']) == ('l1', None, None)
  assert client.get('/api/wines/w2', auth=auth('alice')).json()['slot_row'] == 0

  # Placing a bottle needs the same rack in the URL and the body
  r = client.post(
    '/api/cellar/locations/other/assign-slot',
    json={'wine_id': 'w2', 'location_id': 'l1', 'slot_row': 1, 'slot_column': 1},
    auth=auth('alice'),
  )
  assert r.status_code == 422
  assert client.get('/api/wines/w2', auth=auth('alice')).json()['slot_row'] == 0

  # Unassigning via assign-slot with no location
  r = client.post(
    '/api/cellar/locations/l1/assign-slot',
    json={'wine_id': 'w2', 'location_id': None},
    auth=auth('alice'),
  )
  assert (r.json()['location_id'], r.json()['slot_row']) == (None, None)

  # Deleting the rack takes its bottles out of it
  client.delete('/api/cellar/locations/l1', auth=auth('alice'))
  assert client.get('/api/wines/w1', auth=auth('alice')).json()['location_id'] is None


def test_server_cleans_up_unused_pictures(client: TestClient) -> None:
  def upload() -> str:
    response = client.post(
      '/api/images/upload',
      files={'file': ('x.jpg', b'img', 'image/jpeg')},
      auth=auth('alice'),
    )
    return str(response.json()['filename'])

  first, second = upload(), upload()
  client.post('/api/wines', json={**WINE, 'photo_url': first}, auth=auth('alice'))
  client.put('/api/wines/w1', json={**WINE, 'photo_url': second}, auth=auth('alice'))
  assert client.get(f'/api/images/{first}', auth=auth('alice')).status_code == 404
  assert client.get(f'/api/images/{second}', auth=auth('alice')).status_code == 200
  client.delete('/api/wines/w1', auth=auth('alice'))
  assert client.get(f'/api/images/{second}', auth=auth('alice')).status_code == 404


def test_back_label_picture(client: TestClient) -> None:
  def upload(name: str) -> str:
    response = client.post(
      '/api/images/upload',
      files={'file': ('x.jpg', b'img', 'image/jpeg')},
      auth=auth(name),
    )
    return str(response.json()['filename'])

  def exists(filename: str, name: str = 'alice') -> bool:
    return client.get(f'/api/images/{filename}', auth=auth(name)).status_code == 200

  front, back = upload('alice'), upload('alice')
  wine = {**WINE, 'photo_url': front, 'photo_back_url': back}
  assert client.post('/api/wines', json=wine, auth=auth('alice')).status_code == 201
  assert client.get('/api/wines/w1', auth=auth('alice')).json()['photo_back_url'] == back

  # A household member adding a back picture moves it into the wine's collection
  client.put('/api/shares/bob', json={'permission': 'write'}, auth=auth('alice'))
  bobs = upload('bob')
  r = client.put('/api/wines/w1', json={**wine, 'photo_back_url': bobs}, auth=auth('bob'))
  assert r.status_code == 200, r.text
  assert not exists(back)  # the replaced back picture is gone
  assert exists(bobs)
  assert exists(front)
  client.delete('/api/shares/bob', auth=auth('alice'))
  assert exists(bobs)  # it belongs to alice's collection now

  # Removing the back picture keeps the front one; deleting the wine removes both
  client.put('/api/wines/w1', json={**wine, 'photo_back_url': None}, auth=auth('alice'))
  assert not exists(bobs)
  assert exists(front)
  other_back = upload('alice')
  client.put('/api/wines/w1', json={**wine, 'photo_back_url': other_back}, auth=auth('alice'))
  client.delete('/api/wines/w1', auth=auth('alice'))
  assert not exists(front)
  assert not exists(other_back)


def test_wine_currency(client: TestClient) -> None:
  r = client.post(
    '/api/wines',
    json={**WINE, 'purchase_price': 45.5, 'currency': 'EUR'},
    auth=auth('alice'),
  )
  assert (r.json()['purchase_price'], r.json()['currency']) == (45.5, 'EUR')
  assert client.post('/api/wines', json={**WINE, 'id': 'w2'}, auth=auth('alice')).json()['currency'] is None
  assert client.put('/api/wines/w1', json={**WINE, 'currency': 'euro'}, auth=auth('alice')).status_code == 422


def test_merchant_type_and_date_added(client: TestClient) -> None:
  r = client.post(
    '/api/suppliers',
    json={
      'id': 's1',
      'name': 'Domaine',
      'type': 'Winery Direct',
      'date_added': '2024-05-01',
    },
    auth=auth('alice'),
  )
  assert (r.status_code, r.json()['type'], r.json()['date_added']) == (
    201,
    'Winery Direct',
    '2024-05-01',
  )
  r = client.put(
    '/api/suppliers/s1',
    json={
      'id': 's1',
      'name': 'Renamed',
      'type': 'Auction House',
      'date_added': '2024-06-02',
    },
    auth=auth('alice'),
  )
  assert (r.json()['name'], r.json()['type'], r.json()['date_added']) == (
    'Renamed',
    'Auction House',
    '2024-06-02',
  )
  # Without a date a new merchant gets today's date, and the default type
  r = client.post('/api/suppliers', json={'id': 's2', 'name': 'Shop'}, auth=auth('alice'))
  assert r.json()['type'] == 'Wine Merchant'
  assert r.json()['date_added'] is not None


def test_cors_off_by_default(client: TestClient) -> None:
  r = client.get('/api/health', headers={'Origin': 'https://evil.example'})
  assert 'access-control-allow-origin' not in r.headers


@pytest.fixture
def cors_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> TestClient:
  config = tmp_path / 'config.yaml'
  config.write_text('cors:\n  allow_origins:\n    - https://cellar.example.com\n')
  monkeypatch.setenv('LIBRECELLAR_CONFIG', str(config))
  cors = request.getfixturevalue('client')
  assert isinstance(cors, TestClient)
  return cors


def test_cors_origins_from_config(cors_client: TestClient) -> None:
  r = cors_client.get('/api/health', headers={'Origin': 'https://cellar.example.com'})
  assert r.headers['access-control-allow-origin'] == 'https://cellar.example.com'
  r = cors_client.get('/api/health', headers={'Origin': 'https://evil.example'})
  assert 'access-control-allow-origin' not in r.headers


def test_upload_size_limit(client: TestClient) -> None:
  from backend.config import MAX_UPLOAD_BYTES

  def upload(size: int) -> httpx2.Response:
    return client.post(
      '/api/images/upload',
      files={'file': ('bottle.jpg', b'\0' * size, 'image/jpeg')},
      auth=auth('alice'),
    )

  assert upload(MAX_UPLOAD_BYTES).status_code == 200
  assert upload(MAX_UPLOAD_BYTES + 1).status_code == 413


def test_default_rack(client: TestClient) -> None:
  me = client.get('/api/me', auth=auth('alice')).json()
  assert me['default_location'] is None

  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  client.post('/api/cellar/locations', json={**LOC, 'id': 'l2', 'name': 'Rack B'}, auth=auth('alice'))
  r = client.put('/api/me/default-location', json={'location_id': 'l1'}, auth=auth('alice'))
  assert r.status_code == 200
  assert r.json()['default_location'] == 'l1'
  assert client.get('/api/me', auth=auth('alice')).json()['default_location'] == 'l1'

  # Unknown or someone else's (not shared) rack: not found, the choice stays
  assert client.put('/api/me/default-location', json={'location_id': 'nope'}, auth=auth('alice')).status_code == 404
  assert client.put('/api/me/default-location', json={'location_id': 'l1'}, auth=auth('bob')).status_code == 404
  assert client.get('/api/me', auth=auth('alice')).json()['default_location'] == 'l1'

  # A shared rack (read-only is enough) can be bob's default until the share ends
  client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice'))
  r = client.put('/api/me/default-location', json={'location_id': 'l2'}, auth=auth('bob'))
  assert r.json()['default_location'] == 'l2'
  client.delete('/api/shares/bob', auth=auth('alice'))
  assert client.get('/api/me', auth=auth('bob')).json()['default_location'] is None

  # Deleting the rack clears it; null clears the choice
  client.delete('/api/cellar/locations/l1', auth=auth('alice'))
  assert client.get('/api/me', auth=auth('alice')).json()['default_location'] is None
  r = client.put('/api/me/default-location', json={'location_id': 'l2'}, auth=auth('alice'))
  assert r.json()['default_location'] == 'l2'
  r = client.put('/api/me/default-location', json={'location_id': None}, auth=auth('alice'))
  assert r.json()['default_location'] is None
  # The Android app leaves out nulls: an empty body clears the choice too
  client.put('/api/me/default-location', json={'location_id': 'l2'}, auth=auth('alice'))
  r = client.put('/api/me/default-location', json={}, auth=auth('alice'))
  assert r.json()['default_location'] is None


def test_health_reports_versions(client: TestClient) -> None:
  import tomllib

  from backend import API_VERSION, __version__

  pyproject = tomllib.loads((Path(__file__).parent.parent / 'pyproject.toml').read_text(encoding='utf-8'))
  assert __version__ == pyproject['project']['version']
  assert client.get('/api/health').json() == {
    'status': 'ok',
    'app': 'LibreCellar Server',
    'version': __version__,
    'api_version': API_VERSION,
  }
  assert client.get('/openapi.json').json()['info']['version'] == __version__


def test_api_description_has_no_code_documentation(client: TestClient) -> None:
  text = client.get('/openapi.json').text
  assert 'Create a wine, or update it if its id already exists.' in text
  for section in ('Args:', 'Returns:', 'Raises:', 'Yields:', 'Attributes:'):
    assert section not in text


def test_shares_report_their_date_in_utc(client: TestClient) -> None:
  created = client.put('/api/shares/bob', json={'permission': 'read'}, auth=auth('alice')).json()['created_at']
  listed = client.get('/api/shares', auth=auth('alice')).json()[0]['created_at']
  assert created == listed
  assert datetime.fromisoformat(listed).tzinfo == UTC


@pytest.mark.parametrize(('method', 'path'), [('PUT', '/api/cellar/locations/l1'), ('POST', '/api/cellar/locations')])
def test_shrinking_a_rack_frees_slots_that_are_gone(client: TestClient, method: str, path: str) -> None:
  client.post('/api/cellar/locations', json=LOC, auth=auth('alice'))
  for wine_id, row, column in (('kept', 1, 2), ('row-gone', 3, 0), ('column-gone', 0, 5)):
    client.post('/api/wines', json={**WINE, 'id': wine_id}, auth=auth('alice'))
    slot = {'wine_id': wine_id, 'location_id': 'l1', 'slot_row': row, 'slot_column': column}
    assert client.post('/api/cellar/locations/l1/assign-slot', json=slot, auth=auth('alice')).status_code == 200

  assert client.request(method, path, json={**LOC, 'rows': 2, 'columns': 3}, auth=auth('alice')).is_success

  wines = {w['id']: w for w in client.get('/api/wines', auth=auth('alice')).json()}
  assert (wines['kept']['slot_row'], wines['kept']['slot_column'], wines['kept']['slot_label']) == (1, 2, 'Row 2, Slot 3')
  for gone in ('row-gone', 'column-gone'):
    assert wines[gone]['location_id'] == 'l1'
    assert (wines[gone]['slot_row'], wines[gone]['slot_column'], wines[gone]['slot_label']) == (None, None, None)
