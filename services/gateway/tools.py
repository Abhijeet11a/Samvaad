"""Opt-in Sarvam tools. Return previews only, never mutate projects or takes."""
import asyncio
from contextlib import asynccontextmanager
from difflib import SequenceMatcher
from io import BytesIO
import re
import unicodedata
from uuid import UUID
import wave

import httpx
from services.meter import generated, check_capacity
from services.quota import word_count
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from services.gateway import production
from services.sessions import current
from services.gateway.allowance import reserve
from services.director.script import labelled_speaker, STAGE
from services.policy import exhausted, LANGUAGES, remaining_requests

router = APIRouter(prefix="/api")


@asynccontextmanager
async def provider():
    try:
        async with httpx.AsyncClient(base_url="https://api.sarvam.ai", trust_env=False,
                                     timeout=40, verify=production.LOCAL_CONTEXT) as client:
            yield client
    except (httpx.TimeoutException, TimeoutError):
        raise HTTPException(504, "Sarvam timed out. Try again later.") from None
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code == 402:
            raise HTTPException(402, exhausted()) from None
        messages = {429: "Provider rate limit reached.",
                    403: "Provider access unavailable.", 401: "Provider authorization failed."}
        raise HTTPException(code if code in messages else 502,
                            messages.get(code, "Sarvam rejected the request.")) from None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise HTTPException(502, "Could not read the Sarvam response.") from None


async def submit(client, path, **options):
    current.get().check()
    client.headers["api-subscription-key"] = await reserve()
    return (await client.post(path, **options)).raise_for_status().json()


class Dialogue(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=2000)
    language: str


class Translation(BaseModel):
    lines: list[Dialogue] = Field(min_length=1, max_length=500)
    target: str


@router.post("/translate")
@generated("translation")
async def translate(data: Translation, request: Request):
    if (data.target not in LANGUAGES or len({line.id for line in data.lines}) != len(data.lines)
            or any(line.language not in LANGUAGES or not line.text.strip() for line in data.lines)
            or sum(len(line.text) for line in data.lines) > 10000):
        raise HTTPException(422, "Check dialogue, language and length before translating.")
    needed = sum(line.language != data.target for line in data.lines)
    check_capacity(request, needed)
    if needed > (await asyncio.to_thread(remaining_requests) or 0):
        raise HTTPException(403, "Translation is unavailable for this selection. Try fewer lines or return later.")
    lines = []
    translated = 0
    async with provider() as client:
        for line in data.lines:
            text = line.text
            if line.language != data.target:
                if await request.is_disconnected():
                    raise HTTPException(409, "Translation cancelled.")
                result = await submit(client, "/translate", json={
                    "model": "sarvam-translate:v1", "input": text,
                    "source_language_code": line.language, "target_language_code": data.target})
                text = result["translated_text"].strip()
                if not text:
                    raise ValueError
                translated += max(1, word_count(text))
                needed -= 1
                check_capacity(request, translated + needed)
            lines.append(dict(id=line.id, text=text, language=data.target))
    return {"lines": lines}


def tokens(text):
    # Keep combining marks intact in Indic scripts. Ignore punctuation and case.
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c if unicodedata.category(c)[0] in "LMN" else " "
                   for c in text if c not in "'’\u200c\u200d").split()


def compare(script, result):
    transcript = result["transcript"]
    expected, heard = tokens(script), tokens(transcript)
    missing, unexpected = [], []
    for op, a, b, c, d in SequenceMatcher(None, expected, heard, autojunk=False).get_opcodes():
        if op != "equal":
            missing.extend(expected[a:b])
            unexpected.extend(heard[c:d])
    confidence = result.get("language_probability")
    if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
        confidence = None
    timestamps = [dict(word=w["text"], start=w["start"], end=w["end"])
                  for w in result.get("words") or []
                  if isinstance(w.get("text"), str) and 0 <= w["start"] <= w["end"] <= 30]
    review = not heard or expected != heard or (confidence is not None and confidence < .7)
    return dict(transcript=transcript, missing=missing, unexpected=unexpected,
                review=review, confidence=confidence, timestamps=timestamps)


class Verification(BaseModel):
    project: UUID
    take: UUID


@router.post("/verify")
@generated("transcript")
async def verify(data: Verification):
    take = next((job for job in await production.jobs(data.project)
                 if job["id"] == str(data.take) and job["state"] == "done"), None)
    if not take:
        raise HTTPException(404, "Choose a completed take in this project.")
    audio = (await production.audio(data.take)).body
    try:
        with wave.open(BytesIO(audio)) as wav:
            if wav.getnframes() > 30 * wav.getframerate():
                raise HTTPException(422, "Saaras verification supports takes up to 30 seconds.")
    except (wave.Error, EOFError):
        raise HTTPException(422, "Cannot read this take.") from None
    async with provider() as client:
        result = await submit(client, "/speech-to-text", files={"file": ("take.wav", audio, "audio/wav")},
                              data={"model": "saaras:v4", "mode": "transcribe",
                                    "timestamp_granularity": "word"})
        return await asyncio.to_thread(compare, take["text"], result)


def reflow_document(text: str) -> str:
    """Unwrap PDF print lines in labelled dialogue, never generic text imports."""
    rows = text.splitlines()
    if sum(bool(labelled_speaker(row)) for row in rows) < 2:
        return text
    output = []
    dialogue = False
    for row in rows:
        line = row.strip()
        if not line or labelled_speaker(line) or STAGE.fullmatch(line):
            dialogue = bool(labelled_speaker(line))
        elif dialogue:
            output[-1] += " " + line
            continue
        output.append(line)
    return "\n".join(output)


@router.post("/document")
@generated("text")
async def document(request: Request):
    pdf = await request.body()
    if len(pdf) > 4_000_000:
        raise HTTPException(413, "Choose a PDF up to 4 MB.")
    if (request.headers.get("content-type", "").split(";")[0] != "application/pdf"
            or not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-1024:]):
        raise HTTPException(422, "Choose a complete PDF script.")
    async with provider() as client, asyncio.timeout(120):
        job = await submit(client, "/doc-ai/v1/job/parse",
                           files={"file": ("script.pdf", pdf, "application/pdf")},
                           data={"output_format": "json", "content_type": "mixed"})
        if not re.fullmatch(r"[\w-]{1,150}", job["job_id"]):
            raise ValueError
        path = f"/doc-ai/v1/job/{job['job_id']}"
        while True:
            current.get().check()
            if await request.is_disconnected():
                raise HTTPException(409, "Document import cancelled.")
            state = (await client.get(path + "/status")).raise_for_status().json()["status"]
            if state == "completed":
                break
            if state in ("partially_completed", "failed", "rejected", "cancelled"):
                raise HTTPException(502, "Document AI could not read the entire PDF. Try a clearer scan.")
            await asyncio.sleep(2)
        result = (await client.get(path + "/results")).raise_for_status().json()
        pages = result["documents"][0]["pages"]
        text = "\n".join(block["text"] for page in sorted(pages, key=lambda p: p["page_num"])
                         for block in sorted(page["blocks"], key=lambda b: b["reading_order"])).strip()
        if not text:
            raise HTTPException(422, "No script text found. Try a clearer scan.")
        return {"text": reflow_document(text)}
