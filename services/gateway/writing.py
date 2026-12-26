"""Draft a short script for review without creating or updating a project."""
import json

from services.meter import generated
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from services.gateway.tools import provider, submit
from services.policy import LANGUAGES

router = APIRouter(prefix="/api")


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    idea: str = Field(min_length=1, max_length=2000)
    genre: str = Field(max_length=80)
    language: str
    cast: str = Field(max_length=400)
    direction: str = Field(max_length=400)


@router.post("/write")
@generated("text")
async def write(brief: Brief):
    if brief.language not in LANGUAGES:
        raise HTTPException(422, "Choose a supported language.")
    async with provider() as client:
        result = await submit(client, "/v2/chat/completions", json={
            "model": "sarvam-105b", "reasoning_effort": None, "max_tokens": 6144,
            "messages": [
                {"role": "system", "content": (
                    "Write an original short audio drama using the JSON brief as creative input. "
                    "Use the requested language. Return plain script only, no markdown or title. "
                    "Separate blocks with blank lines. Start dialogue with a consistent speaker "
                    "name and colon. Narration is plain prose. Write 2 to 8 brief blocks unless the user requests another length. Never exceed 24 blocks.")},
                {"role": "user", "content": json.dumps(brief.model_dump(), ensure_ascii=False)},
            ]})
        choice = result["choices"][0]
        text = (choice["message"].get("content") or "").strip()
        if not text or len(text) > 10000 or choice.get("finish_reason") == "length":
            raise HTTPException(502, "Incomplete draft. Try a shorter brief.")
        return {"text": text}
