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
# Unit suffixes exempt a bare 2-3 decimal number only when attached directly
# ("1.25L", "5x"); multi-letter units may follow one space ("2.50 kg").
_UNIT_ATTACHED = re.compile(
    r"^(?:kg|kgs|g|gm|mg|l|ltr|ltrs|litre|liter|ml|oz|lb|lbs|gb|tb|mb|cm|mm|m|"
    r"inch|ft|w|kw|v|mah|hz|ghz|pcs|pc|pack|x)(?![A-Za-z])",
    re.I,
)
_UNIT_SPACED = re.compile(
    r"^ (?:kg|kgs|gm|mg|ltr|ltrs|litre|liter|ml|oz|lb|lbs|gb|tb|mb|cm|mm|"
    r"inch|mah|hz|ghz|pcs|pack)(?![A-Za-z])",
    re.I,
)
_AR_UNITS = "كغ|كجم|كيلوغرام|كيلو|غم|غرام|غ|جم|جرام|لتر|مل|قطعة|قطع|حبة"
_UNIT_AR = re.compile(r"^ ?(?:" + _AR_UNITS + r")(?![؀-ۿ])")
_PRICE_TOL = 0.01 + 1e-9
_PCT_TOL = 0.5 + 1e-9


def _extract(text: str) -> list[tuple[float, bool]]:
    """Return (value, is_percent) for each price-like number."""
    text = text.translate(_DIGITS)
    out = []
    for m in _TOKEN.finditer(text):
        v = _VALID.match(m.group())
        before, after = text[: m.start()], text[m.end():]
        has_cur = bool(_CUR_BEFORE.search(before) or _CUR_AFTER.match(after))
        if not v:
            if has_cur:  # malformed price ("12,5 QAR"): fail closed via NaN
                out.append((float("nan"), False))
            continue
        value = float(m.group().replace(",", ""))
        if _PCT_AFTER.match(after):
            out.append((value, True))
            continue
        decimals = len(v.group(1) or "")
        if has_cur:
            out.append((value, False))
        elif decimals in (2, 3) and not (_UNIT_ATTACHED.match(after) or _UNIT_SPACED.match(after) or _UNIT_AR.match(after)):
            out.append((value, False))
    return out


def price_numbers(text: str) -> list[float]:
    return [v for v, _ in _extract(text)]


def failures(text: str, turn) -> list[tuple[float, bool]]:
    """Return (value, is_pct) for each number in text not backed by tool data."""
    prices, pcts = [], []
    for row in turn.rows.values():
        prices += [row.get("price"), row.get("was_price")]
        pcts.append(row.get("discount_pct"))
    prices += [t.get("total") for t in turn.totals]
    prices = [p for p in prices if p is not None]
    pcts = [p for p in pcts if p is not None]
    bad = []
    for value, is_pct in _extract(text):
        pool, tol = (pcts, _PCT_TOL) if is_pct else (prices, _PRICE_TOL)
        if not any(abs(value - a) <= tol for a in pool):
            bad.append((value, is_pct))
    return bad


def check(text: str, turn) -> bool:
    return not failures(text, turn)
