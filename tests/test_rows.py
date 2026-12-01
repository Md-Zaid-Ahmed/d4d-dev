import json
from datetime import datetime, timedelta
from pathlib import Path

from app.rows import is_live, parse_offers_html, to_row

FIX = Path(__file__).parent / "fixtures"


def _rice():
    return json.loads((FIX / "raw_rice.json").read_text(encoding="utf-8"))


def test_to_row_maps_fields():
    row = to_row(_rice()[0])
    assert row["id"] == "101592926"
    assert row["store"] == "Retail Mart"
    assert row["price"] == 20.0
    assert row["was_price"] is None
    assert row["discount_pct"] is None
    assert row["image"].startswith("https://cdn.d4donline.com/u/a/")
    assert isinstance(row["branches"], list) and "Mesaieed" in row["branches"]
    assert "\n" not in row["description"]


def test_to_row_discount():
    item = next(i for i in _rice() if i["text_footer_en"] == "Paris Hypermarket"
                and float(i["was_price"]) == 24.75)
    row = to_row(item)
    assert row["was_price"] == 24.75
    assert row["discount_pct"] == 24.2


def test_is_live_filters():
    now = datetime(2026, 11, 24, 12, 0, 0)
    fmt = "%Y-%m-%d %H:%M:%S"
    base = to_row(_rice()[0])
    live = dict(base, price=5.0, valid_to=(now + timedelta(hours=1)).strftime(fmt))
    assert is_live(live, now)
    assert not is_live(dict(live, price=0.0), now)
    assert not is_live(dict(live, valid_to=(now - timedelta(hours=1)).strftime(fmt)), now)


def test_parse_offers_html():
    flyers = parse_offers_html((FIX / "offers.html").read_text(encoding="utf-8"))
    assert len(flyers) >= 100
    for f in flyers:
        assert f["store"]
        assert "/offers/" in f["url"]
        assert f["id"].isdigit()
        assert f["ends_at"] and f["ends_at"].endswith("Z")
    assert sum(1 for f in flyers if f["pages"]) > 50
    assert all(f["thumb"].startswith("https://cdn.d4donline.com/u/o/cp/") for f in flyers[:20])
