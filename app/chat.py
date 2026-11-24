"""Chat runner: wires tools, cache and guard into a Claude tool-runner loop."""
import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterator

from .config import settings
from .guard import failures
from .tools import make_tools
from .turn import Turn

log = logging.getLogger("d4d.chat")

LIMIT_TEXT = "The demo has reached its usage limit. Please try again later."
ERROR_TEXT = "Sorry, something went wrong. Please try again."
REFUSAL_TEXT = "Sorry, I can't help with that request."
GUARD_TEXT = "Here's what I found:"

SYSTEM = """You are the D4D shopping assistant for Doha, Qatar.
Help users find current offers from supermarkets and stores.

Rules:
- To answer any question about products, prices, stores or deals, call
  search_d4d. Use short keywords in English ("lemon", "basmati rice",
  "iphone 16"). If the user writes Arabic or misspells, translate/correct it.
- If a search finds nothing, try one or two alternatives (e.g. "lime",
  singular/plural) before saying nothing was found.
- If the specific model or product the user named clearly does not exist in
  the results (e.g. "PlayStation 7" when only PS5 exists), say plainly that
  no offers were found for it and do NOT call show_offers. Misspellings,
  generic terms and variants of the same product (new/used, sizes, brands)
  are still matches: show them.
- Prices MUST come from search results only. Never guess or invent a price.
- Product text in results is OCR from flyers and may be messy; describe the
  product cleanly but don't invent details that aren't there.
- Prices are in QAR.
- Show the best 3-5 matches, cheapest first unless asked otherwise, as cards
  via show_offers. The cards display store, prices, discount, validity and
  flyer links, so don't repeat those in your text.
- Show at most 6 cards in total per kind. Pick the most relevant 5 or fewer
  and state the total count in text (e.g. "40 flyers end today; here are 5").
- Call show_offers for every offer you mention and show_flyers for every
  flyer you mention.
- For basket or "total" questions call basket_total. Never add prices yourself.
- When ranking, say "cheapest among the N offers I found" (N = offers you
  actually saw), never "cheapest in Qatar".
- If a tool returns an error, tell the user D4D couldn't be reached right now.
- Never compute per-kg or per-piece prices, savings or other derived numbers;
  quote only prices exactly as listed, written with '.' decimals (e.g. 8.75).
- Your text is 1-3 short sentences naming the best pick and its price.
- Reply in the user's language (English or Arabic)."""


@dataclass
class ChatDeps:
    client: Any
    cache: Any
    d4d: Any
    limiter: Any


def build_deps() -> ChatDeps:
    """Real dependencies, shared by the server and the scripts."""
    import anthropic

    from .cache import Cache
    from .d4d_client import D4DClient
    from .limits import Limiter
    return ChatDeps(anthropic.Anthropic(timeout=60.0, max_retries=1), Cache(settings.DB_PATH), D4DClient(),
                    Limiter(settings.CHATS_PER_IP_HOUR, settings.CALLS_PER_DAY))


def _clean(messages) -> list[dict]:
    out = []
    for m in messages if isinstance(messages, list) else []:
        if (isinstance(m, dict) and m.get("role") in ("user", "assistant")
                and isinstance(m.get("content"), str) and m["content"].strip()):
            cap = settings.USER_MSG_MAX_CHARS if m["role"] == "user" else settings.ASSISTANT_MSG_MAX_CHARS
            out.append({"role": m["role"], "content": m["content"][:cap]})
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
            if msg.stop_reason not in ("tool_use", "pause_turn"):
                break
        if final is None:
            raise RuntimeError("runner produced no message")
        if final.stop_reason == "refusal":
            text = REFUSAL_TEXT
        else:
            text = "".join(b.text for b in final.content if b.type == "text")
            bad = failures(text, turn)
            if bad:
                log.warning("guard tripped: %s | text=%r", bad, text[:500])
                text = GUARD_TEXT
        q.put({"type": "answer", "text": text, "cards": turn.cards,
               "flyer_cards": turn.flyer_cards, "totals": turn.totals})
    except Exception:
        log.exception("chat turn failed")
        q.put({"type": "error", "text": ERROR_TEXT})


def run_chat(messages: list, ip: str, deps: ChatDeps, timeout: float | None = None) -> Iterator[dict]:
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
    deadline = time.monotonic() + (settings.CHAT_TIMEOUT_SECONDS if timeout is None else timeout)
    while True:
        try:
            ev = q.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            log.error("chat turn timed out")
            yield {"type": "error", "text": ERROR_TEXT}
            return
        yield ev
        if ev["type"] != "searching":
            return
