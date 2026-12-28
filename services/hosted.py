"""Render entry point. A single process owns the temporary studio and its workers."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from ipaddress import ip_address
import logging
import os
import re
from pathlib import Path
import secrets

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from services import brevo, email_auth, identity, meter, policy, quota
from services.gateway import access, main, mix, dubs
from services.projects import main as projects
from services.voice import worker

WEB = Path(__file__).resolve().parents[1] / "web"
ACCOUNT = email_auth.PATHS | {"/api/account", "/api/auth/google", "/api/auth/callback", "/api/logout", "/api/feedback"}


async def configured():
    if os.getenv("PUBLIC_STUDIO") != "enabled":
        return False
    if os.getenv("PREPAID_ONLY") != "confirmed" or not all(
            os.getenv(k, "").strip() for k in ("SARVAM_API_KEY", "SARVAM_TTS_MODEL", "DATABASE_URL")):
        stage = "provider configuration"
    elif not await identity.ready():
        stage = "identity"
    elif not await asyncio.to_thread(quota.ready):
        stage = "quota"
    else:
        return True
    logging.getLogger("uvicorn.error").warning("Studio locked during %s check", stage)
    return False


@asynccontextmanager
async def lifespan(app):
    async with AsyncExitStack() as stack:
        if await configured():
            if app.state.email_sender is not None and not await asyncio.to_thread(email_auth.ready):
                app.state.email_sender = None
            # The hosted process never reads workstation allowances or .env files.
            def temporary(module, name, value):
                stack.callback(setattr, module, name, getattr(module, name))
                setattr(module, name, value)

            temporary(policy, "hosted", True)
            if "SAMVAAD_SERVICE_TOKEN" in os.environ:
                stack.callback(os.environ.__setitem__, "SAMVAAD_SERVICE_TOKEN", os.environ["SAMVAAD_SERVICE_TOKEN"])
            else:
                stack.callback(os.environ.pop, "SAMVAAD_SERVICE_TOKEN", None)
            os.environ["SAMVAAD_SERVICE_TOKEN"] = secrets.token_urlsafe()
            temporary(worker, "SESSION_AUDIO", 24 << 20)
            temporary(worker, "MAX_AUDIO", 60 << 20)
            temporary(worker, "MAX_TAKE", 6 << 20)
            temporary(access, "MAX_SESSIONS", 6)
            temporary(mix, "slots", asyncio.Semaphore(1))
            await stack.enter_async_context(projects.lifespan(app))
            await stack.enter_async_context(worker.lifespan(app))
            app.state.live = True
        try:
            yield
        finally:
            app.state.live = False


async def studio(request, call_next):
    principal = await identity.authenticate(request)
    token = meter.actor.set(principal)
    key = meter.operation.set(request.headers.get("idempotency-key", ""))
    try:
        return await access.restrict(request, call_next)
    finally:
        meter.actor.reset(token)
        meter.operation.reset(key)


def create_app(web: Path):
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
                  redirect_slashes=False)
    app.state.live = False
    app.state.email_sender = brevo.configured_sender()
    app.include_router(identity.router)
    app.include_router(dubs.router)
    app.include_router(email_auth.router)
    app.include_router(main.app.router)
    app.add_exception_handler(RequestValidationError, main.invalid)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        path = request.url.path
        if path.lstrip("/").split("/", 1)[0].lower() != "api":
            return await call_next(request)
        if not app.state.live or not path.startswith("/api/"):
            return access.reject(403, "Hosted studio access is disabled.")
        origin = os.environ["PUBLIC_ORIGIN"]
        if any(len(request.headers.getlist(name)) > 1 for name in
               ("origin", "host", "x-forwarded-for", "x-forwarded-proto", "content-length", "content-type")):
            return access.reject(400, "Ambiguous headers.")
        if "https://" + request.headers.get("host", "") != origin:
            return access.reject(403, "Invalid host.")
        # Render terminates TLS. Trust only the nearest hop appended by the edge.
        if request.url.scheme != "https":
            proto = request.headers.get("x-forwarded-proto", "").split(",")[-1].strip()
            try:
                ip = ip_address(request.headers.get("x-forwarded-for", "").split(",")[-1].strip())
            except ValueError:
                return access.reject(403, "Secure connection required.")
            if proto != "https":
                return access.reject(403, "Secure connection required.")
            request.scope["client"] = (str(ip), 0)
        if request.method != "GET":
            if request.method not in {"POST", "DELETE"} or request.headers.get("origin") != origin:
                return access.reject(403, "Use the original Samvaad tab.")
            if path in ACCOUNT:
                length = request.headers.get("content-length", "0")
                if (not length.isdigit() or len(length) > 5 or int(length) > 16000
                        or "transfer-encoding" in request.headers):
                    return access.reject(413, "Request too large.")
        if path in email_auth.PATHS:
            if not email_auth.enabled(request):
                return access.reject(503, "Email access is unavailable.")
            if (request.method != "POST" or request.url.query or
                    request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json"
                    or not request.headers.get("content-length")):
                return access.reject(400, "Expected a JSON request.")
        try:
            if path in {"/api/auth/google", identity.CALLBACK} and os.getenv("PAUSE_GOOGLE_AUTH") == "1":
                return access.reject(503, "Google sign-in is paused during a security review.")
            if path in ACCOUNT:
                response = await call_next(request)
                if response.status_code == 200:
                    browsers = getattr(request.state, "revoked_browsers", set())
                    if path == "/api/logout":
                        browsers.add(request.state.browser_id)
                    if browsers:
                        await asyncio.gather(*(access.revoke(key) for key, session in list(access.sessions.items())
                                               if session.browser in browsers))
            else:
                response = await studio(request, call_next)
        except HTTPException as exc:
            return access.reject(exc.status_code, exc.detail)
        except Exception:
            # Never return or log provider payloads, credentials or database exceptions.
            return access.reject(503, "Service unavailable. Please try again later.")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/healthz")
    async def health():
        return {"status": "ok", "live": app.state.live}

    app.mount("/assets", StaticFiles(directory=web / "assets"))

    @app.get("/mark.svg")
    async def icon():
        return FileResponse(web / "mark.svg")

    @app.get("/")
    @app.get("/{page}")
    async def frontend(request: Request, page: str = ""):
        if "." in page:
            return JSONResponse({"detail": "Not found"}, 404)
        html = (web / "index.html").read_text(encoding="utf8")
        if app.state.live:
            html = html.replace("<head>", '<head><meta name="samvaad-mode" content="public">', 1)
            if os.getenv("PAUSE_GOOGLE_AUTH") == "1":
                html = html.replace("<head>", '<head><meta name="auth-paused" content="true">', 1)
        verification = os.getenv("GOOGLE_SITE_VERIFICATION", "")
        if (request.url.path == "/" and "https://" + request.headers.get("host", "") == os.getenv("PUBLIC_ORIGIN")
                and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", verification)):
            tag = f'<meta name="google-site-verification" content="{verification}" />'
            html = html.replace("<head>", "<head>" + tag, 1)
        return HTMLResponse(html, headers={
            "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                       "media-src 'self' blob:; frame-ancestors 'none'; "
                                       "object-src 'none'; base-uri 'none'; form-action 'self'",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "microphone=(self), camera=()" if app.state.live else "microphone=(), camera=()",
        })

    return app


if __name__ == "__main__":
    uvicorn.run(create_app(WEB), host="0.0.0.0", port=int(os.getenv("PORT", "10000")),
                workers=1, limit_concurrency=24, timeout_keep_alive=5,
                proxy_headers=False, access_log=False)
