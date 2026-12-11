# AK MKT

Class project marketplace (Marketplace Gurus). Python/Flask backend, HTML/CSS/JavaScript frontend, PostgreSQL database.

All commands below are run inside the `ak-mkt` folder (the one that contains `app.py`).

## One-time setup (each person, on their own computer)

1. Install PostgreSQL (https://www.postgresql.org/download/). Remember the password you choose for the `postgres` user.
2. Create an empty database named `akmkt`. In pgAdmin: right-click Databases, Create, Database. Or in the SQL Shell (psql) run: `CREATE DATABASE akmkt;`
3. Copy `.env.example` to a new file named `.env`. Put your PostgreSQL password in it, and replace the `SECRET_KEY` line with a long random string (run `python -c "import secrets; print(secrets.token_hex(32))"` to make one). The `.env` file is ignored by git, so your password is never uploaded.
4. Install the Python packages, create the tables and load the data:

```
pip install -r requirements.txt
python init_db.py
```

`init_db.py` creates the tables, then loads `data/categories.csv` (248 categories) and `data/products_clean.csv` (20,000 items) into any table that is empty. It is safe to run again: tables that already have data are left alone.

- `python init_db.py --reset` DELETES everything, including user accounts and purchases, then reloads the CSV data. Use it only on your own development database.

### Where the data comes from

`data/clean_data.py` turns the Kaggle "Amazon Products Dataset 2023 (1.4M Products)" into the two CSV files in `data/`. It keeps only `asin`, `title`, `imgUrl`, `price` and `category_id`, drops rows with a missing value, a price of 0 or a repeated `asin`, takes up to 80 items per category (then tops up to 20,000), and gives each item a random stock from 5 to 100 because the dataset has none. The big source file (`data/products.csv`) is ignored by git; the two small output files are committed, so everyone loads the same items.

## Run it on your own computer (development)

```
python app.py
```

Then open http://127.0.0.1:5000 in a browser. Debug mode is OFF by default. To turn it on while you are developing (automatic reload and detailed error pages), set `FLASK_DEBUG=1` first. Never use debug mode when other people can reach the site.

## Deployment: run it for other people (ngrok)

| Environment | What it is | How it is started |
|---|---|---|
| Development | Each person's own computer, `akmkt` database, Flask on 127.0.0.1:5000 | `python app.py` |
| Testing | The same computer, a separate `akmkt_test` database that tests empty and refill | `python -m pytest` |
| Production (demo) | One team computer running Waitress, plus an ngrok tunnel giving a public HTTPS address | `python serve.py` and `ngrok http 5000` |

Steps on the computer that will host the site (it must stay on and online while people use the site):

1. Do the one-time setup above, so the database has the data.
2. In `.env`, add the production settings from `.env.example`: `SESSION_COOKIE_SECURE=1` and `BEHIND_PROXY=1`.
3. Start the website: `python serve.py`. It prints the address it is running at.
4. In a second terminal, start the tunnel: `ngrok http 5000`. Copy the `https://...` forwarding address it shows.
5. Verify: open `<forwarding address>/health`. It should show `"status":"ok"` and `"items":20000`. Then open the forwarding address, register, and buy something.

`serve.py` uses the Waitress server with debug mode off. Stopping `serve.py`, stopping ngrok, or turning off the host computer makes the site unreachable. That is a known limit of this deployment.

## Testing

Install the test tools once, then run everything:

```
pip install -r requirements-dev.txt
python -m pytest
```

Tests use their own database, `akmkt_test`, which is created automatically and emptied before every test, so your real data is never touched. (The name must end in `_test`, or the tests refuse to run.)

| Level | What it checks | Run only these |
|---|---|---|
| Unit | One function at a time: account rules, password hashing, search text handling, admin form rules, redirect safety | `python -m pytest -m unit` |
| Integration | Functions with the real database: search, category filter and paging, suggestions, purchases, history privacy, constraints, the CSV loader, backup and restore | `python -m pytest -m integration` |
| System | Whole pages through Flask: logins, confirm and receipt, catalog, admin pages, error pages, health check, logging | `python -m pytest -m system` |
| Acceptance | One test per user story and requirement (US1 to US5, FR2, FR6 to FR8, security, maintainability) | `python -m pytest -m acceptance` |

Concurrency (the last-item race) is tested at the function level and through the website in `tests/test_purchase_concurrency.py`: 10 threads try to buy the last unit and exactly one succeeds.

US6 and FR9 (the ngrok link) cannot be automated and show as skipped. Check them by hand with the deployment steps.

Coverage report:

```
python -m pytest --cov=. --cov-report=term-missing --cov-report=html
```

Open `htmlcov/index.html` for the detailed view. `serve.py` and `load_test.py` are excluded from coverage because they are run by hand.

## Load test and performance

With the site running (`python serve.py`), in a second terminal:

```
python load_test.py                       10 visitors browsing, 5 rounds each
python load_test.py --users 20 --rounds 10
python load_test.py --with-purchases      visitors log in and compete to buy a shared item
```

It prints response times (mean, median, 95th percentile, max) per page type, and passes if the 95th percentile is under 2 seconds with no errors. The purchase mode also checks that the stock left matches the purchases exactly, then deletes the temporary accounts and item it created. Take a screenshot of the output, and of Task Manager (Windows) or Activity Monitor (Mac) while it runs, if you need CPU and memory figures for the report.

Logging in is the slowest action on purpose. Argon2id uses a deliberate amount of time and memory per login, so many people logging in at the same instant queue up behind each other.

## Monitoring and logs

The site writes one line per page visit, login, purchase and error to the console and to `logs/akmkt.log` (about 1 MB per file, the 5 most recent kept). The `logs` folder is ignored by git.

```
2026-11-30 13:26:14,456 WARNING akmkt request method=POST path=/login status=302 ms=1009 user=5 client=203.0.113.9 SLOW
2026-11-30 13:26:14,411 INFO akmkt.auth login ok user=7
2026-11-30 13:26:14,500 INFO akmkt purchase ok user=7 item=412 qty=1 purchase_id=31 stock_left=3
2026-11-30 13:26:15,020 WARNING akmkt purchase rejected user=9 item=412 qty=1 reason='Sorry, that item is out of stock.'
```

- Pages slower than 1 second are marked `SLOW` (the requirement is 1 to 2 seconds). Server errors (status 500) are logged at ERROR level with the full traceback.
- Passwords, email addresses and search text are never written to the log.
- `/health` returns 200 with the item count when the website can reach the database, and 503 when it cannot. Any uptime checker (or a person) can use it.

Finding problems (PowerShell shown; use `grep` and `tail -f` on Mac or Linux):

```
Get-Content logs\akmkt.log -Wait                      watch the log live
Select-String "ERROR|SLOW" logs\akmkt.log            errors and slow pages
Select-String "login failed" logs\akmkt.log          repeated failed logins from one address
```

Response: a 503 from `/health` means check that PostgreSQL is running, then restart `serve.py`. Errors in the log point to the failing page and time. A burst of `login failed` from one address looks like password guessing; stop the tunnel if it continues.

## Backup and restore

```
python backup_db.py
python restore_db.py backups/akmkt_20261207_093000.dump
```

`backup_db.py` saves the whole database (accounts, items, purchases) to `backups/`. Copy backups off the computer (a USB drive or cloud folder), because they are on the same disk as the database. `restore_db.py` REPLACES the current contents with the backup, so it asks first. The scripts find `pg_dump` and `pg_restore` even if PostgreSQL's `bin` folder is not on your PATH. The `backups` folder is ignored by git because it holds user data.

Updating: stop the site, copy or pull the new files, run `pip install -r requirements.txt`, run the tests, run `python backup_db.py`, then start `python serve.py` again.

## Layout

| File | Job |
|---|---|
| `app.py` | Flask routes: catalog (search, category filter, paging), product page, confirm and receipt pages, history, buy and stock endpoints, `/health`, request logging |
| `inventory.py` | Item SQL: paged search, suggestions, the atomic purchase, purchase history, admin changes |
| `accounts.py` | Creating users and checking passwords (Argon2id) |
| `auth.py` | Register, login and logout routes; the login-required and admin-required checks |
| `admin.py` | Admin inventory pages: list, add, edit and delete items |
| `make_admin.py` | `python make_admin.py EMAIL` gives an existing account admin access |
| `db.py` | Opens database connections using `DATABASE_URL` |
| `schema.sql` | Table definitions (users, categories, items, purchases) |
| `init_db.py` | Creates the tables and loads the CSV data from `data/` |
| `data/` | `categories.csv`, `products_clean.csv`, and `clean_data.py` that makes them |
| `serve.py` | Starts the site for other people with Waitress, debug off |
| `backup_db.py`, `restore_db.py`, `pgtools.py` | Database backup and restore |
| `load_test.py` | Simulates many visitors and reports response times |
| `tests/` | The automated test suite (`python -m pytest`) |
| `templates/` | HTML pages (Jinja2). `base.html` is the shared layout |
| `static/style.css` | Styling |
| `static/product.js` | Buy button: checks the quantity, then opens the confirmation page |

## Database tables

- `users(user_id, name, email, password_hash, is_admin, created_at)`
- `categories(category_id, category_name)`: the ids match the dataset's category ids.
- `items(item_id, asin, name, img_url, price, category_id, stock_quantity)`: `asin` is the Amazon product id (unique); `stock_quantity` cannot go below 0.
- `purchases(purchase_id, user_id, item_id, quantity, unit_price, purchased_at)`: `unit_price` is copied at purchase time so later price changes do not rewrite history.

## How a purchase works

`purchase()` runs one `UPDATE items SET stock_quantity = stock_quantity - qty WHERE item_id = ... AND stock_quantity >= qty`. PostgreSQL locks the row while it runs, so if two buyers race for the last unit, only one UPDATE matches. A `CHECK (stock_quantity >= 0)` on the table is a second safety net.

## Buying

On an item page, Buy opens `/confirm/<id>?quantity=N`, which shows the item, quantity and total. Nothing is bought until Confirm is pressed. Confirm places the order, then redirects to `/receipt/<id>`, so refreshing the receipt cannot buy a second time. Logged-out visitors are sent to log in first and returned to the confirmation page afterward. Receipts and "My Purchases" are private: another user's receipt shows a 404. `/api/buy/<id>` (JSON) still exists and uses the same `purchase()` function.

## Accounts

Visitors can register, log in and log out. Buying requires login, and every purchase is saved to `purchases` with the price paid. Passwords are hashed with Argon2id and never stored or logged in plain text. The login is kept in Flask's signed session cookie.

Known limits for version 1.0: no CSRF tokens (the login cookie is SameSite=Lax, which blocks most cross-site form posts) and no rate limiting on login. HTTPS comes from ngrok, not from Flask itself.

## Admin

Administrators get a **Manage Inventory** link. From there they can search the inventory (50 per page), add items, and edit the name, category, image web address, price and stock, or delete items. The page checks the database on every request, so access ends as soon as `is_admin` is turned off. Items that have been purchased cannot be deleted, because purchase history points to them. Set the stock to 0 instead. Everyone else gets a 403 page. Items an admin adds get a made-up `asin` that starts with `AKM`.

The Stock field on the edit form sets an exact number. If someone buys an item while the form is open, saving will overwrite that purchase's effect on stock, so edit stock when the site is quiet.

## Browsing

The catalog shows 24 items per page with Previous and Next links, and a Category dropdown. Search needs every word you type to match the item's name or category, and it combines with the category filter. Item pictures are web addresses (the `img_url` column) shown straight from Amazon's image servers, and a letter placeholder appears if a picture is missing or fails to load.
