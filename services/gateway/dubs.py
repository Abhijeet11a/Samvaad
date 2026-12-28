"""Authenticated, session-bound dubbing of a previously rendered studio mix."""
import asyncio
from dataclasses import dataclass, field
import io
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4
import wave

from fastapi import APIRouter, HTTPException, Request, Response

from services import meter, quota
from services.sessions import Scope, current
from services.gateway import dub_provider as provider, mix

router = APIRouter(prefix="/api/dubs")
MAX_SECONDS = 30
media_slot = asyncio.Semaphore(1)


@dataclass
class Dub:
    principal: str
    target: str
    key: UUID = field(default_factory=uuid4)
    remote: str = ""
    state: str = "pending"
    progress: int | None = None
    next_check: float = 0
    busy: bool = False
    wav: bytes | None = None


jobs: dict[Scope, Dub] = {}


def owned(key=None):
    scope = current.get()
    scope.check()
    job = jobs.get(scope)
    if job and job.principal != meter.actor.get()[0]:
        job = None
    if key is not None and (not job or job.key != key):
        raise HTTPException(404, "Dub not found in this session.")
    return job


@router.get("")
async def summary():
    principal, signed = meter.actor.get()
    remaining, limit = await asyncio.to_thread(quota.dub_allowance, principal, signed)
    data = dict(remaining=remaining, limit=limit, maxSeconds=MAX_SECONDS)
    if signed is quota.UNLIMITED:
        data["unlimited"] = True
    if job := owned():
        data.update(job=job.key, state=job.state, progress=job.progress, target=job.target)
    return data


def clip(scope, export_id, start, end):
    saved = mix.exports.get(scope)
    if not saved or saved[0] != export_id:
        raise HTTPException(422, "Export your WAV again in this tab.")
    saved[1].seek(0)
    with wave.open(saved[1], "rb") as wav:
        rate = wav.getframerate()
        if not (0 <= start < end <= wav.getnframes() and rate <= end-start <= MAX_SECONDS * rate):
            raise HTTPException(422, "Choose 1 to 30 seconds within this recording.")
        wav.setpos(start)
        frames = wav.readframes(end-start)
        if len(frames) != (end-start)*wav.getnchannels()*wav.getsampwidth():
            raise HTTPException(422, "Export your WAV again.")
        out = io.BytesIO()
        with wave.open(out, "wb") as dest:
            dest.setparams(wav.getparams())
            dest.writeframes(frames)
        return out.getvalue()


@router.post("", status_code=202)
async def submit(request: Request, source: str, target: str, speakers: int, consent: Literal["synthetic-only"],
                 export: UUID, start: int, end: int):
    scope = current.get()
    principal, signed = meter.actor.get()
    try:
        operation = UUID(meter.operation.get())
    except (ValueError, LookupError):
        raise HTTPException(422, "A request identifier is required.") from None
    if (source not in provider.LANGUAGES or target not in provider.LANGUAGES or source == target
            or not 1 <= speakers <= 9 or request.headers.get("content-length") != "0"):
        raise HTTPException(422, "Check the WAV, languages and speaker count.")
    scope.check()
    audio = clip(scope, export, start, end)
    if any(j.principal == principal and (j.state in ("pending", "exporting") or j.busy) for j in jobs.values()):
        raise HTTPException(409, "Check your existing dub in its original tab before starting another.")
    previous = jobs.get(scope)
    job = jobs[scope] = Dub(principal, target)
    try:
        month = quota.dub_month()
        await asyncio.to_thread(quota.dub_allowance, principal, signed, operation, month=month)
    except (Exception, asyncio.CancelledError):
        if jobs.get(scope) is job:
            if previous:
                jobs[scope] = previous
            else:
                jobs.pop(scope)
        raise
    try:
        scope.check()
        job.remote = await provider.submit(audio, source, target, speakers,
                                           on_start=lambda remote: setattr(job, "remote", remote))
    except (Exception, asyncio.CancelledError):
        # If start lost its response, status checks must use the same remote ID.
        if not job.remote:
            job.state = "failed"
            if signed is not quota.UNLIMITED:
                await asyncio.shield(asyncio.to_thread(quota.release_dub, principal, month, operation))
        raise
    return {"job": job.key}


@router.get("/{key}")
async def status(key: UUID):
    job = owned(key)
    if job.state in ("pending", "exporting") and job.remote and monotonic() >= job.next_check and not job.busy:
        job.busy = True
        try:
            result = await provider.status(job.remote, job.target)
            job.state = result["state"]
            job.progress = result.get("progress")
        finally:
            job.next_check = monotonic() + 5
            job.busy = False
    return {"state": job.state, "progress": job.progress}


@router.get("/{key}/{format}")
async def download(key: UUID, format: Literal["wav", "mp3"]):
    job = owned(key)
    if job.state != "completed":
        raise HTTPException(409, "Your dub is not ready.")
    if job.busy or media_slot.locked():
        raise HTTPException(429, "Another audio download is being prepared. Try again shortly.")
    async with media_slot:
        job.busy = True
        try:
            if job.wav is None:
                # Cache at most one provider file across the single worker.
                for other in jobs.values():
                    other.wav = None
                job.wav = await provider.download(job.remote, job.target)
            audio = job.wav if format == "wav" else await provider.mp3(job.wav)
            current.get().check()
            return Response(audio, media_type="audio/wav" if format == "wav" else "audio/mpeg",
                            headers={"Content-Disposition": f'attachment; filename="Samvaad-dub.{format}"'})
        finally:
            job.busy = False
