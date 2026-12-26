"""Gateway facade for project and voice services on the local workstation."""
import re
import ssl
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from services.sessions import current
from services.policy import VOICES, LANGUAGES, EMOTIONS, SOUNDS

router = APIRouter(prefix="/api")
LOCAL_CONTEXT = ssl.create_default_context()
PROJECTS = "http://127.0.0.1:8002/projects"
JOBS = "http://127.0.0.1:8003/jobs"
AUDITIONS = dict(zip(LANGUAGES, [
    "Listen. The last train is almost here.", "सुनो, आखिरी ट्रेन आने वाली है।",
    "শোনো, শেষ ট্রেন আসছে।", "கேளுங்கள், கடைசி ரயில் வருகிறது.",
    "వినండి, చివరి రైలు వస్తోంది.", "સાંભળો, છેલ્લી ટ્રેન આવી રહી છે.",
    "ಕೇಳಿ, ಕೊನೆಯ ರೈಲು ಬರುತ್ತಿದೆ.", "കേൾക്കൂ, അവസാന ട്രെയിൻ വരുന്നു.",
    "ऐका, शेवटची गाडी येत आहे.", "ਸੁਣੋ, ਆਖਰੀ ਰੇਲ ਆ ਰਹੀ ਹੈ।", "ଶୁଣ, ଶେଷ ଟ୍ରେନ୍ ଆସୁଛି।"
], strict=True))


def internal(port):
    # In the hosted process no service listens on a network interface.
    from services import policy
    if not policy.hosted:
        return {}
    from services.director import main as director
    from services.projects import main as projects
    from services.voice import worker
    return {"transport": httpx.ASGITransport(app={8001: director.app, 8002: projects.app,
                                                  8003: worker.app}[port])}


async def call(url, payload=None):
    if not url.endswith("/discard"):
        scope = current.get()
        scope.check()
        scope.services.add(str(httpx.URL(url).copy_with(path="", query=None)))
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=12, verify=LOCAL_CONTEXT,
                                     **internal(httpx.URL(url).port)) as client:
            result = await client.request("GET" if payload is None else "POST", url,
                headers=current.get().headers(), json=payload)
        if result.status_code >= 500:
            raise HTTPException(result.status_code, "Local service or storage unavailable.")
        if result.status_code == 402 and result.headers.get("X-Samvaad-Quota") == "exceeded":
            raise HTTPException(402, result.json()["detail"], headers={"X-Samvaad-Quota": "exceeded"})
        if result.status_code >= 400:
            message = result.json().get("detail")
            raise HTTPException(result.status_code, message if isinstance(message, str)
                                else "The voice service rejected these settings." if url == JOBS
                                else "The script or character settings are invalid.")
        if url.endswith("/audio"):
            return Response(result.content, media_type="audio/wav")
        return result.json()
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(503, "Local service unavailable. Check the studio launcher.") from None


@router.get("/catalog")
def catalog():
    return dict(voices=VOICES, languages=LANGUAGES, emotions=EMOTIONS, sounds=SOUNDS)


@router.get("/projects")
async def projects():
    return await call(PROJECTS)


@router.get("/projects/{key}")
async def get_project(key: UUID):
    return await call(f"{PROJECTS}/{key}")


@router.post("/projects")
async def create(data: dict):
    return await call(PROJECTS, data)


@router.post("/projects/{key}")
async def update(key: UUID, data: dict):
    lines = data.get("lines")
    if not isinstance(lines, list) or not all(isinstance(b, dict) for b in lines):
        raise HTTPException(422, "Invalid lines.")
    if any(b.get("selected") for b in lines):
        takes = {job["id"]: job for job in await jobs(key) if job["state"] == "done"}
        for line in lines:
            if line.get("selected") is None:
                continue
            take = takes.get(str(line["selected"]))
            if not take or (take["line"], take["text"]) != (line.get("id"), line.get("spoken")):
                raise HTTPException(422, "Choose a completed take for these words and this line.")
    return await call(f"{PROJECTS}/{key}", data)


@router.get("/jobs")
async def jobs(project: UUID):
    return await call(f"{JOBS}?project={project}")


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: UUID
    revision: int
    line: str = Field(max_length=100)
    intent: UUID
    force: bool = Field(strict=True)


@router.post("/jobs", status_code=202)
async def submit(intent: Intent):
    project = await get_project(intent.project)
    if project["revision"] != intent.revision:
        raise HTTPException(409, "Project changed. Reopen it before generating.")
    line = next((b for b in project["lines"] if b["id"] == intent.line), None)
    audition = intent.line.startswith("audition-")
    if not audition and not line:
        raise HTTPException(404, "Unknown line.")
    key = intent.line[9:] if audition else line["character"]
    actor = next((c for c in project["characters"] if c["id"] == key), None)
    if not actor:
        raise HTTPException(422, "Assign a character first.")
    settings = dict(voice=actor["voice"], language=actor["language"])
    if audition:
        settings.update(text=AUDITIONS[actor["language"]], emotion="neutral", sound="none")
    else:
        number = project["lines"].index(line) + 1
        if not line["spoken"].strip():
            raise HTTPException(422, f"Line {number} has no spoken words. Add dialogue in Studio.")
        if re.search(r"[<>\[\]\x00]", line["spoken"]):
            raise HTTPException(422, f"Line {number} contains unsupported brackets or tags. Edit it in Studio.")
        settings.update(text=line["spoken"], language=line["language"] or actor["language"])
        settings.update({k: line[k] for k in ("emotion", "sound", "pace", "pitch", "loudness")})
    return await call(JOBS, dict(intent.model_dump(mode="json", exclude={"revision"}), **settings))


@router.get("/jobs/{key}/audio")
async def audio(key: UUID):
    return await call(f"{JOBS}/{key}/audio")


@router.post("/jobs/{key}/cancel")
async def cancel(key: UUID):
    return await call(f"{JOBS}/{key}/cancel", {})

@router.post("/alternate")
async def alternate(data: dict):
    return await call("http://127.0.0.1:8002/alternate", data)
