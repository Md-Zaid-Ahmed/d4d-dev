"""Parsing of D4D Online data: search items -> offer rows, offers page -> flyers."""
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

BASE = "https://d4donline.com"
CDN = "https://cdn.d4donline.com/"


def _first(item: dict, *keys):
    for k in keys:
        if item.get(k) not in (None, ""):
            return item[k]
    return ""


def _float(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _abs(u: str, prefix: str) -> str:
    return u if not u or u.startswith("http") else prefix + u.lstrip("/")


def to_row(raw: dict) -> dict:
    price = _float(raw.get("price"))
    was = _float(raw.get("was_price"))
    disc = round((was - price) / was * 100, 1) if was > price > 0 else None
    branches = raw.get("company_branch") or []
    if not isinstance(branches, list):
        branches = [str(branches)]
    return {
        "id": str(raw.get("idoffer_special", "")),
        # OCR'd flyer text (Arabic + English); whitespace-collapsed
        "description": " ".join(str(_first(raw, "description")).split()),
        "store": _first(raw, "text_footer_en"),
        "price": price,
        "was_price": was if was > 0 else None,
        "discount_pct": disc,
        "validity": _first(raw, "text_header_en"),
        "valid_to": _first(raw, "valid_to"),
        "branches": [str(b) for b in branches],
        "image": _abs(_first(raw, "image_url", "thumb_url"), CDN),
        "url": _abs(_first(raw, "url"), BASE + "/"),
        "category_id": _first(raw, "idproduct_category"),
    }


def is_live(row: dict, now_utc: datetime) -> bool:
    if row["price"] <= 0:
        return False
    try:
        valid_to = datetime.strptime(row["valid_to"], "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return False
    if now_utc.tzinfo is not None:
        valid_to = valid_to.replace(tzinfo=timezone.utc)
    return valid_to >= now_utc


_OFFER_ID = re.compile(r"/offers/[^/]+/(\d+)(?:/|$|\?)")
_TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_PAGES = re.compile(r"\+?(\d+)\s*Pages", re.I)


def parse_offers_html(html: str) -> list[dict]:
    """Flyer cards are `a.book-cover`: store in h2.client-name, title in p.book-name,
    page count in div.page-count, thumbnail in img.banner_offer."""
    soup = BeautifulSoup(html, "html.parser")
    flyers = []
    for a in soup.select("a.book-cover"):
        href = a.get("href", "")
        m = _OFFER_ID.search(href)
        if not m:
            continue
        ts = _TS.search(a.get("title", ""))
        store = a.select_one("h2.client-name")
        name = a.select_one("p.book-name")
        pages = a.select_one("div.page-count")
        pm = _PAGES.search(pages.get_text(" ", strip=True)) if pages else None
        img = a.select_one("img.banner_offer")
        flyers.append({
            "id": m.group(1),
            "store": " ".join(store.get_text().split()) if store else "",
            "title": " ".join(name.get_text().split()) if name else "",
            "ends_at": ts.group(0) if ts else None,
            "pages": int(pm.group(1)) if pm else None,
            "thumb": img.get("src", "") if img else "",
            "url": _abs(href, BASE + "/"),
        })
    return flyers
