"""Split scripts into exact, ordered source spans. Never normalize authored text."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    speaker: str | None = Field(min_length=1, max_length=80)
    kind: Literal["narration", "dialogue"]
    direction: str | None = Field(min_length=1, max_length=240)


class Block(Annotation):
    text: str


QUOTES = re.compile(r'“[^“”]+”|"[^"]+"|‘[^‘’]+’')
LABEL = re.compile(r"^\s*([^\W\d_][\w\u0900-\u0963 .’'-]{0,79})(?<!\d):\s*(?=\S)")
CUE = re.compile(r"[A-Z][A-Z ’'-]{1,49}")
NAME = r"([A-Z][a-zA-Z’'-]{0,49}|[\u0900-\u0963]{1,50})"
VERB = r"(?:said|whispered|asked|replied|shouted|cried|murmured|called|answered|कहा|बोली|बोला|पूछा|चिल्लाया|चिल्लाई)"
BEFORE = re.compile(rf"(?<!\w){NAME}\s+(?:ने\s+)?{VERB}\s*[,ः:-]?\s*$")
AFTER = re.compile(rf"^\s*[,—-]?\s*{NAME}\s+(?:ने\s+)?{VERB}(?!\w)")
PRONOUNS = {"I", "He", "She", "We", "They", "You", "It", "वह", "उसने", "मैं", "तुम", "हम"}


def attribute(before: str, after: str) -> str | None:
    cue = AFTER.match(after)
    if cue and re.match(r'[\s,:ः-]*[“"‘]', after[cue.end():]):
        after = ""
    names = {m[1] for m in (BEFORE.search(before), AFTER.match(after)) if m}
    if len(names) != 1 or names & PRONOUNS:
        return None
    return names.pop()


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
        if speaker and speaker.casefold() in {"narrator", "narration", "कथावाचक", "scene", "दृश्य"}:
            speaker = "Narrator"
        kind = "narration" if speaker == "Narrator" else "dialogue"
        blocks.append(Block(text=leading + span, kind=kind, speaker=speaker, direction=None))
        leading = ""

    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if match := LABEL.match(line):
            append(line, match[1].strip())
        elif (CUE.fullmatch(line.strip()) and i < len(lines) and lines[i].strip()
              and not LABEL.match(lines[i])):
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
    return blocks
