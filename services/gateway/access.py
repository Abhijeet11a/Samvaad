"""Anonymous capabilities live only in one gateway process and the calling tab."""
import asyncio
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import secrets
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from services.gateway import production, mix
from services.sessions import Scope, current
from services import policy

router = APIRouter(prefix="/api")
LIFETIME = 2 * 60 * 60
MAX_SESSIONS = 16
issued = deque()


@dataclass
class Session:
    scope: Scope
    browser: str | None = None
    requests: deque = field(default_factory=deque)
    assisted: deque = field(default_factory=deque)
    busy: int = 0


sessions: dict[str, Session] = {}


def admit(history, limit):
    now = monotonic()
    while history and history[0] <= now - 60:
        history.popleft()
    if len(history) >= limit:
        return False
    history.append(now)
    return True


def reject(code, detail):
    return JSONResponse({"detail": detail}, code, headers={"Cache-Control": "no-store"})


async def restrict(request: Request, call_next):
    path = request.url.path
    if request.method in ("POST", "DELETE"):
        if not policy.hosted and request.headers.get("origin") != "http://127.0.0.1:5173":
            return reject(403, "Open the local studio to continue.")
        size = request.headers.get("content-length", "0" if request.method == "DELETE" else "")
        limit = 4_000_000 if path.startswith(("/api/projects", "/api/exports/")) or path in {
            "/api/document", "/api/dictate", "/api/alternate", "/api/translate"} else 65000
        if policy.hosted and path.startswith(("/api/projects", "/api/alternate")):
            limit = 500_000
        if not size.isdigit() or len(size) > 7 or int(size) > limit or "transfer-encoding" in request.headers:
            return reject(413, "Request too large.")
    if request.method == "POST" and path == "/api/session":
        response = await call_next(request)
    else:
        token = request.headers.get("authorization", "")
        session = sessions.get(token)
        if not session or session.scope.expires <= monotonic():
            response = reject(401, "Session ended. Start a new session.")
            response.headers["WWW-Authenticate"] = "Bearer"
            return response
        if policy.hosted and session.browser != request.state.browser_id:
            return reject(403, "Open this project in the original browser.")
        deleting = path in {"/api/session", "/api/discard"}
        assisted = path in {"/api/dubs", "/api/analyze", "/api/write", "/api/document", "/api/dictate",
                            "/api/review", "/api/translate", "/api/verify"}
        if not deleting and (not admit(session.requests, 600)
                             or assisted and (session.busy >= 3 or not admit(session.assisted, 20))):
            return reject(429, "Session is busy. Try again shortly.")
        marker = current.set(session.scope)
        session.busy += int(assisted)
        try:
            response = await call_next(request)
        finally:
            session.busy -= int(assisted)
            current.reset(marker)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@router.post("/session")
async def start(request: Request):
    if policy.hosted and sum(s.browser == request.state.browser_id for s in sessions.values()) >= 2:
        raise HTTPException(429, "Close an unused Studio tab before starting another session.")
    if len(sessions) >= MAX_SESSIONS or not admit(issued, 45):
        raise HTTPException(429, "Session limit reached. Close unused sessions and try again shortly.")
    token = secrets.token_urlsafe(32)
    sessions["Bearer " + token] = Session(Scope(uuid4(), monotonic() + LIFETIME),
                                           getattr(request.state, "browser_id", None))
    return {"token": token}


async def revoke(token):
    session = sessions.pop(token, None)
    if not session:
        return True
    session.scope.closed.set()
    mix.discard(session.scope)
    if policy.hosted:
        from services.gateway import dubs
        dubs.jobs.pop(session.scope, None)
    marker = current.set(session.scope)
    try:
        # Each service also expires its own store if unreachable during cleanup.
        results = await asyncio.gather(*(production.call(url + "/discard", {})
                                         for url in session.scope.services),
                                       return_exceptions=True)
        return all(result == {"deleted": True} for result in results)
    finally:
        current.reset(marker)


@router.delete("/session")
@router.post("/discard")
async def discard(request: Request):
    if not await revoke(request.headers["authorization"]):
        raise HTTPException(503, "Access revoked. A service could not confirm cleanup before expiry.")
    return {"deleted": True}


async def sweep():
    while True:
        await asyncio.sleep(30)
        for token, session in list(sessions.items()):
            if session.scope.expires <= monotonic():
                await revoke(token)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(sweep())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        if policy.hosted:
            await asyncio.gather(*(revoke(token) for token in list(sessions)))
        sessions.clear()
