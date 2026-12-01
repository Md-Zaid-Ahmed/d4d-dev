"""In-memory usage limits: chats per IP per rolling hour, Claude calls per Doha day."""
import threading
import time
from collections import defaultdict, deque

DOHA_OFFSET = 3 * 3600


class Limiter:
    def __init__(self, chats_per_ip_hour: int, calls_per_day: int, clock=time.time):
        self.chats_per_ip_hour = chats_per_ip_hour
        self.calls_per_day = calls_per_day
        self._clock = clock
        self._lock = threading.Lock()
        self._chats = defaultdict(deque)
        self._day = self._today()
        self._calls = 0

    def _today(self) -> int:
        return int((self._clock() + DOHA_OFFSET) // 86400)

    def _roll(self):
        today = self._today()
        if today != self._day:
            self._day, self._calls = today, 0

    def allow_chat(self, ip: str) -> bool:
        with self._lock:
            now = self._clock()
            q = self._chats[ip]
            while q and now - q[0] >= 3600:
                q.popleft()
            if len(q) >= self.chats_per_ip_hour:
                return False
            q.append(now)
            return True

    def allow_call(self) -> bool:
        with self._lock:
            self._roll()
            return self._calls < self.calls_per_day

    def record_call(self) -> None:
        with self._lock:
            self._roll()
            self._calls += 1
