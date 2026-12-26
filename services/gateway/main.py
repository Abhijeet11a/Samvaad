"""Loopback-only gateway for the temporary studio."""
import os
import asyncio
from services.policy import reserve, remaining_requests
from services.director.script import labelled_speaker
from services.gateway.production import router
from services.gateway import assistance, tools, mix, access, writing, languages

import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

app = FastAPI(lifespan=access.lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)
app.include_router(assistance.router)
app.include_router(tools.router)
app.include_router(mix.router)
app.include_router(access.router)
app.include_router(writing.router)
app.middleware("http")(access.restrict)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Check the submitted fields and limits."}, 422)


@app.get("/api/status")
def status():
    return {"sarvam": bool(remaining_requests()), "samples": []}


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
    if data["mode"] == "sarvam" and not await asyncio.to_thread(reserve):
        raise HTTPException(403, "AI direction is unavailable. Local direction is still available.")
    try:
        async with httpx.AsyncClient(timeout=95, trust_env=False, verify=tools.production.LOCAL_CONTEXT) as client:
            result = await client.post("http://127.0.0.1:8001/analyze", json=data,
                headers={"X-Service-Token": os.environ["SAMVAAD_SERVICE_TOKEN"]})
        if result.status_code in (413, 422):
            raise HTTPException(422, "Try a shorter script with fewer blocks.")
        failures = {402: "AI direction is currently unavailable.",
                    429: "Provider rate limit reached. Wait before trying again.",
                    504: "Analysis took too long. Try again later."}
        if result.status_code in failures:
            raise HTTPException(result.status_code, failures[result.status_code])
        result.raise_for_status()
        body = result.json()
        if "".join(block["text"] for block in body["blocks"]) != data["text"]:
            raise ValueError
        if data["mode"] == "sarvam":
            # Authored labels win over guesses, including when the model
            # mistakes the speaker cue for part of the narration.
            for block in body["blocks"]:
                if speaker := labelled_speaker(block["text"]):
                    block["speaker"] = speaker
                    block["kind"] = "narration" if speaker == "Narrator" else "dialogue"
            await languages.enrich(body, request)
        return body
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Analysis failed. Your script is unchanged. Try local analysis.")
