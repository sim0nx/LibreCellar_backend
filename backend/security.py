# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Password hashing, credential caching, session tokens and API keys."""

import hashlib
import hmac
import re
import secrets
import string
import threading
import time
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Argon2id with the library's recommended (RFC 9106 low-memory) parameters
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
  """Hash `password` with argon2id.

  Args:
    password: The plain-text password.

  Returns:
    The encoded argon2 hash.
  """
  return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
  """Check `password` against a stored argon2 hash.

  Args:
    password: The plain-text password.
    password_hash: The stored argon2 hash.

  Returns:
    True if the password matches; False if not, or if the hash is invalid.
  """
  try:
    return _hasher.verify(password_hash, password)
  except (VerificationError, InvalidHashError):
    return False


def needs_rehash(password_hash: str) -> bool:
  """True for hashes with outdated argon2 parameters, or that are no argon2 hashes.

  Args:
    password_hash: The stored argon2 hash.

  Returns:
    Whether the password should be hashed again.
  """
  try:
    return _hasher.check_needs_rehash(password_hash)
  except InvalidHashError:
    return True


# Used to spend the same time on unknown usernames as on wrong passwords
DUMMY_HASH = hash_password('dummy-password-for-timing')


class CredentialCache:
  """Remembers recently verified Basic-auth credentials for a few minutes.

  Clients with HTTP Basic send username and password with every request; running argon2 for
  each of them would cost tens of milliseconds of CPU. Entries are keyed by
  the stored hash, so changing or resetting a password invalidates them immediately.

  Args:
    ttl_seconds: How long a verified password is remembered, in seconds.
  """

  def __init__(self, ttl_seconds: float = 300.0) -> None:
    self._ttl = ttl_seconds
    self._entries: dict[str, tuple[bytes, float]] = {}
    self._lock = threading.Lock()
    self._key = secrets.token_bytes(32)

  def _digest(self, password: str) -> bytes:
    return hmac.new(self._key, password.encode(), hashlib.sha256).digest()

  def check(self, password_hash: str, password: str) -> bool:
    """Whether `password` was verified recently against `password_hash`.

    Args:
      password_hash: The user's stored argon2 hash.
      password: The plain-text password just received.

    Returns:
      True if a matching, unexpired entry exists.
    """
    with self._lock:
      entry = self._entries.get(password_hash)
    if entry is None or entry[1] < time.monotonic():
      return False
    return hmac.compare_digest(entry[0], self._digest(password))

  def remember(self, password_hash: str, password: str) -> None:
    """Remember that `password` matched `password_hash`, for the cache's lifetime.

    Args:
      password_hash: The user's stored argon2 hash.
      password: The plain-text password that matched it.
    """
    with self._lock:
      now = time.monotonic()
      # Drop expired entries so the cache cannot grow without bound
      self._entries = {k: v for k, v in self._entries.items() if v[1] >= now}
      self._entries[password_hash] = (self._digest(password), now + self._ttl)


credential_cache = CredentialCache()


def new_session_token() -> str:
  """A new random session token for the web or Android app.

  Returns:
    The token.
  """
  return secrets.token_urlsafe(32)


# API keys: `lck_<key id>_<secret>`, only letters and digits so a double click selects all of it.
# The secret is random enough (over 250 bits) for a fast hash
_KEY_ALPHABET = string.ascii_letters + string.digits
_KEY_PATTERN = re.compile(r'lck_([A-Za-z0-9]{12})_([A-Za-z0-9]{43})')


@dataclass(frozen=True)
class NewApiKey:
  """A new API key: `token` goes to the user once, the rest into the database.

  Attributes:
    token: The whole key.
    key_id: Public part of the key.
    secret_hash: SHA-256 of its secret part.
  """

  token: str
  key_id: str
  secret_hash: str


def new_api_key() -> NewApiKey:
  """A new random API key.

  Returns:
    The key and what is stored of it.
  """
  key_id, secret = (''.join(secrets.choice(_KEY_ALPHABET) for _ in range(n)) for n in (12, 43))
  return NewApiKey(token=f'lck_{key_id}_{secret}', key_id=key_id, secret_hash=token_digest(secret))


def parse_api_key(token: str) -> tuple[str, str] | None:
  """Key id and hash of the secret of an API key, or None if `token` is not one.

  Args:
    token: The bearer token.

  Returns:
    Key id and hash of the secret, or None.
  """
  match = _KEY_PATTERN.fullmatch(token)
  if match is None:
    return None
  return str(match.group(1)), token_digest(str(match.group(2)))


def token_digest(token: str) -> str:
  """Only this digest of a session token (or key secret) is stored, never the token itself.

  Args:
    token: The session token or key secret.

  Returns:
    The SHA-256 digest (hex).
  """
  return hashlib.sha256(token.encode()).hexdigest()
