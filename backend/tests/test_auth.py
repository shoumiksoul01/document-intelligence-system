"""Passwords, tokens and the rate limiter (standard library only, runs anywhere)."""
import time

from app import auth


def test_password_hash_roundtrip_and_salt():
    h1, h2 = auth.hash_password("correct horse"), auth.hash_password("correct horse")
    assert h1 != h2                                          # random salt
    assert auth.verify_password("correct horse", h1)
    assert not auth.verify_password("correct horsE", h1)
    assert "correct horse" not in h1


def test_verify_password_survives_garbage():
    assert not auth.verify_password("x", "")
    assert not auth.verify_password("x", "scrypt$bad")
    assert not auth.verify_password("x", "scrypt$16384$8$1$zz$zz")


def test_token_roundtrip():
    assert auth.read_token(auth.make_token(42)) == 42


def test_token_expires():
    old = auth.make_token(7, now=time.time() - auth.TOKEN_TTL_S - 10)
    assert auth.read_token(old) is None


def test_tampered_or_foreign_tokens_are_rejected():
    t = auth.make_token(1)
    body, sig = t.split(".")
    forged_body = auth._b64(b'{"uid":2,"exp":9999999999}')
    for bad in (f"{forged_body}.{sig}", f"{body}.{sig[:-2]}AA", body, sig, "", "a.b.c", "....", None):
        assert auth.read_token(bad) is None


def test_token_signed_with_another_secret_is_rejected(monkeypatch):
    t = auth.make_token(1)
    monkeypatch.setattr(auth, "_secret", lambda: b"a different secret")
    assert auth.read_token(t) is None


def test_credentials_shape():
    ok = auth.check_credentials_shape
    assert ok("a@b.co", "longenough") == ""
    assert ok("not-an-email", "longenough")
    assert ok("a@b", "longenough")
    assert ok("a b@c.com", "longenough")
    assert ok("a@b.co", "short")
    assert ok("a@b.co", "x" * (auth.MAX_PASSWORD + 1))


def test_email_is_normalised():
    assert auth.normalize_email("  Me@Example.COM ") == "me@example.com"


def test_rate_limiter_window():
    r = auth.RateLimiter()
    assert all(r.allow("k", 3, 60, now=100 + i) for i in range(3))
    assert not r.allow("k", 3, 60, now=110)
    assert r.allow("other", 3, 60, now=110)                  # keys are independent
    assert r.allow("k", 3, 60, now=161)                      # the oldest hit has aged out


def test_stored_secret_signs_tokens_and_changing_it_signs_everyone_out(monkeypatch):
    monkeypatch.setattr(auth, "_stored", "")
    before = auth.make_token(5)
    auth.configure_secret("secret-from-database-1")
    try:
        t = auth.make_token(5)
        assert auth.read_token(t) == 5
        assert auth.read_token(before) is None                       # signed with the earlier (per-process) secret
        auth.configure_secret("secret-from-database-2")
        assert auth.read_token(t) is None
    finally:
        auth.configure_secret("")
