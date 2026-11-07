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

`init_db.py` creates the tables and adds a few starter items. It is safe to run again.

- `python init_db.py --reset-items` wipes the catalog and purchase history but KEEPS user accounts.
- `python init_db.py --reset` wipes everything, including accounts.

If you update from an older version, `init_db.py` will tell you to run `--reset-items`, because the items table changed shape (categories were added).

## Load the Amazon dataset (optional)

1. Download the Kaggle dataset "Amazon Products Dataset 2023 (1.4M Products)" and put its two CSV files in a folder named `data` next to `app.py` (so you have `data/amazon_products.csv` and `data/amazon_categories.csv`). The `data` folder is ignored by git. Do not commit these files, they are far too big for GitHub, so each person downloads them.
2. Run `python import_dataset.py`.

By default it loads about 10,000 items spread evenly over the 12 categories with the most usable products, gives each item a random stock level (the dataset has none), and skips rows with no title, no image link, no price or a price of 0. Everyone who runs it with the same settings gets the same items. It REPLACES the current catalog and purchase history (accounts are kept), so it asks first. Options: `--count`, `--categories-used`, `--seed`, `--yes`. Only these columns are used: `asin`, `title`, `imgUrl`, `price`, `category_id`.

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
| `app.py` | Flask routes only (catalog, product page, confirm and receipt pages, history, buy and stock endpoints) |
| `inventory.py` | Item SQL: paged search, suggestions, the atomic purchase, purchase history, admin changes |
| `accounts.py` | Creating users and checking passwords (Argon2id) |
| `auth.py` | Register, login and logout routes; the login-required and admin-required checks |
| `admin.py` | Admin inventory pages: list, add, edit and delete items |
| `make_admin.py` | `python make_admin.py EMAIL` gives an existing account admin access |
| `db.py` | Opens database connections using `DATABASE_URL` |
| `schema.sql` | Table definitions (users, categories, items, purchases) |
| `import_dataset.py` | Loads a balanced sample of the Amazon dataset |
| `init_db.py` | Creates the tables and loads the starter items |
| `test_concurrency.py` | The 10-thread last-item purchase test |
| `templates/` | HTML pages (Jinja2). `base.html` is the shared layout |
| `static/style.css` | Styling |
| `static/product.js` | Buy button: checks the quantity, then opens the confirmation page |

## How a purchase works

`purchase()` runs one `UPDATE items SET stock_quantity = stock_quantity - qty WHERE item_id = ... AND stock_quantity >= qty`.
PostgreSQL locks the row while it runs, so if two buyers race for the last unit, only one UPDATE matches. A `CHECK (stock_quantity >= 0)`
on the table is a second safety net.

## Buying

On an item page, Buy opens `/confirm/<id>?quantity=N`, which shows the item, quantity and total. Nothing is
bought until Confirm is pressed. Confirm places the order, then redirects to `/receipt/<id>`, so refreshing the
receipt cannot buy a second time. Logged-out visitors are sent to log in first and returned to the
confirmation page afterward. `/api/buy/<id>` (JSON) still exists and uses the same `purchase()` function.

## Accounts

Visitors can register, log in and log out. Buying requires login, and every purchase is saved to
`purchases` with the price paid. "My Purchases" shows only the logged-in user's own orders.
Passwords are hashed with Argon2id and never stored or logged in plain text. The login is kept in
Flask's signed session cookie.

Known limits for version 1.0 (listed in the architecture document): no CSRF tokens and no rate
limiting on login.

## Admin

Administrators get a **Manage Inventory** link. From there they can search the inventory (50 per page), add items,
edit any field including category, image web address, price and stock, and delete items. The page checks the database on every request, so access ends as soon as
`is_admin` is turned off. Items that have been purchased cannot be deleted, because purchase history points to
them. Set the stock to 0 instead. Everyone else gets a 403 page.

Note: the Stock field on the edit form sets an exact number. If someone buys an item while the form is open,
saving will overwrite that purchase's effect on stock, so edit stock when the site is quiet.

## Browsing

The catalog shows 24 items per page with Previous and Next links. Search needs every word you type to match the
item's name, category or keywords. Item pictures are web addresses (the `image_path` column) shown straight from
the source, and a letter placeholder appears if a picture is missing or fails to load.
