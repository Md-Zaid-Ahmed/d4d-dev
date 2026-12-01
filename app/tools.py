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


MAX_CARDS = 6  # per turn, for both product cards and flyer cards


def good_rows(raw_items, t):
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
                rows = good_rows(client.search(q), now())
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

    @beta_tool
    def show_offers(items: list[dict]) -> str:
        """Show product offer cards on the user's screen. This is the ONLY way
        offers appear on screen, so call it for every product you recommend.

        Only ids returned by search_d4d in this turn are valid; unknown ids are
        skipped and ids already shown are not shown twice. Prices on the cards
        come from the server, never from you.

        Args:
            items: List of {"id": "<offer id>", "display_name": "<name>"}.
                display_name is a short clean product name (brand, product,
                size), with no price in it.
        """
        shown, capped = 0, False
        have = {str(c["id"]) for c in turn.cards}
        for it in items if isinstance(items, (list, tuple)) else []:
            try:
                oid = str(it["id"])
                name = str(it.get("display_name") or "")
            except (KeyError, TypeError, AttributeError):
                continue
            row = turn.rows.get(oid)
            if row is None or oid in have:
                continue
            if len(turn.cards) >= MAX_CARDS:
                capped = True
                continue
            turn.cards.append({**row, "display_name": name})
            have.add(oid)
            shown += 1
        return f"shown {shown}" + (f" (max {MAX_CARDS} per turn; extra ids ignored)" if capped else "")

    @beta_tool
    def show_flyers(ids: list[str]) -> str:
        """Show flyer (weekly catalogue) cards on the user's screen. This is the
        ONLY way flyers appear on screen, so call it for every flyer you mention.

        Only ids returned by list_offers in this turn are valid; unknown ids are
        skipped and flyers already shown are not shown twice.

        Args:
            ids: Flyer ids from list_offers.
        """
        shown, capped = 0, False
        have = {str(c["id"]) for c in turn.flyer_cards}
        for fid in ids if isinstance(ids, (list, tuple)) else []:
            fid = str(fid)
            f = turn.flyers.get(fid)
            if f is None or fid in have:
                continue
            if len(turn.flyer_cards) >= MAX_CARDS:
                capped = True
                continue
            turn.flyer_cards.append(f)
            have.add(fid)
            shown += 1
        return f"shown {shown}" + (f" (max {MAX_CARDS} per turn; extra ids ignored)" if capped else "")

    @beta_tool
    def basket_total(baskets: list[dict]) -> str:
        """Compute basket totals per store, server-side. Always use this for sums
        instead of adding prices yourself.

        Only ids returned by search_d4d in this turn are counted; unknown ids are
        ignored. Returns JSON of {store, total, found, ids} sorted by total
        ascending. Compare totals only between baskets with the same found count.

        Args:
            baskets: List of {"store": "<store name>", "ids": ["<offer id>", ...]}.
        """
        out = []
        for b in baskets if isinstance(baskets, (list, tuple)) else []:
            try:
                store = b["store"]
                raw_ids = b.get("ids") or []
            except (KeyError, TypeError, AttributeError):
                continue
            if not isinstance(raw_ids, (list, tuple)):
                continue
            ids = [str(i) for i in raw_ids if str(i) in turn.rows]
            total = round(sum(turn.rows[i]["price"] for i in ids), 2)
            entry = {"store": store, "total": total, "found": len(ids), "ids": ids}
            out.append(entry)
        turn.totals[:] = out
        return _dump(sorted(out, key=lambda e: e["total"]))

    return [search_d4d, list_offers, show_offers, show_flyers, basket_total]
