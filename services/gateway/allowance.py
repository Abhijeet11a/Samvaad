"""All assisted editing operations share the studio's durable request cap."""
import os
from asyncio import to_thread

from fastapi import HTTPException
from services import policy


async def reserve():
    if not await to_thread(policy.reserve):
        raise HTTPException(403, "AI tools are temporarily unavailable. Your script is unchanged.")
    return os.environ["SARVAM_API_KEY"]
