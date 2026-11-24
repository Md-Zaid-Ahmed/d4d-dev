import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.cache import Cache
from app.d4d_client import D4DError
from app.tools import make_tools
from app.turn import Turn

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


class FakeClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.search_calls = 0
        self.offers_calls = 0

    def search(self, query):
        self.search_calls += 1
        if self.fail:
            raise D4DError("down")
        return json.loads((FIX / "raw_rice.json").read_text(encoding="utf-8"))

    def offers_html(self):
        self.offers_calls += 1
        if self.fail:
            raise D4DError("down")
        return (FIX / "offers.html").read_text(encoding="utf-8")


def setup(tmp_path, client=None):
    turn, cache = Turn(), Cache(str(tmp_path / "c.db"))
    client = client or FakeClient()
    tools = {t.name: t for t in make_tools(turn, cache, client, now=lambda: NOW)}
    return turn, cache, client, tools


def run(tools, name, **kw):
    return json.loads(tools[name].call(kw))


def test_tool_names(tmp_path):
    assert set(setup(tmp_path)[3]) == {"search_d4d", "list_offers"}


def test_search_sorted_and_filtered(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    out = run(tools, "search_d4d", query="rice")
    assert out and len(out) <= 50
    prices = [o["price"] for o in out]
    assert prices == sorted(prices) and all(p > 0 for p in prices)
    assert all(o["id"] in turn.rows for o in out)
    assert set(out[0]) == {"id", "product", "store", "price", "was_price",
                           "discount_pct", "validity", "branches"}
    assert turn.searches == ["rice"]


def test_search_uses_cache(tmp_path):
    _, _, client, tools = setup(tmp_path)
    run(tools, "search_d4d", query="rice")
    run(tools, "search_d4d", query="Rice")
    assert client.search_calls == 1


def test_search_stale_on_error(tmp_path):
    turn, cache, _, tools = setup(tmp_path)
    first = run(tools, "search_d4d", query="rice")
    import app.cache as cm
    t = cm._now()
    orig = cm._now
    cm._now = lambda: t + 7 * 3600
    try:
        tools2 = {x.name: x for x in make_tools(Turn(), cache, FakeClient(fail=True), now=lambda: NOW)}
        assert run(tools2, "search_d4d", query="rice") == first
    finally:
        cm._now = orig


def test_search_error_no_cache(tmp_path):
    _, _, _, tools = setup(tmp_path, FakeClient(fail=True))
    assert run(tools, "search_d4d", query="rice") == {"error": "D4D unavailable"}


def test_search_empty(tmp_path):
    class Empty(FakeClient):
        def search(self, q):
            return []
    _, _, _, tools = setup(tmp_path, Empty())
    assert run(tools, "search_d4d", query="zzz") == {"result": "no offers found"}


def test_on_search_called(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    seen = []
    turn.on_search = seen.append
    run(tools, "search_d4d", query="rice")
    assert seen == ["rice"]


def test_list_offers_store_filter(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    out = run(tools, "list_offers", store="lulu")
    assert out and all("lulu" in f["store"].lower() for f in out)
    assert all(f["id"] in turn.flyers for f in out)


def test_list_offers_ending_today(tmp_path):
    _, _, _, tools = setup(tmp_path)
    today = run(tools, "list_offers", ending_within_days=0)
    assert today and all(f["ends_at"] < "2026-11-24T21:00:00Z" for f in today)
    nxt = run(tools, "list_offers", ending_within_days=1)
    assert len(nxt) > len(today)
    assert all(f["ends_at"] < "2026-11-25T21:00:00Z" for f in nxt)
    everything = run(tools, "list_offers")
    assert len(everything) >= len(nxt)


def test_list_offers_error_no_cache(tmp_path):
    _, _, _, tools = setup(tmp_path, FakeClient(fail=True))
    assert run(tools, "list_offers") == {"error": "D4D unavailable"}
