"""Single-process, loopback-only voice service. Run one instance per database."""
import asyncio
import base64
from contextlib import asynccontextmanager
from io import BytesIO
import os
from time import monotonic
import re
from services.sessions import Vault, current
from threading import Event, Thread
from uuid import UUID, uuid4
import wave

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from services.policy import exhausted, EMOTIONS, LANGUAGES, SOUNDS, VOICES, reserve

SESSION_AUDIO = 128 * 1024**2
MAX_AUDIO = 512 * 1024**2
MAX_TAKE = 32 * 1024**2
FIELDS = "id,project,line,intent,state,text,voice,language,emotion,sound,pace,pitch,loudness,error,progress"


class Take(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str = Field(min_length=1, max_length=128)
    line: str = Field(min_length=1, max_length=128)
    intent: UUID
    force: bool = Field(strict=True)
    text: str = Field(min_length=1, max_length=10_000)
    voice: str
    language: str
    emotion: str
    sound: str
    pace: float = Field(default=1, strict=True, ge=.5, le=2)
    pitch: float = Field(default=0, strict=True, ge=-.5, le=.5)
    loudness: float = Field(default=1, strict=True, ge=.1, le=2.5)

    @model_validator(mode="after")
    def validate_settings(self):
        if (not self.text.strip() or re.search(r"[<>\[\]\x00]", self.text)
                or self.voice not in VOICES or self.language not in LANGUAGES
                or self.emotion not in EMOTIONS or self.sound not in SOUNDS):
            raise ValueError("Unsupported performance settings or inline markup.")
        return self


vault = Vault("""
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY, project TEXT, line TEXT, intent TEXT, state TEXT,
        text TEXT, voice TEXT, language TEXT, emotion TEXT, sound TEXT,
        pace REAL, pitch REAL, loudness REAL,
        error TEXT, progress INTEGER DEFAULT 0, audio BLOB);
    CREATE INDEX by_line ON jobs(project,line,state);
    CREATE TABLE intents (intent TEXT PRIMARY KEY, id TEXT, force INTEGER);
""")
database = vault.transaction


def find(db, job_id):
    row = db.execute(f"SELECT {FIELDS} FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown take.")
    return dict(row)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(vault.sweep())
    stop = Event()
    workers = [Thread(target=consume, args=(stop,), daemon=True) for _ in range(2)]
    for thread in workers:
        thread.start()
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        stop.set()
        for thread in workers:
            thread.join(timeout=2)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


app.middleware("http")(vault.authorize)


@app.post("/jobs")
def submit(take: Take):
    intent = str(take.intent)
    fields = take.model_dump(exclude={"intent", "force"})
    with database() as db:
        previous = db.execute("SELECT id,force FROM intents WHERE intent=?", (intent,)).fetchone()
        if previous:
            job = find(db, previous["id"])
            if previous["force"] != take.force or any(job[k] != v for k, v in fields.items()):
                raise HTTPException(409, "Intent already used with different settings.")
            return job
        if db.execute("SELECT count(*) FROM intents").fetchone()[0] >= 1000:
            raise HTTPException(429, "Session request limit reached.")
        cached = None
        if not take.force:
            cached = db.execute("""SELECT id FROM jobs WHERE project=:project AND line=:line
                AND text=:text AND voice=:voice AND language=:language AND emotion=:emotion
                AND pace=:pace AND pitch=:pitch AND loudness=:loudness
                AND sound=:sound AND state IN ('done','queued','running')
                ORDER BY rowid DESC LIMIT 1""", fields).fetchone()
        if cached:
            job_id = cached["id"]
        else:
            pending = "SELECT count(*) FROM jobs WHERE state IN ('running','queued')"
            if (db.execute(pending).fetchone()[0] >= 16
                    or sum(c.execute(pending).fetchone()[0] for c in vault.dbs.values()) >= 32):
                raise HTTPException(429, "Voice queue is full.")
            if full(db, 1):
                raise HTTPException(507, "Audio storage is full.")
            from services import policy
            if policy.hosted:
                from services import quota
                from services.meter import actor
                principal, signed = actor.get()
                quota.charge(principal, signed, "speech:" + intent, take.text)
            job_id = str(uuid4())
            db.execute("""INSERT INTO jobs(id,project,line,intent,state,text,voice,language,
                emotion,sound,pace,pitch,loudness) VALUES (:id,:project,:line,:intent,'queued',
                :text,:voice,:language,:emotion,:sound,:pace,:pitch,:loudness)""",
                dict(fields, id=job_id, intent=intent))
        db.execute("INSERT INTO intents VALUES (?,?,?)", (intent, job_id, take.force))
        return find(db, job_id)


@app.get("/jobs")
def list_jobs(project: str):
    with database() as db:
        return [dict(row) for row in db.execute(
            f"SELECT {FIELDS} FROM jobs WHERE project=? ORDER BY rowid DESC", (project,))]


@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    with database() as db:
        return find(db, job_id)


@app.post("/jobs/{job_id}/cancel")
def cancel(job_id: str):
    with database() as db:
        db.execute("UPDATE jobs SET state='cancelled' WHERE id=? AND state IN ('queued','running')",
                   (job_id,))
        return find(db, job_id)


@app.get("/jobs/{job_id}/audio")
def audio(job_id: str):
    with database() as db:
        row = db.execute("SELECT audio FROM jobs WHERE id=? AND state='done'", (job_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Audio is not available.")
        return Response(row[0], media_type="audio/wav")


def audio_size(db):
    return db.execute("SELECT coalesce(sum(length(audio)),0) FROM jobs").fetchone()[0]


def full(db, extra):
    return (audio_size(db) + extra > SESSION_AUDIO
            or sum(audio_size(c) for c in vault.dbs.values()) + extra > MAX_AUDIO)


class Failure(Exception):
    """Only sanitized, locally authored messages may cross the service boundary."""


def segments(job):
    emotion = "" if job["emotion"] == "neutral" else f"<{job['emotion']}>"
    sound = "" if job["sound"] == "none" else f"[{job['sound']}]"
    # Keep the editable words intact. Avoid feeding long vowels and pauses to TTS.
    text = re.sub(r"\b(hm{2,}|um+|uh+)(?:\.{2,}|…+)", lambda m:
                  {"h": "Hm", "u": "Um" if "m" in m[1].lower() else "Uh"}[m[1][0].lower()]
                  + ("," if m.string[m.end():].strip() else "."), job["text"], flags=re.I)
    while text.strip():
        prefix = emotion + sound
        limit = 500 - len(prefix)
        cut = limit
        if len(text) > limit:
            window = text[:limit]
            for pattern in (r'[.!?।…]["”’]?\s+|\n+', r"\s+"):
                ends = [m.end() for m in re.finditer(pattern, window)]
                if ends and window[:ends[-1]].strip():
                    cut = ends[-1]
                    break
        if text[:cut].strip():
            yield prefix + text[:cut]
            sound = ""
        text = text[cut:]


def convert(job, text):
    from sarvamai import SarvamAI
    client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"], timeout=90,
                      follow_redirects=False)
    result = client.text_to_speech.convert(
        text=text, language_code=job["language"], speaker=job["voice"],
        pace=job["pace"], pitch=job["pitch"], loudness=job["loudness"],
        model=os.environ["SARVAM_TTS_MODEL"], request_options={"max_retries": 0})
    return base64.b64decode(result.audios[0], validate=True)


def request_audio(job, text, stop):
    if not os.getenv("SARVAM_TTS_MODEL") or not os.getenv("SARVAM_API_KEY"):
        raise Failure("Voice generation is not configured.")
    for attempt in range(2):
        if stop.is_set():
            raise Failure("Voice generation was interrupted.")
        if get_job(job["id"])["state"] != "running":
            raise Failure("Cancelled.")
        if not reserve():
            raise Failure("Voice generation is currently unavailable. Your script is unchanged.")
        try:
            return convert(job, text)
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if status == 429 and attempt == 0:
                stop.wait(1)
                continue
            if status == 429:
                raise Failure("Rate limited. Try again later.") from None
            if status == 402:
                raise Failure(exhausted()) from None
            raise Failure("Voice generation failed. Try again later.") from None


def synthesize(job, stop):
    parts = list(segments(job))
    output = BytesIO()
    audio_format = None
    for index, text in enumerate(parts):
        data = request_audio(job, text, stop)
        with wave.open(BytesIO(data), "rb") as source:
            params = source.getparams()[:3]
            frames = source.readframes(source.getnframes())
            if not frames or len(frames) != source.getnframes() * params[0] * params[1]:
                raise Failure("Incomplete audio.")
            if audio_format and params != audio_format:
                raise Failure("Audio format changed between segments.")
            audio_format = params
            if output.tell() + len(frames) > MAX_TAKE:
                raise Failure("Take too large. Split this dialogue.")
            if re.fullmatch(r"\s*(?:hm+|um+|uh+)[.…,\s]*", job["text"], re.I):
                frames = frames[:int(params[2] * .75) * params[0] * params[1]]
            output.write(frames)
        with database() as db:
            db.execute("UPDATE jobs SET progress=? WHERE id=? AND state='running'",
                       (int(99 * (index + 1) / len(parts)), job["id"]))
    result = BytesIO()
    with wave.open(result, "wb") as wav:
        wav.setparams((*audio_format, 0, "NONE", ""))
        wav.writeframes(output.getbuffer())
    return result.getvalue()


def claim():
    # Rotate served sessions to the back. Within each session, claim FIFO.
    with vault.lock:
        for scope, db in list(vault.dbs.items()):
            if scope.expires <= monotonic():
                continue
            with db:
                row = db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
                if row:
                    db.execute("UPDATE jobs SET state='running' WHERE id=?", (row[0],))
                    vault.dbs[scope] = vault.dbs.pop(scope)
                    return scope, find(db, row[0])


def consume(stop):
    while not stop.is_set():
        work = claim()
        if not work:
            stop.wait(.2)
            continue
        scope, job = work
        marker = current.set(scope)
        try:
            run(job, stop)
        except HTTPException:
            # The session expired or was deleted during synthesis.
            pass
        finally:
            current.reset(marker)
            del work, job


def run(job, stop):
    try:
        data = synthesize(job, stop)
        with database() as db:
            if full(db, len(data)):
                raise Failure("Audio storage limit exceeded.")
            db.execute("""UPDATE jobs SET state='done',progress=100,audio=?
                          WHERE id=? AND state='running'""", (data, job["id"]))
    except Exception as exc:
        message = str(exc) if isinstance(exc, Failure) else "Invalid audio or synthesis failure."
        with database() as db:
            db.execute("UPDATE jobs SET state='failed',error=? WHERE id=? AND state='running'",
                       (message, job["id"]))
