"""AK MKT: Flask routes. Business logic lives in inventory.py and accounts.py."""

import os
import secrets

from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

import inventory
from admin import admin_bp
from auth import auth_bp, current_user, login_required

app = Flask(__name__)
app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)

# Signs the login cookie. Set SECRET_KEY in .env so logins survive a server restart.
# Without it, a random key is made each time the server starts and everyone is logged out.
_secret = os.environ.get("SECRET_KEY")
if not _secret:
    _secret = secrets.token_hex(32)
    print("NOTE: SECRET_KEY is not set in .env, so logins reset whenever the server restarts.")
app.config["SECRET_KEY"] = _secret
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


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


@app.route("/")
def home():
    suggestions = inventory.suggest_items(limit=4)
    return render_template("home.html", suggestions=suggestions)


@app.route("/items")
def catalog():
    query = request.args.get("q", "")
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = 1
    result = inventory.search_items(query, page)
    return render_template("catalog.html", items=result["items"], query=query, page=result["page"],
                           pages=result["pages"], total=result["total"])


@app.route("/item/<int:item_id>")
def product(item_id):
    item = inventory.get_item(item_id)
    if item is None:
        abort(404)
    return render_template("product.html", item=item)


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
    app.run(debug=True)
