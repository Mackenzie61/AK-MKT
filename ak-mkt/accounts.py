"""User accounts for AK MKT: creating users and checking passwords.

Passwords are hashed with Argon2id (through the argon2-cffi package). The hash
string includes its own random salt, so nothing extra is stored, and the plain
password is never saved or logged.
"""

import re

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from psycopg2 import errors

from db import get_conn

_hasher = PasswordHasher()  # defaults to Argon2id

# Used to spend the same time on a login for an unknown email as for a real one,
# so response time does not reveal which emails have accounts.
_DUMMY_HASH = _hasher.hash("not-a-real-password")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
MAX_PASSWORD = 128


def create_user(name, email, password):
    """Create a customer account.

    Returns (user, error). On success `user` is a dict with user_id, name and
    is_admin, and `error` is None. On failure `user` is None and `error` is a
    message that is safe to show the person.
    """
    name = (name or "").strip()
    email = (email or "").strip().lower()
    password = password or ""

    if not name or len(name) > 100:
        return None, "Enter your name (up to 100 characters)."
    if len(email) > 255 or not _EMAIL_RE.match(email):
        return None, "Enter a valid email address."
    if len(password) < MIN_PASSWORD:
        return None, f"Password must be at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return None, f"Password must be at most {MAX_PASSWORD} characters."

    password_hash = _hasher.hash(password)
    try:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """INSERT INTO users (name, email, password_hash)
                   VALUES (%s, %s, %s)
                   RETURNING user_id, name, is_admin""",
                (name, email, password_hash),
            )
            return dict(cur.fetchone()), None
    except errors.UniqueViolation:
        return None, "An account with that email already exists."


def authenticate(email, password):
    """Return the user dict (user_id, name, is_admin) if the login is right, else None."""
    email = (email or "").strip().lower()
    password = password or ""

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT user_id, name, is_admin, password_hash FROM users WHERE email = %s",
            (email,),
        )
        row = cur.fetchone()

    stored_hash = row["password_hash"] if row else _DUMMY_HASH
    try:
        _hasher.verify(stored_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return None
    if row is None:
        return None

    # If the hashing settings were strengthened since this hash was made, upgrade it.
    if _hasher.check_needs_rehash(stored_hash):
        with get_conn() as conn:
            conn.cursor().execute(
                "UPDATE users SET password_hash = %s WHERE user_id = %s",
                (_hasher.hash(password), row["user_id"]),
            )

    return {"user_id": row["user_id"], "name": row["name"], "is_admin": row["is_admin"]}


def is_admin(user_id):
    """Check the database (not the login cookie), so removing admin access takes effect immediately."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT is_admin FROM users WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
        return bool(row and row["is_admin"])
