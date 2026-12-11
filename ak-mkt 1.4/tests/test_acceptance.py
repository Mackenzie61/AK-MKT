"""Acceptance tests: one per user story or requirement in the System Requirements document.

Each test name starts with the story or requirement it checks (US1 to US6, FR1 to FR9, NFRs).
US6 and FR9 (the ngrok tunnel) cannot be run automatically, so they are listed as skipped.
"""

import pytest

import inventory
from conftest import db_one, login, make_category, make_item, make_user
from db import get_conn

pytestmark = pytest.mark.acceptance


def test_US1_FR1_user_can_create_an_account_and_the_password_is_stored_hashed(client):
    client.post("/register", data={"name": "Ann", "email": "ann@example.com", "password": "my password 1"})
    row = db_one("SELECT email, password_hash FROM users")
    assert row["email"] == "ann@example.com"
    assert row["password_hash"].startswith("$argon2id$") and "my password 1" not in row["password_hash"]


def test_US2_FR5_item_page_shows_stock_and_it_updates_after_a_purchase(client, catalog):
    make_user("ann@example.com"); login(client, "ann@example.com")
    assert "Number In Stock: <strong id=\"stock-count\">12" in client.get(f"/item/{catalog['bottle']}").get_data(as_text=True)
    client.post(f"/confirm/{catalog['bottle']}", data={"quantity": 2})
    assert "Number In Stock: <strong id=\"stock-count\">10" in client.get(f"/item/{catalog['bottle']}").get_data(as_text=True)


def test_US3_cannot_buy_an_item_that_is_out_of_stock(client, catalog):
    make_user("ann@example.com"); login(client, "ann@example.com")
    assert client.post(f"/confirm/{catalog['mug']}", data={"quantity": 1}).status_code == 409
    assert db_one("SELECT count(*) AS n FROM purchases")["n"] == 0


def test_US3_two_customers_for_the_last_item_only_one_gets_it(app, catalog):
    make_user("a@example.com"); make_user("b@example.com")
    a, b = app.test_client(), app.test_client()
    login(a, "a@example.com"); login(b, "b@example.com")
    first = a.post(f"/confirm/{catalog['last']}", data={"quantity": 1})
    second = b.post(f"/confirm/{catalog['last']}", data={"quantity": 1})
    assert (first.status_code, second.status_code) == (302, 409)
    assert inventory.get_item(catalog["last"])["stock"] == 0


def test_US4_FR3_search_by_keyword_shows_matching_items_on_a_new_page(client, catalog):
    html = client.get("/items?q=bottle").get_data(as_text=True)
    assert "Insulated Water Bottle" in html and "Wool Beanie" not in html


def test_US5_FR7_admin_can_add_an_item_and_change_stock_and_the_catalog_updates_immediately(client, catalog):
    make_user("boss@example.com", admin=True); login(client, "boss@example.com")
    client.post("/admin/items/new", data={"name": "Rope", "category_id": "1", "price": "30", "stock": "2"})
    assert "Rope" in client.get("/items").get_data(as_text=True)
    rope = inventory.search_items("Rope")["items"][0]
    client.post(f"/admin/items/{rope['id']}/edit", data={"name": "Rope", "category_id": "1", "price": "30", "stock": "8"})
    assert "Number In Stock: <strong id=\"stock-count\">8" in client.get(f"/item/{rope['id']}").get_data(as_text=True)


@pytest.mark.skip(reason="Manual test: needs a running ngrok tunnel. See 'Deployment' in the README for the checks.")
def test_US6_FR9_site_is_reachable_through_the_ngrok_https_link():
    pass


def test_FR2_item_page_shows_name_picture_price_and_category(client):
    make_category(1, "Test")
    item = make_item("Lantern", 1, price=12.50, image="https://example.com/lantern.jpg")
    html = client.get(f"/item/{item}").get_data(as_text=True)
    assert "Lantern" in html and "$12.50" in html and "Test" in html
    assert 'src="https://example.com/lantern.jpg"' in html


def test_FR6_buying_needs_a_confirmation_step_and_informs_the_user(client, catalog):
    make_user("ann@example.com"); login(client, "ann@example.com")
    assert inventory.get_item(catalog["beanie"])["stock"] == 7
    review = client.get(f"/confirm/{catalog['beanie']}?quantity=1")
    assert "Confirm purchase" in review.get_data(as_text=True) and inventory.get_item(catalog["beanie"])["stock"] == 7
    receipt = client.post(f"/confirm/{catalog['beanie']}", data={"quantity": 1}, follow_redirects=True)
    assert "Purchase complete" in receipt.get_data(as_text=True) and inventory.get_item(catalog["beanie"])["stock"] == 6


def test_FR7_inventory_and_users_are_separate_tables():
    tables = {r["table_name"] for r in _all("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")}
    assert {"items", "users", "purchases", "categories"} <= tables


def test_FR8_users_see_their_own_purchase_history_on_a_separate_page(client, catalog):
    make_user("ann@example.com"); login(client, "ann@example.com")
    client.post(f"/confirm/{catalog['bottle']}", data={"quantity": 3})
    html = client.get("/history").get_data(as_text=True)
    assert "Insulated Water Bottle" in html and "$74.97" in html


def test_NFR_security_users_only_see_their_own_purchase_history(app, catalog):
    make_user("a@example.com"); make_user("b@example.com")
    a, b = app.test_client(), app.test_client()
    login(a, "a@example.com"); login(b, "b@example.com")
    a.post(f"/confirm/{catalog['bottle']}", data={"quantity": 1})
    assert "Insulated Water Bottle" not in b.get("/history").get_data(as_text=True)


def test_NFR_maintainability_backend_is_split_into_separate_modules():
    import importlib
    for name in ["app", "auth", "accounts", "admin", "inventory", "db"]:
        assert importlib.import_module(name) is not None


def _all(sql):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(sql)
        return cur.fetchall()
