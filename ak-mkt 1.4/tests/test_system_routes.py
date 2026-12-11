"""System tests: whole pages and routes through Flask's test client."""

import logging

import pytest

import app as app_module
import inventory
from conftest import db_one, login, make_category, make_item, make_user

pytestmark = pytest.mark.system


# ---- Basic pages and error handling ----

@pytest.mark.parametrize("path", ["/", "/items", "/login", "/register", "/health"])
def test_public_pages_load(client, catalog, path):
    assert client.get(path).status_code == 200


def test_item_page_shows_name_price_stock_and_category(client, catalog):
    html = client.get(f"/item/{catalog['bottle']}").get_data(as_text=True)
    assert "Insulated Water Bottle" in html and "$24.99" in html and "Outdoors" in html
    assert 'id="stock-count">12<' in html


def test_unknown_pages_show_a_friendly_404(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404 and "Page not found" in response.get_data(as_text=True)
    assert client.get("/item/99999").status_code == 404


def test_server_errors_show_a_friendly_500_page_and_are_logged(client, monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure")
    monkeypatch.setattr(app_module.inventory, "suggest_items", boom)
    app_module.app.config["PROPAGATE_EXCEPTIONS"] = False
    with caplog.at_level(logging.ERROR):
        response = client.get("/")
    assert response.status_code == 500 and "Something went wrong" in response.get_data(as_text=True)
    assert "status=500" in caplog.text


def test_health_check_reports_ok_and_item_count(client, catalog):
    body = client.get("/health").get_json()
    assert body == {"status": "ok", "database": "ok", "items": 5}


def test_health_check_returns_503_when_the_database_is_down(client, monkeypatch):
    def down():
        raise RuntimeError("database down")
    monkeypatch.setattr(app_module, "get_conn", down)
    response = client.get("/health")
    assert response.status_code == 503 and response.get_json()["status"] == "error"


def test_home_page_suggests_six_items_with_pictures(client):
    make_category(1, "Test")
    for n in range(8):
        make_item(f"Thing {n}", 1, stock=5, image=f"https://example.com/{n}.jpg")
    html = client.get("/").get_data(as_text=True)
    assert html.count('class="card"') == 6 and "https://example.com/" in html


# ---- Catalog and search pages ----

def test_catalog_pages_and_links(client):
    make_category(1, "Bulk")
    for n in range(30):
        make_item(f"Thing {n:02d}", 1)
    page1 = client.get("/items").get_data(as_text=True)
    assert page1.count('class="card"') == 24 and "Page 1 of 2" in page1 and "page=2" in page1
    assert client.get("/items?page=2").get_data(as_text=True).count('class="card"') == 6
    assert client.get("/items?page=abc").status_code == 200
    assert "Page 2 of 2" in client.get("/items?page=999").get_data(as_text=True)


def test_catalog_shows_item_pictures_with_a_letter_fallback(client):
    make_category(1, "Test")
    make_item("Lantern", 1, image="https://example.com/lantern.jpg")
    html = client.get("/items").get_data(as_text=True)
    assert 'src="https://example.com/lantern.jpg"' in html and 'referrerpolicy="no-referrer"' in html
    assert "onerror" in html      # a broken picture is removed, leaving the letter placeholder


def test_catalog_category_filter_dropdown_and_paging_keep_the_category(client):
    make_category(1, "Bulk")
    make_category(2, "Other")
    for n in range(30):
        make_item(f"Thing {n:02d}", 1)
    make_item("Lonely", 2)
    html = client.get("/items").get_data(as_text=True)
    assert '<option value="1"' in html and '<option value="2"' in html and "31 items" in html
    only_bulk = client.get("/items?category=1").get_data(as_text=True)
    assert "30 items" in only_bulk and "Lonely" not in only_bulk and "Page 1 of 2" in only_bulk
    assert "category=1" in only_bulk and "page=2" in only_bulk          # Next keeps the filter
    assert '<option value="1" selected' in only_bulk
    assert "1 item" in client.get("/items?category=2").get_data(as_text=True)
    assert client.get("/items?category=abc").status_code == 200           # bad value is ignored
    assert "No items found" in client.get("/items?category=999").get_data(as_text=True)


def test_search_page_lists_matches_and_the_empty_message(client, catalog):
    assert "Wool Beanie" in client.get("/items?q=beanie").get_data(as_text=True)
    assert "No items found" in client.get("/items?q=zzzz").get_data(as_text=True)


def test_item_names_are_escaped_so_html_cannot_be_injected(client):
    make_category(1, "Test")
    make_item("<script>alert(1)</script>", 1)
    html = client.get("/items").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html


# ---- Accounts and sessions ----

def test_registering_logs_the_user_in_and_logout_ends_the_session(client):
    response = client.post("/register", data={"name": "Ann", "email": "ann@example.com", "password": "password123"})
    assert response.status_code == 302
    assert "Hi, Ann" in client.get("/").get_data(as_text=True)
    client.post("/logout")
    assert "Hi, Ann" not in client.get("/").get_data(as_text=True)
    assert client.get("/history").status_code == 302


def test_registration_errors_keep_the_form_filled_in(client):
    response = client.post("/register", data={"name": "Ann", "email": "bad", "password": "password123"})
    html = response.get_data(as_text=True)
    assert response.status_code == 400 and "valid email" in html and 'value="Ann"' in html


def test_wrong_password_and_unknown_email_give_the_same_message(client):
    make_user("ann@example.com")
    one = client.post("/login", data={"email": "ann@example.com", "password": "nope nope"})
    two = client.post("/login", data={"email": "ghost@example.com", "password": "nope nope"})
    assert one.status_code == two.status_code == 401
    assert "Invalid email or password." in one.get_data(as_text=True)
    assert "Invalid email or password." in two.get_data(as_text=True)


def test_login_only_redirects_to_pages_on_this_site(client):
    make_user("ann@example.com")
    for target, expected in [("/history", "/history"), ("https://evil.com", "/"), ("//evil.com", "/")]:
        response = client.post("/login", data={"email": "ann@example.com", "password": "password123", "next": target})
        assert response.headers["Location"].endswith(expected) and "evil" not in response.headers["Location"]
        client.post("/logout")


def test_login_cookie_is_httponly_and_samesite(client):
    make_user("ann@example.com")
    cookie = client.post("/login", data={"email": "ann@example.com", "password": "password123"}).headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


def test_pages_that_need_a_login_send_visitors_to_the_login_page(client, catalog):
    for path in ["/history", f"/confirm/{catalog['bottle']}", "/receipt/1", "/admin/items"]:
        response = client.get(path)
        assert response.status_code == 302 and "/login?next=" in response.headers["Location"], path


def test_login_page_returns_you_to_the_confirmation_page_with_your_quantity(client, catalog):
    make_user("ann@example.com")
    location = client.get(f"/confirm/{catalog['bottle']}?quantity=3").headers["Location"]
    response = client.post(location, data={"email": "ann@example.com", "password": "password123"})
    assert response.headers["Location"].endswith(f"/confirm/{catalog['bottle']}?quantity=3")


# ---- Buying: confirm, receipt, history ----

def test_confirmation_page_shows_the_total_and_buys_nothing_yet(client, catalog):
    make_user("ann@example.com"); login(client, "ann@example.com")
    html = client.get(f"/confirm/{catalog['bottle']}?quantity=2").get_data(as_text=True)
    assert "Confirm purchase" in html and "$49.98" in html and "No real payment" in html
    assert inventory.get_item(catalog["bottle"])["stock"] == 12


def test_confirming_buys_redirects_to_a_receipt_and_refreshing_does_not_rebuy(client, catalog):
    make_user("ann@example.com"); login(client, "ann@example.com")
    response = client.post(f"/confirm/{catalog['bottle']}", data={"quantity": 2})
    assert response.status_code == 302 and "/receipt/" in response.headers["Location"]
    for _ in range(3):
        receipt = client.get(response.headers["Location"])
        assert receipt.status_code == 200 and "Purchase complete" in receipt.get_data(as_text=True)
    assert inventory.get_item(catalog["bottle"])["stock"] == 10
    assert "Insulated Water Bottle" in client.get("/history").get_data(as_text=True)


@pytest.mark.parametrize("quantity", ["0", "-2", "abc", "", "99999"])
def test_confirm_rejects_bad_quantities(client, catalog, quantity):
    make_user("ann@example.com"); login(client, "ann@example.com")
    assert client.get(f"/confirm/{catalog['bottle']}?quantity={quantity}").status_code == 400
    assert client.post(f"/confirm/{catalog['bottle']}", data={"quantity": quantity}).status_code == 400
    assert inventory.get_item(catalog["bottle"])["stock"] == 12


def test_confirm_refuses_more_than_stock_and_sold_out_items(client, catalog):
    make_user("ann@example.com"); login(client, "ann@example.com")
    over = client.get(f"/confirm/{catalog['lamp']}?quantity=5")
    assert over.status_code == 409 and "Only 3 in stock" in over.get_data(as_text=True)
    assert "Confirm purchase" not in over.get_data(as_text=True)
    assert client.post(f"/confirm/{catalog['mug']}", data={"quantity": 1}).status_code == 409
    assert client.get("/confirm/99999").status_code == 404


def test_receipts_and_history_are_private(app, catalog):
    make_user("a@example.com"); make_user("b@example.com")
    a, b = app.test_client(), app.test_client()
    login(a, "a@example.com"); login(b, "b@example.com")
    receipt = a.post(f"/confirm/{catalog['bottle']}", data={"quantity": 1}).headers["Location"]
    assert a.get(receipt).status_code == 200
    assert b.get(receipt).status_code == 404
    assert "Insulated Water Bottle" not in b.get("/history").get_data(as_text=True)


def test_json_buy_endpoint(client, catalog):
    assert client.post(f"/api/buy/{catalog['bottle']}", json={"quantity": 1}).status_code == 401
    make_user("ann@example.com"); login(client, "ann@example.com")
    ok = client.post(f"/api/buy/{catalog['bottle']}", json={"quantity": 2})
    assert ok.status_code == 200 and ok.get_json()["stock"] == 10
    assert client.post(f"/api/buy/{catalog['lamp']}", json={"quantity": 9}).status_code == 409
    assert client.post(f"/api/buy/{catalog['bottle']}", json={"quantity": "x"}).status_code == 400
    assert client.post("/api/buy/99999", json={"quantity": 1}).status_code == 404


def test_stock_endpoint(client, catalog):
    assert client.get(f"/api/stock/{catalog['lamp']}").get_json() == {"ok": True, "stock": 3}
    assert client.get("/api/stock/99999").status_code == 404


# ---- Admin pages ----

def test_non_admins_are_blocked_from_every_admin_action(client, catalog):
    make_user("cust@example.com"); login(client, "cust@example.com")
    assert client.get("/admin/items").status_code == 403
    assert client.get("/admin/items/new").status_code == 403
    assert client.get(f"/admin/items/{catalog['bottle']}/edit").status_code == 403
    assert client.post("/admin/items/new", data={"name": "Hack", "category_id": "1", "price": "1", "stock": "1"}).status_code == 403
    assert client.post(f"/admin/items/{catalog['bottle']}/delete").status_code == 403
    assert inventory.get_item(catalog["bottle"]) is not None
    assert "Manage Inventory" not in client.get("/").get_data(as_text=True)


def test_admin_can_add_edit_and_delete_items(client, catalog):
    make_user("boss@example.com", admin=True); login(client, "boss@example.com")
    assert "Manage Inventory" in client.get("/").get_data(as_text=True)
    added = client.post("/admin/items/new", data={"name": "Ice Axe", "category_id": "1",
                                                   "image_url": "https://example.com/a.png", "price": "89.50", "stock": "4"},
                        follow_redirects=True)
    assert "Added Ice Axe" in added.get_data(as_text=True)
    item = inventory.search_items("Ice Axe")["items"][0]
    edited = client.post(f"/admin/items/{item['id']}/edit", data={"name": "Ice Axe", "category_id": "1", "price": "79.00", "stock": "9"},
                         follow_redirects=True)
    assert "Saved changes" in edited.get_data(as_text=True)
    assert inventory.get_item(item["id"])["stock"] == 9
    deleted = client.post(f"/admin/items/{item['id']}/delete", follow_redirects=True)
    assert "Deleted Ice Axe" in deleted.get_data(as_text=True)


def test_admin_form_errors_are_shown_and_nothing_is_saved(client, catalog):
    make_user("boss@example.com", admin=True); login(client, "boss@example.com")
    response = client.post("/admin/items/new", data={"name": "", "category_id": "1", "price": "-1", "stock": "x"})
    html = response.get_data(as_text=True)
    assert response.status_code == 400 and "Name is required" in html and "Price must be" in html
    assert inventory.search_items()["total"] == 5


def test_admin_cannot_delete_an_item_that_was_bought_and_delete_needs_post(client, catalog):
    make_user("boss@example.com", admin=True); login(client, "boss@example.com")
    inventory.purchase(catalog["bottle"], 1, user_id=db_one("SELECT user_id FROM users")["user_id"])
    html = client.post(f"/admin/items/{catalog['bottle']}/delete", follow_redirects=True).get_data(as_text=True)
    assert "purchase history" in html and inventory.get_item(catalog["bottle"]) is not None
    assert client.get(f"/admin/items/{catalog['bottle']}/delete").status_code == 405


def test_admin_list_is_paged_and_searchable(client):
    make_category(1, "Bulk")
    for n in range(60):
        make_item(f"Widget {n:02d}", 1)
    make_user("boss@example.com", admin=True); login(client, "boss@example.com")
    assert "Page 1 of 2" in client.get("/admin/items").get_data(as_text=True)
    assert "Widget 07" in client.get("/admin/items?q=Widget+07").get_data(as_text=True)


def test_removing_admin_access_takes_effect_immediately(client, catalog):
    make_user("boss@example.com", admin=True); login(client, "boss@example.com")
    assert client.get("/admin/items").status_code == 200
    from db import get_conn
    with get_conn() as conn:
        conn.cursor().execute("UPDATE users SET is_admin = FALSE")
    assert client.get("/admin/items").status_code == 403


# ---- Logging (monitoring) ----

def test_requests_logins_and_purchases_are_logged_without_secrets(client, catalog, caplog):
    make_user("ann@example.com", password="s3cret-pass-xyz")
    with caplog.at_level(logging.INFO, logger="akmkt"):
        client.post("/login", data={"email": "ann@example.com", "password": "wrong-pass-abc"})
        client.post("/login", data={"email": "ann@example.com", "password": "s3cret-pass-xyz"})
        client.post(f"/confirm/{catalog['bottle']}", data={"quantity": 1})
        client.get("/items?q=private-search")
    text = caplog.text
    assert "login failed" in text and "login ok" in text and "purchase ok" in text
    assert "request method=GET path=/items status=200" in text
    assert "wrong-pass-abc" not in text and "s3cret-pass-xyz" not in text and "ann@example.com" not in text
    assert "private-search" not in text        # only the path is logged, not the query string
