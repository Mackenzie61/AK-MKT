"""Create the AK MKT tables and load a few starter items.

    python init_db.py                create tables if missing; add starter items if the catalog is empty
    python init_db.py --reset-items  wipe the catalog AND purchase history, but KEEP user accounts
    python init_db.py --reset        wipe everything, including user accounts (dev database only)

To load the Amazon dataset instead of the starter items, see import_dataset.py.
"""

import random
import sys
from pathlib import Path

from db import get_conn

# (category_id, name)
SEED_CATEGORIES = [(1, "Outdoors"), (2, "Apparel"), (3, "Office"), (4, "Food")]

# (name, description, category_id, keywords, price, stock)
SEED_ITEMS = [
    ("Insulated Water Bottle", "32 oz double-wall bottle that keeps drinks cold for 24 hours.",
     1, "bottle water hydration cold camping", 24.99, 12),
    ("Wool Beanie", "Warm merino wool beanie, one size fits most.",
     2, "hat beanie wool winter warm", 18.50, 7),
    ("Headlamp", "300 lumen rechargeable headlamp with red night mode.",
     1, "light lamp headlamp flashlight camping night", 29.00, 3),
    ("Notebook (3-pack)", "Lined 80-page notebooks, three per pack.",
     3, "notebook paper school writing", 9.99, 25),
    ("Trail Mix Bulk Bag", "One pound of nut and dried fruit trail mix. Last one in stock.",
     4, "snack trail mix nuts hiking", 14.25, 1),
    ("Camp Mug", "Enamel camp mug. Currently sold out.",
     1, "mug cup coffee camping enamel", 12.00, 0),
]


def random_stock(rng):
    """A believable stock level: a few sold out, some nearly gone, most well stocked."""
    roll = rng.random()
    if roll < 0.05:
        return 0
    if roll < 0.20:
        return rng.randint(1, 3)
    return rng.randint(4, 60)


def _items_table_is_old(cur):
    """True if an `items` table exists from before categories were added."""
    cur.execute("SELECT to_regclass('public.items') IS NOT NULL AS exists")
    if not cur.fetchone()["exists"]:
        return False
    cur.execute("""SELECT count(*) AS n FROM information_schema.columns
                   WHERE table_name = 'items' AND column_name = 'category_id'""")
    return cur.fetchone()["n"] == 0


def main():
    args = set(sys.argv[1:])
    schema = (Path(__file__).parent / "schema.sql").read_text()

    with get_conn() as conn:
        cur = conn.cursor()
        if "--reset" in args:
            cur.execute("DROP TABLE IF EXISTS purchases, items, categories, users CASCADE")
            print("Dropped all tables, including user accounts.")
        elif "--reset-items" in args:
            cur.execute("DROP TABLE IF EXISTS purchases, items, categories CASCADE")
            print("Dropped the catalog and purchase history. User accounts were kept.")

        if _items_table_is_old(cur):
            print("Your items table is from an older version of AK MKT (it has no category_id).")
            print("Run:  python init_db.py --reset-items   (keeps user accounts, wipes items and purchases)")
            sys.exit(1)

        cur.execute(schema)
        print("Tables are ready.")

        cur.execute("SELECT count(*) AS n FROM items")
        if cur.fetchone()["n"] == 0:
            cur.executemany(
                "INSERT INTO categories (category_id, name) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                SEED_CATEGORIES,
            )
            cur.executemany(
                "INSERT INTO items (name, description, category_id, keywords, price, stock_quantity) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                SEED_ITEMS,
            )
            print(f"Added {len(SEED_ITEMS)} starter items.")
        else:
            print("The catalog already has items, so no starter items were added.")


if __name__ == "__main__":
    main()
