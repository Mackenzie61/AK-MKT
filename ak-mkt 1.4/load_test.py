"""Simulate several visitors using AK MKT at the same time and report response times.

Start the website first (python serve.py), then in a second terminal:

    python load_test.py                         10 visitors browsing, 5 rounds each
    python load_test.py --users 20 --rounds 10  more visitors, longer
    python load_test.py --with-purchases        also has each visitor log in and buy from a shared item

Browsing mode only reads pages and changes nothing. --with-purchases creates temporary test accounts and a
temporary item with limited stock, checks that stock afterwards matches the successful purchases exactly,
then deletes everything it created. Run it on the same computer as the website and its .env file.
Requirement checked: pages respond within 2 seconds for at least 10 concurrent users.
"""

import argparse
import http.cookiejar
import random
import re
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

LIMIT_MS = 2000
results, lock = [], threading.Lock()


def record(label, ms, ok):
    with lock:
        results.append((label, ms, ok))


def make_opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def fetch(opener, label, url, data=None, ok_statuses=(200,)):
    """Make one request, time it, and record whether the status was one we expected. Returns (status, body, final_url)."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    start = time.perf_counter()
    try:
        with opener.open(url, body, timeout=30) as response:
            text = response.read().decode("utf-8", "replace")
            status, final = response.status, response.geturl()
    except urllib.error.HTTPError as error:
        text, status, final = error.read().decode("utf-8", "replace"), error.code, url
    except Exception as error:  # connection refused, timeout, ...
        record(label, (time.perf_counter() - start) * 1000, False)
        return None, str(error), url
    record(label, (time.perf_counter() - start) * 1000, status in ok_statuses)
    return status, text, final


def browse(base, rounds):
    opener = make_opener()
    for _ in range(rounds):
        fetch(opener, "home page", f"{base}/")
        status, text, _ = fetch(opener, "catalog page", f"{base}/items")
        fetch(opener, "search", f"{base}/items?q=" + random.choice(["a", "e", "set", "pack", "the"]))
        fetch(opener, "catalog page 2", f"{base}/items?page=2")
        ids = re.findall(r"/item/(\d+)", text or "")
        if ids:
            fetch(opener, "item page", f"{base}/item/{random.choice(ids)}")
        fetch(opener, "health check", f"{base}/health")


def buyer(base, email, password, item_id, quantity, outcomes):
    opener = make_opener()
    fetch(opener, "login", f"{base}/login", {"email": email, "password": password})
    fetch(opener, "confirm page", f"{base}/confirm/{item_id}?quantity={quantity}", ok_statuses=(200, 409))
    status, _, final = fetch(opener, "buy (confirm)", f"{base}/confirm/{item_id}", {"quantity": quantity},
                             ok_statuses=(200, 409))
    outcomes.append((quantity, "/receipt/" in final))


def percentile(values, pct):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * pct / 100))]


def report(duration):
    print(f"\n{'request':<16}{'count':>7}{'mean ms':>10}{'p50':>8}{'p95':>8}{'max':>8}{'errors':>8}")
    labels = sorted({r[0] for r in results})
    for label in labels + ["ALL"]:
        rows = [r for r in results if label == "ALL" or r[0] == label]
        times = [r[1] for r in rows]
        errors = sum(1 for r in rows if not r[2])
        print(f"{label:<16}{len(rows):>7}{statistics.mean(times):>10.0f}{percentile(times, 50):>8.0f}"
              f"{percentile(times, 95):>8.0f}{max(times):>8.0f}{errors:>8}")
    times = [r[1] for r in results]
    errors = sum(1 for r in results if not r[2])
    p95 = percentile(times, 95)
    print(f"\n{len(results)} requests in {duration:.1f} s ({len(results) / duration:.1f} requests per second)")
    good = errors == 0 and p95 <= LIMIT_MS
    print(f"p95 response {p95:.0f} ms (limit {LIMIT_MS} ms), {errors} errors -> {'PASS' if good else 'FAIL'}")
    return good


def run_purchases(base, users):
    """Have `users` logged-in visitors compete for a small stock of one temporary item."""
    import accounts
    from db import get_conn

    run_id = int(time.time())
    stock = users  # each buyer wants 1 or 2, so about half again more is wanted than exists
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO categories (category_id, category_name) VALUES (-2, 'Load Test') ON CONFLICT DO NOTHING")
        cur.execute("INSERT INTO items (asin, name, category_id, price, stock_quantity) "
                    "VALUES (%s, 'Load Test Item', -2, 1.00, %s) RETURNING item_id", (f"LOADTEST{run_id}", stock))
        item_id = cur.fetchone()["item_id"]

    accounts_made, outcomes, threads = [], [], []
    try:
        for n in range(users):
            email, password = f"loadtest_{run_id}_{n}@example.com", f"pw-{random.random()}-{n}"
            user, error = accounts.create_user(f"Load Test {n}", email, password)
            if error:
                raise SystemExit(f"Could not create a test account: {error}")
            accounts_made.append(user["user_id"])
            quantity = random.choice([1, 2])
            threads.append(threading.Thread(target=buyer, args=(base, email, password, item_id, quantity, outcomes)))

        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        duration = time.perf_counter() - start

        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT stock_quantity FROM items WHERE item_id = %s", (item_id,))
            left = cur.fetchone()["stock_quantity"]
            cur.execute("SELECT coalesce(sum(quantity), 0) AS n, count(*) AS c FROM purchases WHERE item_id = %s", (item_id,))
            row = cur.fetchone()
        sold_by_visitors = sum(q for q, won in outcomes if won)
        print(f"\nStarted with {stock} in stock. {sum(1 for _, won in outcomes if won)} of {users} buyers succeeded "
              f"({sold_by_visitors} units), {sum(1 for _, won in outcomes if not won)} were turned away.")
        print(f"Stock left: {left}. Units recorded in purchase history: {row['n']}.")
        consistent = left >= 0 and stock - left == sold_by_visitors == row["n"]
        print(f"Stock matches purchases exactly and never went negative -> {'PASS' if consistent else 'FAIL'}")
        return report(duration) and consistent
    finally:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM purchases WHERE item_id = %s", (item_id,))
            cur.execute("DELETE FROM items WHERE item_id = %s", (item_id,))
            cur.execute("DELETE FROM categories WHERE category_id = -2")
            if accounts_made:
                cur.execute("DELETE FROM users WHERE user_id = ANY(%s)", (accounts_made,))
        print("Temporary test data removed.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://127.0.0.1:5000", help="address of the running website")
    p.add_argument("--users", type=int, default=10, help="visitors at the same time (default 10)")
    p.add_argument("--rounds", type=int, default=5, help="page visits per visitor in browsing mode (default 5)")
    p.add_argument("--with-purchases", action="store_true", help="also run the competing-buyers test")
    args = p.parse_args()
    base = args.url.rstrip("/")

    status, text, _ = fetch(make_opener(), "startup check", f"{base}/health")
    if status != 200:
        raise SystemExit(f"The website is not answering at {base} ({status or text}). Start it with: python serve.py")
    results.clear()

    if args.with_purchases:
        print(f"{args.users} visitors logging in and buying at the same time, against {base}")
    else:
        print(f"{args.users} visitors, {args.rounds} rounds each, against {base}")
    if args.with_purchases:
        ok = run_purchases(base, args.users)
    else:
        threads = [threading.Thread(target=browse, args=(base, args.rounds)) for _ in range(args.users)]
        start = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        ok = report(time.perf_counter() - start)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
