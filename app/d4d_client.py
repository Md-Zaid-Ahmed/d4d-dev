"""Thin D4D Online HTTP client: CSRF handling, retry on 400, 1 s global throttle."""
import re
import threading
import time

import requests

from .config import settings

BASE = "https://d4donline.com"
PRODUCTS_PAGE = f"{BASE}/en/qatar/doha/products"
SEARCH_URL = f"{BASE}/products/search"
OFFERS_PAGE = f"{BASE}/en/qatar/doha/offers"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/130 Safari/537.36")

_lock = threading.Lock()
_last = 0.0


class D4DError(Exception):
    pass


def _throttle():
    """Call while holding _lock: ensure >= 1 s since the previous request."""
    global _last
    wait = 1.0 - (time.monotonic() - _last)
    if wait > 0:
        time.sleep(wait)
    _last = time.monotonic()


class D4DClient:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = UA
        self._token = None

    def _request(self, method, url, **kw):
        with _lock:
            _throttle()
            return self.session.request(method, url, timeout=30, **kw)

    def _csrf(self, refresh=False):
        if self._token is None or refresh:
            html = self._request("GET", PRODUCTS_PAGE).text
            m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
            if not m:
                raise D4DError("csrf token not found")
            self._token = m.group(1)
        return self._token

    def search(self, query: str) -> list[dict]:
        payload = {"search": query, "offset": 0, "limit": settings.SEARCH_LIMIT,
                   "country": "QADH", "category": "", "get_brands": "true",
                   "get_models": "true", "get_names": "true"}
        try:
            for attempt in range(2):
                payload["_csrf-frontend"] = self._csrf(refresh=attempt > 0)
                r = self._request("POST", SEARCH_URL, data=payload)
                if r.status_code != 400:
                    break
            r.raise_for_status()
            return r.json().get("items") or []
        except D4DError:
            raise
        except (requests.RequestException, ValueError, AttributeError) as e:
            raise D4DError(str(e)) from e

    def offers_html(self) -> str:
        try:
            r = self._request("GET", OFFERS_PAGE)
            r.raise_for_status()
            return r.text
        except requests.RequestException as e:
            raise D4DError(str(e)) from e
