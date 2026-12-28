"""Split scripts into exact, ordered source spans. Never normalize authored text."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from .performance import CUES, STAGE


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    voice_type: Literal["male", "female"] | None = None
    hindi_hi: list[int] = Field(default_factory=list, max_length=100)
    speaker: str | None = Field(min_length=1, max_length=80)
    kind: Literal["narration", "dialogue"]
    direction: str | None = Field(min_length=1, max_length=240)


class Block(Annotation):
    language_hint: str | None = Field(default=None, exclude_if=lambda v: v is None)
    hindi_phrases: list[str] | None = Field(default=None, exclude_if=lambda v: v is None)
    text: str


QUOTES = re.compile(r'“[^“”]+”|"[^"]+"|‘[^‘’]+’')
LABEL = re.compile(r"^([^\W\d_][\w\u0900-\u0d7f .’'-]{0,79})")
PAREN = re.compile(r"\(([^()\[\]<>\x00\r\n]{1,160})\)")
CUE = re.compile(r"[A-Z][A-Z ’'-]{1,49}")
NAME = r"([^\W\d_][^\W\d_’'-]*(?:[’'-][^\W\d_]+)*|[\u0900-\u0963]{1,50})"
VERB = r"(?:said|whispered|asked|replied|shouted|cried|murmured|called|answered|says|asks|replies|whispers|kaha|bola|boli|poocha|pucha|कहा|बोली|बोला|पूछा|चिल्लाया|चिल्लाई)"
BEFORE = re.compile(rf"(?<!\w){NAME}\s+(?:(?:ने|ne)\s+)?{VERB}\s*[,ः:-]?\s*$")
AFTER = re.compile(rf"^\s*[,—-]?\s*{NAME}\s+(?:(?:ने|ne)\s+)?{VERB}(?!\w)")
PRONOUNS = {"I", "He", "She", "We", "They", "You", "It", "वह", "उसने", "मैं", "तुम", "हम"}
NARRATORS = {"narrator", "voiceover", "voice over", "वाचक", "narration", "कथावाचक", "scene", "दृश्य"}


def _parenthetical(text: str) -> re.Match | None:
    # Do not silence ordinary parenthetical speech, numbers or asides.
    match = PAREN.match(text)
    if match and re.fullmatch(r"[a-zA-Z ,;-]+", match[1]):
        words = re.findall(r"[a-z]+", match[1].lower())
        if any(w in CUES for w in words) and all(w in CUES or w in {"and", "very"} for w in words):
            return match
    return None


def labelled_line(text: str) -> tuple[str, str] | None:
    """Return the explicit actor and a delivery copy, never edit the source span."""
    line = text.lstrip()
    prefix = []
    while cue := STAGE.match(line):
        prefix.append(cue[0])
        line = line[cue.end():].lstrip()
    match = LABEL.match(line)
    if not match:
        return None
    name = match[1].strip()
    rest = line[match.end():].lstrip(" \t")
    while cue := STAGE.match(rest) or _parenthetical(rest):
        if not cue[1].strip() or cue[1].isdecimal():
            return None
        prefix.append("[" + cue[1] + "]")
        rest = rest[cue.end():].lstrip(" \t")
    if not rest.startswith(":") or rest.startswith("://"):
        return None
    body = rest[1:].lstrip()
    if (not body or (name[-1].isdigit() and body[0].isdigit())
            or re.search(r"\s(?:" + VERB + r"|read|reads|wrote|explained)$", name, re.I)):
        return None
    while cue := _parenthetical(body):
        prefix.append("[" + cue[1] + "]")
        body = body[cue.end():].lstrip()
    actor = "Narrator" if name.casefold() in NARRATORS else name
    return actor, " ".join([*prefix, body])


def labelled_speaker(text: str) -> str | None:
    parsed = labelled_line(text)
    return parsed[0] if parsed else None


def attribute(before: str, after: str) -> str | None:
    cue = AFTER.match(after)
    if cue and re.match(r'[\s,:ः-]*[“"‘]', after[cue.end():]):
        after = ""
    names = {m[1] for m in (BEFORE.search(before), AFTER.match(after)) if m}
    if len(names) != 1:
        return None
    name = names.pop()
    if name.casefold() in {p.casefold() for p in PRONOUNS} | {"usne", "woh", "vo", "main", "they", "someone"}:
        return None
    if name[0].islower() and name not in {"mother", "father", "teacher", "doctor", "child", "guard", "boy", "girl"}:
        return None
    return name


def split_script(text: str) -> list[Block]:
    blocks: list[Block] = []
    leading = ""

    def append(span: str, speaker: str | None = "Narrator") -> None:
        nonlocal leading
        if not span.strip():
            if blocks:
                blocks[-1].text += span
            else:
                leading += span
            return
        if speaker and speaker.casefold() in NARRATORS:
            speaker = "Narrator"
        kind = "narration" if speaker == "Narrator" else "dialogue"
        blocks.append(Block(text=leading + span, kind=kind, speaker=speaker, direction=None))
        leading = ""

    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if speaker := labelled_speaker(line):
            append(line, speaker)
        elif (CUE.fullmatch(line.strip()) and i < len(lines) and lines[i].strip()
              and not labelled_speaker(lines[i])):
            append(line + lines[i], line.strip())
            i += 1
        else:
            cursor = 0
            for quote in QUOTES.finditer(line):
                before = line[cursor:quote.start()]
                append(before)
                append(quote[0], attribute(before, line[quote.end():quote.end() + 100]))
                cursor = quote.end()
            append(line[cursor:])
    # A standalone direction belongs to the next utterance, not a synthetic actor.
    result = []
    pending = ""
    for block in blocks:
        if STAGE.fullmatch(block.text.strip()):
            pending += block.text
            continue
        block.text = pending + block.text
        pending = ""
        result.append(block)
    if pending and result:
        result[-1].text += pending
    # Preserve first spelling and use a short alias only when unique in this script.
    roster, explicit = {}, set()
    for block in result:
        if block.speaker:
            key = " ".join(block.speaker.split()).casefold()
            roster.setdefault(key, block.speaker)
            if labelled_speaker(block.text) or CUE.fullmatch(block.text.strip().splitlines()[0]):
                explicit.add(key)
    for block in result:
        if block.speaker and block.speaker != "Narrator":
            key = " ".join(block.speaker.split()).casefold()
            matches = [v for k, v in roster.items() if k.startswith(key + " ")
                       and k.split()[1].isalpha() and k.split()[0] not in {"speaker", "person", "voice", "guest"}]
            block.speaker = matches[0] if key not in explicit and len(matches) == 1 else roster[key]
    return result or blocks
