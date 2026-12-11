"""Inventory and purchase logic for AK MKT, backed by PostgreSQL.

app.py and admin.py call these functions and never write SQL themselves. All SQL
uses parameter placeholders, never string building with user input, to prevent
SQL injection.

Item dicts use the keys id, asin, name, category (the category's name),
category_id, image_url, price and stock, so the HTML templates do not depend
on the real column names (item_id, category_name, img_url, stock_quantity).
"""

import math
import secrets

from psycopg2 import errors

from db import get_conn

_ITEM_FROM = "FROM items i JOIN categories c ON c.category_id = i.category_id"

_ITEM_COLUMNS = """
    i.item_id AS id, i.asin, i.name, c.category_name AS category, i.category_id,
    i.img_url AS image_url, i.price::float AS price, i.stock_quantity AS stock
"""

PAGE_SIZE = 24
MAX_QUANTITY = 1000
MAX_SEARCH_WORDS = 8


def _escape_like(text):
    """Make %, _ and \\ in user input match literally inside an ILIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_clause(query):
    """SQL and parameters for a search. Every word must match the item name or its category name."""
    clauses, params = [], {}
    for n, word in enumerate((query or "").split()[:MAX_SEARCH_WORDS]):
        key = f"w{n}"
        params[key] = f"%{_escape_like(word)}%"
        clauses.append(f"(i.name ILIKE %({key})s OR c.category_name ILIKE %({key})s)")
    return " AND ".join(clauses), params


def search_items(query=None, page=1, per_page=PAGE_SIZE, category_id=None):
    """One page of items, optionally filtered by a search and/or a category id.

    Returns a dict: items, total (all matches), page (after clamping to a valid
    page number) and pages (how many pages there are).
    """
    where, params = _search_clause(query)
    clauses = [where] if where else []
    if category_id is not None:
        params["cat"] = category_id
        clauses.append("i.category_id = %(cat)s")
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT count(*) AS n {_ITEM_FROM} {where_sql}", params)
        total = cur.fetchone()["n"]
        pages = max(1, math.ceil(total / per_page))
        page = min(max(1, page), pages)
        cur.execute(
            f"""SELECT {_ITEM_COLUMNS} {_ITEM_FROM} {where_sql}
                ORDER BY i.name, i.item_id LIMIT %(limit)s OFFSET %(offset)s""",
            {**params, "limit": per_page, "offset": (page - 1) * per_page},
        )
        return {"items": [dict(r) for r in cur.fetchall()], "total": total, "page": page, "pages": pages}


def get_item(item_id):
    """Return one item by id, or None if it does not exist."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT {_ITEM_COLUMNS} {_ITEM_FROM} WHERE i.item_id = %s", (item_id,))
        row = cur.fetchone()
        return dict(row) if row else None


def suggest_items(limit=4, like_id=None):
    """Return up to `limit` in-stock items to suggest to the user.

    With no `like_id` the picks are random. With `like_id`, items in the same
    category as that item come first (it is never suggested itself), then other
    items fill any remaining spots. Sold-out items are never suggested.
    """
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            f"""SELECT {_ITEM_COLUMNS} {_ITEM_FROM}
                WHERE i.stock_quantity > 0
                  AND (%(like)s::int IS NULL OR i.item_id <> %(like)s::int)
                ORDER BY (i.category_id = (SELECT category_id FROM items WHERE item_id = %(like)s::int)) DESC NULLS LAST,
                         random()
                LIMIT %(limit)s""",
            {"like": like_id, "limit": limit},
        )
        return [dict(row) for row in cur.fetchall()]


def purchase(item_id, quantity=1, user_id=None):
    """Try to buy `quantity` units of an item.

    Returns a dict: ok, message, stock (the stock after the attempt, or None),
    and on success purchase_id (None if no user_id was given) and unit_price.
    Stock never goes below zero.

    The check and the subtraction happen in ONE UPDATE statement. If two buyers
    race for the last unit, PostgreSQL locks the row for the first one and makes
    the second one re-check the new stock value, so only one UPDATE matches.

    A row is added to `purchases` when `user_id` is given, using the price at
    the moment of purchase.
    """
    def fail(message, stock=None):
        return {"ok": False, "message": message, "stock": stock,
                "purchase_id": None, "unit_price": None}

    if quantity < 1:
        return fail("Quantity must be at least 1.")
    if quantity > MAX_QUANTITY:
        return fail(f"You can buy at most {MAX_QUANTITY} at a time.")

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """UPDATE items
               SET stock_quantity = stock_quantity - %s
               WHERE item_id = %s AND stock_quantity >= %s
               RETURNING name, price::float AS price, stock_quantity""",
            (quantity, item_id, quantity),
        )
        row = cur.fetchone()

        if row:
            purchase_id = None
            if user_id is not None:
                cur.execute(
                    """INSERT INTO purchases (user_id, item_id, quantity, unit_price)
                       VALUES (%s, %s, %s, %s) RETURNING purchase_id""",
                    (user_id, item_id, quantity, row["price"]),
                )
                purchase_id = cur.fetchone()["purchase_id"]
            return {"ok": True, "message": f"Purchase confirmed: {quantity} x {row['name']}.",
                    "stock": row["stock_quantity"], "purchase_id": purchase_id,
                    "unit_price": row["price"]}

        # No row changed: either the item does not exist or there was not enough stock.
        cur.execute("SELECT stock_quantity FROM items WHERE item_id = %s", (item_id,))
        existing = cur.fetchone()
        if existing is None:
            return fail("Item not found.")
        in_stock = existing["stock_quantity"]
        if in_stock == 0:
            return fail("Sorry, that item is out of stock.", in_stock)
        return fail(f"Only {in_stock} in stock. Choose a smaller quantity.", in_stock)


def get_purchase(purchase_id, user_id):
    """Return one purchase, but only if it belongs to `user_id`. Otherwise None."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT p.purchase_id, p.item_id, i.name, p.quantity,
                      p.unit_price::float AS unit_price,
                      (p.quantity * p.unit_price)::float AS total,
                      p.purchased_at
               FROM purchases p
               JOIN items i ON i.item_id = p.item_id
               WHERE p.purchase_id = %s AND p.user_id = %s""",
            (purchase_id, user_id),
        )
        row = cur.fetchone()
        return dict(row) if row else None


def purchase_history(user_id):
    """Return one user's purchases, newest first. Only that user's rows are returned."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT p.purchase_id, p.item_id, i.name, p.quantity,
                      p.unit_price::float AS unit_price,
                      (p.quantity * p.unit_price)::float AS total,
                      p.purchased_at
               FROM purchases p
               JOIN items i ON i.item_id = p.item_id
               WHERE p.user_id = %s
               ORDER BY p.purchased_at DESC, p.purchase_id DESC""",
            (user_id,),
        )
        return [dict(row) for row in cur.fetchall()]


# ---- Admin functions (used only by the admin pages) ----

def list_categories():
    """All categories as dicts with id and name, A to Z, for the catalog filter and admin dropdown."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT category_id AS id, category_name AS name FROM categories ORDER BY category_name")
        return [dict(row) for row in cur.fetchall()]


def _new_asin():
    """Items added by an admin have no Amazon id, so make a unique-looking one (AKM + 10 characters)."""
    return "AKM" + secrets.token_hex(5).upper()


def create_item(name, category_id, image_url, price, stock):
    """Add an item and return its new id."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO items (asin, name, category_id, img_url, price, stock_quantity)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING item_id""",
            (_new_asin(), name, category_id, image_url, price, stock),
        )
        return cur.fetchone()["item_id"]


def update_item(item_id, name, category_id, image_url, price, stock):
    """Change an item. Returns False if the item does not exist."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """UPDATE items
               SET name = %s, category_id = %s, img_url = %s, price = %s, stock_quantity = %s
               WHERE item_id = %s RETURNING item_id""",
            (name, category_id, image_url, price, stock, item_id),
        )
        return cur.fetchone() is not None


def delete_item(item_id):
    """Delete an item. Returns (ok, message).

    Items that were ever purchased cannot be deleted, because purchase history
    points to them. The database refuses (ON DELETE RESTRICT) and we explain why.
    """
    try:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM items WHERE item_id = %s RETURNING name", (item_id,))
            row = cur.fetchone()
    except errors.ForeignKeyViolation:
        return False, ("This item has purchase history, so it cannot be deleted. "
                       "Set its stock to 0 instead to stop it from being sold.")
    if row is None:
        return False, "Item not found."
    return True, f"Deleted {row['name']}."
