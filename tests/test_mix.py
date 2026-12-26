from services.sessions import Scope, current
import io
import subprocess
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.gateway import mix

app = FastAPI()
app.include_router(mix.router)
take = str(uuid4())
clip = dict(take=take, volume=.5, start=100, fade=50)
payload = dict(project=str(uuid4()), format="wav", clips=[clip, dict(clip, start=200)])


@pytest.fixture
def studio(monkeypatch):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(b"\x00\x20" * 3200)

    async def jobs(project):
        return [dict(id=take, state="done", line="1")]

    async def audio(key):
        return mix.production.Response(buf.getvalue())

    monkeypatch.setattr(mix.production, "jobs", jobs)
    monkeypatch.setattr(mix.production, "audio", audio)
    owner = Scope(uuid4(), time.monotonic() + 60)
    app.state.owner = owner
    with TestClient(app) as client:
        yield client, "/api/exports/" + str(uuid4())


@app.middleware("http")
async def owner(request, call_next):
    current.set(app.state.owner)
    return await call_next(request)


def test_render_overlap_and_gain(studio):
    client, url = studio
    result = client.post(url, json=payload)
    assert result.status_code == 200
    with wave.open(io.BytesIO(result.content)) as wav:
        assert wav.getframerate() == 24000
        assert wav.getnframes() == 9600
        def sample(ms):
            wav.setpos(ms * 24)
            return int.from_bytes(wav.readframes(1), "little", signed=True)
        assert sample(50) == 0
        assert abs(sample(125) - 2048) < 10
        assert abs(sample(175) - 4096) < 10
        assert abs(sample(250) - 8192) < 10
        assert abs(sample(375) - 2048) < 10


def test_mp3_decodes(studio):
    client, url = studio
    result = client.post(url, json=dict(payload, format="mp3", clips=[clip]))
    assert result.status_code == 200
    decoded = subprocess.run([mix.get_ffmpeg_exe(), "-v", "error", "-i", "-", "-f", "s16le", "-"],
                             input=result.content, capture_output=True, check=True)
    assert len(decoded.stdout) >= 14400


def test_reject_foreign_take_and_bad_parameters(studio):
    client, url = studio
    for invalid in [dict(start=-1), dict(take=str(uuid4())), dict(volume=100), dict(fade=3000)]:
        assert client.post(url, json=dict(payload, clips=[dict(clip, **invalid)])).status_code == 422
    assert not mix.active


def test_cancel_and_release(studio, monkeypatch):
    client, url = studio
    async def slow(root, request, render):
        render.progress = 32
        for _ in range(200):
            render.check()
            await mix.asyncio.sleep(.02)
        raise AssertionError
    monkeypatch.setattr(mix, "encode", slow)
    with ThreadPoolExecutor() as pool:
        work = pool.submit(client.post, url, json=payload)
        for _ in range(100):
            if client.get(url).json()["progress"] == 32:
                break
            time.sleep(.01)
        assert client.post(url, json=payload).status_code == 409
        assert client.post(url + "/cancel").json()["cancelled"]
        assert work.result().status_code == 409
        assert not mix.active

def test_parallel_exports_scope_same_id_and_cancel_queued(studio, monkeypatch):
    import threading
    from services.gateway.main import app as gateway

    _, url = studio
    release = threading.Event()
    both = threading.Barrier(3, timeout=8)
    render_audio = mix.render_audio

    def encode(*args):
        both.wait()
        assert release.wait(8)
        return render_audio(*args)

    monkeypatch.setattr(mix, "render_audio", encode)
    with TestClient(gateway, base_url="http://127.0.0.1:8000",
                    headers={"origin": "http://127.0.0.1:5173"}) as client, ThreadPoolExecutor() as pool:
        a, b, c = [dict(authorization="Bearer " + client.post("/api/session").json()["token"])
                   for _ in range(3)]
        left = pool.submit(client.post, url, json=payload, headers=a)
        right = pool.submit(client.post, url, json=dict(payload, format="mp3"), headers=b)
        try:
            both.wait()
            assert client.get(url, headers=c).json() == {"progress": 0, "prepared": 0}
            assert not client.post(url + "/cancel", headers=c).json()["cancelled"]
            assert client.get(url, headers=a).json() == {"progress": 75, "prepared": len(payload["clips"])}
            assert client.get(url, headers=b).json()["progress"] == 75
            queued = pool.submit(client.post, url, json=payload, headers=c)
            for _ in range(100):
                if client.post(url + "/cancel", headers=c).json()["cancelled"]:
                    break
                time.sleep(.01)
            assert queued.result(timeout=2).status_code == 409
            assert client.post(url + "/cancel", headers=a).json()["cancelled"]
            assert client.get("/api/catalog", headers=c).status_code == 200
        finally:
            release.set()
        assert left.result(timeout=5).status_code == 409
        result = right.result(timeout=5)
        assert result.status_code == 200 and result.headers["content-type"] == "audio/mpeg"
        decoded = subprocess.run([mix.get_ffmpeg_exe(), "-v", "error", "-i", "-", "-f", "s16le", "-"],
                                 input=result.content, capture_output=True, check=True)
        assert len(decoded.stdout) >= 19200
        assert not mix.active

@pytest.mark.parametrize("fmt", ["wav", "mp3"])
def test_opening_burst_survives_export_and_overlap(studio, monkeypatch, fmt):
    """A short first syllable at sample zero must survive an unfaded mix."""
    import math
    import struct

    client, url = studio
    buf = io.BytesIO()
    samples = [int(12000 * math.cos(2 * math.pi * 440 * i / 24000))
               if i < 960 or i >= 3600 else 0 for i in range(7200)]
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(struct.pack("<7200h", *samples))

    async def audio(key):
        return mix.production.Response(buf.getvalue())

    monkeypatch.setattr(mix.production, "audio", audio)
    first = dict(clip, start=0, volume=1, fade=0)
    result = client.post(url, json=dict(payload, format=fmt, clips=[first, dict(first, start=200, volume=.25)]))
    assert result.status_code == 200
    if fmt == "wav":
        with wave.open(io.BytesIO(result.content)) as wav:
            assert wav.readframes(960) == struct.pack("<960h", *samples[:960])
    else:

        decoded = subprocess.run([mix.get_ffmpeg_exe(), "-v", "error", "-i", "-", "-f", "s16le", "-"],
                                 input=result.content, capture_output=True, check=True)
        pcm = [s[0] for s in struct.iter_unpack("<h", decoded.stdout)]
        onset = next(i for i, sample in enumerate(pcm) if abs(sample) > 3000)
        assert onset < 1200
        assert sum(abs(x) for x in pcm[onset:onset+900]) > 5_000_000
        assert max(map(abs, pcm[onset+1200:onset+2300])) < 1000
