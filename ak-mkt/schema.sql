-- AK MKT database schema (matches the ERD in the System Architecture document).
-- Safe to run more than once: tables are only created if they do not exist.

CREATE TABLE IF NOT EXISTS users (
    user_id       SERIAL PRIMARY KEY,
    name          VARCHAR(100) NOT NULL,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS items (
    item_id        SERIAL PRIMARY KEY,
    name           VARCHAR(150) NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    category       VARCHAR(50) NOT NULL,
    keywords       TEXT NOT NULL DEFAULT '',
    price          NUMERIC(10, 2) NOT NULL CHECK (price >= 0),
    -- Last line of defense: the database refuses negative stock even if code has a bug.
    stock_quantity INTEGER NOT NULL CHECK (stock_quantity >= 0),
    image_path     VARCHAR(255)
);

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
