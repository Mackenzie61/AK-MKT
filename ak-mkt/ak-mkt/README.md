# AK MKT

Class project marketplace (Marketplace Gurus). Python/Flask backend, HTML/CSS/JavaScript frontend, PostgreSQL planned.

## Run it

```
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 in a browser.

## Layout

| File | Job |
|---|---|
| `app.py` | Flask routes only (catalog, product page, buy and stock endpoints) |
| `inventory.py` | Inventory data and purchase logic. Placeholder in-memory data for now |
| `templates/` | HTML pages (Jinja2). `base.html` is the shared layout |
| `static/style.css` | Styling |
| `static/product.js` | Buy button: sends the purchase to Flask, updates stock without a reload |

## Next step: PostgreSQL

`inventory.py` is the only file that touches data. When PostgreSQL is ready, keep the three
function names (`list_items`, `get_item`, `purchase`) and replace their bodies with SQL.
`purchase()` should check and decrement stock inside one transaction so two buyers cannot
both take the last unit. The `threading.Lock` in the placeholder version is only a stand-in
for that.
