"""Public-only metering around validated operations, before returning generated words."""
import asyncio
from contextvars import ContextVar
from functools import wraps
from uuid import UUID

from fastapi import HTTPException

from services import policy, quota

actor = ContextVar("actor")
operation = ContextVar("operation")


def check_capacity(request, minimum):
    if policy.hosted and minimum > request.state.word_budget:
        raise quota.denied(actor.get()[1])


def generated(kind):
    def decorate(endpoint):
        @wraps(endpoint)
        async def run(*args, **kwargs):
            if not policy.hosted:
                return await endpoint(*args, **kwargs)
            if kind == "direction":
                try:
                    data = await kwargs["request"].json()
                except ValueError:
                    raise HTTPException(400, "Expected JSON.") from None
                if isinstance(data, dict) and data.get("mode") == "local":
                    return await endpoint(*args, **kwargs)
            try:
                key = str(UUID(operation.get()))
            except (ValueError, LookupError):
                raise HTTPException(422, "A request identifier is required.") from None
            account = (*actor.get(), "tool:" + key)
            # Direction returns the original script. Require a nonempty allowance
            # but release its gate so the same words count only when recorded.
            held = await asyncio.to_thread(quota.hold, *account, 1 if kind == "direction" else 10000)
            if "request" in kwargs:
                kwargs["request"].state.word_budget = held
            words = ""
            try:
                result = await endpoint(*args, **kwargs)
                if kind == "translation":
                    source = kwargs["data"]
                    words = " ".join(line["text"] for line, original in zip(result["lines"], source.lines)
                                     if original.language != source.target)
                elif kind == "review":
                    words = "review"
                elif kind != "direction":
                    words = result[kind]
                return result
            finally:
                await asyncio.shield(asyncio.to_thread(quota.settle, *account, words))
        return run
    return decorate
