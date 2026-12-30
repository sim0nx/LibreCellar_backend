# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A fake OpenID Connect provider behind an httpx2.MockTransport (code flow with PKCE, signed ID tokens)."""

import base64
import hashlib
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx2
from joserfc import jwk, jwt

ISSUER = 'https://idp.example'
CLIENT_ID = 'librecellar'
CLIENT_SECRET = 'idp-client-secret'


def _b64(data: bytes) -> str:
  return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


class FakeProvider:
  """Answers discovery, JWKS, token and userinfo requests; attributes make it misbehave."""

  def __init__(self) -> None:
    self.key = jwk.RSAKey.generate_key(2048, parameters={'kid': 'k1'})
    self.signing_key: Any = self.key
    self.header: dict[str, Any] = {'alg': 'RS256', 'kid': 'k1'}
    self.token_claims: dict[str, Any] = {}
    self.userinfo: dict[str, Any] | None = None
    self.codes: dict[str, dict[str, Any]] = {}
    self.down = False
    self.issuer: str | None = ISSUER
    self.jwks_requests = 0

  def authorize(self, url: str, claims: dict[str, Any]) -> dict[str, str]:
    """What the provider does when somebody logs in on its page: the query of the redirect back."""
    query = dict(parse_qsl(urlsplit(url).query))
    assert query['response_type'] == 'code'
    assert query['client_id'] == CLIENT_ID
    assert query['code_challenge_method'] == 'S256'
    code = secrets.token_urlsafe(16)
    self.codes[code] = {**query, 'claims': claims}
    return {'code': code, 'state': query['state']}

  def _id_token(self, login: dict[str, Any]) -> str:
    now = int(time.time())
    claims = {'iss': ISSUER, 'aud': CLIENT_ID, 'iat': now, 'exp': now + 300, 'nonce': login['nonce'], **login['claims'], **self.token_claims}
    if self.header['alg'] == 'none':
      return f'{_b64(json.dumps(self.header).encode())}.{_b64(json.dumps(claims).encode())}.'
    return jwt.encode(self.header, claims, self.signing_key)

  def _token(self, request: httpx2.Request) -> httpx2.Response:
    if request.headers.get('authorization') != 'Basic ' + base64.b64encode(f'{CLIENT_ID}:{CLIENT_SECRET}'.encode()).decode():
      return httpx2.Response(401, json={'error': 'invalid_client'})
    form = dict(parse_qsl(request.content.decode()))
    login = self.codes.pop(form['code'], None)
    if (
      login is None or form['redirect_uri'] != login['redirect_uri'] or _b64(hashlib.sha256(form['code_verifier'].encode()).digest()) != login['code_challenge']
    ):
      return httpx2.Response(400, json={'error': 'invalid_grant'})
    return httpx2.Response(200, json={'id_token': self._id_token(login), 'access_token': 'at', 'token_type': 'Bearer'})

  def handle(self, request: httpx2.Request) -> httpx2.Response:
    """MockTransport handler."""
    if self.down:
      msg = 'connection refused'
      raise httpx2.ConnectError(msg)
    match request.url.path:
      case '/.well-known/openid-configuration':
        names = {'authorization_endpoint': 'authorize', 'token_endpoint': 'token', 'jwks_uri': 'jwks', 'userinfo_endpoint': 'userinfo'}
        return httpx2.Response(200, json={'issuer': self.issuer, **{k: f'{ISSUER}/{v}' for k, v in names.items()}})
      case '/jwks':
        self.jwks_requests += 1
        return httpx2.Response(200, json={'keys': [self.key.as_dict(private=False)]})
      case '/token':
        return self._token(request)
      case '/userinfo' if self.userinfo is not None:
        return httpx2.Response(200, json=self.userinfo)
      case _:
        return httpx2.Response(404)
