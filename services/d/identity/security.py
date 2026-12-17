"""D-01 password derivation, random credentials and session token digests."""
import hashlib
import hmac
import re
import secrets

ITERATIONS = 600_000


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8", errors="replace"), salt, ITERATIONS, dklen=32)


def password_record(password):
    salt = secrets.token_bytes(32)
    return salt, password_hash(password, salt)


def matches(password, record):
    # Unknown users perform the same derivation and comparison as registered users.
    salt = bytes(record["password_salt"]) if record else bytes(32)
    expected = bytes(record["password_hash"]) if record else bytes(32)
    actual = password_hash(password, salt)
    equal = hmac.compare_digest(actual, expected)
    return equal and record is not None and record["password_iterations"] == ITERATIONS


def new_password():
    return secrets.token_urlsafe(9)


def new_token():
    return secrets.token_urlsafe(32)


def token_digest(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    return hashlib.sha256(token.encode("ascii")).digest()
