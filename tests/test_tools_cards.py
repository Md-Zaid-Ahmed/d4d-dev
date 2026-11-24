import json

from tests.test_tools_data import setup


def seed(turn):
    turn.rows["1"] = {"id": "1", "price": 20.0, "store": "A", "description": "x"}
    turn.rows["2"] = {"id": "2", "price": 18.75, "store": "A", "description": "y"}
    turn.rows["3"] = {"id": "3", "price": 5.0, "store": "B", "description": "z"}


def test_show_offers_uses_row_prices(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    seed(turn)
    out = tools["show_offers"].call({"items": [{"id": "1", "display_name": "Rice 5kg 99"}]})
    assert out == "shown 1"
    assert turn.cards[0]["price"] == 20.0
    assert turn.cards[0]["display_name"] == "Rice 5kg 99"


def test_show_offers_skips_unknown_and_duplicates(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    seed(turn)
    items = [{"id": "nope", "display_name": "n"}, {"id": "1", "display_name": "a"}]
    assert tools["show_offers"].call({"items": items}) == "shown 1"
    assert tools["show_offers"].call({"items": items}) == "shown 0"
    assert len(turn.cards) == 1


def test_show_flyers(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    turn.flyers["f1"] = {"id": "f1", "store": "X"}
    assert tools["show_flyers"].call({"ids": ["f1", "zz", "f1"]}) == "shown 1"
    assert tools["show_flyers"].call({"ids": ["f1"]}) == "shown 0"
    assert turn.flyer_cards == [{"id": "f1", "store": "X"}]


def test_basket_total_sums(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    seed(turn)
    out = json.loads(tools["basket_total"].call({"baskets": [
        {"store": "A", "ids": ["1", "2", "missing"]},
        {"store": "B", "ids": ["3"]},
        {"store": "C", "ids": ["x"]},
    ]}))
    assert [o["store"] for o in out] == ["C", "B", "A"]
    a = out[2]
    assert a["total"] == 38.75 and a["found"] == 2 and a["ids"] == ["1", "2"]
    assert out[0]["total"] == 0.0 and out[0]["found"] == 0
    assert len(turn.totals) == 3
