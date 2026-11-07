"""Load a sample of the Kaggle "Amazon Products Dataset 2023 (1.4M Products)" into AK MKT.

Put the two CSV files in a folder named `data` next to this file, then run:

    python import_dataset.py

or give the paths and sizes yourself:

    python import_dataset.py --products data/amazon_products.csv --categories data/amazon_categories.csv --count 10000 --categories-used 12

What it does
  * Keeps only rows with an ASIN, a title, an http(s) image link, a price above 0, and a known category.
  * Skips duplicate ASINs.
  * Picks the N categories that have the most usable products, then takes an equal random share from each,
    so every category on the site has plenty of items (and "similar item" suggestions make sense).
  * Gives each item a made-up stock level, because the dataset has none.
  * REPLACES the current catalog and purchase history. User accounts are kept. Pass --yes to skip the prompt.

Only the columns asin, title, imgUrl, price and category_id are used. The data folder is ignored by git.
"""

import argparse
import csv
import random
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from psycopg2.extras import execute_values

from db import get_conn
from init_db import random_stock

HERE = Path(__file__).parent
MAX_PRICE = Decimal("99999999.99")


def normalize(header):
    return "".join(ch for ch in header.lower() if ch.isalnum())


def find_columns(fieldnames, wanted, filename):
    """Map our names to the file's real header names, ignoring case, spaces and underscores."""
    by_norm = {normalize(h): h for h in fieldnames}
    found, missing = {}, []
    for ours, options in wanted.items():
        match = next((by_norm[o] for o in options if o in by_norm), None)
        if match is None:
            missing.append(ours)
        found[ours] = match
    if missing:
        sys.exit(f"{filename}: could not find column(s) for {', '.join(missing)}.\n"
                 f"Columns in the file: {', '.join(fieldnames)}")
    return found


PRODUCT_COLS = {
    "asin": ["asin"],
    "title": ["title", "name", "producttitle"],
    "image": ["imgurl", "imageurl", "image", "img"],
    "price": ["price"],
    "category_id": ["categoryid", "categorieid", "category"],
}
CATEGORY_COLS = {
    "id": ["id", "categoryid"],
    "name": ["categoryname", "name", "category"],
}


def parse_price(raw):
    try:
        price = Decimal(str(raw).replace("$", "").replace(",", "").strip())
    except InvalidOperation:
        return None
    if not price.is_finite() or price <= 0 or price > MAX_PRICE:
        return None
    return price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def read_products(path):
    """Yield clean (asin, title, image, price, category_id) tuples, skipping unusable rows and duplicate ASINs."""
    seen = set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = find_columns(reader.fieldnames or [], PRODUCT_COLS, path.name)
        for row in reader:
            asin = (row[cols["asin"]] or "").strip()
            title = (row[cols["title"]] or "").strip()
            image = (row[cols["image"]] or "").strip()
            price = parse_price(row[cols["price"]])
            try:
                category_id = int(float(row[cols["category_id"]]))
            except (TypeError, ValueError):
                continue
            if (not asin or len(asin) > 20 or not title or price is None
                    or not image.lower().startswith(("http://", "https://")) or asin in seen):
                continue
            seen.add(asin)
            yield asin, title[:500], image, price, category_id


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--products", type=Path, default=HERE / "data" / "amazon_products.csv")
    p.add_argument("--categories", type=Path, default=HERE / "data" / "amazon_categories.csv")
    p.add_argument("--count", type=int, default=10000, help="total items to load (default 10000)")
    p.add_argument("--categories-used", type=int, default=12, help="how many categories to use (default 12)")
    p.add_argument("--seed", type=int, default=2026, help="random seed, so everyone gets the same sample")
    p.add_argument("--yes", action="store_true", help="do not ask before replacing the catalog")
    args = p.parse_args()

    for path in (args.products, args.categories):
        if not path.exists():
            sys.exit(f"File not found: {path}\nPut the two Kaggle CSV files in the data folder, "
                     f"or pass --products and --categories.")
    if args.count < 1 or args.categories_used < 1:
        sys.exit("--count and --categories-used must be at least 1.")

    # Category id -> name
    names = {}
    with open(args.categories, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = find_columns(reader.fieldnames or [], CATEGORY_COLS, args.categories.name)
        for row in reader:
            try:
                names[int(float(row[cols["id"]]))] = (row[cols["name"]] or "").strip()[:200]
            except (TypeError, ValueError):
                continue
    names = {i: n for i, n in names.items() if n}

    # Pass 1: how many usable products does each category have?
    print("Reading products (pass 1 of 2)...")
    counts = {}
    for _, _, _, _, cat in read_products(args.products):
        if cat in names:
            counts[cat] = counts.get(cat, 0) + 1
    if not counts:
        sys.exit("No usable products found. Check the file format.")

    chosen = [c for c, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:args.categories_used]]
    per_category = max(1, args.count // len(chosen))
    print(f"Using {len(chosen)} categories, up to {per_category} items each.")

    # Pass 2: random sample from each chosen category (reservoir sampling, so memory stays small)
    print("Sampling products (pass 2 of 2)...")
    rng = random.Random(args.seed)
    reservoirs = {c: [] for c in chosen}
    seen_in_cat = {c: 0 for c in chosen}
    for row in read_products(args.products):
        cat = row[4]
        if cat not in reservoirs:
            continue
        seen_in_cat[cat] += 1
        bucket = reservoirs[cat]
        if len(bucket) < per_category:
            bucket.append(row)
        else:
            j = rng.randint(0, seen_in_cat[cat] - 1)
            if j < per_category:
                bucket[j] = row

    rows = [r for c in chosen for r in reservoirs[c]]
    if not args.yes:
        answer = input(f"This will REPLACE the catalog and purchase history with {len(rows)} items "
                       f"(user accounts are kept). Continue? [y/N] ")
        if answer.strip().lower() != "y":
            sys.exit("Cancelled. Nothing was changed.")

    schema = (HERE / "schema.sql").read_text()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("DROP TABLE IF EXISTS purchases, items, categories CASCADE")
        cur.execute(schema)
        execute_values(cur, "INSERT INTO categories (category_id, name) VALUES %s",
                       [(c, names[c]) for c in chosen])
        execute_values(
            cur,
            "INSERT INTO items (asin, name, category_id, price, stock_quantity, image_path) VALUES %s",
            [(asin, title, cat, price, random_stock(rng), image) for asin, title, image, price, cat in rows],
            page_size=1000,
        )

    print(f"Done. Loaded {len(rows)} items in {len(chosen)} categories:")
    for c in chosen:
        print(f"  {names[c]}: {len(reservoirs[c])}")


if __name__ == "__main__":
    main()
