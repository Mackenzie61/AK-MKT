"""Integration tests: inventory functions working with the real PostgreSQL database."""

import pytest
from psycopg2 import errors

import inventory
from conftest import db_one, make_category, make_item, make_user
from db import get_conn

pytestmark = pytest.mark.integration


# ---- Search and paging (FR3) ----

def test_search_matches_name_and_category(catalog):
    assert [i["name"] for i in inventory.search_items("beanie")["items"]] == ["Wool Beanie"]
    assert inventory.search_items("apparel")["total"] == 1          # category name
    assert inventory.search_items("BOTTLE")["total"] == 1           # not case sensitive


def test_category_filter_narrows_results_and_combines_with_search(catalog):
    assert inventory.search_items(category_id=2)["total"] == 1
    assert inventory.search_items(category_id=1)["total"] == 4
    assert inventory.search_items("lamp", category_id=1)["total"] == 1
    assert inventory.search_items("lamp", category_id=2)["total"] == 0
    assert inventory.search_items(category_id=999)["total"] == 0


def test_search_requires_every_word_to_match(catalog):
    assert inventory.search_items("water bottle")["total"] == 1
    assert inventory.search_items("water beanie")["total"] == 0


def test_search_treats_special_characters_as_plain_text(catalog):
    for text in ["100%", "_", "'; DROP TABLE items;--", "\\"]:
        assert inventory.search_items(text)["total"] == 0
    assert inventory.search_items()["total"] == 5     # the table is still there


def test_empty_search_returns_everything_sorted_by_name(catalog):
    names = [i["name"] for i in inventory.search_items()["items"]]
    assert names == sorted(names) and len(names) == 5


def test_paging_splits_results_and_clamps_page_numbers():
    make_category(1, "Bulk")
    for n in range(30):
        make_item(f"Item {n:02d}", 1)
    first = inventory.search_items(page=1)
    assert (first["total"], first["pages"], len(first["items"])) == (30, 2, 24)
    assert len(inventory.search_items(page=2)["items"]) == 6
    assert inventory.search_items(page=999)["page"] == 2
    assert inventory.search_items(page=-4)["page"] == 1


def test_get_item_returns_category_name_and_none_for_missing(catalog):
    item = inventory.get_item(catalog["bottle"])
    assert item["category"] == "Outdoors" and item["stock"] == 12 and item["price"] == 24.99
    assert inventory.get_item(99999) is None


# ---- Suggestions (FR4) ----

def test_suggestions_skip_sold_out_items(catalog):
    for _ in range(10):
        assert all(i["stock"] > 0 for i in inventory.suggest_items(10))


def test_suggestions_prefer_the_same_category_and_exclude_the_item(catalog):
    for _ in range(10):
        picks = inventory.suggest_items(4, like_id=catalog["bottle"])
        assert all(p["id"] != catalog["bottle"] for p in picks)
        assert picks[0]["category"] == "Outdoors"      # lamp or last-unit bag come before the beanie


def test_suggestions_respect_the_limit(catalog):
    assert len(inventory.suggest_items(2)) == 2


# ---- Purchasing (FR5, FR6) ----

def test_purchase_reduces_stock_and_records_history_at_the_current_price(catalog):
    uid = make_user()
    result = inventory.purchase(catalog["bottle"], 2, user_id=uid)
    assert result["ok"] and result["stock"] == 10 and result["unit_price"] == 24.99
    row = db_one("SELECT quantity, unit_price FROM purchases WHERE purchase_id = %s", (result["purchase_id"],))
    assert row["quantity"] == 2 and float(row["unit_price"]) == 24.99


def test_history_keeps_the_old_price_when_the_price_changes_later(catalog):
    uid = make_user()
    inventory.purchase(catalog["bottle"], 1, user_id=uid)
    with get_conn() as conn:
        conn.cursor().execute("UPDATE items SET price = 99.00 WHERE item_id = %s", (catalog["bottle"],))
    assert inventory.purchase_history(uid)[0]["unit_price"] == 24.99


def test_purchase_more_than_stock_is_refused_and_changes_nothing(catalog):
    result = inventory.purchase(catalog["lamp"], 4)
    assert not result["ok"] and "Only 3 in stock" in result["message"]
    assert inventory.get_item(catalog["lamp"])["stock"] == 3


def test_purchase_of_sold_out_and_missing_items_is_refused(catalog):
    assert "out of stock" in inventory.purchase(catalog["mug"], 1)["message"]
    assert inventory.purchase(99999, 1)["message"] == "Item not found."


@pytest.mark.parametrize("quantity", [0, -1, inventory.MAX_QUANTITY + 1])
def test_purchase_rejects_bad_quantities(catalog, quantity):
    assert not inventory.purchase(catalog["bottle"], quantity)["ok"]
    assert inventory.get_item(catalog["bottle"])["stock"] == 12


def test_last_unit_can_be_bought_once(catalog):
    assert inventory.purchase(catalog["last"], 1)["ok"]
    assert not inventory.purchase(catalog["last"], 1)["ok"]
    assert inventory.get_item(catalog["last"])["stock"] == 0


def test_purchase_without_a_user_records_no_history(catalog):
    result = inventory.purchase(catalog["bottle"], 1)
    assert result["ok"] and result["purchase_id"] is None
    assert db_one("SELECT count(*) AS n FROM purchases")["n"] == 0


# ---- Purchase history privacy (NFR: users only see their own) ----

def test_users_only_see_their_own_history_and_receipts(catalog):
    a, b = make_user("a@example.com"), make_user("b@example.com")
    pa = inventory.purchase(catalog["bottle"], 1, user_id=a)["purchase_id"]
    inventory.purchase(catalog["beanie"], 1, user_id=b)
    assert [p["name"] for p in inventory.purchase_history(a)] == ["Insulated Water Bottle"]
    assert [p["name"] for p in inventory.purchase_history(b)] == ["Wool Beanie"]
    assert inventory.get_purchase(pa, a) is not None
    assert inventory.get_purchase(pa, b) is None


def test_history_is_newest_first(catalog):
    uid = make_user()
    inventory.purchase(catalog["bottle"], 1, user_id=uid)
    inventory.purchase(catalog["beanie"], 1, user_id=uid)
    assert [p["name"] for p in inventory.purchase_history(uid)] == ["Wool Beanie", "Insulated Water Bottle"]


# ---- Admin functions (US5) ----

def test_create_update_and_delete_item(catalog):
    item_id = inventory.create_item("Ice Axe", 1, "https://x.com/a.png", 89.5, 4)
    item = inventory.get_item(item_id)
    assert (item["name"], item["price"], item["stock"], item["image_url"]) == ("Ice Axe", 89.5, 4, "https://x.com/a.png")
    assert item["asin"].startswith("AKM") and len(item["asin"]) == 13       # made up, because admins have no Amazon id
    assert inventory.update_item(item_id, "Ice Axe Pro", 2, None, 99, 10)
    updated = inventory.get_item(item_id)
    assert (updated["name"], updated["category"], updated["stock"], updated["image_url"]) == ("Ice Axe Pro", "Apparel", 10, None)
    assert inventory.delete_item(item_id) == (True, "Deleted Ice Axe Pro.")
    assert inventory.get_item(item_id) is None


def test_update_and_delete_of_missing_items_report_failure(catalog):
    assert inventory.update_item(99999, "x", 1, None, 1, 1) is False
    assert inventory.delete_item(99999) == (False, "Item not found.")


def test_item_with_purchase_history_cannot_be_deleted(catalog):
    inventory.purchase(catalog["bottle"], 1, user_id=make_user())
    ok, message = inventory.delete_item(catalog["bottle"])
    assert not ok and "purchase history" in message
    assert inventory.get_item(catalog["bottle"]) is not None


def test_categories_are_listed_a_to_z(catalog):
    assert [c["name"] for c in inventory.list_categories()] == ["Apparel", "Outdoors"]


# ---- Database rules (last line of defense) ----

def test_database_refuses_negative_stock(catalog):
    with pytest.raises(errors.CheckViolation):
        with get_conn() as conn:
            conn.cursor().execute("UPDATE items SET stock_quantity = -1 WHERE item_id = %s", (catalog["bottle"],))


def test_database_refuses_negative_price_and_bad_references(catalog):
    with pytest.raises(errors.CheckViolation):
        make_item("Bad", 1, price=-1)
    with pytest.raises(errors.ForeignKeyViolation):
        make_item("Orphan", category_id=999)


def test_database_refuses_a_duplicate_asin(catalog):
    make_item("One", 1, asin="B000000001")
    with pytest.raises(errors.UniqueViolation):
        make_item("Two", 1, asin="B000000001")
