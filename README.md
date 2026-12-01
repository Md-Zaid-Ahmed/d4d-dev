# D4D Deals Chatbot (demo)

A small chat app that answers questions about current supermarket and store offers in Doha, using live data from D4D Online and Claude.

## Setup

```
pip install -r requirements.txt
copy .env.example .env
```

(On bash use `cp .env.example .env`.)

Edit `.env` and set `ANTHROPIC_API_KEY`. Never commit `.env`.

## Pre-warm the cache

Fills the local cache (`demo_cache.db`) with about 30 common searches and the flyer list, so the demo is fast and survives a slow D4D. It makes about 31 requests at 1 per second (roughly 40 seconds):

```
python scripts/prewarm.py
```

Run it before starting the server: the script and the server each throttle their own D4D requests, so running both at once can exceed 1 request per second. (The database itself is safe to share.)

## Run the server

```
uvicorn app.main:app
```

Open http://localhost:8000. Add `?mock=1` (http://localhost:8000/?mock=1) to preview the UI with canned data and no API calls.

## Demo check

Runs the 10 scripted demo questions against the real Claude API and prints searches, card counts, totals, the start of each answer and a PASS/FAIL verdict per question. This spends a small amount of API credit.

```
python scripts/demo_check.py             # all 10
python scripts/demo_check.py --only 4,5  # just some
```

## Tests

```
python -m pytest
```

## Before the demo

- Run `python scripts/prewarm.py` within a few hours of the demo (the cache lives 6 hours), or set `CACHE_HOURS=24` in `.env` for demo day.
- Run `python scripts/demo_check.py` and confirm every question gives a sensible answer.
- Start the server and click through the page once on the machine you will present from.
- Keep a backup screen recording of a good run in case the network or an API fails.
