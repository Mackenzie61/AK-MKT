"""Create the AK MKT tables and load the cleaned dataset.

    python init_db.py           create tables if missing, load the CSVs into any table that is empty
    python init_db.py --reset   DELETE everything and start over (use only on your own dev database)

Expects these files in the data/ folder next to this script:
    data/categories.csv       columns: id, category_name
    data/products_clean.csv   columns: asin, name, img_url, price, category_id, stock_quantity
Both must be comma-separated with a header row.
"""

import sys
from pathlib import Path

from db import get_conn

HERE = Path(__file__).parent
DATA_DIR = HERE / "data"
CATEGORIES_CSV = DATA_DIR / "categories.csv"
PRODUCTS_CSV = DATA_DIR / "products_clean.csv"


def load_csv(cur, sql, path):
    """Bulk-load one CSV file with COPY (much faster than row-by-row INSERTs)."""
    with open(path, "r", encoding="utf-8", newline="") as f:
        cur.copy_expert(sql, f)


def main():
    reset = "--reset" in sys.argv
    schema = (HERE / "schema.sql").read_text()

    for path in (CATEGORIES_CSV, PRODUCTS_CSV):
        if not path.exists():
            sys.exit(f"Missing {path}. Put the CSV files in the data/ folder and try again.")

    with get_conn() as conn:
        cur = conn.cursor()
        if reset:
            cur.execute("DROP TABLE IF EXISTS purchases, items, categories, users CASCADE")
            print("Dropped existing tables.")
        cur.execute(schema)
        print("Tables are ready.")

        # Categories first, because items reference them.
        cur.execute("SELECT count(*) AS n FROM categories")
        if cur.fetchone()["n"] == 0:
            load_csv(
                cur,
                "COPY categories (category_id, category_name) FROM STDIN WITH (FORMAT csv, HEADER true)",
                CATEGORIES_CSV,
            )
            cur.execute("SELECT count(*) AS n FROM categories")
            print(f"Loaded {cur.fetchone()['n']} categories.")
        else:
            print("Categories table already has data, so nothing was loaded.")

        cur.execute("SELECT count(*) AS n FROM items")
        if cur.fetchone()["n"] == 0:
            load_csv(
                cur,
                "COPY items (asin, name, img_url, price, category_id, stock_quantity) "
                "FROM STDIN WITH (FORMAT csv, HEADER true)",
                PRODUCTS_CSV,
            )
            cur.execute("SELECT count(*) AS n FROM items")
            print(f"Loaded {cur.fetchone()['n']} items.")
        else:
            print("Items table already has data, so nothing was loaded.")


if __name__ == "__main__":
    main()
