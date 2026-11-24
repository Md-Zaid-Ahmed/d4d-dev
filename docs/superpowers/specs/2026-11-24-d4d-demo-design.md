# D4D Shopping Assistant Demo: Design

Date: 24 Nov 2026 · Builder: one person (Diaz) · Target: live demo to D4D in about a week

## Why

D4D Online (d4donline.com) shows Doha offers as flyers (often 60+ image pages) and a Products tab whose search is hard to use: no clean product names, no sort by price, odd results. Shoppers can't ask "where is rice cheapest this week?".

The goal is to **win a pilot with D4D**. We do that by showing them, live and through a link they can open themselves, a chat assistant that answers shopping questions in English and Arabic from their own data and sends people back to their flyer pages.

Success:
- The live demo runs without a failure on the scripted questions (below).
- D4D can open a shared link and try it themselves.
- Every price shown matches D4D's data and links to the exact flyer page.

## Goals / non-goals / anti-goals

Goals
- Chat web page (Part A) with product cards, English + Arabic (RTL), hosted at a shareable URL.
- Chrome extension (Part B) that adds a chat bubble on d4donline.com pages, loading the Part A chat.
- Doha only. Groceries, household and electronics all work, since the search covers everything.

Non-goals (save for the pilot pitch)
- Full-site crawl, Postgres/pgvector, review queue, nightly test runs, user accounts, other cities/countries, flyer-image OCR.

Anti-goals: if any of these happens, the demo fails even if the code works
- The bot states a price that isn't in D4D's data.
- The demo stalls or errors in front of D4D.
- We send heavy traffic to D4D (they're the audience; it must look respectful).
- A shared link drains the Claude API credits.

## What we already know (tested 21 Nov)

- **Products search endpoint:** `POST https://d4donline.com/products/search`, form-encoded.
  - Fields: `search`, `offset`, `limit`, `country=QADH`, `category`, `get_brands/get_models/get_names=true`, and `_csrf-frontend`.
  - The CSRF token comes from `<meta name="csrf-token">` on `/en/qatar/doha/products`, with the same session cookie. Without it the endpoint returns 400.
  - Returns `items[]` with `idoffer_special`, `idcompany`, `idoffer_company`, `price`, `was_price` (0 = none), `valid_from`, `valid_to` (UTC), `text_header_en` ("Till 24th November"), `text_footer_en` (store), `company_branch[]`, `image_url` (relative; prefix `https://cdn.d4donline.com/`), `idproduct_category`, `description` (OCR flyer text, mixed Arabic/English, no clean name), `url` (flyer page link with `?page=`).
  - Empty search returns all ~37k items. Do not page through them.
- **Offers list:** `GET /en/qatar/doha/offers` is one ~1 MB HTML page holding all ~209 current offers. There's no pagination. Each card has store, title, page count and days left, and the link `title` attribute holds the end timestamp.
- **Data quality:** some items have price 0. Sister stores repeat the same deal. Most items have no old price. D4D labels its prices "AI-generated; flyer prices prevail".
- **Working code:**
  - [d4d_sample.py](../../../d4d_sample.py): the field mapping (`to_row`).
  - [d4d_bot.py](../../../d4d_bot.py): a command-line Claude bot with a `search_d4d` tool and SQLite cache.
  - Both scripts are reused.
- Only the products search endpoint and the offers page are used. The automated-access safety check blocked bulk scraping earlier; per-question searches were fine.

## Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | Standalone hosted chat page, live search per question + cache | Shareable, ~3–4 days. Doesn't look "inside" D4D. | **Build first** |
| B | A + Chrome extension showing the chat bubble on d4donline.com | Most convincing in the room. +1–2 days, works only on the presenter's laptop. | **Build second, reusing A** |
| C | Full pipeline from the 23 Nov plan doc (full crawl, Postgres, checks) | Robust, but 1–2 weeks for two people and heavy crawling before D4D agrees | Rejected for the demo; offered as the pilot |

Chosen by Diaz: A first, then B. Both are needed for the demo.

## Design

### Architecture

```
Browser (chat page or extension iframe)
   │  POST /api/chat  {messages}
   ▼
Python backend (FastAPI)  ── Claude API (claude-opus-5-5, tool runner)
   │                              │ tool calls
   ▼                              ▼
SQLite cache  ◄────────── tools: search_d4d, list_offers, show_offers
   │ miss
   ▼
d4donline.com (1 request per new keyword, max 20 items)
```

My calls: Python with FastAPI, because the existing code is Python. Plain HTML/CSS/JS frontend with no build step. SQLite.

### Tools Claude gets

1. `search_d4d(query)`: as in `d4d_bot.py`. Cache key is the lowercased query, kept for 6 h.
   - Drops rows with price ≤ 0 or `valid_to` in the past.
   - Gives each row a short id (its `idoffer_special`) Claude can refer to.
2. `list_offers(store=None, ending_within_days=None)`: for questions like "What offers does LuLu have?" and "Which offers end today?".
   - Parses the offers page, fetched at most once per 6 h.
   - Returns store, title, end date, page count and URL.
3. `show_offers(items=[{id, display_name}])`: how Claude picks which products appear as cards.
   - Claude supplies only the id and a cleaned-up display name (e.g. "Taj Classic Basmati Rice 5kg").
   - **Price, old price, store, dates, image and link come from the cached row, never from Claude.** This is the main defence against invented prices.
4. `show_flyers(ids)`: same idea for flyer cards, for answers built from `list_offers`. A flyer card shows the store logo or thumbnail, title, "Ends …", page count and an **Open flyer** button. *(My call: store and "ending today" questions show flyers, because that's what `list_offers` returns.)*
5. `basket_total(items=[{store, ids}])`: the backend adds up prices for each store and returns the totals, so Claude never does the sums itself. The basket answer shows a small summary card, one row per store with its total and how many items were found. *(My call: this way the price guard never sees an invented total.)*

**Search depth for "cheapest" and price limits** *(my call)*:
- `search_d4d` asks D4D for 50 items in a single request, the most we've tested, instead of 20.
- The backend sorts the rows by price before handing them to Claude.
- The system prompt makes Claude say "cheapest among the N offers I found", never "cheapest in Doha".
- Prices are compared per pack as listed. No per-kg comparison in the demo, because sizes would have to come from OCR text.
- If D4D's search turns out to accept a sort-by-price field (the website has a "Price Low-High" option), the builder may use it, as long as it's still one request.

### Chat behaviour

- The system prompt builds on `d4d_bot.py`'s rules:
  - always search before answering, and retry with other spellings or synonyms;
  - never state a price that isn't in the tool results;
  - reply in the user's language;
  - keep replies short, with cards carrying the details;
  - for multi-item basket questions, search each item, then sum per store.
- Settings: `effort: "low"`, refusal fallback `"default"`, adaptive thinking (always on for this model).
- Guard: after each reply, the backend checks every number that looks like a price (written with QAR/ر.ق, or with decimals) in Claude's text.
  - It must match a price, old price or discount % from a row or total returned this turn.
  - If one doesn't match, the backend drops the text and shows "Here's what I found:" plus the cards.
  - Sizes and model numbers ("5kg", "iPhone 16") are not checked.
- Conversation history is kept in the browser and sent with each request, so the server stays stateless. Cap it at the last 10 turns.
- Follow-ups ("only Carrefour") repeat the search. It comes from the cache, so it's free and quick, and every price stays tied to rows from the current turn. *(My call)*
- "Today" and "this week" mean Doha time (UTC+3).

### Part A: chat page

- Single page at `/`. Welcome message plus 4–6 tappable example questions (English and Arabic).
- Cards show: product image, display name, price QAR, crossed-out old price and % off (if `was_price` > 0), store, branches (first 2 + "more"), "Valid till …", and a **View on flyer** button that opens the D4D URL in a new tab.
- RTL layout when the user writes Arabic. Mobile-friendly. While waiting, a "Searching D4D…" indicator shows which keyword is being searched.
- Footer: "Prices from D4D Online. Flyer prices prevail." (D4D's own disclaimer).
- `?embed=1` hides the page header so Part B can use it in an iframe.

### Part B: Chrome extension

- A Manifest V3 extension that runs only on `https://d4donline.com/*`.
- A content script adds a floating bubble (bottom-right; bottom-left on `/ar/` pages). Clicking it opens a panel with an iframe of the hosted Part A at `?embed=1`.
- Loaded unpacked from a folder; no Chrome Web Store.

### Demo safety

- **Pre-warm:** a script runs the scripted demo questions plus about 30 common keywords the evening before and the morning of the demo, filling the cache. Cache entries are kept through the demo even if D4D is unreachable: a stale cache beats an error, so stale entries are served.
- **Rate limits for the shared link:**
  - 20 chats per IP per hour;
  - a global daily cap on Claude calls (e.g. 300);
  - a polite "demo limit reached" message.
  - The API key lives only in a server environment variable.
- **D4D politeness:** at most one D4D request per second globally, max 20 items per request, browser-like User-Agent, no retries beyond one CSRF refresh.

### Hosting

**Diaz's decision: local first. Hosting is decided later**, once everything runs properly on the laptop.
- Build and demo with `uvicorn` locally. The API key comes from an environment variable or `.env`, never committed.
- Keep the code ready to deploy: the database path, port and limits are set in config, and the app runs on any Python host.
- Open for later: paid always-on host vs free tier, and whether D4D accepts requests from a cloud IP. Test that first when deploying.

### Claude spend

$100 of credits are loaded, and Diaz has set spend limits in the Anthropic Console. The in-app limits stay as a second safety net. They're set in config with modest defaults (20 chats per IP per hour, 300 Claude calls a day), and the counter counts API calls, not user messages.

### Scripted demo questions (must pass)

1. "Find rice offers below 20 QAR"
2. "Cheapest chicken in Doha this week"
3. "Show me iPhone 16 deals"
4. "What offers does LuLu have?"
5. "Which offers end today?"
6. "My list: milk, eggs, rice. Which store is cheapest?"
7. Arabic: "أرخص دجاج في الدوحة"
8. A follow-up: "only Carrefour" after question 2
9. A misspelling: "detergnt offers"
10. Nothing found: "PlayStation 7" (must say none found, not guess)

### What's left to the builder

- File layout, FastAPI route details, CSS styling, exact card markup.
- How to parse the offers HTML (store, title, end timestamp, URL, page count).
- Dedupe of sister-store duplicates (same description + price): optional.
- Exact pre-warm keyword list.

## Build order

1. Backend: tools + cache + chat endpoint + guard (reuse `d4d_bot.py`).
2. Chat page with cards and Arabic RTL; run the 10 scripted questions locally.
3. Rate limits, pre-warm script, deploy and share the link.
4. Chrome extension.
5. Rehearse the demo; record a 2-minute backup video in case the network fails in the room.
