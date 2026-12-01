"""Settings loaded from environment / .env. The API key is read by the SDK, never logged."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


@dataclass(frozen=True)
class Settings:
    ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")
    DB_PATH: str = os.getenv("DB_PATH", str(ROOT / "demo_cache.db"))
    CACHE_HOURS: int = _int("CACHE_HOURS", 6)
    SEARCH_LIMIT: int = _int("SEARCH_LIMIT", 50)
    CHATS_PER_IP_HOUR: int = _int("CHATS_PER_IP_HOUR", 20)
    CALLS_PER_DAY: int = _int("CALLS_PER_DAY", 300)
    CHAT_TIMEOUT_SECONDS: int = _int("CHAT_TIMEOUT_SECONDS", 90)
    USER_MSG_MAX_CHARS: int = _int("USER_MSG_MAX_CHARS", 1000)
    ASSISTANT_MSG_MAX_CHARS: int = _int("ASSISTANT_MSG_MAX_CHARS", 2000)
    MAX_BODY_BYTES: int = _int("MAX_BODY_BYTES", 65536)
    D4D_COOLDOWN_SECONDS: int = _int("D4D_COOLDOWN_SECONDS", 60)
    HISTORY_TURNS: int = _int("HISTORY_TURNS", 10)


settings = Settings()
