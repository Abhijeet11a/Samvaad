"""Loopback-only gateway for the single-user development studio."""
import os
from pathlib import Path
import sqlite3

import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

PRIVATE = Path(__file__).resolve().parents[2] / ".private"
SAMPLES = {"happy": "Happy", "sad": "Sad"}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])


def available():
    return reserve(check_only=True)


def reserve(check_only=False):
    limit = os.getenv("SAMVAAD_LIVE_REQUESTS", "0")
    if not os.getenv("SARVAM_API_KEY") or limit not in {str(i) for i in range(1, 13)}:
        return False
    PRIVATE.mkdir(exist_ok=True)
    db = sqlite3.connect(PRIVATE / "usage.sqlite")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS requests (at_utc TEXT DEFAULT CURRENT_TIMESTAMP)")
            if db.execute("SELECT count(*) FROM requests").fetchone()[0] >= int(limit):
                return False
            if not check_only:
                db.execute("INSERT INTO requests DEFAULT VALUES")
            return True
    finally:
        db.close()


@app.middleware("http")
async def restrict(request: Request, call_next):
    if request.method == "POST":
        if request.headers.get("origin") != "http://127.0.0.1:5173":
            return JSONResponse({"detail": "Open the local studio to analyze a script."}, 403)
        size = request.headers.get("content-length", "")
        if not size.isdigit() or len(size) > 5 or int(size) > 65000 or "transfer-encoding" in request.headers:
            return JSONResponse({"detail": "Request too large."}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/status")
def status():
    return {"sarvam": available(), "samples": [
        {"label": label, "url": f"/api/samples/{key}"}
        for key, label in SAMPLES.items() if (PRIVATE / f"{key}.wav").is_file()
    ]}


@app.get("/api/samples/{key}")
def sample(key: str):
    if key not in SAMPLES or not (PRIVATE / f"{key}.wav").is_file():
        raise HTTPException(404, "Sample unavailable.")
    return FileResponse(PRIVATE / f"{key}.wav", media_type="audio/wav")


@app.post("/api/analyze")
async def analyze(request: Request):
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400, "Expected JSON.")
    if (not isinstance(data, dict) or set(data) != {"text", "mode"}
            or data["mode"] not in ("local", "sarvam")
            or not isinstance(data["text"], str) or not data["text"].strip()
            or len(data["text"]) > 10000):
        raise HTTPException(422, "Enter a script of up to 10,000 characters.")
    if data["mode"] == "sarvam" and not reserve():
        raise HTTPException(403, "Live analysis disabled or budget exhausted.")
    try:
        async with httpx.AsyncClient(timeout=95, trust_env=False) as client:
            result = await client.post("http://127.0.0.1:8001/analyze", json=data,
                headers={"X-Service-Token": os.environ["SAMVAAD_SERVICE_TOKEN"]})
        if result.status_code in (413, 422):
            raise HTTPException(422, "Try a shorter script with fewer blocks.")
        failures = {402: "Provider credits exhausted. Use local analysis.",
                    429: "Provider rate limit reached. Wait before trying again.",
                    504: "Provider timed out. Check usage before retrying."}
        if result.status_code in failures:
            raise HTTPException(result.status_code, failures[result.status_code])
        result.raise_for_status()
        body = result.json()
        if "".join(block["text"] for block in body["blocks"]) != data["text"]:
            raise ValueError
        return body
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Analysis failed. Your script is unchanged. Try local analysis.")
