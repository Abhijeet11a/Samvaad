"""Per-launch service authentication and separate, in-memory session stores."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from math import isfinite
import os
import secrets
import sqlite3
from threading import Event, RLock
from time import monotonic
from uuid import UUID

from fastapi import HTTPException
from fastapi.responses import JSONResponse


@dataclass(frozen=True)
class Scope:
    owner: UUID
    expires: float

    # Local gateway state only. Internal requests propagate the immutable identity.
    services: set[str] = field(default_factory=set, compare=False)
    closed: Event = field(default_factory=Event, compare=False)

    def check(self):
        if self.closed.is_set() or self.expires <= monotonic():
            raise HTTPException(401, "Session ended.")

    def headers(self):
        return {"X-Service-Token": os.environ["SAMVAAD_SERVICE_TOKEN"],
                "X-Owner": str(self.owner), "X-Expires": str(self.expires)}


current: ContextVar[Scope] = ContextVar("studio_scope")


class Vault:
    """One process per service. Hold the lock only for local DB work."""
    def __init__(self, schema):
        self.schema = schema
        self.lock = RLock()
        self.dbs: dict[Scope, sqlite3.Connection] = {}
        self.revoked: set[Scope] = set()

    def expire(self):
        with self.lock:
            now = monotonic()
            for scope in list(self.dbs):
                if scope.expires <= now:
                    self.dbs.pop(scope).close()
            self.revoked = {scope for scope in self.revoked if scope.expires > now}

    async def sweep(self):
        while True:
            await asyncio.sleep(30)
            await asyncio.to_thread(self.expire)

    def discard(self, scope):
        with self.lock:
            # A late request admitted before deletion must not reopen this store.
            self.revoked.add(scope)
            if scope in self.dbs:
                self.dbs.pop(scope).close()

    async def authorize(self, request, call_next):
        expected = os.getenv("SAMVAAD_SERVICE_TOKEN")
        token = request.headers.get("x-service-token", "")
        if not expected or not secrets.compare_digest(token.encode(), expected.encode()):
            return JSONResponse({"detail": "Unauthorized service request."}, 403)
        try:
            scope = Scope(UUID(request.headers["x-owner"]), float(request.headers["x-expires"]))
            if not isfinite(scope.expires):
                raise ValueError
        except (KeyError, ValueError):
            return JSONResponse({"detail": "Invalid session."}, 403)
        marker = current.set(scope)
        try:
            if request.url.path == "/discard" and request.method == "POST":
                await asyncio.to_thread(self.discard, scope)
                return JSONResponse({"deleted": True})
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response
        finally:
            current.reset(marker)

    @contextmanager
    def transaction(self):
        scope = current.get()
        with self.lock:
            if scope in self.revoked or scope.expires <= monotonic():
                raise HTTPException(401, "Session ended.")
            if scope not in self.dbs:
                db = sqlite3.connect(":memory:", check_same_thread=False)
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA temp_store=MEMORY")
                db.executescript(self.schema)
                self.dbs[scope] = db
            with self.dbs[scope] as db:
                yield db
