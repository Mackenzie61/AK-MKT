"""Admin inventory pages: list, add, edit and delete items. Administrators only."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import inventory
from auth import admin_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

MAX_STOCK = 1_000_000
MAX_PRICE = Decimal("99999999.99")  # the most a NUMERIC(10, 2) column can hold


def _parse_form(form, categories):
    """Check the item form. Returns (values, errors, parsed).

    `values` is always filled in so the form can be shown again with what the admin typed.
    `parsed` is the ready-to-save tuple, or None if there were errors.
    """
    values = {
        "name": form.get("name", "").strip(),
        "description": form.get("description", "").strip(),
        "category_id": form.get("category_id", "").strip(),
        "keywords": form.get("keywords", "").strip(),
        "image": form.get("image", "").strip(),
        "price": form.get("price", "").strip(),
        "stock": form.get("stock", "").strip(),
    }
    errors = []

    if not values["name"] or len(values["name"]) > 500:
        errors.append("Name is required (up to 500 characters).")
    if len(values["description"]) > 2000:
        errors.append("Description can be at most 2000 characters.")
    if len(values["keywords"]) > 500:
        errors.append("Keywords can be at most 500 characters.")

    category_id = None
    try:
        category_id = int(values["category_id"])
        if category_id not in {c["id"] for c in categories}:
            raise ValueError
    except ValueError:
        category_id = None
        errors.append("Choose a category from the list.")

    image = values["image"] or None
    if image and (len(image) > 1000 or not image.lower().startswith(("http://", "https://"))):
        image = None
        errors.append("Image must be a web address starting with http:// or https://, or left blank.")

    price = None
    try:
        price = Decimal(values["price"])
        if not price.is_finite() or price < 0 or price > MAX_PRICE:
            raise InvalidOperation
        price = price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        price = None
        errors.append("Price must be a number of 0 or more, like 12.99.")

    stock = None
    try:
        stock = int(values["stock"])
        if not 0 <= stock <= MAX_STOCK:
            raise ValueError
    except ValueError:
        stock = None
        errors.append(f"Stock must be a whole number from 0 to {MAX_STOCK:,}.")

    if errors:
        return values, errors, None
    return values, [], (values["name"], values["description"], category_id,
                        values["keywords"], image, price, stock)


@admin_bp.route("/items")
@admin_required
def item_list():
    query = request.args.get("q", "")
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = 1
    result = inventory.search_items(query, page, per_page=50)
    return render_template("admin_items.html", items=result["items"], query=query, page=result["page"],
                           pages=result["pages"], total=result["total"])


@admin_bp.route("/items/new", methods=["GET", "POST"])
@admin_required
def item_new():
    categories = inventory.list_categories()
    if request.method == "GET":
        return render_template("admin_item_form.html", mode="new", categories=categories,
                               values={"price": "", "stock": "0"})
    values, errors, parsed = _parse_form(request.form, categories)
    if errors:
        return render_template("admin_item_form.html", mode="new", values=values, errors=errors,
                               categories=categories), 400
    inventory.create_item(*parsed)
    flash(f"Added {values['name']}.")
    return redirect(url_for("admin.item_list"))


@admin_bp.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
@admin_required
def item_edit(item_id):
    item = inventory.get_item(item_id)
    if item is None:
        abort(404)
    categories = inventory.list_categories()
    if request.method == "GET":
        values = {"name": item["name"], "description": item["description"],
                  "category_id": str(item["category_id"]), "keywords": item["keywords"],
                  "image": item["image"] or "", "price": f"{item['price']:.2f}",
                  "stock": str(item["stock"])}
        return render_template("admin_item_form.html", mode="edit", item=item, values=values,
                               categories=categories)
    values, errors, parsed = _parse_form(request.form, categories)
    if errors:
        return render_template("admin_item_form.html", mode="edit", item=item, values=values,
                               errors=errors, categories=categories), 400
    if not inventory.update_item(item_id, *parsed):
        abort(404)
    flash(f"Saved changes to {values['name']}.")
    return redirect(url_for("admin.item_list"))


@admin_bp.route("/items/<int:item_id>/delete", methods=["POST"])
@admin_required
def item_delete(item_id):
    ok, message = inventory.delete_item(item_id)
    flash(message, "success" if ok else "error")
    return redirect(url_for("admin.item_list"))
