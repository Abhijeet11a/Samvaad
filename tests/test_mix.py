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
    with TestClient(app) as client:
        yield client, "/api/exports/" + str(uuid4())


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
