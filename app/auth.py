"""Email and password accounts with server-side sessions."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

COOKIE = "psx_session"
SESSION_SECONDS = 14 * 24 * 3600
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


class Limiter:
    """Allows `limit` calls per `seconds` for each key. Kept in memory, so it resets on restart."""

    def __init__(self, limit, seconds, message):
        self.limit, self.seconds, self.message, self.calls = limit, seconds, message, defaultdict(deque)

    def check(self, key):
        now = time.monotonic()
        if len(self.calls) > 5000:  # forget visitors whose calls have all expired
            for old in [k for k, v in self.calls.items() if not v or now - v[-1] > self.seconds]:
                del self.calls[old]
        calls = self.calls[key]
        while calls and now - calls[0] > self.seconds:
            calls.popleft()
        if len(calls) >= self.limit:
            raise HTTPException(429, self.message)
        calls.append(now)


def client_key(request: Request):
    """The visitor's address. Behind Vercel every request comes from its proxy, which sets x-real-ip itself.
    Elsewhere that header could be made up by the visitor, so it is ignored."""
    if os.environ.get("VERCEL") and request.headers.get("x-real-ip"):
        return request.headers["x-real-ip"]
    return request.client.host if request.client else ""


def is_https(request: Request):
    return request.url.scheme == "https" or bool(os.environ.get("VERCEL"))


login_limit = Limiter(8, 60, "Too many attempts. Wait a minute and try again.")


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5, maxmem=64 * 1024 * 1024)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def password_ok(password, stored):
    salt, expected = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), expected)


_NOBODY = hash_password(secrets.token_hex(8))  # checked for unknown emails, so timing does not reveal them


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db, user_id, response, secure):
    token = secrets.token_urlsafe(32)
    with db:
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
        db.execute("INSERT INTO sessions VALUES (?,?,?)", (_token_hash(token), user_id, int(time.time()) + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict", secure=secure)


def sign_up(db, email, password):
    email = email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise HTTPException(400, "Enter a valid email address.")
    if len(password) < 8:
        raise HTTPException(400, "Use a password with at least 8 characters.")
    try:
        with db:
            return db.execute("INSERT INTO users (email, password) VALUES (?,?)", (email, hash_password(password))).lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That email already has an account. Log in instead.") from None


def log_in(db, email, password):
    user = db.execute("SELECT id, password FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    if not password_ok(password, user["password"] if user else _NOBODY) or not user:
        raise HTTPException(401, "The email or password is not right.")
    return user["id"]


def find_user(db, request: Request):
    token = request.cookies.get(COOKIE)
    row = token and db.execute(
        "SELECT u.id, u.email FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.expires_at > ?",
        (_token_hash(token), int(time.time()))).fetchone()
    return dict(row) if row else None


def end_session(db, request: Request, response):
    with db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE)
