"""Tests for the setup scripts: init_db.py (loads the CSV data), backup and restore, and make_admin.py."""

import csv
import shutil
import sys
from pathlib import Path

import pytest

import init_db
import inventory
from conftest import db_one, make_category, make_item, make_user
from db import get_conn

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parent.parent


# ---- init_db.py ----

@pytest.fixture
def small_csvs(tmp_path, monkeypatch):
    """Point init_db.py at two tiny CSV files instead of the real 20,000-row data."""
    cats = tmp_path / "categories.csv"
    with open(cats, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "category_name"])
        w.writerows([(1, "Alpha"), (2, "Beta")])
    products = tmp_path / "products_clean.csv"
    with open(products, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["asin", "name", "img_url", "price", "category_id", "stock_quantity"])
        w.writerows([
            ("B000000001", "First, with a comma", "https://img.example.com/1.jpg", "10.50", 1, 5),
            ("B000000002", 'Quote "x" and <b>html</b>', "https://img.example.com/2.jpg", "20.00", 2, 0),
            ("B000000003", "Third", "https://img.example.com/3.jpg", "3.99", 2, 100),
        ])
    monkeypatch.setattr(init_db, "CATEGORIES_CSV", cats)
    monkeypatch.setattr(init_db, "PRODUCTS_CSV", products)


def run_init(monkeypatch, *flags):
    monkeypatch.setattr(sys, "argv", ["init_db.py", *flags])
    init_db.main()


def test_init_db_loads_categories_and_items_once(monkeypatch, small_csvs):
    run_init(monkeypatch)
    assert db_one("SELECT count(*) AS n FROM categories")["n"] == 2
    assert inventory.search_items()["total"] == 3
    run_init(monkeypatch)
    assert inventory.search_items()["total"] == 3          # not loaded twice


def test_init_db_keeps_awkward_text_and_numbers_exactly(monkeypatch, small_csvs):
    run_init(monkeypatch)
    row = db_one("SELECT name, price, stock_quantity, img_url FROM items WHERE asin = 'B000000002'")
    assert row["name"] == 'Quote "x" and <b>html</b>' and float(row["price"]) == 20.0
    assert row["stock_quantity"] == 0 and row["img_url"] == "https://img.example.com/2.jpg"
    assert db_one("SELECT name FROM items WHERE asin = 'B000000001'")["name"] == "First, with a comma"


def test_init_db_does_not_touch_existing_items(monkeypatch, small_csvs):
    make_category(7, "Mine")
    make_item("My own item", 7)
    run_init(monkeypatch)                 # items table already has data, so the CSV is skipped
    assert [i["name"] for i in inventory.search_items()["items"]] == ["My own item"]


def test_full_reset_removes_users_too_and_reloads(monkeypatch, small_csvs):
    run_init(monkeypatch)
    make_user("gone@example.com")
    run_init(monkeypatch, "--reset")
    assert db_one("SELECT count(*) AS n FROM users")["n"] == 0
    assert inventory.search_items()["total"] == 3


def test_init_db_stops_with_a_clear_message_when_a_csv_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(init_db, "CATEGORIES_CSV", tmp_path / "nope.csv")
    with pytest.raises(SystemExit) as info:
        run_init(monkeypatch)
    assert "Missing" in str(info.value)


# ---- The real data files that ship with the project ----

def test_shipped_csv_files_are_consistent_with_the_schema():
    with open(ROOT / "data" / "categories.csv", newline="", encoding="utf-8") as f:
        category_ids = {int(r["id"]) for r in csv.DictReader(f)}
    asins, rows = set(), 0
    with open(ROOT / "data" / "products_clean.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows += 1
            assert r["asin"] not in asins
            asins.add(r["asin"])
            assert int(r["category_id"]) in category_ids
            assert float(r["price"]) > 0 and int(r["stock_quantity"]) >= 0
            assert r["name"].strip() and r["img_url"].startswith("http")
    assert rows > 0


def test_the_real_dataset_loads_through_init_db(monkeypatch):
    run_init(monkeypatch)                 # uses the real files in data/
    total = inventory.search_items()["total"]
    assert total == db_one("SELECT count(*) AS n FROM items")["n"] and total > 1000
    first = inventory.search_items(per_page=1)["items"][0]
    assert first["category"] and first["image_url"].startswith("http")


# ---- backup_db.py and restore_db.py ----

@pytest.mark.skipif(shutil.which("pg_dump") is None and not __import__("glob").glob("/usr/lib/postgresql/*/bin/pg_dump")
                    and not __import__("glob").glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe"),
                    reason="pg_dump is not installed on this computer")
def test_backup_and_restore_bring_the_data_back(monkeypatch, tmp_path, catalog):
    import backup_db
    import restore_db
    monkeypatch.setattr(backup_db, "__file__", str(tmp_path / "backup_db.py"))
    uid = make_user("ann@example.com")
    inventory.purchase(catalog["bottle"], 2, user_id=uid)

    monkeypatch.setattr(sys, "argv", ["backup_db.py"])
    backup_db.main()
    dump = next((tmp_path / "backups").glob("*.dump"))
    assert dump.stat().st_size > 0

    with get_conn() as conn:                 # damage the data after the backup
        conn.cursor().execute("TRUNCATE purchases, items, categories, users RESTART IDENTITY CASCADE")
    assert inventory.search_items()["total"] == 0

    monkeypatch.setattr(sys, "argv", ["restore_db.py", str(dump), "--yes"])
    restore_db.main()
    assert inventory.search_items()["total"] == 5
    assert inventory.get_item(catalog["bottle"])["stock"] == 10
    assert db_one("SELECT count(*) AS n FROM purchases")["n"] == 1
    assert db_one("SELECT email FROM users")["email"] == "ann@example.com"


# ---- make_admin.py ----

def test_make_admin_promotes_an_existing_account_and_reports_unknown_ones(monkeypatch, capsys):
    import make_admin
    make_user("boss@example.com")
    monkeypatch.setattr(sys, "argv", ["make_admin.py", "BOSS@example.com"])
    make_admin.main()
    assert "now an administrator" in capsys.readouterr().out
    assert db_one("SELECT is_admin FROM users")["is_admin"] is True
    monkeypatch.setattr(sys, "argv", ["make_admin.py", "ghost@example.com"])
    make_admin.main()
    assert "No account found" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["make_admin.py"])
    with pytest.raises(SystemExit):
        make_admin.main()
