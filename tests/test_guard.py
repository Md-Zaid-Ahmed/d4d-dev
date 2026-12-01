from app.guard import check, price_numbers
from app.turn import Turn


def make_turn(**row):
    t = Turn()
    base = {"id": "1", "price": 18.75, "was_price": 24.75, "discount_pct": 24.2}
    base.update(row)
    t.rows["1"] = base
    return t


def test_ignores_sizes_models():
    assert price_numbers("Taj rice 5kg and iPhone 16 128GB, 2L milk") == []


def test_ignores_dates_counts_versions():
    assert price_numbers("3 stores, 24th November, version 1.2.3, on 24.11.2026") == []


def test_ignores_decimal_with_unit():
    assert price_numbers("Milk 1.25L and 2.50 kg rice") == []


def test_catches_invented():
    assert check("only 17.50 QAR", make_turn()) is False


def test_allows_known():
    assert check("QAR 18.75 (was 24.75, 24% off)", make_turn()) is True


def test_percent_checked_only_against_discount():
    # 18.75 is a price, not a discount
    assert check("18.75% off", make_turn()) is False
    # 24 is not a price
    assert check("QAR 24", make_turn()) is False
    assert check("25% off", make_turn()) is False  # 0.8 away


def test_allows_totals():
    t = Turn()
    t.totals.append({"total": 38.75})
    assert check("total QAR 38.75", t) is True
    assert check("total QAR 38.00", t) is False


def test_arabic_digits():
    assert price_numbers("١٨٫٧٥ ر.ق") == [18.75]
    assert price_numbers("ر.ق ٢٠") == [20.0]
    assert price_numbers("خصم ٢٤٪") == [24.0]
    assert price_numbers("١٬٤٩٩٫٥٠ ر.ق") == [1499.5]
    assert check("السعر ١٨٫٧٥ ر.ق", make_turn()) is True


def test_integer_with_currency_is_price():
    t = make_turn(price=20.0, was_price=None, discount_pct=None)
    assert price_numbers("QAR 20 and 5kg") == [20.0]
    assert price_numbers("20 QR") == [20.0]
    assert check("QAR 20 for 5kg", t) is True
    assert check("QAR 21 for 5kg", t) is False


def test_fewer_decimals_than_stored():
    t = make_turn(price=20.0)
    assert check("QAR 20", t) is True
    assert check("QAR 20.0", t) is True  # one decimal, currency adjacent
    assert check("QAR 20.00", t) is True


def test_western_thousands():
    assert price_numbers("QAR 1,499.00") == [1499.0]
    t = make_turn(price=1499.0)
    assert check("QAR 1,499.00 or QAR 1,499", t) is True


def test_percent_variants():
    assert price_numbers("24 %") == [24.0]
    assert price_numbers("24.5%") == [24.5]


def test_missing_values_and_no_numbers():
    t = Turn()
    t.rows["1"] = {"price": 10.0, "was_price": None, "discount_pct": None}
    assert check("Nothing priced here, 5kg", t) is True
    assert check("QAR 10.00", t) is True
    assert check("20% off", t) is False


def test_tolerance():
    assert check("QAR 18.75", make_turn(price=18.754)) is True


def test_spaced_single_letter_not_a_unit():
    assert check("18.75 x 2", Turn()) is False
    assert check("2.50 x 3", Turn()) is False
    assert price_numbers("18.75 m") == [18.75]
    assert price_numbers("1.25L and 5x and 2.50 kg") == []


def test_malformed_currency_adjacent_fails_closed():
    t = make_turn()
    assert check("only 12,5 QAR", t) is False
    assert check("QAR 1,49", t) is False
    assert check("1,50 QR", t) is False
    assert check("QAR 18.75", t) is True


def test_currency_forms():
    assert price_numbers("QR18.75") == [18.75]
    assert price_numbers("18.75ر.ق") == [18.75]
    assert price_numbers("18.75 ر.ق") == [18.75]


def test_failures_returns_offending_values():
    from app.guard import failures
    assert failures("QAR 18.75 and 17.50 QAR, 25% off", make_turn()) == [(17.5, False), (25.0, True)]
    assert failures("QAR 18.75", make_turn()) == []


def test_arabic_units_exempt():
    for t in ["دجاج سيارا 1.100 كغ", "١٫١٠٠ كجم", "1.25 كيلو", "1.250 لتر", "2.500غم", "1.100 قطعة"]:
        assert price_numbers(t) == [], t
    assert price_numbers("٨٫٧٥ ريال") == [8.75]
