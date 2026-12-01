"""Fill the local cache with common searches and the flyer list before a demo."""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from app.cache import Cache  # noqa: E402
from app.config import settings  # noqa: E402
from app.d4d_client import D4DClient, D4DError  # noqa: E402
from app.rows import parse_offers_html  # noqa: E402
from app.tools import good_rows  # noqa: E402

KEYWORDS = ["rice", "basmati rice", "chicken", "eggs", "milk", "oil", "sugar", "detergent", "diapers",
            "iphone", "iphone 16", "samsung", "tv", "laptop", "lemon", "tomato", "onion", "potato",
            "water", "juice", "tea", "coffee", "nescafe", "bread", "cheese", "yogurt", "fish", "meat",
            "shampoo", "tissue", "carrefour chicken", "chicken breast"]


def main() -> int:
    cache, client = Cache(settings.DB_PATH), D4DClient()
    failures = 0
    for kw in KEYWORDS:
        try:
            rows = good_rows(client.search(kw), datetime.now(timezone.utc))
            cache.put_search(kw, rows)
            print(f"{kw}: {len(rows)} rows", flush=True)
        except D4DError as e:
            failures += 1
            print(f"{kw}: FAILED ({e})", flush=True)
    try:
        flyers = parse_offers_html(client.offers_html())
        cache.put_offers(flyers)
        print(f"offers page: {len(flyers)} flyers")
    except D4DError as e:
        failures += 1
        print(f"offers page: FAILED ({e})")
    print(f"done, {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
