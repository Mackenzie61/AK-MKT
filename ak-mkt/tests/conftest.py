"""Shared test setup.

Tests run against their OWN database (default name: akmkt_test), never your real one, because every
test starts by emptying the tables. The database is created automatically if it does not exist.
Set TEST_DATABASE_URL to use a different one. Its name must end in _test, as a safety check.
"""

import itertools
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg2
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _test_database_url():
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    base = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/akmkt")
    return urlunparse(urlparse(base)._replace(path="/akmkt_test"))


TEST_URL = _test_database_url()
if not urlparse(TEST_URL).path.lstrip("/").endswith("_test"):
    pytest.exit("Refusing to run: the test database name must end in _test, so a real database is never wiped.",
                returncode=2)

# These must be set BEFORE the application modules are imported anywhere.
os.environ["DATABASE_URL"] = TEST_URL
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["AKMKT_LOG_DIR"] = tempfile.mkdtemp(prefix="akmkt-test-logs-")


def _create_database_if_missing():
    parts = urlparse(TEST_URL)
    name = parts.path.lstrip("/")
    conn = psycopg2.connect(urlunparse(parts._replace(path="/postgres")))
    conn.autocommit = True
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
        if cur.fetchone() is None:
            cur.execute(f'CREATE DATABASE "{name}"')
    finally:
        conn.close()


_create_database_if_missing()

import accounts  # noqa: E402
from app import app as flask_app  # noqa: E402
from db import get_conn  # noqa: E402


def reset_schema():
    """Drop every table and create them again from schema.sql."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("DROP TABLE IF EXISTS purchases, items, categories, users CASCADE")
        cur.execute((ROOT / "schema.sql").read_text())


@pytest.fixture(scope="session", autouse=True)
def _schema():
    reset_schema()


@pytest.fixture(autouse=True)
def _empty_tables():
    with get_conn() as conn:
        conn.cursor().execute("TRUNCATE purchases, items, categories, users RESTART IDENTITY CASCADE")


@pytest.fixture
def app():
    flask_app.config.update(TESTING=False)  # keep real error handling so 500 pages can be tested
    return flask_app


@pytest.fixture
def client(app):
    return app.test_client()


def make_category(category_id, name):
    with get_conn() as conn:
        conn.cursor().execute("INSERT INTO categories (category_id, category_name) VALUES (%s, %s)",
                              (category_id, name))


_asin_counter = itertools.count(1)


def make_item(name="Test Item", category_id=1, price=10.00, stock=5, image=None, asin=None):
    """Insert one item. A unique asin is made up if none is given (the column is required)."""
    asin = asin or f"TEST{next(_asin_counter):08d}"
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO items (asin, name, category_id, price, stock_quantity, img_url)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING item_id""",
            (asin, name, category_id, price, stock, image))
        return cur.fetchone()["item_id"]


def make_user(email="user@example.com", password="password123", name="Test User", admin=False):
    user, error = accounts.create_user(name, email, password)
    assert error is None, error
    if admin:
        with get_conn() as conn:
            conn.cursor().execute("UPDATE users SET is_admin = TRUE WHERE user_id = %s", (user["user_id"],))
    return user["user_id"]


def login(client, email="user@example.com", password="password123"):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302, "login failed in test setup"


def db_one(sql, params=None):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(sql, params)
        return cur.fetchone()


@pytest.fixture
def catalog():
    """A small known catalog. Returns a dict of item ids by short name."""
    make_category(1, "Outdoors")
    make_category(2, "Apparel")
    return {
        "bottle": make_item("Insulated Water Bottle", 1, 24.99, 12),
        "beanie": make_item("Wool Beanie", 2, 18.50, 7),
        "lamp": make_item("Headlamp", 1, 29.00, 3),
        "last": make_item("Trail Mix Bulk Bag", 1, 14.25, 1),
        "mug": make_item("Camp Mug", 1, 12.00, 0),
    }
