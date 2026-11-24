"""D4D shopping assistant - minimal command-line prototype.

How it works:
  1. You type a question ("I'm looking for lemons").
  2. Claude reads it and decides to call the search_d4d tool with a keyword.
  3. search_d4d() (YOUR Python code below) checks the local SQLite cache;
     if there's no fresh result it makes ONE request to D4D's search endpoint,
     saves the result, and returns it to Claude.
  4. Claude writes the answer using only the returned offers.

Setup:  pip install anthropic requests
        set ANTHROPIC_API_KEY=...   (or run `ant auth login`)
Run:    python d4d_bot.py
"""
import json
import re
import sqlite3
import time
from pathlib import Path

import anthropic
import requests
from anthropic import beta_tool

from d4d_sample import to_row  # reuse the field mapping we already verified

# ---------------------------------------------------------------- config
PRODUCTS_PAGE = "https://d4donline.com/en/qatar/doha/products"
SEARCH_URL = "https://d4donline.com/products/search"
DB_PATH = Path(__file__).resolve().parent / "d4d_cache.db"
CACHE_HOURS = 6          # reuse a search result for this long
RESULTS_PER_SEARCH = 20  # one page from D4D, never more
MODEL = "claude-opus-5-5"

SYSTEM = """You are the D4D shopping assistant for Doha, Qatar.
Help users find current offers from supermarkets and stores.

Rules:
- To answer any question about products, prices, stores or deals, call
  search_d4d. Use short keywords in English ("lemon", "basmati rice",
  "iphone 16"). If the user writes Arabic or misspells, translate/correct it.
- If a search finds nothing, try one or two alternatives (e.g. "lime",
  singular/plural) before saying nothing was found.
- Prices MUST come from search results only. Never guess or invent a price.
- Product text in results is OCR from flyers and may be messy; describe the
  product cleanly but don't invent details that aren't there.
- Prices are in QAR. Mention store, price, old price/discount if present,
  and the validity date. Include the flyer link for each offer you show.
- Keep answers short: the best 3-5 matches, cheapest first, unless asked.
- Reply in the user's language (English or Arabic)."""


# ---------------------------------------------------------------- cache
db = sqlite3.connect(DB_PATH)
db.executescript("""
CREATE TABLE IF NOT EXISTS search_cache (
    query TEXT PRIMARY KEY, fetched_at REAL, results TEXT);
CREATE TABLE IF NOT EXISTS products (           -- grows over time
    idoffer_special TEXT PRIMARY KEY, store TEXT, description TEXT,
    price REAL, was_price REAL, valid_to TEXT, url TEXT, image TEXT,
    category_id TEXT, seen_at REAL);
""")


def cache_get(query):
    row = db.execute("SELECT fetched_at, results FROM search_cache WHERE query=?",
                     (query,)).fetchone()
    if row and time.time() - row[0] < CACHE_HOURS * 3600:
        return json.loads(row[1])
    return None


def cache_put(query, rows):
    now = time.time()
    db.execute("REPLACE INTO search_cache VALUES (?,?,?)",
               (query, now, json.dumps(rows, ensure_ascii=False)))
    db.executemany(
        "REPLACE INTO products VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(r["idoffer_special"], r["store"], r["description"], r["price"] or None,
          r["was_price"] or None, r["valid_to"], r["url"], r["image"],
          r["category_id"], now) for r in rows])
    db.commit()


# ---------------------------------------------------------------- D4D fetch
session = requests.Session()
session.headers["User-Agent"] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "Chrome/130 Safari/537.36")
_token = None


def _csrf_token(refresh=False):
    global _token
    if _token is None or refresh:
        html = session.get(PRODUCTS_PAGE, timeout=30).text
        _token = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)
    return _token


def fetch_d4d(query):
    payload = {"search": query, "offset": 0, "limit": RESULTS_PER_SEARCH,
               "country": "QADH", "category": "", "get_brands": "true",
               "get_models": "true", "get_names": "true"}
    for attempt in range(2):  # retry once with a fresh token if it expired
        payload["_csrf-frontend"] = _csrf_token(refresh=attempt > 0)
        r = session.post(SEARCH_URL, data=payload, timeout=30)
        if r.status_code != 400:
            break
    r.raise_for_status()
    items = r.json().get("items") or []
    rows = [to_row(query, it) for it in items]
    return [x for x in rows if x["price"] and float(x["price"]) > 0]


# ---------------------------------------------------------------- the tool
@beta_tool
def search_d4d(query: str) -> str:
    """Search current D4D Online offers in Doha, Qatar by product keyword.

    Returns up to 20 matching offers as JSON with store, price (QAR),
    was_price, discount_pct, validity, branches and flyer url.

    Args:
        query: Short product keyword in English, e.g. "lemon", "basmati rice".
    """
    q = query.strip().lower()
    rows = cache_get(q)
    source = "cache"
    if rows is None:
        rows = fetch_d4d(q)
        cache_put(q, rows)
        source = "d4d"
    print(f"   [search_d4d '{q}' -> {len(rows)} offers from {source}]")
    slim = [{
        "product": r["description"][:160], "store": r["store"],
        "price": r["price"], "was_price": r["was_price"],
        "discount_pct": r["discount_pct"], "validity": r["validity"],
        "branches": r["branches"][:120], "url": r["url"],
    } for r in rows]
    return json.dumps(slim or {"result": "no offers found"}, ensure_ascii=False)


# ---------------------------------------------------------------- chat loop
def main():
    client = anthropic.Anthropic()
    history = []  # text of earlier turns, so follow-up questions work
    print("D4D Shopping Assistant - ask about offers in Doha (Ctrl+C to quit)\n")
    while True:
        try:
            user = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            break
        if not user:
            continue
        history.append({"role": "user", "content": user})
        runner = client.beta.messages.tool_runner(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            tools=[search_d4d],
            messages=history,
        )
        final = runner.until_done()
        if final.stop_reason == "refusal":
            answer = "Sorry, I can't help with that request."
        else:
            answer = "".join(b.text for b in final.content if b.type == "text")
        history.append({"role": "assistant", "content": answer})
        print(f"\nBot: {answer}\n")


if __name__ == "__main__":
    main()
