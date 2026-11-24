"""Price guard: every price-like number in a reply must be backed by tool data."""
import re

_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬٪",
    "01234567890123456789.,%",
)
# Raw numeric token: digits with embedded . or , (greedy, ends on a digit so
# sentence punctuation is excluded). Validated afterwards so dates/versions drop out.
_TOKEN = re.compile(r"\d(?:[\d.,]*\d)?")
_VALID = re.compile(r"^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?$")
_CUR = r"(?:QAR|QR|ر\s?\.\s?ق|ريال)"
_CUR_BEFORE = re.compile(r"(?<![A-Za-z])" + _CUR + r"\s*$", re.I)
_CUR_AFTER = re.compile(r"^\s*" + _CUR + r"(?![A-Za-z])", re.I)
_PCT_AFTER = re.compile(r"^\s*%")
_UNIT_AFTER = re.compile(
    r"^\s*(?:kg|kgs|g|gm|mg|l|ltr|ltrs|litre|liter|ml|oz|lb|lbs|gb|tb|mb|cm|mm|m|"
    r"inch|ft|w|kw|v|mah|hz|ghz|pcs|pc|pack|x)(?![A-Za-z])",
    re.I,
)
_PRICE_TOL = 0.01 + 1e-9
_PCT_TOL = 0.5 + 1e-9


def _extract(text: str) -> list[tuple[float, bool]]:
    """Return (value, is_percent) for each price-like number."""
    text = text.translate(_DIGITS)
    out = []
    for m in _TOKEN.finditer(text):
        v = _VALID.match(m.group())
        if not v:
            continue
        value = float(m.group().replace(",", ""))
        before, after = text[: m.start()], text[m.end():]
        if _PCT_AFTER.match(after):
            out.append((value, True))
            continue
        decimals = len(v.group(1) or "")
        has_cur = bool(_CUR_BEFORE.search(before) or _CUR_AFTER.match(after))
        if has_cur:
            out.append((value, False))
        elif decimals in (2, 3) and not _UNIT_AFTER.match(after):
            out.append((value, False))
    return out


def price_numbers(text: str) -> list[float]:
    return [v for v, _ in _extract(text)]


def check(text: str, turn) -> bool:
    prices, pcts = [], []
    for row in turn.rows.values():
        prices += [row.get("price"), row.get("was_price")]
        pcts.append(row.get("discount_pct"))
    prices += [t.get("total") for t in turn.totals]
    prices = [p for p in prices if p is not None]
    pcts = [p for p in pcts if p is not None]
    for value, is_pct in _extract(text):
        pool, tol = (pcts, _PCT_TOL) if is_pct else (prices, _PRICE_TOL)
        if not any(abs(value - a) <= tol for a in pool):
            return False
    return True
