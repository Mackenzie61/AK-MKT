"""Concurrency tests (NFR: concurrent purchases never take the inventory below zero; US3)."""

import threading

import pytest

import inventory
from conftest import db_one, login, make_category, make_item, make_user

pytestmark = pytest.mark.integration


def run_together(count, target):
    """Start `count` threads at the same instant and wait for them all."""
    barrier = threading.Barrier(count)
    results, lock = [], threading.Lock()

    def worker(n):
        barrier.wait()
        value = target(n)
        with lock:
            results.append(value)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_ten_buyers_race_for_the_last_unit_and_exactly_one_wins():
    make_category(1, "Test")
    item = make_item(stock=1)
    results = run_together(10, lambda n: inventory.purchase(item, 1))
    assert sum(r["ok"] for r in results) == 1
    assert inventory.get_item(item)["stock"] == 0


def test_twenty_buyers_for_five_units_sell_exactly_five():
    make_category(1, "Test")
    item = make_item(stock=5)
    results = run_together(20, lambda n: inventory.purchase(item, 1))
    assert sum(r["ok"] for r in results) == 5
    assert inventory.get_item(item)["stock"] == 0


def test_mixed_quantities_never_oversell():
    make_category(1, "Test")
    item = make_item(stock=10)
    results = run_together(12, lambda n: (1 + n % 3, inventory.purchase(item, 1 + n % 3)))
    sold = sum(quantity for quantity, result in results if result["ok"])
    stock = inventory.get_item(item)["stock"]
    assert stock >= 0
    assert stock == 10 - sold          # every unit that left stock belongs to a successful purchase


def test_purchase_history_matches_stock_after_a_race():
    make_category(1, "Test")
    item = make_item(stock=4)
    users = [make_user(f"u{n}@example.com") for n in range(10)]
    results = run_together(10, lambda n: inventory.purchase(item, 1, user_id=users[n]))
    won = sum(r["ok"] for r in results)
    assert won == 4
    assert db_one("SELECT count(*) AS n FROM purchases")["n"] == won
    assert inventory.get_item(item)["stock"] == 0


def test_buyers_going_through_the_website_cannot_oversell_either(app):
    """The same race, but through the confirm page with real logins and sessions."""
    make_category(1, "Test")
    item = make_item(stock=1)
    emails = [f"web{n}@example.com" for n in range(8)]
    for email in emails:
        make_user(email)
    clients = [app.test_client() for _ in emails]
    for c, email in zip(clients, emails):
        login(c, email)

    statuses = run_together(8, lambda n: clients[n].post(f"/confirm/{item}", data={"quantity": 1}).status_code)
    assert sorted(statuses) == [302] + [409] * 7        # one redirect to a receipt, seven refusals
    assert inventory.get_item(item)["stock"] == 0
    assert db_one("SELECT count(*) AS n FROM purchases")["n"] == 1
