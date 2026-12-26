from services.sessions import Scope, current
import base64
from io import BytesIO
import sys
import threading
import time
from types import SimpleNamespace
from uuid import uuid4
import wave

import pytest
from fastapi.testclient import TestClient

from services.voice import worker


def payload(**changes):
    return dict(dict(project="book", line="one", intent=str(uuid4()), force=False,
                     text="The last train.", voice=next(iter(worker.VOICES)),
                     language=next(iter(worker.LANGUAGES)), emotion="neutral", sound="none"),
                **changes)


def sample():
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(bytes(2400))
    return output.getvalue()


@pytest.fixture
def studio(monkeypatch):
    monkeypatch.setenv("SAMVAAD_SERVICE_TOKEN", "fixture")
    monkeypatch.setenv("SARVAM_API_KEY", "fixture")
    monkeypatch.setenv("SARVAM_TTS_MODEL", "fixture")
    calls = []
    monkeypatch.setattr(worker, "reserve", lambda: calls.append("reserve") or True)
    monkeypatch.setattr(worker, "convert", lambda job, text: calls.append(text) or sample())
    scope = Scope(uuid4(), time.monotonic() + 60)
    with TestClient(worker.app, headers=scope.headers()) as client:
        yield client, calls
        assert client.post("/discard").status_code == 200


def submit(client, **changes):
    result = client.post("/jobs", json=payload(**changes))
    assert result.status_code in {200, 202}
    return result.json()["id"]


def wait_for(client, job, state="done"):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        item = client.get(f"/jobs/{job}").json()
        if item["state"] == state:
            return item
        time.sleep(.02)
    pytest.fail(f"Expected {state}, got {item}")


def test_reject_before_spending(studio):
    client, calls = studio
    assert client.get("/jobs?project=book", headers={"x-service-token": "wrong"}).status_code == 403
    for change in [dict(text=" "), dict(text="<angry>Hey"), dict(text="[SOUND]"),
                   dict(voice="bad"), dict(emotion="unknown"), dict(sound="unknown"),
                   dict(intent="not-a-uuid"), dict(language="xx-ZZ"), dict(pitch=-.51),
                   dict(pace=2.01), dict(loudness=.09), dict(loudness=True)]:
        assert client.post("/jobs", json=payload(**change)).status_code == 422
    assert not calls


def test_takes_cache_force_and_isolation(studio):
    client, calls = studio
    first = submit(client)
    assert wait_for(client, first)["progress"] == 100
    assert client.get(f"/jobs/{first}/audio").content == sample()
    assert submit(client) == first
    intent = str(uuid4())
    second = submit(client, force=True, intent=intent)
    assert second != first
    wait_for(client, second)
    assert submit(client, force=True, intent=intent) == second
    assert client.post("/jobs", json=payload(intent=intent, text="changed")).status_code == 409
    other = submit(client, project="other")
    wait_for(client, other)
    assert [x["id"] for x in client.get("/jobs?project=book").json()] == [second, first]
    assert calls == ["reserve", "The last train."] * 3


def test_performance_fingerprint(studio):
    client, calls = studio
    original = wait_for(client, submit(client))
    assert (original["pitch"], original["pace"], original["loudness"]) == (0, 1, 1)
    for settings in [dict(pitch=-.5), dict(pace=2), dict(loudness=.1)]:
        job = submit(client, **settings)
        assert job != original["id"]
        assert settings.items() <= wait_for(client, job).items()
        assert submit(client, **settings) == job
    assert len(calls) == 8


def test_sdk_arguments_without_network(monkeypatch):
    sent = []

    def fake_convert(**options):
        sent.append(options)
        return SimpleNamespace(audios=[base64.b64encode(sample())])

    def fake_client(**options):
        assert not options["follow_redirects"]
        return SimpleNamespace(text_to_speech=SimpleNamespace(convert=fake_convert))

    monkeypatch.setitem(sys.modules, "sarvamai", SimpleNamespace(SarvamAI=fake_client))
    monkeypatch.setenv("SARVAM_API_KEY", "fixture")
    monkeypatch.setenv("SARVAM_TTS_MODEL", "test-model")
    job = payload(pace=1.1, pitch=.1, loudness=1.2)
    assert worker.convert(job, "hello") == sample()
    assert sent == [dict(text="hello", language_code=job["language"], speaker=job["voice"],
                         pace=1.1, pitch=.1, loudness=1.2, model="test-model",
                         request_options={"max_retries": 0})]


def test_bad_audio_never_published(studio, monkeypatch):
    client, calls = studio
    monkeypatch.setattr(worker, "convert", lambda *args: sample()[:-1])
    job = submit(client)
    wait_for(client, job, "failed")
    assert client.get(f"/jobs/{job}/audio").status_code == 404
    assert calls == ["reserve"]


def test_fair_queue_and_discard_without_replay():
    a, b = [Scope(uuid4(), time.monotonic() + 60) for _ in range(2)]
    marker = current.set(a)
    try:
        first = worker.submit(worker.Take(**payload()))
        worker.submit(worker.Take(**payload(line="two")))
        current.set(b)
        second = worker.submit(worker.Take(**payload()))
        assert worker.claim()[1]["id"] == first["id"]
        assert worker.claim()[1]["id"] == second["id"]
        worker.vault.discard(a)
        assert worker.claim() is None
    finally:
        current.reset(marker)
        worker.vault.discard(a)
        worker.vault.discard(b)


def test_segmentation_and_audio_join(studio):
    client, calls = studio
    text = "यह स्टेशन है। " + "एक" * 275
    sound = next(s for s in worker.SOUNDS if s != "none")
    job = submit(client, text=text, emotion="happy", sound=sound)
    wait_for(client, job)
    parts = calls[1::2]
    assert parts[0].rstrip() == f"<happy>[{sound}]यह स्टेशन है।"
    assert all(p.startswith("<happy>") and len(p) <= 500 for p in parts)
    assert "".join(p.removeprefix("<happy>") for p in parts) == f"[{sound}]" + text
    with wave.open(BytesIO(client.get(f"/jobs/{job}/audio").content)) as wav:
        assert wav.getnframes() == len(parts) * 1200


def test_cancel_and_bounded_concurrency(studio, monkeypatch):
    client, calls = studio
    release = threading.Event()
    monkeypatch.setattr(worker, "convert", lambda *args: release.wait(5) and sample())
    try:
        jobs = [submit(client, line=str(i)) for i in range(3)]
        wait_for(client, jobs[0], "running")
        wait_for(client, jobs[1], "running")
        assert submit(client, line="0") == jobs[0]
        assert client.get(f"/jobs/{jobs[2]}").json()["state"] == "queued"
        for job in (jobs[0], jobs[2]):
            assert client.post(f"/jobs/{job}/cancel").json()["state"] == "cancelled"
    finally:
        release.set()
    wait_for(client, jobs[1])
    assert client.get(f"/jobs/{jobs[0]}/audio").status_code == 404
    assert len(calls) <= 2


@pytest.mark.parametrize(("code", "attempts"), [(429, 2), (500, 1), (402, 1)])
def test_retry_policy(studio, monkeypatch, code, attempts):
    client, calls = studio

    def fail(*args):
        error = RuntimeError("private")
        error.status_code = code
        raise error

    monkeypatch.setattr(worker, "convert", fail)
    item = wait_for(client, submit(client), "failed")
    assert "private" not in item["error"]
    assert calls == ["reserve"] * attempts


def test_prepaid_exhaustion_stops_following_jobs(studio, tmp_path, monkeypatch):
    from services import policy
    client, calls = studio
    monkeypatch.setattr(policy, "PRIVATE", tmp_path)
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "prepaid")
    monkeypatch.setattr(policy, "loopback", True)
    monkeypatch.setattr(worker, "reserve", policy.reserve)

    def empty(job, text):
        calls.append(text)
        error = RuntimeError("private")
        error.status_code = 402
        raise error

    monkeypatch.setattr(worker, "convert", empty)
    first = wait_for(client, submit(client), "failed")
    assert first["error"] == policy.EXHAUSTED
    wait_for(client, submit(client, line="two"), "failed")
    assert len(calls) == 1 and not policy.reserve()
    with monkeypatch.context() as restart:
        restart.setenv("SAMVAAD_SERVICE_TOKEN", "new-launch")
        assert policy.reserve()


def test_budget_and_storage(studio, monkeypatch):
    client, calls = studio
    monkeypatch.setattr(worker, "reserve", lambda: False)
    wait_for(client, submit(client), "failed")
    assert not calls
    monkeypatch.setattr(worker, "reserve", lambda: True)
    monkeypatch.setattr(worker, "MAX_AUDIO", 10)
    job = submit(client)
    wait_for(client, job, "failed")
    assert client.get(f"/jobs/{job}/audio").status_code == 404


def test_export_completed_take_during_regeneration(studio, monkeypatch):
    from services.gateway import mix
    from services.gateway.main import app

    client, _ = studio
    project = str(uuid4())
    first = submit(client, project=project)
    wait_for(client, first)
    started, release = threading.Event(), threading.Event()

    def pending(job, text):
        started.set()
        assert release.wait(10)
        return sample()

    async def jobs(key):
        return client.get(f"/jobs?project={key}").json()

    async def audio(key):
        return mix.production.Response(client.get(f"/jobs/{key}/audio").content)

    monkeypatch.setattr(worker, "convert", pending)
    monkeypatch.setattr(mix.production, "jobs", jobs)
    monkeypatch.setattr(mix.production, "audio", audio)
    second = submit(client, project=project, force=True)
    try:
        assert started.wait(5)
        with TestClient(app, base_url="http://127.0.0.1:8000",
                        headers={"origin": "http://127.0.0.1:5173"}) as gateway:
            gateway.headers["authorization"] = "Bearer " + gateway.post("/api/session").json()["token"]
            result = gateway.post(f"/api/exports/{uuid4()}", json=dict(
                project=project, format="wav", clips=[dict(take=first, volume=1, start=0, fade=0)]))
            assert result.status_code == 200 and result.content.startswith(b"RIFF")
            assert client.get(f"/jobs/{second}").json()["state"] == "running"
    finally:
        release.set()
    wait_for(client, second)
