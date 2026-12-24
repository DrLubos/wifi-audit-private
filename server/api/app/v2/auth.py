"""Sign-in of the dashboard (schema 23; PLAN.md 11.4): password hashes,
session tokens, the session cookie and the same-origin check. Every /api/v2
request belongs to a session (deps.get_session()); a write needs one that was
opened with a password.

- Passwords: scrypt (standard library), stored as
  scrypt$<n>$<r>$<p>$<salt hex>$<key hex>. 16 MB and one short burst of CPU
  per check - what the 1 GB box affords; the failed attempts are limited per
  client address on top (routes/auth.py).
- Sessions: a random token in an HttpOnly cookie; the database keeps only its
  SHA-256 (as the sensors' ingest tokens), so a leaked dump opens no session.
- The cookie is SameSite=Strict. The box's name is a sub-domain of sslip.io,
  which it shares with strangers, so writes also compare the Origin header
  with the Host (same_origin()).

Standard library only (tests/test_auth.py).
"""

import hashlib
import hmac
import re
import secrets
from urllib.parse import urlsplit

# TODO(lubos): remove the automatic sign-in before the app is used for real.
# While this names a user, a visitor without a session reads that user's
# account without the login form - read only: a change, the label exports and
# the e-mail addresses need the password. Set it to None to turn it off (then
# tests/perf/v2_smoke.py and http_timing.py need a session of their own), and
# remove its branches: deps.get_session() and frontend/src/data/session.js.
AUTO_LOGIN_USER = "lubos"

COOKIE = "wifi_audit_session"
SESSION_DAYS = 14
PASSWORD_MIN, PASSWORD_MAX = 10, 200
USERNAME_MAX = 64

_N, _R, _P, _DKLEN = 2 ** 14, 8, 1, 32
_STORED = re.compile(r"^scrypt\$(\d+)\$(\d+)\$(\d+)\$([0-9a-f]+)\$([0-9a-f]+)$")


def _scrypt(password, salt, n, r, p, dklen):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=64 * 1024 * 1024)


def hash_password(password, salt=None):
    salt = secrets.token_bytes(16) if salt is None else salt
    return "scrypt$%d$%d$%d$%s$%s" % (_N, _R, _P, salt.hex(), _scrypt(password, salt, _N, _R, _P, _DKLEN).hex())


# checked for an unknown user name, so the answer takes as long as for a known one
_NOBODY = "scrypt$%d$%d$%d$%s$%s" % (_N, _R, _P, "00" * 16, "00" * _DKLEN)


def verify_password(password, stored):
    """True when password matches the stored hash; None (no such user) costs the same and is False."""
    m = _STORED.match(stored or _NOBODY)
    if m is None:
        return False
    n, r, p = (int(x) for x in m.groups()[:3])
    salt, key = bytes.fromhex(m.group(4)), bytes.fromhex(m.group(5))
    same = hmac.compare_digest(_scrypt(password, salt, n, r, p, len(key)), key)
    return same and stored is not None


def password_problem(new):
    """Why new is not accepted as a password, or None."""
    if not isinstance(new, str) or not PASSWORD_MIN <= len(new) <= PASSWORD_MAX or credentials(
            {"username": "x", "password": new}) is None:
        return "the new password needs %d to %d characters" % (PASSWORD_MIN, PASSWORD_MAX)
    return None


def credentials(body):
    """(username, password) of a login body; None when it cannot be one."""
    name, password = body.get("username"), body.get("password")
    if not isinstance(name, str) or not isinstance(password, str):
        return None
    name = name.strip()
    if any(c == "\0" or "\ud800" <= c <= "\udfff" for c in name + password):    # neither UTF-8 nor storable
        return None
    if not 0 < len(name) <= USERNAME_MAX or not 0 < len(password) <= PASSWORD_MAX:
        return None
    return name, password


def new_token():
    return secrets.token_urlsafe(32)


def token_hash(token):
    """What the sessions table stores of a cookie's token."""
    return hashlib.sha256(token.encode("utf-8", "replace")).digest()


def same_origin(origin, host):
    """False when a browser says the request comes from another site. No
    Origin header: not a browser's cross-site request (a script, curl)."""
    if not origin:
        return True
    try:
        return bool(host) and urlsplit(origin).netloc.lower() == host.strip().lower()
    except ValueError:
        return False
