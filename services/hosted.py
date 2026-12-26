"""Hosted web entry point. Never expose the anonymous workstation gateway."""
import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

WEB = Path(__file__).resolve().parents[1] / "web"


def create_app(web: Path):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        # No configuration flag can substitute for verified identity and durable
        # spend reservations. Keep all internal services dormant while locked.
        if request.url.path.lstrip("/").split("/", 1)[0].lower() == "api":
            return JSONResponse({"detail": "Hosted studio access is disabled."}, 403,
                                headers={"Cache-Control": "no-store"})
        return await call_next(request)

    @app.get("/healthz")
    async def health():
        return {"status": "ok", "live": False}

    app.mount("/assets", StaticFiles(directory=web / "assets"))

    @app.get("/mark.svg")
    async def icon():
        return FileResponse(web / "mark.svg")

    @app.get("/")
    @app.get("/{page}")
    async def frontend(page: str = ""):
        if "." in page:
            return JSONResponse({"detail": "Not found"}, 404)
        return FileResponse(web / "index.html", headers={
            "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                       "frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
            "Permissions-Policy": "microphone=(), camera=()",
        })

    return app


if __name__ == "__main__":
    uvicorn.run(create_app(WEB), host="0.0.0.0", port=int(os.getenv("PORT", "10000")),
                workers=1, limit_concurrency=24, timeout_keep_alive=5,
                proxy_headers=False, access_log=False)
