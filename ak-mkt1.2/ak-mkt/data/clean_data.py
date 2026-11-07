import pandas as pd
import numpy as np

PER_CAT = 80
TOTAL = 20000

# 1. Load only the columns you need (saves memory on a huge file)
keep = ["asin", "title", "imgUrl", "price", "category_id"]
df = pd.read_csv("products.csv", usecols=keep)    # add sep="\t" if your file is tab-separated
cats = pd.read_csv("categories.csv")              # columns: id, category_name

# 2. Clean
df = df[df["category_id"].isin(cats["id"])]       # only categories that exist
df = df.dropna(subset=["asin", "title", "price", "category_id"])
df = df[df["price"] > 0]                          # price 0 usually means "no price"
df = df.drop_duplicates(subset="asin")

# 3. Shuffle once, then take up to PER_CAT from each category
df = df.sample(frac=1, random_state=42)
picked = df.groupby("category_id").head(PER_CAT)

# 4. Top up toward TOTAL using random leftover rows (covers small categories)
if len(picked) < TOTAL:
    leftovers = df.drop(picked.index)
    picked = pd.concat([picked, leftovers.head(TOTAL - len(picked))])

# 5. Shape it to match the table
picked = picked.rename(columns={"title": "name", "imgUrl": "img_url"})
picked["stock_quantity"] = np.random.default_rng(42).integers(5, 101, size=len(picked))
picked["category_id"] = picked["category_id"].astype(int)
picked = picked[["asin", "name", "img_url", "price", "category_id", "stock_quantity"]]

picked.to_csv("products_clean.csv", index=False)
print(len(picked), "rows,", picked["category_id"].nunique(), "categories")