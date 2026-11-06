"""AK MKT: Flask routes. Business logic lives in inventory.py and accounts.py."""

import os
import secrets

from flask import Flask, abort, jsonify, render_template, request

import inventory
from auth import auth_bp, current_user, login_required

app = Flask(__name__)
app.register_blueprint(auth_bp)

# Signs the login cookie. Set SECRET_KEY in .env so logins survive a server restart.
# Without it, a random key is made each time the server starts and everyone is logged out.
_secret = os.environ.get("SECRET_KEY")
if not _secret:
    _secret = secrets.token_hex(32)
    print("NOTE: SECRET_KEY is not set in .env, so logins reset whenever the server restarts.")
app.config["SECRET_KEY"] = _secret
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

ITEMS_PER_PAGE = 48


@app.context_processor
def inject_user():
    """Make `current_user` available in every template."""
    return {"current_user": current_user()}


@app.route("/")
def home():
    suggestions = inventory.suggest_items(limit=4)
    return render_template("home.html", suggestions=suggestions)


@app.route("/items")
def catalog():
    query = request.args.get("q", "")
    category_id = request.args.get("category", type=int)   # None if missing or not a number
    page = max(request.args.get("page", 1, type=int), 1)

    # Ask for one extra row so we know whether a next page exists.
    rows = inventory.list_items(
        query,
        category_id=category_id,
        limit=ITEMS_PER_PAGE + 1,
        offset=(page - 1) * ITEMS_PER_PAGE,
    )
    has_more = len(rows) > ITEMS_PER_PAGE
    items = rows[:ITEMS_PER_PAGE]

    return render_template(
        "catalog.html",
        items=items,
        query=query,
        categories=inventory.list_categories(),
        category_id=category_id,
        page=page,
        has_more=has_more,
    )


@app.route("/item/<int:item_id>")
def product(item_id):
    item = inventory.get_item(item_id)
    if item is None:
        abort(404)
    return render_template("product.html", item=item)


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

    ok, message, new_stock = inventory.purchase(item_id, quantity, user_id=user["user_id"])
    status = 200 if ok else 409
    if message == "Item not found.":
        status = 404
    return jsonify(ok=ok, message=message, stock=new_stock), status


@app.route("/api/stock/<int:item_id>")
def stock(item_id):
    item = inventory.get_item(item_id)
    if item is None:
        return jsonify(ok=False, message="Item not found."), 404
    return jsonify(ok=True, stock=item["stock"])


if __name__ == "__main__":
    app.run(debug=True)
