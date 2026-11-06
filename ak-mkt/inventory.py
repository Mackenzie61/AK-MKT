"""Inventory and purchase logic for AK MKT, backed by PostgreSQL.

app.py calls these functions and never writes SQL itself. All SQL uses
parameter placeholders (%s), never string building, to prevent SQL injection.

Results use the keys `id` and `stock` (not the column names item_id and
stock_quantity) so the HTML templates and JavaScript did not have to change.
Each item dict has: id, asin, name, description, category, category_id,
image_url, price, stock.
"""

from db import get_conn

# Column list shared by the queries below (the items table is aliased `i`,
# categories is aliased `c`). `description` is always an empty string because
# the dataset has no descriptions; it is kept so the templates keep working.
_ITEM_COLUMNS = """
    i.item_id AS id, i.asin, i.name, '' AS description,
    c.category_name AS category, i.category_id,
    i.img_url AS image_url,
    i.price::float AS price, i.stock_quantity AS stock
"""

_ITEM_FROM = """
    FROM items i
    JOIN categories c ON c.category_id = i.category_id
"""

MAX_QUANTITY = 1000


def _escape_like(text):
    """Make %, _ and \\ in user input match literally inside an ILIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_categories():
    """Return all categories as dicts with keys id and name, sorted by name."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT category_id AS id, category_name AS name FROM categories ORDER BY category_name"
        )
        return [dict(row) for row in cur.fetchall()]


def list_items(query=None, category_id=None, limit=None, offset=0):
    """Return items, optionally filtered by a search word and/or category id.

    The search matches the item name or category name. Use `limit` and `offset`
    for paging instead of loading all ~20,000 items into one page.
    """
    conditions = []
    params = {}

    if query and query.strip():
        params["p"] = f"%{_escape_like(query.strip())}%"
        conditions.append("(i.name ILIKE %(p)s OR c.category_name ILIKE %(p)s)")
    if category_id is not None:
        params["cat"] = category_id
        conditions.append("i.category_id = %(cat)s")

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    limit_sql = ""
    if limit is not None:
        params["limit"] = int(limit)
        params["offset"] = max(int(offset), 0)
        limit_sql = "LIMIT %(limit)s OFFSET %(offset)s"

    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            f"SELECT {_ITEM_COLUMNS} {_ITEM_FROM} {where} ORDER BY i.name {limit_sql}",
            params,
        )
        return [dict(row) for row in cur.fetchall()]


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
