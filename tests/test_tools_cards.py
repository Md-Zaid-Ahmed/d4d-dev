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


def test_malformed_input_never_raises(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    seed(turn)
    so, sf, bt = tools["show_offers"], tools["show_flyers"], tools["basket_total"]
    assert so.func([{"display_name": "x"}, {"id": 99, "display_name": "x"}, None, 5]) == "shown 0"
    assert so.func(5) == "shown 0"
    assert so.func("123") == "shown 0"
    assert sf.func(5) == "shown 0"
    assert sf.func("f1") == "shown 0"
    assert json.loads(bt.func(5)) == []
    out = json.loads(bt.func([{"store": "A", "ids": 5}, {"store": "A", "ids": "123"},
                                          {"ids": ["1"]}, 7, None]))
    assert out == [] and turn.cards == [] and turn.flyer_cards == [] and turn.totals == []


def test_basket_total_replaces_totals(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    seed(turn)
    for _ in range(2):
        tools["basket_total"].call({"baskets": [{"store": "A", "ids": ["1"]}]})
    assert len(turn.totals) == 1


def test_show_offers_capped_at_six(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    for i in range(10):
        turn.rows[str(i)] = {"id": str(i), "price": 1.0, "store": "A", "description": "x"}
    items = [{"id": str(i), "display_name": "n"} for i in range(10)]
    out = tools["show_offers"].call({"items": items})
    assert out.startswith("shown 6")
    assert len(turn.cards) == 6
    assert tools["show_offers"].call({"items": items}).startswith("shown 0")
    assert len(turn.cards) == 6


def test_show_flyers_capped_at_six(tmp_path):
    turn, _, _, tools = setup(tmp_path)
    for i in range(10):
        turn.flyers[f"f{i}"] = {"id": f"f{i}", "store": "A"}
    out = tools["show_flyers"].call({"ids": [f"f{i}" for i in range(10)]})
    assert out.startswith("shown 6")
    assert len(turn.flyer_cards) == 6
