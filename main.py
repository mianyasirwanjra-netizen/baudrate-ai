"""SYSOP-96 BBS web server.

Run locally:  uvicorn main:app --reload
Env: PORT (default 8000), SYSOP_DB (SQLite path), LLM_API_KEY / LLM_PROVIDER.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager, closing
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import db, fsm, llm

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="SYSOP-96 BBS", version="1.0.0", lifespan=lifespan)


class SessionIn(BaseModel):
    sid: str | None = Field(default=None, max_length=64)


class InputIn(BaseModel):
    sid: str = Field(max_length=64)
    text: str = Field(default="", max_length=2000)


class CommandIn(BaseModel):
    sid: str | None = Field(default=None, max_length=64)
    text: str = Field(default="", max_length=2000)


# Plain `def` endpoints run in FastAPI's thread pool, so the blocking sandbox
# subprocess and LLM calls never stall the event loop.
@app.post("/api/session")
def open_session(body: SessionIn | None = None) -> dict:
    """Start a session, or resume `sid` at its saved state (R1.7)."""
    with closing(db.connect()) as conn:
        if body and body.sid:
            found = fsm.resume(conn, body.sid)
            if found:
                s, reply = found
                return {"sid": s["sid"], "resumed": True, **reply}
        s, reply = fsm.new_session(conn)
        return {"sid": s["sid"], "resumed": False, **reply}


@app.post("/api/input")
def send_input(body: InputIn) -> dict:
    with closing(db.connect()) as conn:
        s = db.load_session(conn, body.sid)
        if s is None:
            raise HTTPException(status_code=404, detail="unknown session")
        return {"sid": s["sid"], **fsm.step(conn, s, body.text)}


@app.post("/api/command")
def command(body: CommandIn) -> dict:
    """One endpoint for both: no sid starts a session, otherwise sends input."""
    with closing(db.connect()) as conn:
        s = db.load_session(conn, body.sid) if body.sid else None
        if s is None:
            s, reply = fsm.new_session(conn)
            return {"sid": s["sid"], "resumed": False, **reply}
        return {"sid": s["sid"], **fsm.step(conn, s, body.text)}


@app.get("/api/health")
def health() -> dict:
    try:
        with closing(db.connect()) as conn:
            conn.execute("SELECT 1 FROM boards LIMIT 1").fetchone()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ok", "ai": llm.provider() or "offline-kb"}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html", media_type="text/html")


if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
