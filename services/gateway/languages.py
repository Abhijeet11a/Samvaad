"""Optional language assistance for explicitly requested live analysis only."""
import asyncio
import re

from fastapi import HTTPException

from services.director.performance import hindi_spans, speech, particles
from services.gateway import tools
from services.policy import remaining_requests


async def enrich(body, request):
    # Per-analysis cache only. Never share script fragments across sessions.
    blocks = body["blocks"]
    capacity = min(4, (await asyncio.to_thread(remaining_requests) or 0) - len(blocks))
    if capacity <= 0:
        return
    cache = {}

    async def query(path, text, **options):
        nonlocal capacity
        key = (path, text)
        if key not in cache:
            if capacity <= 0 or await request.is_disconnected():
                return None
            capacity -= 1
            cache[key] = await tools.submit(client, path, json={"input": text, **options})
        return cache[key]

    try:
        async with asyncio.timeout(15), tools.provider() as client:
            for block in blocks:
                text, _ = speech(block["text"], block["speaker"])
                # Devanagari is shared by Marathi and Hindi. Roman script can
                # interleave English, Hindi and fillers in a single sentence.
                text = particles(text, block.get("hindi_hi", ()))
                spans = hindi_spans(text)
                if not spans and not re.search(r"[\u0900-\u097f]", text):
                    continue
                result = await query("/text-lid", text[:1000])
                if result is None:
                    continue
                lang, script = result.get("language_code"), result.get("script_code")
                if lang == "en-IN" and script == "Latn" and spans:
                    # The dominant language can mask a Hindi clause. Check
                    # just that clause before permitting any script change.
                    start, end = max(spans, key=lambda pair: pair[1] - pair[0])
                    if len(text[start:end].split()) >= 2 and end - start <= 1000:
                        clause = await query("/text-lid", text[start:end])
                        if clause:
                            lang, script = clause.get("language_code"), clause.get("script_code")
                if lang not in ("hi-IN", "mr-IN") or script not in ("Latn", "Deva"):
                    continue
                block["language_hint"] = lang
                if lang != "hi-IN":
                    continue
                normalized = text
                for start, end in reversed(spans):
                    fragment = text[start:end]
                    if len(fragment) > 1000:
                        continue
                    response = await query("/transliterate", fragment,
                                           source_language_code="en-IN", target_language_code="hi-IN")
                    if response is None:
                        continue
                    value = response["transliterated_text"].strip()
                    if (not re.fullmatch(r"[\u0900-\u0963 ]+", value)
                            or len(value.split()) != len(fragment.split()) or len(value) > 4 * len(fragment)):
                        raise ValueError
                    normalized = normalized[:start] + value + normalized[end:]
                if normalized != text and len(normalized) <= 10000:
                    block.pop("hindi_hi", None)
                    block["pronunciation"] = normalized
    except (HTTPException, TimeoutError):
        body["language_fallback"] = True
