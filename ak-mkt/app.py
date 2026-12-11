"""AK MKT: Flask routes. Business logic lives in inventory.py and accounts.py."""

import logging
import os
import secrets
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

import inventory
from admin import admin_bp
from auth import auth_bp, current_user, login_required
from db import get_conn

app = Flask(__name__)
app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)

# ---- Settings (all optional; see .env.example) ----

# Signs the login cookie. Set SECRET_KEY in .env so logins survive a server restart.
# Without it, a random key is made each time the server starts and everyone is logged out.
_secret = os.environ.get("SECRET_KEY")
if not _secret:
    _secret = secrets.token_hex(32)
    print("NOTE: SECRET_KEY is not set in .env, so logins reset whenever the server restarts.")
app.config["SECRET_KEY"] = _secret
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Only send the login cookie over HTTPS. Turn on when the site is reached through ngrok (which is HTTPS).
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE") == "1"

# Behind ngrok, trust its forwarding headers so logs show the visitor's real address and Flask knows
# the visit was HTTPS. Only turn this on when a proxy really is in front of the app.
if os.environ.get("BEHIND_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# ---- Logging ----

SLOW_REQUEST_MS = 1000  # the requirements say pages should load in 1 to 2 seconds
log = logging.getLogger("akmkt")


def _setup_logging():
    """Write one line per request, login, purchase and error to the console and logs/akmkt.log."""
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    log.addHandler(console)
    log_dir = Path(os.environ.get("AKMKT_LOG_DIR", Path(__file__).parent / "logs"))
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(log_dir / "akmkt.log", maxBytes=1_000_000, backupCount=5,
                                           encoding="utf-8")
        file_handler.setFormatter(formatter)
        log.addHandler(file_handler)
    except OSError as error:  # a read-only folder should not stop the website
        log.warning("Could not open the log file, logging to the console only: %s", error)


_setup_logging()


@app.before_request
def _start_timer():
    g.start = time.perf_counter()


@app.after_request
def _log_request(response):
    if request.endpoint == "static":
        return response  # CSS and JavaScript files would only add noise
    elapsed_ms = (time.perf_counter() - g.get("start", time.perf_counter())) * 1000
    user = current_user()
    line = "request method=%s path=%s status=%s ms=%.0f user=%s client=%s" % (
        request.method, request.path, response.status_code, elapsed_ms,
        user["user_id"] if user else "-", request.remote_addr)
    if response.status_code >= 500:
        log.error(line)
    elif elapsed_ms > SLOW_REQUEST_MS:
        log.warning(line + " SLOW")
    else:
        log.info(line)
    return response


@app.context_processor
def inject_user():
    """Make `current_user` available in every template."""
    return {"current_user": current_user()}


@app.errorhandler(403)
def forbidden(_error):
    return render_template("error.html", title="Not allowed",
                           message="You do not have permission to view that page."), 403


@app.errorhandler(404)
def not_found(_error):
    return render_template("error.html", title="Page not found",
                           message="We could not find what you were looking for."), 404


@app.errorhandler(500)
def server_error(_error):
    # The full traceback is already logged by Flask; the visitor only sees a friendly page.
    return render_template("error.html", title="Something went wrong",
                           message="The server had a problem. Please try again in a moment."), 500


@app.route("/health")
def health():
    """Status check for monitoring: 200 if the website can reach the database, 503 if not."""
    try:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT count(*) AS items FROM items")
            items = cur.fetchone()["items"]
        return jsonify(status="ok", database="ok", items=items)
    except Exception:
        log.exception("health check failed")
        return jsonify(status="error", database="unreachable"), 503


@app.route("/")
def home():
    suggestions = inventory.suggest_items(limit=6)
    return render_template("home.html", suggestions=suggestions)


@app.route("/items")
def catalog():
    query = request.args.get("q", "")
    category_id = request.args.get("category", type=int)  # None if missing or not a number
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = 1
    result = inventory.search_items(query, page, category_id=category_id)
    return render_template("catalog.html", items=result["items"], query=query, page=result["page"],
                           pages=result["pages"], total=result["total"],
                           categories=inventory.list_categories(), category_id=category_id)


@app.route("/item/<int:item_id>")
def product(item_id):
    item = inventory.get_item(item_id)
    if item is None:
        abort(404)
    return render_template("product.html", item=item)


def _log_purchase(result, item_id, quantity):
    user_id = current_user()["user_id"]
    if result["ok"]:
        log.info("purchase ok user=%s item=%s qty=%s purchase_id=%s stock_left=%s",
                 user_id, item_id, quantity, result["purchase_id"], result["stock"])
    else:
        log.warning("purchase rejected user=%s item=%s qty=%s reason=%r",
                    user_id, item_id, quantity, result["message"])


def _parse_quantity(raw):
    """A whole number from 1 to the maximum, or None if it is not valid."""
    try:
        quantity = int(raw)
    except (TypeError, ValueError):
        return None
    return quantity if 1 <= quantity <= inventory.MAX_QUANTITY else None


@app.route("/confirm/<int:item_id>", methods=["GET", "POST"])
@login_required
def confirm(item_id):
    """GET shows the order for review. POST (the Confirm button) places it."""
    item = inventory.get_item(item_id)
    if item is None:
        abort(404)

    raw = request.form.get("quantity") if request.method == "POST" else request.args.get("quantity", "1")
    quantity = _parse_quantity(raw)
    if quantity is None:
        return render_template("confirm.html", item=item, quantity=1, can_confirm=False,
                               error=f"Enter a quantity from 1 to {inventory.MAX_QUANTITY}."), 400

    if request.method == "POST":
        result = inventory.purchase(item_id, quantity, user_id=current_user()["user_id"])
        _log_purchase(result, item_id, quantity)
        if result["ok"]:
            # Redirect so refreshing the receipt page cannot buy a second time.
            return redirect(url_for("receipt", purchase_id=result["purchase_id"]))
        item = inventory.get_item(item_id) or item
        return render_template("confirm.html", item=item, quantity=quantity, can_confirm=False,
                               error=result["message"]), 409

    if item["stock"] < quantity:
        error = ("Sorry, that item is out of stock." if item["stock"] == 0
                 else f"Only {item['stock']} in stock. Go back and choose a smaller quantity.")
        return render_template("confirm.html", item=item, quantity=quantity, can_confirm=False,
                               error=error), 409
    return render_template("confirm.html", item=item, quantity=quantity, can_confirm=True)


@app.route("/receipt/<int:purchase_id>")
@login_required
def receipt(purchase_id):
    purchase = inventory.get_purchase(purchase_id, current_user()["user_id"])
    if purchase is None:
        abort(404)  # also what you get for someone else's purchase, so ids cannot be probed
    return render_template("receipt.html", purchase=purchase)


@app.route("/history")
@login_required
def history():
    purchases = inventory.purchase_history(current_user()["user_id"])
    return render_template("history.html", purchases=purchases)


@app.route("/api/buy/<int:item_id>", methods=["POST"])
def buy(item_id):
    user = current_user()
    if user is None:
        return jsonify(ok=False, message="Please log in to buy."), 401

    data = request.get_json(silent=True) or {}
    try:
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        return jsonify(ok=False, message="Quantity must be a whole number."), 400

    result = inventory.purchase(item_id, quantity, user_id=user["user_id"])
    _log_purchase(result, item_id, quantity)
    status = 200 if result["ok"] else 409
    if result["message"] == "Item not found.":
        status = 404
    return jsonify(ok=result["ok"], message=result["message"], stock=result["stock"]), status


@app.route("/api/stock/<int:item_id>")
def stock(item_id):
    item = inventory.get_item(item_id)
    if item is None:
        return jsonify(ok=False, message="Item not found."), 404
    return jsonify(ok=True, stock=item["stock"])


if __name__ == "__main__":
    # Local development only. Debug mode shows an interactive debugger in the browser, so it is OFF
    # unless you ask for it with FLASK_DEBUG=1. To run for other people (through ngrok), use serve.py.
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
