"""Run the 10 scripted demo questions through the real chat stack (uses the Claude API)."""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from app.chat import GUARD_TEXT, build_deps, run_chat  # noqa: E402
from app.limits import Limiter  # noqa: E402

QUESTIONS = {
    1: "Find rice offers below 20 QAR",
    2: "Cheapest chicken in Doha this week",
    3: "Show me iPhone 16 deals",
    4: "What offers does LuLu have?",
    5: "Which offers end today?",
    6: "My list: milk, eggs, rice. Which store is cheapest?",
    7: "أرخص دجاج في الدوحة",
    8: "only Carrefour",
    9: "detergnt offers",
    10: "PlayStation 7",
}


GUARD_FAILS = []


class _GuardLog(logging.Handler):
    def emit(self, record):
        if record.msg.startswith("guard tripped"):
            GUARD_FAILS.append(record.args[0])


logging.getLogger("d4d.chat").addHandler(_GuardLog())

NONE_WORDS = ("no offers", "couldn't find", "could not find", "didn't find", "nothing", "not find",
              "لم أجد", "لا توجد")


def verdict(n, final):
    if final is None or final["type"] != "answer":
        return False, "no answer event"
    c, f, t = len(final["cards"]), len(final["flyer_cards"]), final["totals"]
    if n in (1, 2, 3, 7):
        return c > 0, "needs product cards"
    if n in (4, 5):
        return 0 < f <= 6, "needs 1-6 flyer cards"
    if n == 6:
        return bool(t), "needs totals"
    if n == 10:
        return c == 0 and any(w in final["text"].lower() for w in NONE_WORDS), "needs 0 cards and a not-found message"
    return True, ""


def ask(n, messages, deps):
    searches, final = [], None
    for ev in run_chat(messages, "demo-check", deps):
        if ev["type"] == "searching":
            searches.append(ev["query"])
        else:
            final = ev
    print(f"\n[{n}] {messages[-1]['content']}")
    print(f"  searches: {searches}")
    if final is None:
        print("  RESULT: no final event")
        print("  VERDICT: FAIL")
        return {"type": "error", "text": ""}
    ok, why = verdict(n, final)
    if final["type"] == "answer":
        text = final["text"]
        print(f"  cards: {len(final['cards'])}  flyer_cards: {len(final['flyer_cards'])}  totals: {final['totals']}")
        print(f"  answer: {text[:200]!r}")
        tripped = text == GUARD_TEXT
        print(f"  guard tripped: {tripped}")
        if tripped:
            print(f"  failing numbers: {GUARD_FAILS[-1] if GUARD_FAILS else 'unknown'}")
            ok, why = False, "guard tripped"
    else:
        print(f"  RESULT: {final['type']} -> {final.get('text')}")
    print(f"  VERDICT: {'PASS' if ok else 'FAIL (' + why + ')'}")
    return final


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated question numbers, e.g. 4,5")
    args = ap.parse_args()
    only = {int(x) for x in args.only.split(",")} if args.only else None
    deps = build_deps()
    deps.limiter = Limiter(1000, 1000)
    history2 = None
    for n, q in QUESTIONS.items():
        if n == 8:
            if only is not None and 8 not in only:
                continue
            if history2 is None:  # question 2 not run in this invocation; skip needs it
                if only is not None:
                    f = ask(2, [{"role": "user", "content": QUESTIONS[2]}], deps)
                    history2 = [{"role": "user", "content": QUESTIONS[2]},
                                {"role": "assistant", "content": f.get("text", "")}]
                else:
                    continue
            msgs = history2 + [{"role": "user", "content": q}]
        else:
            if only is not None and n not in only:
                continue
            msgs = [{"role": "user", "content": q}]
        final = ask(n, msgs, deps)
        if n == 2:
            history2 = msgs + [{"role": "assistant", "content": final.get("text", "")}]


if __name__ == "__main__":
    main()
