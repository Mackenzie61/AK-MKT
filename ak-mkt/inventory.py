"""Inventory and purchase logic for AK MKT, backed by PostgreSQL.

app.py calls these functions and never writes SQL itself. All SQL uses
parameter placeholders (%s), never string building, to prevent SQL injection.

Results use the keys `id` and `stock` (not the column names item_id and
stock_quantity) so the HTML templates and JavaScript did not have to change.
"""

from db import get_conn

# Column list shared by the queries below. The aliases give each item dict the
# keys id, name, description, category, price and stock.
_ITEM_COLUMNS = """
    item_id AS id, name, description, category,
    price::float AS price, stock_quantity AS stock
"""

MAX_QUANTITY = 1000


def _escape_like(text):
    """Make %, _ and \\ in user input match literally inside an ILIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_items(query=None):
    """Return all items, optionally filtered by name, category or keywords."""
    with get_conn() as conn:
        cur = conn.cursor()
        if query and query.strip():
            pattern = f"%{_escape_like(query.strip())}%"
            cur.execute(
                f"""SELECT {_ITEM_COLUMNS} FROM items
                    WHERE name ILIKE %(p)s OR category ILIKE %(p)s OR keywords ILIKE %(p)s
                    ORDER BY name""",
                {"p": pattern},
            )
        else:
            cur.execute(f"SELECT {_ITEM_COLUMNS} FROM items ORDER BY name")
        return [dict(row) for row in cur.fetchall()]


def get_item(item_id):
    """Return one item by id, or None if it does not exist."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(f"SELECT {_ITEM_COLUMNS} FROM items WHERE item_id = %s", (item_id,))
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
            f"""SELECT {_ITEM_COLUMNS} FROM items
                WHERE stock_quantity > 0
                  AND (%(like)s::int IS NULL OR item_id <> %(like)s::int)
                ORDER BY (category = (SELECT category FROM items WHERE item_id = %(like)s::int)) DESC NULLS LAST,
                         random()
                LIMIT %(limit)s""",
            {"like": like_id, "limit": limit},
        )
        return [dict(row) for row in cur.fetchall()]


def purchase(item_id, quantity=1, user_id=None):
    """Try to buy `quantity` units of an item.

    Returns (ok, message, new_stock). Stock never goes below zero.

    The check and the subtraction happen in ONE UPDATE statement. If two buyers
    race for the last unit, PostgreSQL locks the row for the first one and makes
    the second one re-check the new stock value, so only one UPDATE matches.

    A row is added to `purchases` when `user_id` is given. Accounts are not
    built yet, so the website passes no user_id for now and no history is saved.
    """
    if quantity < 1:
        return False, "Quantity must be at least 1.", None
    if quantity > MAX_QUANTITY:
        return False, f"You can buy at most {MAX_QUANTITY} at a time.", None

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """UPDATE items
               SET stock_quantity = stock_quantity - %s
               WHERE item_id = %s AND stock_quantity >= %s
               RETURNING name, price, stock_quantity""",
            (quantity, item_id, quantity),
        )
        row = cur.fetchone()

        if row:
            if user_id is not None:
                cur.execute(
                    """INSERT INTO purchases (user_id, item_id, quantity, unit_price)
                       VALUES (%s, %s, %s, %s)""",
                    (user_id, item_id, quantity, row["price"]),
                )
            return True, f"Purchase confirmed: {quantity} x {row['name']}.", row["stock_quantity"]

        # No row changed: either the item does not exist or there was not enough stock.
        cur.execute("SELECT stock_quantity FROM items WHERE item_id = %s", (item_id,))
        existing = cur.fetchone()
        if existing is None:
            return False, "Item not found.", None
        return False, "Sorry, that item is out of stock.", existing["stock_quantity"]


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
