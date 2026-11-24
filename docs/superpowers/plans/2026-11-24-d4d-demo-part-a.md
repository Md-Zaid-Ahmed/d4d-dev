# D4D Shopping Assistant Demo (Part A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local chat web page where shoppers ask about Doha offers in English or Arabic. Claude searches D4D through tools and answers with product and flyer cards whose prices come only from D4D data.

**Architecture:**
- A FastAPI backend runs Claude Opus 5.5 through the SDK tool runner with five tools.
- The tools read D4D through a throttled client and a SQLite cache, and record everything they return in a per-request `Turn` object.
- Cards are built from that `Turn`, never from Claude's text. A guard checks the prices in Claude's text against the `Turn`.
- The page is plain HTML/JS and reads a server-sent event stream.

**Tech Stack:** Python 3.11, FastAPI + uvicorn, anthropic SDK (`client.beta.messages.tool_runner`, `@beta_tool`), requests, BeautifulSoup, SQLite, pytest.

**Spec:** [docs/superpowers/specs/2026-11-24-d4d-demo-design.md](../specs/2026-11-24-d4d-demo-design.md)

## Global Constraints

- Model `claude-opus-5-5`.
  - Request settings: `output_config={"effort": "low"}`, `betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`, `max_tokens=16000`.
  - Thinking: don't send a `thinking` param.
- D4D requests:
  - at most 1 request per second globally, one search request per keyword (`limit=50`, `offset=0`), never paging;
  - browser-like User-Agent; only one retry, after a CSRF refresh on HTTP 400.
- Endpoints, and nothing else on D4D:
  - `GET https://d4donline.com/en/qatar/doha/products` for the token;
  - `POST https://d4donline.com/products/search`;
  - `GET https://d4donline.com/en/qatar/doha/offers`.
- Cache TTL is 6 h. **Stale entries are served when D4D fails.**
- Drop rows with price ≤ 0 or `valid_to` in the past. "Today" means Doha time (UTC+3).
- Image URLs are prefixed with `https://cdn.d4donline.com/`.
- History is capped at the last 10 turns.
- Limits come from config, with defaults of 20 chats per IP per hour and 300 Claude API calls per day. Every runner iteration counts as one call.
- The API key is read from the environment or `.env`, and is never logged or committed.
- Footer copy: `Prices from D4D Online. Flyer prices prevail.`
- Fallback text when the guard trips: `Here's what I found:`
- This folder is not a git repo. Skip commit steps unless Diaz runs `git init`.

## Review Focus

1. **D4D unreachable or returns 400 twice.** Tools serve stale cache. With no cache, the tool returns `{"error": "D4D unavailable"}` and the bot says it couldn't reach D4D; the request never fails with a 500. → test in Task 3.
2. **Claude passes an unknown id to `show_offers` or `show_flyers`.** The id is skipped silently and the other cards still show. → test in Task 4.
3. **Arabic or mixed-case query text.** The cache key is `query.strip().lower()`, and Unicode text round-trips through SQLite. → test in Task 2.
4. **Price-like numbers in Claude's text that aren't prices.** Sizes and models ("5kg", "iPhone 16", "2L") must not trip the guard. "18.75 QAR" not in the rows must trip it. → test in Task 5.
5. **Rate limit hit mid-conversation.** The page shows the polite limit message as a bot bubble, and the input still works afterwards. → test in Task 6.

---

## File structure

```
app/config.py        settings from env (.env via python-dotenv)
app/rows.py          to_row(raw)->Offer dict, is_live(row, now), parse_offers_html(html)->list[Flyer dict]
app/d4d_client.py    D4DClient: search(query)->list[raw], offers_html()->str  (throttle + CSRF)
app/cache.py         Cache(sqlite path): get/put for searches and offers page, products upsert
app/turn.py          Turn: rows, flyers, totals, cards, flyer_cards, searches seen this request
app/tools.py         make_tools(turn, cache, client)->list of @beta_tool functions
app/guard.py         price_numbers(text)->list[float], check(text, turn)->bool
app/limits.py        Limiter: allow_chat(ip)->bool, allow_call()->bool, record_call()
app/chat.py          run_chat(messages, ip) -> generator of SSE event dicts
app/main.py          FastAPI app: GET / (static), POST /api/chat (SSE)
static/index.html, static/app.js, static/style.css
scripts/prewarm.py   fill cache for demo keywords + offers page
scripts/demo_check.py run the 10 scripted questions against the real API, print results
tests/fixtures/raw_rice.json, raw_iphone.json (copy from sample_data/), offers.html (fetched once)
tests/test_*.py
requirements.txt, .env.example
```

`d4d_sample.py` and `d4d_bot.py` stay as they are, for reference. `to_row` moves into `app/rows.py`, extended.

### Shared data shapes (used by all tasks)

- **Offer row** (dict): `id` (str = `idoffer_special`), `description`, `store`, `price` (float), `was_price` (float | None), `discount_pct` (float | None), `validity` (str), `valid_to` (str, UTC `YYYY-MM-DD HH:MM:SS`), `branches` (list[str]), `image` (absolute URL), `url`, `category_id`.
- **Flyer** (dict): `id` (str = offer id from URL), `store`, `title`, `ends_at` (ISO UTC string), `pages` (int | None), `thumb` (absolute URL), `url`.
- **Basket total** (dict): `store`, `total` (float, 2 dp), `found` (int), `ids` (list[str]).

---

### Task 1: Project setup and row parsing

**Files:**
- Create: `requirements.txt`, `.env.example`, `app/__init__.py`, `app/config.py`, `app/rows.py`, `tests/fixtures/` (copy `sample_data/raw_rice.json`, `raw_iphone.json`), `tests/test_rows.py`

**Interfaces:**
- Produces:
  - `to_row(raw: dict) -> dict` (Offer row);
  - `is_live(row: dict, now_utc: datetime) -> bool`;
  - `parse_offers_html(html: str) -> list[dict]` (Flyer);
  - `config.settings` with `ANTHROPIC_MODEL`, `DB_PATH`, `CACHE_HOURS=6`, `SEARCH_LIMIT=50`, `CHATS_PER_IP_HOUR=20`, `CALLS_PER_DAY=300`, `HISTORY_TURNS=10`.

- [ ] **Step 1:** Set up the environment.
  - `requirements.txt`: `anthropic`, `fastapi`, `uvicorn`, `requests`, `beautifulsoup4`, `python-dotenv`, `pytest`, `httpx`.
  - Run `pip install -r requirements.txt`.
  - Fetch `https://d4donline.com/en/qatar/doha/offers` **once** with a browser UA and save it to `tests/fixtures/offers.html`.
- [ ] **Step 2: Write failing tests**
  - `test_to_row_maps_fields`: first item of `raw_rice.json`, with `id == "101592926"`, `store == "Retail Mart"`, `price == 20.0`, `was_price is None`, `image.startswith("https://cdn.d4donline.com/u/a/")`, and `branches` a list containing `"Mesaieed"`.
  - `test_to_row_discount`: the Paris item in `raw_rice.json` (`was_price` 24.75), with `discount_pct == 24.2`.
  - `test_is_live_filters`: price 0 → False; `valid_to` an hour before `now` → False; normal row → True.
  - `test_parse_offers_html`: on the fixture, gets ≥ 100 flyers. Every flyer has `store`, `url` containing `/offers/`, `ends_at` parsed from the link `title` timestamp, and a numeric `id`.
- [ ] **Step 3: Run** `pytest tests/test_rows.py -v`. Expect FAIL (import error).
- [ ] **Step 4: Implement** `app/config.py` and `app/rows.py`.
  - Port `to_row` from `d4d_sample.py`.
  - Read the HTML fixture to find the card selectors. Page count comes from the "+N Pages" text, and the thumb from `cdn.d4donline.com/u/o/cp/…`.
- [ ] **Step 5: Run** `pytest tests/test_rows.py -v`. Expect PASS.

### Task 2: Cache

**Files:** Create `app/cache.py`, `tests/test_cache.py`

**Interfaces:**
- Produces `Cache(path: str)` with:
  - `get_search(q) -> tuple[list[dict], bool] | None` (rows, is_fresh);
  - `put_search(q, rows: list[dict])`;
  - `get_offers() -> tuple[list[dict], bool] | None`;
  - `put_offers(flyers)`;
  - `row(id) -> dict | None`, which looks up any row ever stored (products table, upserted on `put_search`).
- Keys are `q.strip().lower()`. Freshness is `CACHE_HOURS`, and stale rows are still returned with `is_fresh=False`.

- [ ] **Step 1: Write failing tests** (tmp_path DB):
  - `test_put_get_fresh`;
  - `test_stale_still_returned`: monkeypatch time 7 h ahead, expect `is_fresh is False` with rows intact;
  - `test_key_normalised_and_unicode`: put `"ليمون "`, get `"ليمون"` returns rows; put `"Rice"`, get `"rice"` hits;
  - `test_row_lookup_by_id`.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.** Use SQLite tables `search_cache(query PK, fetched_at, rows_json)`, `offers_cache(id=1, fetched_at, flyers_json)` and `products(id PK, row_json, seen_at)`.
- [ ] **Step 4: Run.** Expect PASS.

### Task 3: D4D client and the two data tools

**Files:** Create `app/d4d_client.py`, `app/turn.py`, `app/tools.py` (search and offers part), `tests/test_tools_data.py`

**Interfaces:**
- Consumes: `to_row`, `is_live`, `parse_offers_html`, `Cache`.
- Produces:
  - `D4DClient.search(query: str) -> list[dict]` (raw items) and `D4DClient.offers_html() -> str`. Both raise `D4DError` on failure.
  - `Turn` dataclass: `rows: dict[str, dict]`, `flyers: dict[str, dict]`, `totals: list[dict]`, `cards: list[dict]`, `flyer_cards: list[dict]`, `searches: list[str]`, and an `on_search: Callable[[str], None] | None` hook used for SSE progress.
  - `make_tools(turn, cache, client) -> list` (returns all five tools; Task 4 adds the other three).
    - `search_d4d(query: str) -> str`: JSON list of up to 50 live rows, sorted by price ascending. Each item carries only `id`, `product` (description, first 160 chars), `store`, `price`, `was_price`, `discount_pct`, `validity`, `branches` (first 3). Every row is added to `turn.rows`. Empty → `{"result": "no offers found"}`.
    - `list_offers(store: str | None = None, ending_within_days: int | None = None) -> str`: JSON of flyers, filtered by case-insensitive store substring and/or `ends_at` within N Doha days (0 = ends today). Each flyer is added to `turn.flyers`.

- [ ] **Step 1: Write failing tests** using a `FakeClient` that returns fixture data or raises `D4DError`:
  - `test_search_sorted_and_filtered`: results ascending by price, no price 0, all ids present in `turn.rows`, `turn.searches == ["rice"]`;
  - `test_search_uses_cache`: second call doesn't hit the client;
  - `test_search_stale_on_error`: stale cache plus a raising client returns the stale rows;
  - `test_search_error_no_cache`: returns JSON with `"error": "D4D unavailable"` and doesn't raise;
  - `test_list_offers_store_filter`: `store="lulu"` returns only LuLu flyers;
  - `test_list_offers_ending_today`: use a fixed `now`.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
  - `D4DClient`: `requests.Session`, CSRF from `<meta name="csrf-token">`, refresh-and-retry once on 400, a global lock so requests are at least 1 s apart.
  - Form fields as in `d4d_bot.fetch_d4d`, but with `limit=50`.
  - Tools call `turn.on_search(query)` before searching.
- [ ] **Step 4: Run.** Expect PASS.

### Task 4: Card tools and basket total

**Files:** Modify `app/tools.py`. Create `tests/test_tools_cards.py`.

**Interfaces:** Adds to `make_tools`:
- `show_offers(items: list[dict]) -> str`: each item is `{"id": str, "display_name": str}`. Appends `{**turn.rows[id], "display_name": ...}` to `turn.cards`. Unknown ids are skipped. Returns `"shown N"`.
- `show_flyers(ids: list[str]) -> str`: appends `turn.flyers[id]` to `turn.flyer_cards`. Unknown ids are skipped.
- `basket_total(baskets: list[dict]) -> str`: each basket is `{"store": str, "ids": list[str]}`. Sums `turn.rows[id]["price"]` over known ids. Appends `{store, total, found, ids}` to `turn.totals`. Returns JSON of the totals sorted by total ascending.

- [ ] **Step 1: Write failing tests:**
  - `test_show_offers_uses_row_prices`: the card price comes from the row even if the display name contains another number;
  - `test_show_offers_skips_unknown`;
  - `test_basket_total_sums`: e.g. rows 20.0 + 18.75 → 38.75, `found == 2`, with unknown ids ignored and not counted.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expect PASS.

### Task 5: Price guard

**Files:** Create `app/guard.py`, `tests/test_guard.py`

**Interfaces:**
- `price_numbers(text: str) -> list[float]`: returns these numbers:
  - numbers next to `QAR`, `QR` or `ر.ق` (either side);
  - numbers with exactly 2–3 decimals;
  - numbers followed by `%`.
  - It handles Arabic-Indic digits (٠-٩) by converting them first.
- `check(text: str, turn: Turn) -> bool`: True when every extracted number is within 0.01 of an allowed value. Percentages are allowed within 0.5.
  - Allowed values: the price, was_price and discount_pct of every row in `turn.rows`, plus every total in `turn.totals`.

- [ ] **Step 1: Write failing tests:**
  - `test_ignores_sizes_models`: `"Taj rice 5kg and iPhone 16 128GB, 2L milk"` → `[]`;
  - `test_catches_invented`: turn with a row at 18.75; text `"only 17.50 QAR"` → `check` False;
  - `test_allows_known`: `"QAR 18.75 (was 24.75, 24% off)"` with that row → True;
  - `test_allows_totals`: `"total QAR 38.75"` with that total in the turn → True;
  - `test_arabic_digits`: `"١٨٫٧٥ ر.ق"` is read as 18.75.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expect PASS.

### Task 6: Limits, chat runner and API

**Files:** Create `app/limits.py`, `app/chat.py`, `app/main.py`, `tests/test_api.py`

**Interfaces:**
- `Limiter(chats_per_ip_hour, calls_per_day)`: `allow_chat(ip) -> bool` (records it when allowed), `allow_call() -> bool`, `record_call()`. In memory; the day resets at Doha midnight.
- `run_chat(messages: list[dict], ip: str, deps) -> Iterator[dict]`. It yields these events:
  - `{"type": "searching", "query": str}`;
  - then one final `{"type": "answer", "text": str, "cards": [...], "flyer_cards": [...], "totals": [...]}`;
  - or `{"type": "limit", "text": "The demo has reached its usage limit. Please try again later."}`;
  - or `{"type": "error", "text": "Sorry, something went wrong. Please try again."}`.
  - `deps` bundles `client` (anthropic), `cache`, `d4d`, `limiter`, so tests can pass fakes.
- Behaviour:
  - Keep the last `HISTORY_TURNS*2` messages.
  - Build the system prompt: the `d4d_bot.SYSTEM` rules plus the following:
    - call `show_offers` / `show_flyers` for anything you mention;
    - use `basket_total` for basket questions and never add prices yourself;
    - say "cheapest among the N offers I found";
    - if a tool returns an error, say D4D couldn't be reached.
  - Iterate `tool_runner`. Before each iteration check `allow_call()`, then `record_call()`.
  - On `stop_reason == "refusal"`, the text is `Sorry, I can't help with that request.`
  - Run the guard. On failure, the text becomes `Here's what I found:`.
- `main.py`:
  - `GET /` serves `static/index.html`, with `/static` mounted.
  - `POST /api/chat` takes body `{"messages": [{"role","content"}]}` and returns a `text/event-stream` of `data: <json>\n\n` events.
  - The IP comes from `request.client.host`. If `allow_chat(ip)` is false, it sends the single `limit` event.

- [ ] **Step 1: Write failing tests** (FastAPI `TestClient`, with a fake anthropic client whose runner yields one canned final message, and a monkeypatched guard where needed):
  - `test_chat_streams_answer`: the final event is `answer` and its text matches the canned text;
  - `test_chat_limit_event`: with `chats_per_ip_hour=1`, the second POST gives one `limit` event and status 200; a third POST is still a valid response;
  - `test_guard_fallback`: canned text with an invented price gives `text == "Here's what I found:"`;
  - `test_history_capped`: 30 messages in, the fake client receives ≤ 20.
- [ ] **Step 2: Run.** Expect FAIL.
- [ ] **Step 3: Implement.**
  - Copy the runner usage from `d4d_bot.py`, with `tools=make_tools(turn, cache, d4d)`.
  - `turn.on_search` pushes to a queue that the generator drains between iterations.
- [ ] **Step 4: Run** `pytest -v` (whole suite). Expect PASS.

### Task 7: Chat page

**Files:** Create `static/index.html`, `static/app.js`, `static/style.css`

**Interfaces:** Consumes `POST /api/chat` SSE events (Task 6) and the Offer, Flyer and Basket total shapes.

- [ ] **Step 1: Build the page.**
  - Header "D4D Shopping Assistant" (hidden when the URL has `?embed=1`).
  - Welcome text from the spec.
  - Example chips: "Find rice offers below 20 QAR", "Cheapest chicken this week", "Show me iPhone 16 deals", "What offers does LuLu have?", "Which offers end today?", "أرخص دجاج في الدوحة".
  - Input box and send button.
  - The footer copy from Global Constraints.
- [ ] **Step 2: Chat logic in `app.js`.**
  - History lives in a JS array, with user and assistant text only.
  - Read the event stream with `fetch` + `ReadableStream`.
  - `searching` events update a "Searching D4D for "<query>"…" indicator.
  - `answer` renders the text bubble, then:
    - a basket summary table, if there are totals;
    - product cards;
    - flyer cards.
  - `limit` and `error` render as bot bubbles. Re-enable the input after any final event.
- [ ] **Step 3: Cards** (layout from the spec).
  - **Product card:** image, `display_name`, `QAR price`, struck `was_price` plus `-N%` when present, store, first 2 branches plus "+N more", "Valid till {validity}", and a **View on flyer** button (`target=_blank`).
  - **Flyer card:** thumb, store, title, "Ends {local date}", "{pages} pages", and an **Open flyer** button.
  - Cards sit in a horizontally scrollable row on mobile.
- [ ] **Step 4: RTL.** A message bubble gets `dir="rtl"` when its text contains Arabic (`/[؀-ۿ]/`). Cards follow the language of the user's last message.
- [ ] **Step 5: Manual check.**
  - Run `uvicorn app.main:app --reload`, open http://localhost:8000.
  - Ask "rice" and see a searching indicator, then cards with prices and flyer links that open D4D.
  - Ask in Arabic and get an RTL reply.
  - At a 375 px wide window there's no horizontal page scroll.

### Task 8: Pre-warm, demo check and README

**Files:** Create `scripts/prewarm.py`, `scripts/demo_check.py`, `README.md`

**Interfaces:** Consumes `D4DClient`, `Cache`, `run_chat`.

- [ ] **Step 1: `prewarm.py`.**
  - Searches each keyword in a list (my call, about 30: rice, basmati rice, chicken, eggs, milk, oil, sugar, detergent, diapers, iphone, iphone 16, samsung, tv, laptop, lemon, tomato, onion, potato, water, juice, tea, coffee, nescafe, bread, cheese, yogurt, fish, meat, shampoo, tissue).
  - Also fetches the offers page.
  - Goes through `D4DClient` (1 req/s) and writes to the cache.
  - Prints `keyword: N rows` for each.
- [ ] **Step 2: `demo_check.py`.**
  - Runs the spec's 10 scripted questions through `run_chat` with the real API, in order.
  - Question 8 follows question 2 in the same history.
  - Prints for each: question, searches made, number of cards and flyer cards, totals, the first 200 characters of the answer, and whether the guard tripped.
- [ ] **Step 3: README.** Cover:
  - setup (`pip install -r requirements.txt`, copy `.env.example` to `.env` with `ANTHROPIC_API_KEY`);
  - `python scripts/prewarm.py`;
  - `uvicorn app.main:app`;
  - `python scripts/demo_check.py`.
- [ ] **Step 4: Verify.**
  - Run prewarm, then demo_check.
  - Pass means: all 10 questions return an `answer`, none hits `error`, questions 1–3 and 7 show product cards, 4–5 show flyer cards, 6 shows totals, and 10 says nothing was found with 0 cards.
  - Fix the system prompt until all pass.
