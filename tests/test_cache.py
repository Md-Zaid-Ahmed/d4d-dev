from app import cache as cache_mod
from app.cache import Cache

ROWS = [{"id": "1", "name": "ليمون"}, {"id": "2", "name": "Rice"}]


def make(tmp_path):
    return Cache(str(tmp_path / "c.db"))


def test_put_get_fresh(tmp_path):
    c = make(tmp_path)
    assert c.get_search("x") is None
    c.put_search("x", ROWS)
    assert c.get_search("x") == (ROWS, True)
    assert c.get_offers() is None
    c.put_offers([{"id": "f1"}])
    assert c.get_offers() == ([{"id": "f1"}], True)


def test_stale_still_returned(tmp_path, monkeypatch):
    c = make(tmp_path)
    c.put_search("x", ROWS)
    c.put_offers([{"id": "f1"}])
    t = cache_mod._now()
    monkeypatch.setattr(cache_mod, "_now", lambda: t + 7 * 3600)
    assert c.get_search("x") == (ROWS, False)
    assert c.get_offers() == ([{"id": "f1"}], False)


def test_key_normalised_and_unicode(tmp_path):
    c = make(tmp_path)
    c.put_search("ليمون ", ROWS)
    assert c.get_search("ليمون")[0] == ROWS
    c.put_search("Rice", ROWS)
    assert c.get_search("rice") is not None


def test_row_lookup_by_id(tmp_path):
    c = make(tmp_path)
    c.put_search("x", ROWS)
    assert c.row("2") == ROWS[1]
    assert c.row("nope") is None
