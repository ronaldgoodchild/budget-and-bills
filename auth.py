"""Password login for Budget & Bills.

The password (hashed), the key that signs login cookies and the private calendar
key live in data/auth.json. They are not in the database on purpose: that way
"Download Backup" and the settings API never contain them and "Clear All Data"
does not remove the login.

Forgot the password? Delete data/auth.json and open the app to choose a new one.
"""
import hmac
import json
import os
import secrets
import threading
import time

from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

# Browsers share cookies between all ports of one address, so a general name
# like "session" would clash with other apps on the same server.
COOKIE = "budget_login"
COOKIE_DAYS = 30
MIN_LENGTH = 8
MAX_LENGTH = 200
MAX_TRIES = 10
TRY_WINDOW = 15 * 60  # seconds

_lock = threading.Lock()
_tries = {}


def load(path):
    """The saved login, or None if no password was set yet. A damaged file
    raises an error instead of opening the app without a password."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    if not all(data.get(k) for k in ("password", "secret", "calendar_key")):
        raise ValueError(f"{path} is damaged - delete it to choose a new password")
    return data


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def problem_with(password):
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    return None


def set_password(path, password, first_time):
    """Saves a new password. The signing key changes too, which signs out every
    device. The calendar key stays, so subscribed calendars keep working.
    Returns None if first_time is set but someone else already chose one."""
    hashed = generate_password_hash(password)
    with _lock:
        old = load(path)
        if first_time and old:
            return None
        data = {
            "password": hashed,
            "secret": secrets.token_hex(32),
            "calendar_key": old["calendar_key"] if old else secrets.token_urlsafe(24),
        }
        _save(path, data)
    return data


def _signer(data):
    return URLSafeTimedSerializer(data["secret"], salt="budget-login")


def make_cookie(data):
    return _signer(data).dumps("ok")


def cookie_ok(data, value):
    try:
        return _signer(data).loads(value or "", max_age=COOKIE_DAYS * 86400) == "ok"
    except BadSignature:
        return False


def calendar_key_ok(data, key):
    return hmac.compare_digest((key or "").encode(), data["calendar_key"].encode())


def check_password(data, password, who):
    """True / False, or None after too many wrong tries from this address."""
    now = time.monotonic()
    with _lock:
        for k in [k for k, t in _tries.items() if now - t[-1] > TRY_WINDOW]:
            del _tries[k]
        recent = [t for t in _tries.get(who, []) if now - t < TRY_WINDOW]
        if len(recent) >= MAX_TRIES:
            return None
        # Counted before checking, so many tries at once cannot slip through.
        _tries[who] = recent + [now]
    ok = len(password) <= MAX_LENGTH and check_password_hash(data["password"], password)
    if ok:
        with _lock:
            _tries.pop(who, None)
    return ok
