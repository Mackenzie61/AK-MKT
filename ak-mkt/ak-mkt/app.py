"""AK MKT: Flask routes. Business logic lives in inventory.py."""

from flask import Flask, abort, jsonify, render_template, request

import inventory

app = Flask(__name__)


@app.route("/")
def home():
    suggestions = inventory.suggest_items(limit=4)
    return render_template("home.html", suggestions=suggestions)


@app.route("/items")
def catalog():
    query = request.args.get("q", "")
    items = inventory.list_items(query)
    return render_template("catalog.html", items=items, query=query)


@app.route("/item/<int:item_id>")
def product(item_id):
    item = inventory.get_item(item_id)
    if item is None:
        abort(404)
    return render_template("product.html", item=item)


@app.route("/api/buy/<int:item_id>", methods=["POST"])
def buy(item_id):
    data = request.get_json(silent=True) or {}
    try:
        quantity = int(data.get("quantity", 1))
    except (TypeError, ValueError):
        return jsonify(ok=False, message="Quantity must be a whole number."), 400

    ok, message, new_stock = inventory.purchase(item_id, quantity)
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
