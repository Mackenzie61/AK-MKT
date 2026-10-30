# AK MKT

Class project marketplace (Marketplace Gurus). Python/Flask backend, HTML/CSS/JavaScript frontend, PostgreSQL database.

## One-time setup (each person, on their own computer)

1. Install PostgreSQL (https://www.postgresql.org/download/). Remember the password you choose for the `postgres` user.
2. Create an empty database named `akmkt`. In pgAdmin: right-click Databases, Create, Database. Or in the SQL Shell (psql) run: `CREATE DATABASE akmkt;`
3. Copy `.env.example` to a new file named `.env`. Put your PostgreSQL password in it, and replace the `SECRET_KEY` line with a long random string (run `python -c "import secrets; print(secrets.token_hex(32))"` to make one). The `.env` file is ignored by git, so your password is never uploaded.
4. Install the Python packages and create the tables:

```
pip install -r requirements.txt
python init_db.py
```

`init_db.py` creates the tables and adds a few starter items. It is safe to run again. To wipe the database and start over, run `python init_db.py --reset`.

## Run it

```
python app.py
```

Then open http://127.0.0.1:5000 in a browser.

## Test the purchase logic

```
python test_concurrency.py
```

Ten threads try to buy the last unit of one item at the same moment. It should print one success, nine failures, final stock 0, and PASS. Save that output for the version 1.0 bug report.

## Layout

| File | Job |
|---|---|
| `app.py` | Flask routes only (catalog, product page, buy and stock endpoints) |
| `inventory.py` | Item SQL: list, search, suggest, the atomic purchase, and purchase history |
| `accounts.py` | Creating users and checking passwords (Argon2id) |
| `auth.py` | Register, login and logout routes; the login-required check |
| `make_admin.py` | `python make_admin.py EMAIL` gives an existing account admin access |
| `db.py` | Opens database connections using `DATABASE_URL` |
| `schema.sql` | Table definitions (users, items, purchases), matching the ERD in the architecture document |
| `init_db.py` | Creates the tables and loads the starter items |
| `test_concurrency.py` | The 10-thread last-item purchase test |
| `templates/` | HTML pages (Jinja2). `base.html` is the shared layout |
| `static/style.css` | Styling |
| `static/product.js` | Buy button: sends the purchase to Flask, updates stock without a reload |

## How a purchase works

`purchase()` runs one `UPDATE items SET stock_quantity = stock_quantity - qty WHERE item_id = ... AND stock_quantity >= qty`.
PostgreSQL locks the row while it runs, so if two buyers race for the last unit, only one UPDATE matches. A `CHECK (stock_quantity >= 0)`
on the table is a second safety net.

## Accounts

Visitors can register, log in and log out. Buying requires login, and every purchase is saved to
`purchases` with the price paid. "My Purchases" shows only the logged-in user's own orders.
Passwords are hashed with Argon2id and never stored or logged in plain text. The login is kept in
Flask's signed session cookie.

Known limits for version 1.0 (listed in the architecture document): no CSRF tokens and no rate
limiting on login.

## Not built yet

- Confirmation screen before buying.
- Admin inventory page (add, edit, restock, remove items). `make_admin.py` already marks an account as admin.
