"""Inventory and purchase logic for AK MKT.

Right now this uses an in-memory list as placeholder data so the frontend and
Flask routes can be built and tested first. When PostgreSQL is connected, only
this file should need to change: keep the same function names, replace the
bodies with SQL queries, and wrap purchase() in a database transaction.
"""

import random
import threading

# Placeholder data. Replace with the PostgreSQL `items` table later.
_ITEMS = [
    {"id": 1, "name": "Insulated Water Bottle", "category": "Outdoors", "price": 24.99,
     "stock": 12, "description": "32 oz double-wall bottle that keeps drinks cold for 24 hours."},
    {"id": 2, "name": "Wool Beanie", "category": "Apparel", "price": 18.50,
     "stock": 7, "description": "Warm merino wool beanie, one size fits most."},
    {"id": 3, "name": "Headlamp", "category": "Outdoors", "price": 29.00,
     "stock": 3, "description": "300 lumen rechargeable headlamp with red night mode."},
    {"id": 4, "name": "Notebook (3-pack)", "category": "Office", "price": 9.99,
     "stock": 25, "description": "Lined 80-page notebooks, three per pack."},
    {"id": 5, "name": "Trail Mix Bulk Bag", "category": "Food", "price": 14.25,
     "stock": 1, "description": "One pound of nut and dried fruit trail mix. Last one in stock."},
    {"id": 6, "name": "Camp Mug", "category": "Outdoors", "price": 12.00,
     "stock": 0, "description": "Enamel camp mug. Currently sold out."},
]

# Placeholder-only lock. In PostgreSQL the transaction does this job instead.
_lock = threading.Lock()


def list_items(query=None):
    """Return all items, optionally filtered by name or category."""
    items = _ITEMS
    if query:
        q = query.strip().lower()
        items = [i for i in items if q in i["name"].lower() or q in i["category"].lower()]
    return [dict(i) for i in items]


def get_item(item_id):
    """Return one item by id, or None if it does not exist."""
    for item in _ITEMS:
        if item["id"] == item_id:
            return dict(item)
    return None


def suggest_items(limit=4, like_id=None):
    """Return up to `limit` in-stock items to suggest to the user.

    With no `like_id` the picks are random. With `like_id`, items in the same
    category as that item come first (it is never suggested itself), then other
    items fill any remaining spots. Sold-out items are never suggested.
    """
    candidates = [i for i in _ITEMS if i["stock"] > 0 and i["id"] != like_id]
    random.shuffle(candidates)

    if like_id is not None:
        liked = next((i for i in _ITEMS if i["id"] == like_id), None)
        if liked:
            candidates.sort(key=lambda i: i["category"] != liked["category"])

    return [dict(i) for i in candidates[:limit]]


def purchase(item_id, quantity=1):
    """Try to buy `quantity` units of an item.

    Returns (ok, message, new_stock). Stock never goes below zero.
    """
    if quantity < 1:
        return False, "Quantity must be at least 1.", None

    with _lock:
        for item in _ITEMS:
            if item["id"] == item_id:
                if item["stock"] < quantity:
                    return False, "Sorry, that item is out of stock.", item["stock"]
                item["stock"] -= quantity
                return True, f"Purchase confirmed: {quantity} x {item['name']}.", item["stock"]
    return False, "Item not found.", None
