"""Accounts: password hashing, signed session tokens and a small in-memory rate limiter.

Only the standard library is used (scrypt for passwords, HMAC-SHA256 for tokens), so nothing extra is installed.
Tokens are stateless: `base64url(json).signature`. The signing secret is SECRET_KEY if set; otherwise a random value that
the app creates once and keeps in the database (`app_secrets`), so it survives restarts and nobody needs to know it. If the
database cannot be reached at start, a random per-process secret is used (everyone signs in again after a restart).
Changing the secret signs everyone out.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
from collections import defaultdict, deque

from app.core.config import settings

TOKEN_TTL_S = 24 * 3600
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
MIN_PASSWORD, MAX_PASSWORD = 8, 128

# scrypt parameters (about 16 MB and tens of ms per hash: fine for a 512 MB host)
_N, _R, _P = 2 ** 14, 8, 1


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def check_credentials_shape(email: str, password: str) -> str:
    """Returns an error message, or '' when both look acceptable."""
    if not EMAIL_RE.match(email) or len(email) > 254:
        return "Enter a valid email address."
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters for the password."
    if len(password) > MAX_PASSWORD:
        return f"The password can be at most {MAX_PASSWORD} characters."
    return ""


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(dk) // 2)
        return hmac.compare_digest(got.hex(), dk)
    except Exception:
        return False


# A real hash to compare against when the email is unknown, so "no such user" costs the same time as "wrong password".
DUMMY_HASH = hash_password("not-a-real-password")


_EPHEMERAL = os.urandom(32).hex()
_stored = ""


def configure_secret(value: str):
    """Called at startup with the secret kept in the database."""
    global _stored
    _stored = value or ""


def _secret() -> bytes:
    return (settings.secret_key or _stored or _EPHEMERAL).encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(user_id: int, now: float = None) -> str:
    body = _b64(json.dumps({"uid": user_id, "exp": int((time.time() if now is None else now) + TOKEN_TTL_S)}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str, now: float = None):
    """Returns the user id, or None when the token is malformed, tampered with or expired."""
    try:
        body, sig = token.split(".")
        want = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, want):
            return None
        data = json.loads(_unb64(body))
        if data["exp"] < (time.time() if now is None else now):
            return None
        return int(data["uid"])
    except Exception:
        return None


class RateLimiter:
    """Allow at most `limit` hits per `window` seconds for each key. In memory, so it resets when the server restarts."""

    def __init__(self):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float, now: float = None) -> bool:
        now = time.time() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self._hits) > 10000:                       # keep memory bounded
                for k in [k for k, v in self._hits.items() if not v][:5000]:
                    self._hits.pop(k, None)
            return True


limiter = RateLimiter()
