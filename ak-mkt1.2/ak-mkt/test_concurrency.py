"""Concurrency test for the purchase function (the test described in section 6.3).

Creates a temporary item with exactly 1 unit in stock, then has 10 threads try to
buy it at the same moment. Expected result: exactly 1 success, 9 failures, and a
final stock of 0. The temporary item is deleted afterwards.

    python test_concurrency.py
"""

import threading

import inventory
from db import get_conn

THREADS = 10


def main():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO categories (category_id, name) VALUES (-1, 'Concurrency Test') "
                    "ON CONFLICT DO NOTHING")
        cur.execute(
            "INSERT INTO items (name, category_id, price, stock_quantity) "
            "VALUES ('Concurrency Test Item', -1, 1.00, 1) RETURNING item_id"
        )
        item_id = cur.fetchone()["item_id"]

    results = []
    start = threading.Barrier(THREADS)  # release every thread at the same moment

    def buyer():
        start.wait()
        results.append(inventory.purchase(item_id, 1))

    threads = [threading.Thread(target=buyer) for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    final_stock = inventory.get_item(item_id)["stock"]
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM items WHERE item_id = %s", (item_id,))
        cur.execute("DELETE FROM categories WHERE category_id = -1")

    successes = sum(1 for r in results if r["ok"])
    failures = THREADS - successes
    print(f"Successes: {successes} (expected 1)")
    print(f"Failures:  {failures} (expected {THREADS - 1})")
    print(f"Final stock: {final_stock} (expected 0)")

    assert successes == 1 and failures == THREADS - 1 and final_stock == 0, "TEST FAILED"
    print("PASS")


if __name__ == "__main__":
    main()
