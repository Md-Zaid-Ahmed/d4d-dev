"""FastAPI app: static page plus the SSE chat endpoint."""
import json
from contextlib import asynccontextmanager
from pathlib import Path

import anthropic
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .cache import Cache
from .chat import ERROR_TEXT, ChatDeps, run_chat
from .config import settings
from .d4d_client import D4DClient
from .limits import Limiter

STATIC = Path(__file__).resolve().parent.parent / "static"
deps: ChatDeps | None = None  # tests assign a fake; startup builds the real one


@asynccontextmanager
async def lifespan(app):
    global deps
    if deps is None:
        deps = ChatDeps(anthropic.Anthropic(timeout=60.0, max_retries=1), Cache(settings.DB_PATH), D4DClient(),
                        Limiter(settings.CHATS_PER_IP_HOUR, settings.CALLS_PER_DAY))
    yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


def _sse(events):
    for ev in events:
        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


@app.post("/api/chat")
async def chat(request: Request):
    try:
        body = await request.json()
        messages = body.get("messages") if isinstance(body, dict) else None
    except Exception:
        messages = None
    ip = request.client.host if request.client else "unknown"
    if deps is None:
        events = iter([{"type": "error", "text": ERROR_TEXT}])
    else:
        events = run_chat(messages, ip, deps)
    return StreamingResponse(_sse(events), media_type="text/event-stream")
