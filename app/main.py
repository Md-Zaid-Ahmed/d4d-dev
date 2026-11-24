"""FastAPI app: static page plus the SSE chat endpoint."""
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .chat import ERROR_TEXT, ChatDeps, build_deps, run_chat

STATIC = Path(__file__).resolve().parent.parent / "static"
deps: ChatDeps | None = None  # tests assign a fake; startup builds the real one


@asynccontextmanager
async def lifespan(app):
    global deps
    if deps is None:
        deps = build_deps()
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
        raw = await request.body()
        if len(raw) > settings.MAX_BODY_BYTES:
            return StreamingResponse(_sse([{"type": "error", "text": ERROR_TEXT}]),
                                     media_type="text/event-stream")
        body = json.loads(raw)
        messages = body.get("messages") if isinstance(body, dict) else None
    except Exception:
        messages = None
    ip = request.client.host if request.client else "unknown"
    if deps is None:
        events = iter([{"type": "error", "text": ERROR_TEXT}])
    else:
        events = run_chat(messages, ip, deps)
    return StreamingResponse(_sse(events), media_type="text/event-stream")
