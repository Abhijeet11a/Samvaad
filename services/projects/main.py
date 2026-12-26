"""Temporary project stores accessible only through the gateway."""
import asyncio
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import re
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from services.sessions import Vault
from pydantic import BaseModel, ConfigDict, Field, model_validator

from services.policy import LANGUAGES, EMOTIONS, VOICES, SOUNDS
from services.director.performance import delivery, language, speech, particles

vault = Vault("CREATE TABLE projects(id TEXT PRIMARY KEY,title TEXT,doc TEXT)")
store = vault.transaction


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(vault.sweep())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9-]{1,80}$")]
Name = Annotated[str, Field(min_length=1, max_length=128)]
Mode = Literal["local", "sarvam"]
Kind = Literal["dialogue", "narration"]


app.middleware("http")(vault.authorize)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Character(Model):
    id: Identifier = Field(default_factory=lambda: str(uuid4()))
    name: Name
    voice: str
    language: str
    color: str = Field(pattern=r"^#[a-fA-F0-9]{6}$")


class Block(Model):
    voice_type: Literal["male", "female"] | None = None
    hindi_hi: list[int] = Field(default_factory=list, max_length=100)

    text: str
    kind: Kind
    direction: str | None = Field(max_length=500)
    speaker: Name | None
    language_hint: str | None = None
    pronunciation: str | None = Field(default=None, max_length=10000)


class Script(Model):
    title: Name
    text: str = Field(min_length=1, max_length=10000)
    mode: Mode


class Analysis(Script):
    automatic: bool = False
    language_fallback: bool = False
    blocks: list[Block] = Field(min_length=1, max_length=500)
    id: Identifier | None = None
    revision: int | None = None


class Line(Model):
    id: Identifier = Field(default_factory=lambda: str(uuid4()))
    text: str
    spoken: str = Field(max_length=10000)
    kind: Kind
    character: Identifier | None
    language: str = ""
    direction: str | None = Field(max_length=500)
    emotion: str = "neutral"
    sound: str = "none"
    selected: Identifier | None = None
    manual_speaker: bool = False
    manual_emotion: bool = False
    manual_note: bool = False
    pace: float = Field(default=1, ge=0.5, le=2)
    pitch: float = Field(default=0, ge=-0.5, le=0.5)
    loudness: float = Field(default=1, ge=0.1, le=2.5)


class Project(Script):
    id: Identifier
    revision: int
    characters: list[Character] = Field(max_length=500)
    lines: list[Line] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def valid(self):
        ids = {c.id for c in self.characters}
        names = {c.name.strip().casefold() for c in self.characters}
        if "" in names or len(ids) != len(self.characters) or len(names) != len(ids):
            raise ValueError("Use distinct character names and identifiers.")
        if any(c.voice not in VOICES or c.language not in LANGUAGES for c in self.characters):
            raise ValueError("Unsupported casting choice.")
        if len({b.id for b in self.lines}) != len(self.lines) or "".join(b.text for b in self.lines) != self.text:
            raise ValueError("Invalid script spans.")
        for b in self.lines:
            if ((b.character is not None and b.character not in ids) or b.emotion not in EMOTIONS
                    or b.sound not in SOUNDS or (b.language and b.language not in LANGUAGES)):
                raise ValueError("Invalid performance settings.")
        return self


def load(db, key):
    row = db.execute("SELECT doc FROM projects WHERE id=?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown project.")
    return Project.model_validate_json(row[0])


def persist(db, project):
    if project.revision == 0 and db.execute("SELECT count(*) FROM projects").fetchone()[0] >= 12:
        raise HTTPException(429, "This session already has 12 projects.")
    project.revision += 1
    db.execute("INSERT OR REPLACE INTO projects VALUES (?,?,?)",
               (project.id, project.title, project.model_dump_json()))
    return project


@app.get("/projects")
def projects():
    with store() as db:
        return [{"id": key, "title": title} for key, title in db.execute(
            "SELECT id,title FROM projects ORDER BY rowid DESC")]


@app.get("/projects/{key}")
def get(key: Identifier):
    with store() as db:
        return load(db, key)


# Only identities explicitly labelled by the provider in the voice catalogue.
VOICE_TYPES = {"male": "shubh", "female": "ishita"}


def cast(name, language, roster, bilingual=False, voice_type=None):
    used = {c.voice for c in roster}
    bases = {voice.split("_")[0] for voice in used}
    style = "narration" if name == "Narrator" else "conversation"
    def cost(v):
        identity = VOICE_TYPES.get(voice_type)
        return (bool(identity and v.split("_")[0] != identity), v in used, v.split("_")[0] in bases, bilingual and "_enhi_" not in v,
                f"_{language[:2]}_" not in v, style not in v, "companion" not in v if identity else False)
    colors = ["#efb365", "#81cec1", "#e7a4b3", "#acb7ff", "#a9d58b"]
    return Character(name=name, language=language, voice=min(VOICES, key=cost),
                     color=colors[len(roster) % len(colors)])


@app.post("/projects")
def create(data: Analysis):
    if not data.text.strip() or "".join(b.text for b in data.blocks) != data.text:
        raise HTTPException(422, "Invalid source spans.")
    with store() as db:
        db.execute("BEGIN IMMEDIATE")
        old = load(db, data.id) if data.id else None
        if old and old.revision != data.revision:
            raise HTTPException(409, "Project changed. Reopen it before saving.")
        roster = old.characters if old else []
        names = {c.name.casefold(): c for c in roster}
        prior = defaultdict(deque)
        if old:
            for line in old.lines:
                prior[line.text.strip()].append(line)
        lines, prepared = [], []
        languages = defaultdict(set)
        preferences = defaultdict(set)
        for block in data.blocks:
            if not block.text.strip():
                raise HTTPException(422, "Empty script block.")
            original, cues = speech(block.text, block.speaker)
            spoken = particles(block.pronunciation or original, block.hindi_hi)
            lang = block.language_hint if block.language_hint in LANGUAGES else language(spoken)
            name = (block.speaker or "").strip()
            if data.automatic and not name:
                name = "Narrator"
            if block.voice_type and name != "Narrator":
                preferences[name.casefold()].add(block.voice_type)
            languages[name.casefold()].add(lang)
            if lang == "hi-IN" and re.search("[a-zA-Z]", spoken):
                languages[name.casefold()].add("en-IN")
            prepared.append((block, spoken, cues, lang, name))
        for block, spoken, cues, lang, name in prepared:
            member = names.get(name.casefold())
            if name and not member:
                if len(roster) >= 500:
                    raise HTTPException(422, "Use at most 500 characters.")
                choices = preferences[name.casefold()]
                member = cast(name, lang, roster, {"hi-IN", "en-IN"} <= languages[name.casefold()],
                              next(iter(choices)) if len(choices) == 1 else None)
                roster.append(member)
                names[name.casefold()] = member
            previous = prior[block.text.strip()]
            settings = delivery(spoken, cues, block.direction, lines[-1] if lines else None)
            if previous:
                line = previous.popleft()
                line.text = block.text
                if not line.manual_speaker and member and line.character != member.id:
                    line.character = member.id
                    line.kind = block.kind
                    line.selected = None
                if line.spoken != spoken:
                    line.spoken = spoken
                    line.language = "" if member and member.language == lang else lang
                    line.selected = None
                if block.direction and not line.manual_note:
                    line.direction = settings["direction"]
                if block.direction and not line.manual_emotion and line.emotion != settings["emotion"]:
                    line.emotion = settings["emotion"]
                    line.selected = None
            else:
                line = Line(text=block.text, spoken=spoken, kind=block.kind,
                            **settings, character=member.id if member else None,
                            language="" if member and member.language == lang else lang)
            lines.append(line)
        project = Project(id=old.id if old else str(uuid4()), revision=old.revision if old else 0,
                          title=data.title, mode=data.mode, text=data.text, characters=roster, lines=lines)
        return persist(db, project)


@app.post("/projects/{key}")
def update(key: Identifier, data: Project):
    with store() as db:
        db.execute("BEGIN IMMEDIATE")
        old = load(db, key)
        if old.id != data.id or old.revision != data.revision:
            raise HTTPException(409, "Project changed. Reopen it before saving.")
        if [(b.id, b.text) for b in old.lines] != [(b.id, b.text) for b in data.lines]:
            raise HTTPException(422, "Reanalyze to change the original script.")
        for before, after in zip(old.lines, data.lines, strict=True):
            after.manual_speaker = before.manual_speaker or before.character != after.character
            after.manual_emotion = before.manual_emotion or before.emotion != after.emotion
            after.manual_note = before.manual_note or before.direction != after.direction
        return persist(db, data)

class Replacement(Model):
    id: Identifier
    text: str = Field(min_length=1, max_length=10000)
    language: str


class Alternate(Model):
    project: Identifier
    revision: int
    lines: list[Replacement] = Field(min_length=1)


@app.post("/alternate")
def alternate(data: Alternate):
    changes = {b.id: b for b in data.lines}
    with store() as db:
        db.execute("BEGIN IMMEDIATE")
        draft = load(db, data.project)
        if draft.revision != data.revision:
            raise HTTPException(409, "Reopen the updated source before creating a draft.")
        if len(changes) != len(data.lines) or not changes.keys() <= {b.id for b in draft.lines}:
            raise HTTPException(422, "Check the selected dialogue.")
        for line in draft.lines:
            line.selected = None
            if line.id not in changes:
                continue
            change = changes[line.id]
            text = change.text.strip()
            if not text or change.language not in LANGUAGES:
                raise HTTPException(422, "Check draft text and language.")
            # Replace only the spoken suffix, even if the speaker name is repeated.
            start = line.text.rstrip().rfind(line.spoken)
            if start < 0 or not line.spoken or line.text.rstrip()[start:] != line.spoken:
                # Normalized pronunciation and inline cues need not be a literal
                # suffix. Rebuild only this alternate's line, preserving its cast.
                actor = next((c for c in draft.characters if c.id == line.character), None)
                prefix = actor.name + ": " if actor and line.kind == "dialogue" else ""
                line.text = prefix + text + line.text[len(line.text.rstrip()):]
            else:
                line.text = line.text[:start] + text + line.text[start+len(line.spoken):]
            line.spoken = text
            line.language = change.language
        draft.text = "".join(line.text for line in draft.lines)
        if len(draft.text) > 10000:
            raise HTTPException(422, "Shorten the draft to 10,000 characters.")
        draft.id = str(uuid4())
        draft.title = draft.title[:68] + " (alternate)"
        draft.revision = 0
        return persist(db, draft)
