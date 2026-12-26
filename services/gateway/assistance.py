"""Optional direction checks and short-form voice entry."""
import asyncio
from io import BytesIO
import subprocess
import tempfile
from pathlib import Path
import wave
from imageio_ffmpeg import get_ffmpeg_exe
from services.policy import remaining_requests
from uuid import UUID

from services.meter import generated, check_capacity
from services.quota import word_count
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from services.gateway.production import get_project
from services.gateway.tools import provider, submit

router = APIRouter(prefix="/api")


class Review(BaseModel):
    project: UUID
    line: UUID


QUESTIONS = {
    "speaker": "Is the assigned speaker missing, ambiguous or inconsistent with the dialogue?",
    "intent": "Is the intended meaning ambiguous enough to require a director's decision?",
    "emotion": "Does the selected emotion conflict with the line or its delivery note?",
}


@router.post("/review")
@generated("review")
async def review(data: Review):
    project = await get_project(data.project)
    lines = project["lines"]
    index = next((i for i, line in enumerate(lines) if line["id"] == str(data.line)), None)
    if index is None:
        raise HTTPException(404, "Unknown line.")
    line = lines[index]
    cast = {actor["id"]: actor["name"] for actor in project["characters"]}
    state = dict(line=line["text"], speaker=cast.get(line["character"]),
                 emotion=line["emotion"], note=line["direction"],
                 previous=lines[index-1]["text"] if index else "",
                 following=lines[index+1]["text"] if index+1 < len(lines) else "")
    async with provider() as client:
        result = await submit(client, "/v2/systemone", json={
            "model": "sarvam-prism", "state": state,
            "questions": {k: {"type": "noul", "instructions": q} for k, q in QUESTIONS.items()}})
        scores = {k: result["answers"][k]["noul"] for k in QUESTIONS}
        if any(type(v) not in (float, int) or not 0 <= v <= 1 for v in scores.values()):
            raise ValueError
        return scores


def clips(audio, mime):
    # Decode once. Bound PCM to slightly beyond three minutes to detect overflow.
    try:
        # MP4 sample tables can require seeking even for fragmented recordings.
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "note"
            source.write_bytes(audio)
            demux = ["-f", "webm"] if mime == "audio/webm" else [
                "-f", "mov", "-enable_drefs", "0", "-use_absolute_path", "0"]
            pcm = subprocess.run([
                get_ffmpeg_exe(), "-nostdin", "-v", "error", "-xerror",
                "-protocol_whitelist", "file", *demux, "-i", str(source),
                "-t", "181", "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"
            ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=15, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        raise HTTPException(422, "Could not decode this recording.") from None
    if not pcm or len(pcm) > 180 * 32000:
        raise HTTPException(422, "Record between one second and three minutes.")
    result = []
    start = 0
    while start < len(pcm):
        end = min(start + 29 * 32000, len(pcm))
        if end < len(pcm):
            # Prefer the quietest 40 ms in the preceding three seconds.
            def energy(offset):
                return sum(abs(n) for n in memoryview(pcm)[offset-640:offset+640].cast("h"))
            end = min(range(end - 3 * 32000, end, 640), key=energy)
        buffer = BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(pcm[start:end])
        result.append(buffer.getvalue())
        start = end
    return result


@router.post("/dictate")
@generated("text")
async def dictate(request: Request):
    audio = await request.body()
    mime = request.headers.get("content-type", "").split(";")[0]
    if not ((mime == "audio/webm" and audio.startswith(bytes.fromhex("1a45dfa3")))
            or (mime == "audio/mp4" and audio[4:8] == b"ftyp")):
        raise HTTPException(422, "Record a WebM or MP4 voice note.")
    from services import policy
    if policy.hosted:
        from services.gateway import mix
        async with mix.slots:
            parts = await asyncio.to_thread(clips, audio, mime)
    else:
        parts = await asyncio.to_thread(clips, audio, mime)
    check_capacity(request, len(parts))
    if (await asyncio.to_thread(remaining_requests) or 0) < len(parts):
        raise HTTPException(403, "Not enough requests left for this recording.")
    async with provider() as client:
        words = []
        for part in parts:
            if await request.is_disconnected():
                raise HTTPException(409, "Transcription cancelled.")
            result = await submit(client, "/v2/dictate",
                                  files={"file": ("note.wav", part, "audio/wav")},
                                  data={"mode": "transcribe", "style": '{"preset":"clean"}'})
            if result.get("degraded"):
                raise HTTPException(502, "Dictate could not finish the note. Your script is unchanged.")
            words.append(result["text"].strip())
            check_capacity(request, word_count(" ".join(words)) + len(parts) - len(words))
        text = " ".join(filter(None, words))
        if not text:
            raise HTTPException(422, "No speech detected.")
        return {"text": text}
