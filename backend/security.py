import hashlib
import hmac
import secrets
import threading
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Argon2id with the library's recommended (RFC 9106 low-memory) parameters
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True for argon2 hashes with outdated parameters."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# Used to spend the same time on unknown usernames as on wrong passwords
DUMMY_HASH = hash_password("dummy-password-for-timing")


class CredentialCache:
    """Remembers recently verified Basic-auth credentials for a few minutes.

    The Android app sends username/password with every request; running argon2 for each of
    them would make every list page cost tens of milliseconds of CPU. Entries are keyed by
    the stored hash, so changing or resetting a password invalidates them immediately.
    """

    def __init__(self, ttl_seconds: float = 300.0) -> None:
        self._ttl = ttl_seconds
        self._entries: dict[str, tuple[bytes, float]] = {}
        self._lock = threading.Lock()
        self._key = secrets.token_bytes(32)

    def _digest(self, password: str) -> bytes:
        return hmac.new(self._key, password.encode(), hashlib.sha256).digest()

    def check(self, password_hash: str, password: str) -> bool:
        with self._lock:
            entry = self._entries.get(password_hash)
        if entry is None or entry[1] < time.monotonic():
            return False
        return hmac.compare_digest(entry[0], self._digest(password))

    def remember(self, password_hash: str, password: str) -> None:
        with self._lock:
            now = time.monotonic()
            # Drop expired entries so the cache cannot grow without bound
            self._entries = {k: v for k, v in self._entries.items() if v[1] >= now}
            self._entries[password_hash] = (self._digest(password), now + self._ttl)


credential_cache = CredentialCache()


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    """Only this digest of a session token is stored, never the token itself."""
    return hashlib.sha256(token.encode()).hexdigest()
