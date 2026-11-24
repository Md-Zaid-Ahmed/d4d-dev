"""Chat runner: wires tools, cache and guard into a Claude tool-runner loop."""
import logging
import queue
import threading
from dataclasses import dataclass
from typing import Any, Iterator

from d4d_bot import SYSTEM as BASE_SYSTEM

from .config import settings
from .guard import check
from .tools import make_tools
from .turn import Turn

log = logging.getLogger("d4d.chat")

LIMIT_TEXT = "The demo has reached its usage limit. Please try again later."
ERROR_TEXT = "Sorry, something went wrong. Please try again."
REFUSAL_TEXT = "Sorry, I can't help with that request."
GUARD_TEXT = "Here's what I found:"

SYSTEM = BASE_SYSTEM + """

Additional rules for this web chat:
- The page shows offer cards and flyer cards, so call show_offers for every
  offer you mention and show_flyers for every flyer you mention.
- For basket or "total" questions call basket_total. Never add prices yourself.
- When ranking, say "cheapest among the N offers I found" (N = offers you
  actually saw), never "cheapest in Qatar".
- If a tool returns an error, tell the user D4D couldn't be reached right now.
- Keep your text to 1-3 short sentences because the cards carry the details.
  Don't repeat every price in the text."""


@dataclass
class ChatDeps:
    client: Any
    cache: Any
    d4d: Any
    limiter: Any


def _clean(messages) -> list[dict]:
    out = []
    for m in messages if isinstance(messages, list) else []:
        if (isinstance(m, dict) and m.get("role") in ("user", "assistant")
                and isinstance(m.get("content"), str) and m["content"].strip()):
            out.append({"role": m["role"], "content": m["content"]})
    return out


def _worker(history, deps: ChatDeps, q: queue.Queue):
    turn = Turn(on_search=lambda s: q.put({"type": "searching", "query": s}))
    try:
        tools = make_tools(turn, deps.cache, deps.d4d)
        runner = deps.client.beta.messages.tool_runner(
            model=settings.ANTHROPIC_MODEL, max_tokens=16000, system=SYSTEM,
            output_config={"effort": "low"}, betas=["server-side-fallback-2026-07-01"],
            fallbacks="default", tools=tools, messages=history)
        it, final = iter(runner), None
        while True:
            if not deps.limiter.allow_call():
                q.put({"type": "limit", "text": LIMIT_TEXT})
                return
            try:
                msg = next(it)
            except StopIteration:
                break
            deps.limiter.record_call()
            final = msg
        if final is None:
            raise RuntimeError("runner produced no message")
        if final.stop_reason == "refusal":
            text = REFUSAL_TEXT
        else:
            text = "".join(b.text for b in final.content if b.type == "text")
            if not check(text, turn):
                text = GUARD_TEXT
        q.put({"type": "answer", "text": text, "cards": turn.cards,
               "flyer_cards": turn.flyer_cards, "totals": turn.totals})
    except Exception:
        log.exception("chat turn failed")
        q.put({"type": "error", "text": ERROR_TEXT})


def run_chat(messages: list, ip: str, deps: ChatDeps) -> Iterator[dict]:
    history = _clean(messages)
    if not history or history[-1]["role"] != "user":
        yield {"type": "error", "text": ERROR_TEXT}
        return
    if not deps.limiter.allow_chat(ip):
        yield {"type": "limit", "text": LIMIT_TEXT}
        return
    history = history[-settings.HISTORY_TURNS * 2:]
    while history and history[0]["role"] != "user":
        history.pop(0)
    q: queue.Queue = queue.Queue()
    threading.Thread(target=_worker, args=(history, deps, q), daemon=True).start()
    while True:
        ev = q.get()
        yield ev
        if ev["type"] != "searching":
            return
