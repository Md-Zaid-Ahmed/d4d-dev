"""SQLite cache for D4D responses. Stale entries are still served (is_fresh=False)."""
import json
import sqlite3
import threading
import time

from app.config import settings


def _now() -> float:
    return time.time()


def _key(q: str) -> str:
    return q.strip().lower()


class Cache:
    def __init__(self, path: str, ttl_hours: float | None = None):
        self._ttl = (settings.CACHE_HOURS if ttl_hours is None else ttl_hours) * 3600
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        with self._lock, self._db:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS search_cache(
                    query TEXT PRIMARY KEY, fetched_at REAL, rows_json TEXT);
                CREATE TABLE IF NOT EXISTS offers_cache(
                    id INTEGER PRIMARY KEY CHECK (id = 1), fetched_at REAL, flyers_json TEXT);
                CREATE TABLE IF NOT EXISTS products(
                    id TEXT PRIMARY KEY, row_json TEXT, seen_at REAL);
                """
            )

    @staticmethod
    def _dump(obj) -> str:
        return json.dumps(obj, ensure_ascii=False)

    def _fresh(self, fetched_at: float) -> bool:
        return _now() - fetched_at < self._ttl

    def get_search(self, q: str):
        with self._lock:
            r = self._db.execute(
                "SELECT fetched_at, rows_json FROM search_cache WHERE query=?", (_key(q),)
            ).fetchone()
        return None if r is None else (json.loads(r[1]), self._fresh(r[0]))

    def put_search(self, q: str, rows: list[dict]) -> None:
        now = _now()
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO search_cache VALUES (?,?,?)",
                (_key(q), now, self._dump(rows)),
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO products VALUES (?,?,?)",
                [(str(r["id"]), self._dump(r), now) for r in rows],
            )

    def get_offers(self):
        with self._lock:
            r = self._db.execute(
                "SELECT fetched_at, flyers_json FROM offers_cache WHERE id=1"
            ).fetchone()
        return None if r is None else (json.loads(r[1]), self._fresh(r[0]))

    def put_offers(self, flyers: list[dict]) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO offers_cache VALUES (1,?,?)",
                (_now(), self._dump(flyers)),
            )

    def row(self, id) -> dict | None:
        with self._lock:
            r = self._db.execute(
                "SELECT row_json FROM products WHERE id=?", (str(id),)
            ).fetchone()
        return None if r is None else json.loads(r[0])
