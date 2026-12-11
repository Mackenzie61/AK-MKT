-- AK MKT database schema.
-- Safe to run more than once: tables are only created if they do not exist.
-- NOTE: if you already created the OLD tables, run `python init_db.py --reset`
-- so they are rebuilt with this structure.

CREATE TABLE IF NOT EXISTS users (
    user_id       SERIAL PRIMARY KEY,
    name          VARCHAR(100) NOT NULL,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);

-- Loaded from categories.csv (ids 1-270, about 248 of them used).
CREATE TABLE IF NOT EXISTS categories (
    category_id   INTEGER PRIMARY KEY,
    category_name TEXT NOT NULL
);

-- Loaded from products_clean.csv. item_id is kept as the key so purchases,
-- app.py and the templates keep working; asin is the Amazon product id.
CREATE TABLE IF NOT EXISTS items (
    item_id        SERIAL PRIMARY KEY,
    asin           TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    img_url        TEXT,
    price          NUMERIC(10, 2) NOT NULL CHECK (price >= 0),
    category_id    INTEGER NOT NULL REFERENCES categories (category_id) ON DELETE RESTRICT,
    -- Last line of defense: the database refuses negative stock even if code has a bug.
    stock_quantity INTEGER NOT NULL CHECK (stock_quantity >= 0)
);

CREATE INDEX IF NOT EXISTS idx_items_category ON items (category_id);

CREATE TABLE IF NOT EXISTS purchases (
    purchase_id  SERIAL PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    item_id      INTEGER NOT NULL REFERENCES items (item_id) ON DELETE RESTRICT,
    quantity     INTEGER NOT NULL CHECK (quantity >= 1),
    -- Price at the time of purchase, so later price changes do not rewrite history.
    unit_price   NUMERIC(10, 2) NOT NULL,
    purchased_at TIMESTAMP NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_purchases_user ON purchases (user_id);
