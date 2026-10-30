"""Create the AK MKT tables and load starter items.

    python init_db.py           create tables if missing, add starter items if the items table is empty
    python init_db.py --reset   DELETE everything and start over (use only on your own dev database)
"""

import sys
from pathlib import Path

from db import get_conn

SEED_ITEMS = [
    ("Insulated Water Bottle", "32 oz double-wall bottle that keeps drinks cold for 24 hours.",
     "Outdoors", "bottle water hydration cold camping", 24.99, 12),
    ("Wool Beanie", "Warm merino wool beanie, one size fits most.",
     "Apparel", "hat beanie wool winter warm", 18.50, 7),
    ("Headlamp", "300 lumen rechargeable headlamp with red night mode.",
     "Outdoors", "light lamp headlamp flashlight camping night", 29.00, 3),
    ("Notebook (3-pack)", "Lined 80-page notebooks, three per pack.",
     "Office", "notebook paper school writing", 9.99, 25),
    ("Trail Mix Bulk Bag", "One pound of nut and dried fruit trail mix. Last one in stock.",
     "Food", "snack trail mix nuts hiking", 14.25, 1),
    ("Camp Mug", "Enamel camp mug. Currently sold out.",
     "Outdoors", "mug cup coffee camping enamel", 12.00, 0),
]


def main():
    reset = "--reset" in sys.argv
    schema = (Path(__file__).parent / "schema.sql").read_text()

    with get_conn() as conn:
        cur = conn.cursor()
        if reset:
            cur.execute("DROP TABLE IF EXISTS purchases, items, users CASCADE")
            print("Dropped existing tables.")
        cur.execute(schema)
        print("Tables are ready.")

        cur.execute("SELECT count(*) AS n FROM items")
        if cur.fetchone()["n"] == 0:
            cur.executemany(
                "INSERT INTO items (name, description, category, keywords, price, stock_quantity) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                SEED_ITEMS,
            )
            print(f"Added {len(SEED_ITEMS)} starter items.")
        else:
            print("Items table already has data, so no starter items were added.")


if __name__ == "__main__":
    main()
