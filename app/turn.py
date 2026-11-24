"""Per-chat-turn state collected by the tools."""
from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass
class Turn:
    rows: dict = field(default_factory=dict)
    flyers: dict = field(default_factory=dict)
    totals: list = field(default_factory=list)
    cards: list = field(default_factory=list)
    flyer_cards: list = field(default_factory=list)
    searches: list = field(default_factory=list)
    on_search: Optional[Callable[[str], None]] = None
