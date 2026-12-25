"""Optional direction checks and short-form voice entry."""
from uuid import UUID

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


@router.post("/dictate")
async def dictate(request: Request):
    audio = await request.body()
    mime = request.headers.get("content-type", "").split(";")[0]
    if not ((mime == "audio/webm" and audio.startswith(bytes.fromhex("1a45dfa3")))
            or (mime == "audio/mp4" and audio[4:8] == b"ftyp")):
        raise HTTPException(422, "Record a WebM or MP4 voice note.")
    async with provider() as client:
        result = await submit(client, "/v2/dictate",
                              files={"file": ("note." + mime.split("/")[1], audio, mime)},
                              data={"mode": "transcribe", "style": '{"preset":"clean"}'})
        if result.get("degraded"):
            raise HTTPException(502, "Dictate could not finish the note. Your script is unchanged.")
        text = result["text"].strip()
        if not text:
            raise HTTPException(422, "No speech detected.")
        return {"text": text}
