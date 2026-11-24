"""Claude tools. make_tools closes over per-turn state, cache and D4D client."""
import json
from datetime import datetime, timedelta, timezone

from anthropic import beta_tool

from .config import settings
from .d4d_client import D4DError
from .rows import is_live, parse_offers_html, to_row

DOHA = timedelta(hours=3)


def _utcnow():
    return datetime.now(timezone.utc)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _slim(r: dict) -> dict:
    return {"id": r["id"], "product": (r.get("description") or "")[:160],
            "store": r["store"], "price": r["price"], "was_price": r["was_price"],
            "discount_pct": r["discount_pct"], "validity": r["validity"],
            "branches": (r.get("branches") or [])[:3]}


def _end_of_doha_day(now_utc: datetime, days: int) -> str:
    """ISO UTC string of the end of the Nth Doha day after today."""
    doha = now_utc.astimezone(timezone(DOHA))
    end = (doha + timedelta(days=days + 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _good_rows(raw_items, t):
    """Convert raw items to live rows, skipping malformed ones."""
    out = []
    for x in raw_items or []:
        try:
            r = to_row(x)
            if is_live(r, t):
                out.append(r)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return out


def _safe_live(r, t) -> bool:
    try:
        return is_live(r, t)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def make_tools(turn, cache, client, now=None):
    now = now or _utcnow

    @beta_tool
    def search_d4d(query: str) -> str:
        """Search current D4D Online offers in Doha, Qatar by product keyword.

        Returns up to 50 live offers as JSON, cheapest first, each with id,
        product, store, price (QAR), was_price, discount_pct, validity and the
        first branches. Returns {"result": "no offers found"} if nothing matches.

        Args:
            query: Short product keyword in English, e.g. "lemon", "basmati rice".
        """
        q = query.strip()
        if turn.on_search:
            turn.on_search(q)
        turn.searches.append(q)
        hit = cache.get_search(q)
        rows = None
        if hit and hit[1]:
            rows = hit[0]
        else:
            try:
                rows = _good_rows(client.search(q), now())
                cache.put_search(q, rows)
            except D4DError:
                if not hit:
                    return _dump({"error": "D4D unavailable"})
                rows = hit[0]
        t = now()
        rows = [r for r in rows if _safe_live(r, t)]
        if not rows:
            return _dump({"result": "no offers found"})
        rows = sorted(rows, key=lambda r: r["price"])[:settings.SEARCH_LIMIT]
        for r in rows:
            turn.rows[r["id"]] = r
        return _dump([_slim(r) for r in rows])

    @beta_tool
    def list_offers(store: str | None = None, ending_within_days: int | None = None) -> str:
        """List current D4D flyers (weekly offer catalogues) in Doha.

        Returns JSON flyers with id, store, title, ends_at (UTC), pages and url.
        Flyers that have already ended are excluded.

        Args:
            store: Optional store name filter, case-insensitive substring, e.g. "lulu".
            ending_within_days: Optional. Only flyers ending within this many days in
                Doha time: 0 = ends today, 1 = ends today or tomorrow, and so on.
        """
        hit = cache.get_offers()
        if hit and hit[1]:
            flyers = hit[0]
        else:
            try:
                flyers = parse_offers_html(client.offers_html())
                cache.put_offers(flyers)
            except D4DError:
                if not hit:
                    return _dump({"error": "D4D unavailable"})
                flyers = hit[0]
        t = now()
        t_iso = t.strftime("%Y-%m-%dT%H:%M:%SZ")
        out = [f for f in flyers
               if ending_within_days is None and not f.get("ends_at")
               or (f.get("ends_at") and f["ends_at"] > t_iso)]
        if store:
            out = [f for f in out if store.lower() in (f.get("store") or "").lower()]
        if ending_within_days is not None:
            limit = _end_of_doha_day(t, ending_within_days)
            out = [f for f in out if f.get("ends_at") and f["ends_at"] < limit]
        for f in out:
            turn.flyers[f["id"]] = f
        if not out:
            return _dump({"result": "no flyers found"})
        return _dump(out)

    return [search_d4d, list_offers]
