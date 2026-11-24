"""Fetch a small sample of D4D Online products for a few search terms.

One page load (for the CSRF token) plus ONE request per search term.
Hard cap of 50 items per term so this never crawls the whole catalogue.

Usage:  python d4d_sample.py rice iphone --limit 20
"""
import argparse
import csv
import json
import re
import time
from pathlib import Path

import requests

BASE = "https://d4donline.com"
PRODUCTS_PAGE = f"{BASE}/en/qatar/doha/products"
SEARCH_URL = f"{BASE}/products/search"
CDN = "https://cdn.d4donline.com/"
MAX_LIMIT = 50
OUT_DIR = Path(__file__).resolve().parent / "sample_data"

FIELDS = [
    "search", "description", "brand", "store", "price", "was_price",
    "discount_pct", "validity", "valid_from", "valid_to", "category_id",
    "main_category_id", "branches", "image", "url",
    "idoffer_special", "idcompany", "idoffer_company",
]


def first(item, *keys):
    for k in keys:
        if item.get(k) not in (None, ""):
            return item[k]
    return ""


def to_row(term, it):
    price, was = first(it, "price"), first(it, "was_price")
    disc = ""
    try:
        p, w = float(price), float(was)
        if w > p > 0:
            disc = round((w - p) / w * 100, 1)
    except (TypeError, ValueError):
        pass
    img = first(it, "image_url", "thumb_url")
    url = first(it, "url")
    branches = it.get("company_branch") or []
    if isinstance(branches, list):
        branches = "; ".join(branches)
    return {
        "search": term,
        # No clean name field: description is OCR'd flyer text (Arabic + English)
        "description": " ".join(str(first(it, "description")).split()),
        "brand": first(it, "brand_taq"),
        "store": first(it, "text_footer_en"),
        "price": price,
        "was_price": was if was and float(was or 0) > 0 else "",
        "discount_pct": disc,
        "validity": first(it, "text_header_en"),
        "valid_from": first(it, "valid_from"),
        "valid_to": first(it, "valid_to"),
        "category_id": first(it, "idproduct_category"),
        "main_category_id": first(it, "idproduct_main_category"),
        "branches": branches,
        "image": img if not img or img.startswith("http") else CDN + img.lstrip("/"),
        "url": url if not url or url.startswith("http") else BASE + url,
        "idoffer_special": first(it, "idoffer_special"),
        "idcompany": first(it, "idcompany"),
        "idoffer_company": first(it, "idoffer_company"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("terms", nargs="+", help="search terms, e.g. rice iphone")
    ap.add_argument("--limit", type=int, default=20)
    args = ap.parse_args()
    limit = max(1, min(args.limit, MAX_LIMIT))

    s = requests.Session()
    s.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/130 Safari/537.36"
    )
    html = s.get(PRODUCTS_PAGE, timeout=30).text
    token = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)

    OUT_DIR.mkdir(exist_ok=True)
    rows = []
    for i, term in enumerate(args.terms):
        if i:
            time.sleep(2)
        r = s.post(SEARCH_URL, timeout=30, data={
            "search": term, "offset": 0, "limit": limit, "country": "QADH",
            "category": "", "get_brands": "true", "get_models": "true",
            "get_names": "true", "_csrf-frontend": token,
        })
        r.raise_for_status()
        data = r.json()
        items = data.get("items") or []
        (OUT_DIR / f"raw_{term}.json").write_text(
            json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        rows += [to_row(term, it) for it in items]
        print(f"{term!r}: {len(items)} items")

    out = OUT_DIR / "products_sample.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"Saved {len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()
