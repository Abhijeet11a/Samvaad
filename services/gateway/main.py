"""Loopback-only gateway for the temporary studio."""
import os
import asyncio
from services.policy import EXHAUSTED, reserve, remaining_requests
from services.director.script import labelled_speaker, split_script
from services.gateway.production import router
from services.gateway import assistance, tools, mix, access, writing, languages

import httpx
from services.meter import generated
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
@generated("direction")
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
    assisted = data["mode"] == "sarvam"
    chunks = [data]
    if assisted:
        count = len(split_script(data["text"]))
        if count > 64:
            raise HTTPException(422, "AI direction supports up to 64 lines. Split this script into scenes.")
        if count > 16:
            chunks = [dict(data, window=[i, min(count, i+16)]) for i in range(0, count, 16)]
        # Fresh generation only. Studio resumes missing takes without re-analysis.
        available = await asyncio.to_thread(remaining_requests)
        estimate = count + len(chunks)
        from services import policy
        if policy.hosted and (available or 0) < estimate:
            raise HTTPException(503, "Generation is unavailable for this script. Try a shorter scene.")
        if available is not None and available < estimate:
            raise HTTPException(409, f"Estimated {estimate} requests for direction and speech. "
                                     f"{available} local attempts left. Nothing was sent. "
                                     "Open Studio to record individual lines.")
    try:
        body = {"mode": data["mode"], "blocks": []}
        failures = {402: EXHAUSTED,
                    413: "The script is too large for AI direction.",
                    422: "The script could not be directed automatically.",
                    429: "AI direction is busy. Try again later.",
                    502: "AI direction did not return a complete, valid plan.",
                    504: "AI direction timed out."}
        async with httpx.AsyncClient(timeout=75, trust_env=False, verify=tools.production.LOCAL_CONTEXT,
                                     **tools.production.internal(8001)) as client:
            for chunk in chunks:
                if await request.is_disconnected():
                    raise HTTPException(409, "Analysis cancelled.")
                if assisted and not await asyncio.to_thread(reserve):
                    raise HTTPException(403, "AI direction is unavailable.")
                result = await client.post("http://127.0.0.1:8001/analyze", json=chunk,
                    headers={"X-Service-Token": os.environ["SAMVAAD_SERVICE_TOKEN"]})
                if result.status_code == 502:
                    # Only relay known director messages, never upstream bodies.
                    try:
                        detail = result.json().get("detail")
                    except (ValueError, AttributeError):
                        detail = None
                    if detail in ("AI direction returned an incomplete response.",
                                  "AI direction service rejected the request."):
                        raise HTTPException(502, detail)
                if result.status_code in failures:
                    raise HTTPException(result.status_code, failures[result.status_code])
                result.raise_for_status()
                part = result.json()
                if part["mode"] != data["mode"]:
                    raise ValueError
                body["blocks"].extend(part["blocks"])
        if "".join(block["text"] for block in body["blocks"]) != data["text"]:
            raise ValueError
        if data["mode"] == "sarvam":
            # Authored labels win over guesses, including when the model
            # mistakes the speaker cue for part of the narration.
            for block in body["blocks"]:
                if speaker := labelled_speaker(block["text"]):
                    if (block.get("speaker") or "").casefold() != speaker.casefold():
                        block.pop("voice_type", None)
                    block["speaker"] = speaker
                    block["kind"] = "narration" if speaker == "Narrator" else "dialogue"
            await languages.enrich(body, request)
        return body
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Analysis failed. Your script is unchanged.")
