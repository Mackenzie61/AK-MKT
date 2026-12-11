"""Unit tests: one function at a time, checking its rules."""

from decimal import Decimal

import pytest

import accounts
import admin
import inventory
from auth import _safe_next
from conftest import db_one

pytestmark = pytest.mark.unit


# ---- Account rules (FR1) ----

@pytest.mark.parametrize("name,email,password,fragment", [
    ("", "a@b.co", "longenough1", "name"),
    ("x" * 101, "a@b.co", "longenough1", "name"),
    ("Ann", "not-an-email", "longenough1", "email"),
    ("Ann", "a@b", "longenough1", "email"),
    ("Ann", "a b@c.co", "longenough1", "email"),
    ("Ann", "a@b.co", "short", "at least"),
    ("Ann", "a@b.co", "x" * 129, "at most"),
])
def test_create_user_rejects_bad_input(name, email, password, fragment):
    user, error = accounts.create_user(name, email, password)
    assert user is None
    assert fragment in error.lower()


def test_password_is_stored_as_an_argon2id_hash():
    accounts.create_user("Ann", "ann@example.com", "my secret pass")
    row = db_one("SELECT password_hash FROM users WHERE email = 'ann@example.com'")
    assert row["password_hash"].startswith("$argon2id$")
    assert "my secret pass" not in row["password_hash"]


def test_same_password_gives_different_hashes_because_of_salt():
    accounts.create_user("A", "a@example.com", "same password")
    accounts.create_user("B", "b@example.com", "same password")
    hashes = [r["password_hash"] for r in [db_one("SELECT password_hash FROM users WHERE email = %s", (e,))
                                           for e in ("a@example.com", "b@example.com")]]
    assert hashes[0] != hashes[1]


def test_email_is_lowercased_and_duplicates_are_refused():
    user, _ = accounts.create_user("Ann", "  Ann@Example.COM ", "password123")
    assert user is not None
    assert db_one("SELECT email FROM users")["email"] == "ann@example.com"
    again, error = accounts.create_user("Other", "ANN@example.com", "password123")
    assert again is None and "already exists" in error


def test_authenticate_accepts_only_the_right_password():
    accounts.create_user("Ann", "ann@example.com", "password123")
    assert accounts.authenticate("ann@example.com", "password123")["name"] == "Ann"
    assert accounts.authenticate("ANN@example.com", "password123") is not None
    assert accounts.authenticate("ann@example.com", "wrong password") is None
    assert accounts.authenticate("nobody@example.com", "password123") is None
    assert accounts.authenticate("", "") is None


# ---- Search text handling (FR3) ----

def test_like_characters_are_escaped():
    assert inventory._escape_like("100%_a\\b") == "100\\%\\_a\\\\b"


def test_search_uses_at_most_eight_words():
    clause, params = inventory._search_clause("a b c d e f g h i j")
    assert len(params) == inventory.MAX_SEARCH_WORDS
    assert clause.count(" AND ") == inventory.MAX_SEARCH_WORDS - 1


def test_blank_search_has_no_conditions():
    assert inventory._search_clause("   ") == ("", {})


# ---- Admin form checks (US5) ----

CATEGORIES = [{"id": 1, "name": "Outdoors"}]


def form(**overrides):
    data = {"name": "Axe", "category_id": "1", "image_url": "", "price": "19.99", "stock": "4"}
    data.update(overrides)
    return data


def test_admin_form_accepts_valid_input():
    values, errors, parsed = admin._parse_form(form(image_url="https://example.com/a.png"), CATEGORIES)
    assert errors == []
    assert parsed == ("Axe", 1, "https://example.com/a.png", Decimal("19.99"), 4)


def test_admin_form_rounds_price_to_cents():
    _, errors, parsed = admin._parse_form(form(price="1.005"), CATEGORIES)
    assert errors == [] and parsed[3] == Decimal("1.01")


@pytest.mark.parametrize("field,value", [
    ("name", ""), ("name", "a" * 501), ("category_id", ""), ("category_id", "99"), ("category_id", "abc"),
    ("price", "-1"), ("price", "abc"), ("price", "NaN"), ("price", "Infinity"), ("price", "1e12"),
    ("stock", "-1"), ("stock", "1.5"), ("stock", "abc"), ("stock", "99999999999"),
    ("image_url", "javascript:alert(1)"), ("image_url", "ftp://x.com/a.png"),
])
def test_admin_form_rejects_bad_values(field, value):
    _, errors, parsed = admin._parse_form(form(**{field: value}), CATEGORIES)
    assert errors and parsed is None


def test_admin_form_keeps_what_was_typed_when_invalid():
    values, errors, _ = admin._parse_form(form(name="Keep me", price="oops"), CATEGORIES)
    assert errors and values["name"] == "Keep me" and values["price"] == "oops"


# ---- Redirect safety ----

@pytest.mark.parametrize("target,expected", [
    ("/history", "/history"),
    ("/confirm/3?quantity=2", "/confirm/3?quantity=2"),
    ("https://evil.com", "/"),
    ("//evil.com", "/"),
    ("/\\evil.com", "/"),
    ("", "/"),
    (None, "/"),
])
def test_safe_next_only_allows_pages_on_this_site(app, target, expected):
    with app.test_request_context():
        assert _safe_next(target) == expected
