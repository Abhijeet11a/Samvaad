"""Offline checks for the hosted Sarvam dubbing protocol and audio boundaries."""
import asyncio
import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException

from services.gateway import dub_provider as dub


JOB = "dub_1"
SIGNED = ("https://saas-prod-studio-app.s3.amazonaws.com/dub_1/voice.wav?"
          "X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Date=20260101T000000Z&X-Amz-Expires=3600&"
          "X-Amz-Credential=test%2Fregion&X-Amz-SignedHeaders=host&X-Amz-Signature=" + "a"*64)


def stereo():
    # WAVE_FORMAT_EXTENSIBLE with the PCM subtype used by Sarvam.
    wav = bytearray.fromhex("524946460000000057415645666d742028000000feff020044ac000098090400"
                            "0600180016001800030000000000000000001000800000aa00389b71")
    wav[44] = 1
    wav.extend(b"data" + (44100 * 6).to_bytes(4, "little") + bytes(44100 * 6))
    wav[4:8] = (len(wav)-8).to_bytes(4, "little")
    return bytes(wav)


@pytest.fixture
def provider(monkeypatch):
    calls = []
    replies = []
    monkeypatch.setenv("SARVAM_API_KEY", "private-fixture")

    async def request(self, method, url, **kwargs):
        assert kwargs["headers"]["api-subscription-key"] == "private-fixture"
        assert str(url).startswith("https://api.sarvam.ai/dubbing/jobs")
        calls.append((method, str(url), kwargs.get("json")))
        response = replies.pop(0)
        return httpx.Response(response if isinstance(response, int) else 200, json={"data": response},
                              request=httpx.Request(method, url))

    monkeypatch.setattr(httpx.AsyncClient, "request", request)
    conn = Mock()
    monkeypatch.setattr(dub, "_storage", lambda host: conn)
    conn.getresponse.return_value.status = 200
    conn.getresponse.return_value.read.return_value = stereo()
    return calls, replies, conn


def test_round_trip(provider):
    calls, replies, conn = provider
    output = dict(target_language="bn-IN", export_type="audio", status="completed", download_url=SIGNED)
    exports = {"exports": [dict(output, target_language="hi-IN", download_url="bad"), output]}
    replies.extend([{"job_id": JOB, "upload_url": SIGNED}, {}, {"status": "queued"},
                    {"status": "completed"}, exports, exports])
    assert asyncio.run(dub.submit(stereo(), "en-IN", "bn-IN", 2)) == JOB
    assert calls[0][2] == dict(src_lang="en-IN", target_langs=["bn-IN"], voice_cloning=True,
                               editor_flow=False, num_speakers=2, export_options=["audio"])
    assert calls[1][1].endswith("/dub_1/start")
    upload = conn.request.call_args
    assert upload.args[0] == "PUT"
    assert upload.kwargs["headers"] == {"Content-Type": "audio/wav"}
    assert upload.kwargs["body"] == stereo()
    assert asyncio.run(dub.status(JOB, "bn-IN")) == {"state": "pending"}
    assert asyncio.run(dub.status(JOB, "bn-IN")) == {"state": "completed"}
    assert asyncio.run(dub.download(JOB, "bn-IN")) == stereo()
    assert calls[-1][1].endswith("/export-status")
    assert conn.request.call_args.args[0] == "GET"
    assert conn.request.call_args.kwargs["headers"] == {}
    assert not replies


@pytest.mark.parametrize("url", ["https://127.0.0.1/file?sig=x", "http://api.sarvam.ai/upload?sig=x",
    "https://api.sarvam.ai@localhost/upload?sig=x", SIGNED.replace("dub_1", "other"),
    SIGNED.replace("amazonaws.com", "amazonaws.com.example"), SIGNED.replace("X-Amz-Signature", "x")])
def test_unsafe_upload_is_never_started(provider, url):
    calls, replies, conn = provider
    replies.append({"job_id": JOB, "upload_url": url})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dub.submit(stereo(), "en-IN", "bn-IN", 2))
    assert exc.value.status_code == 502 and url not in exc.value.detail
    assert len(calls) == 1
    conn.request.assert_not_called()


def test_storage_redirect_never_starts(provider):
    calls, replies, conn = provider
    replies.append({"job_id": JOB, "upload_url": SIGNED})
    conn.getresponse.return_value.status = 307
    with pytest.raises(HTTPException):
        asyncio.run(dub.submit(stereo(), "en-IN", "bn-IN", 2))
    assert conn.request.call_count == len(calls) == 1


def test_exhaustion_stops_budget(provider, monkeypatch):
    calls, replies, conn = provider
    replies.append(402)
    stop = Mock(return_value="Out of credits")
    monkeypatch.setattr(dub.policy, "exhausted", stop)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dub.submit(stereo(), "en-IN", "bn-IN", 2))
    assert exc.value.status_code == 402
    stop.assert_called_once()
    conn.request.assert_not_called()


def test_mp3_real_encoder():
    original = stereo()
    encoded = asyncio.run(dub.mp3(original))
    assert encoded.startswith(b"ID3") and len(encoded) > 15000
    assert original == stereo()
    for bad in (original[:-10], original[:44] + b"\x03" + original[45:]):
        with pytest.raises(HTTPException):
            asyncio.run(dub.mp3(bad))


def test_uncertain_start_keeps_remote_job_for_recheck(provider):
    calls, replies, _ = provider
    replies.extend([{"job_id": JOB, "upload_url": SIGNED}, 503, {"status": "in_progress"}])
    saved = []
    with pytest.raises(HTTPException):
        asyncio.run(dub.submit(stereo(), "en-IN", "bn-IN", 2, on_start=saved.append))
    assert saved == [JOB]
    assert asyncio.run(dub.status(saved[0], "bn-IN")) == {"state": "pending"}
    assert [method for method, *_ in calls] == ["POST", "POST", "GET"]

@pytest.mark.parametrize("value,expected", [(37,37), (0,0), (101,None), (-1,None), ("15",None), (True,None)])
def test_progress_from_provider_only(provider, value, expected):
    _, replies, _ = provider
    replies.append({"status":"in_progress", "progress":value})
    result = asyncio.run(dub.status(JOB, "bn-IN"))
    assert result.get("progress") == expected


def test_export_not_ready(provider):
    _, replies, _ = provider
    replies.extend([{"status":"completed"}, {"exports":[]}])
    assert asyncio.run(dub.status(JOB, "bn-IN")) == {"state":"exporting"}


def test_only_selected_frames_are_sent(monkeypatch):
    import io
    import wave
    from uuid import uuid4
    from services.gateway import dubs, mix
    scope, export = object(), uuid4()
    wav = io.BytesIO()
    with wave.open(wav, "wb") as out:
        out.setparams((1, 2, 24000, 0, "NONE", "NONE"))
        out.writeframes(b"aa"*24000 + b"bb"*720000 + b"cc"*24000)
    monkeypatch.setitem(mix.exports, scope, (export, wav))
    with wave.open(io.BytesIO(dubs.clip(scope, export, 24000, 744000)), "rb") as result:
        assert result.getnframes() == 720000
        assert result.readframes(720000) == b"bb"*720000
    for start, end in [(0,720001),(-1,24000),(0,0),(768000,792000)]:
        with pytest.raises(HTTPException):
            dubs.clip(scope, export, start, end)
