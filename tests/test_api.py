import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app import main
from app.cache import Cache
from app.chat import ChatDeps
from app.limits import Limiter


class FakeClient:
    def __init__(self, text="Hello there.", stop_reason="end_turn"):
        self.calls = []
        self.text, self.stop_reason = text, stop_reason
        self.beta = NS(messages=NS(tool_runner=self._runner))

    def _runner(self, **kw):
        self.calls.append(kw)
        msg = NS(content=[NS(type="text", text=self.text)], stop_reason=self.stop_reason)
        return [msg]


def make(tmp_path, client=None, chats=20, calls=300):
    client = client or FakeClient()
    main.deps = ChatDeps(client, Cache(str(tmp_path / "c.db")), object(), Limiter(chats, calls))
    return TestClient(main.app), client


def post(tc, messages):
    r = tc.post("/api/chat", json={"messages": messages})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    return [json.loads(c[len("data: "):]) for c in r.text.split("\n\n") if c.startswith("data: ")]


U = [{"role": "user", "content": "lemons?"}]


def test_chat_streams_answer(tmp_path):
    tc, _ = make(tmp_path, FakeClient("Hello there."))
    ev = post(tc, U)
    assert ev[-1]["type"] == "answer"
    assert ev[-1]["text"] == "Hello there."
    assert ev[-1]["cards"] == [] and ev[-1]["totals"] == []


def test_chat_limit_event(tmp_path):
    tc, _ = make(tmp_path, chats=1)
    assert post(tc, U)[-1]["type"] == "answer"
    ev = post(tc, U)
    assert [e["type"] for e in ev] == ["limit"]
    assert [e["type"] for e in post(tc, U)] == ["limit"]


def test_daily_call_limit(tmp_path):
    tc, client = make(tmp_path, calls=0)
    assert [e["type"] for e in post(tc, U)] == ["limit"]
    assert client.calls[0]["messages"]  # runner built, but never advanced


def test_guard_fallback(tmp_path):
    tc, _ = make(tmp_path, FakeClient("Lemons are QAR 99.00 at Lulu."))
    assert post(tc, U)[-1]["text"] == "Here's what I found:"


def test_refusal(tmp_path):
    tc, _ = make(tmp_path, FakeClient("x", stop_reason="refusal"))
    assert post(tc, U)[-1]["text"] == "Sorry, I can't help with that request."


def test_history_capped(tmp_path):
    tc, client = make(tmp_path)
    post(tc, [{"role": "user", "content": f"u{i}"} if i % 2 == 0 else
              {"role": "assistant", "content": f"a{i}"} for i in range(29)] + [{"role": "user", "content": "x"}])
    assert len(client.calls[0]["messages"]) <= 20
    assert client.calls[0]["messages"][-1]["content"] == "x"


def test_request_settings(tmp_path):
    tc, client = make(tmp_path)
    post(tc, U)
    kw = client.calls[0]
    assert kw["max_tokens"] == 16000 and kw["output_config"] == {"effort": "low"}
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["fallbacks"] == "default"
    assert "thinking" not in kw and len(kw["tools"]) == 5


def test_bad_last_message_and_filtering(tmp_path):
    tc, client = make(tmp_path)
    ev = post(tc, [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"}])
    assert [e["type"] for e in ev] == ["error"]
    ev = post(tc, [{"role": "system", "content": "x"}, {"role": "user", "content": 5}])
    assert [e["type"] for e in ev] == ["error"]
    r = tc.post("/api/chat", json={"messages": "nope"})
    assert r.status_code == 200 and '"error"' in r.text
    assert client.calls == []


def test_client_exception_gives_error_event(tmp_path):
    class Boom(FakeClient):
        def _runner(self, **kw):
            raise RuntimeError("sk-secret")
    tc, _ = make(tmp_path, Boom())
    r = tc.post("/api/chat", json={"messages": U})
    assert r.status_code == 200 and "sk-secret" not in r.text
    assert json.loads(r.text.split("data: ")[1])["type"] == "error"


def test_searching_event_streams(tmp_path):
    class Searching(FakeClient):
        def _runner(self, **kw):
            search = kw["tools"][0]

            def gen():
                search.call({"query": "lemon"})
                yield from FakeClient._runner(self, **kw)
            return gen()
    tc, _ = make(tmp_path, Searching())
    main.deps.d4d = NS(search=lambda q: [])
    ev = post(tc, U)
    assert ev[0] == {"type": "searching", "query": "lemon"}
    assert ev[-1]["type"] == "answer"


def test_last_budget_unit_still_answers(tmp_path):
    tc, _ = make(tmp_path, calls=1)
    assert [e["type"] for e in post(tc, U)] == ["answer"]


def test_limit_trips_mid_turn(tmp_path):
    class TwoStep(FakeClient):
        def _runner(self, **kw):
            search = kw["tools"][0]

            def gen():
                search.call({"query": "lemon"})
                yield NS(content=[], stop_reason="tool_use")
                yield from FakeClient._runner(self, **kw)
            return gen()
    tc, _ = make(tmp_path, TwoStep(), calls=1)
    main.deps.d4d = NS(search=lambda q: [])
    ev = post(tc, U)
    assert [e["type"] for e in ev] == ["searching", "limit"]


def test_turn_timeout(tmp_path):
    import time
    from app.chat import run_chat

    class Slow(FakeClient):
        def _runner(self, **kw):
            def gen():
                time.sleep(2)
                yield from FakeClient._runner(self, **kw)
            return gen()
    tc, client = make(tmp_path, Slow())
    ev = list(run_chat(U, "1.1.1.1", main.deps, timeout=0.2))
    assert [e["type"] for e in ev] == ["error"]


def test_limiter_rules():
    t = [0.0]
    lim = Limiter(2, 2, clock=lambda: t[0])
    assert lim.allow_chat("a") and lim.allow_chat("a") and not lim.allow_chat("a")
    assert lim.allow_chat("b")
    t[0] = 3601
    assert lim.allow_chat("a")
    assert lim.allow_call(); lim.record_call(); lim.record_call()
    assert not lim.allow_call()
    t[0] += 86400
    assert lim.allow_call()


def test_index_served(tmp_path):
    tc, _ = make(tmp_path)
    assert tc.get("/").status_code == 200


def test_message_truncation(tmp_path):
    from app.chat import _clean
    out = _clean([{"role": "user", "content": "u" * 5000}, {"role": "assistant", "content": "a" * 5000}])
    assert len(out[0]["content"]) == 1000 and len(out[1]["content"]) == 2000


def test_oversized_body_rejected(tmp_path):
    tc, client = make(tmp_path)
    ev = post(tc, [{"role": "user", "content": "x" * 70000}])
    assert [e["type"] for e in ev] == ["error"]
    assert client.calls == []
