"""Password hashing with scrypt (standard library). Plain passwords are never stored or logged."""

from __future__ import annotations

import hashlib
import hmac
import secrets

_N, _R, _P, _DKLEN = 2**14, 8, 1, 32


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    """Return ``(hash_hex, salt_hex)`` for ``password``; a fresh 16-byte salt unless one is given."""
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN)
    return digest.hex(), salt.hex()


def verify_password(password: str, hash_hex: str, salt_hex: str) -> bool:
    """Constant-time check of ``password`` against a stored hash and salt."""
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    digest, _ = hash_password(password, salt)
    return hmac.compare_digest(digest, hash_hex)


def new_token() -> str:
    """A random session token (kept in the browser session only; the database stores its SHA-256)."""
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
