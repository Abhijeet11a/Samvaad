"""Offline gateway-to-worker checks. No user scripts or provider access."""
import io
import json
import sqlite3
import time
import wave
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from services import policy
from services.director import main as director
from services.director.performance import speech
from services.gateway import main, tools
from services.projects import main as projects
from services.voice import worker


def test_pdf_reflow_and_stage_cue_boundaries():
    raw = 'Mira: [Calmly] Hello\nthere.\nDev: [Nervously] Uh… "Say [Warmly]."'
    text = tools.reflow_document(raw)
    assert text.split() == raw.split()
    assert len(director.split_script(text)) == 2
    assert speech(text.splitlines()[1], "Dev") == ('Uh… "Say Warmly."', ["nervously"])
    assert tools.reflow_document("Plain text\nwithout labels") == "Plain text\nwithout labels"


@pytest.mark.parametrize("count", [12, 38, 55])
def test_long_script_pipeline(tmp_path, monkeypatch, count):
    monkeypatch.setattr(policy, "PRIVATE", tmp_path)
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "100")
    for key in ("SAMVAAD_SERVICE_TOKEN", "SARVAM_TTS_MODEL", "SARVAM_API_KEY"):
        monkeypatch.setenv(key, "fixture")
    cues = ("Calmly Nervously Amused Firmly Shocked Thoughtfully Frustrated Hurt "
            "Reassuringly Chuckles Proudly Professional Kindly Surprised Cheerfully "
            "Excitedly Playfully Quietly Confidently Warmly Gently").split()
    raw = "\n".join(f"{'Dev' if i%2 else 'Mira'}: [{cues[i%len(cues)]}] Hello, this is\n"
                    f"the next turn in this story, number {i}." for i in range(count))
    if count == 12:
        rows = raw.splitlines()
        rows[14:16] = ["Riya: [Whispers] Haan, yaad hai. But I never thought it would actually happen."]
        raw = "\n".join(rows)
    text = tools.reflow_document(raw)
    if count == 38:
        # Spread the extra words over turns to keep each within one TTS segment.
        pad, extra = divmod(4819 - len(text), count)
        text = "\n".join(line + " " + "a" * (pad - 1 + (i < extra))
                         for i, line in enumerate(text.splitlines()))
        assert len(text) == 4819
    apps = {8001: director.app, 8002: projects.app, 8003: worker.app}
    original = httpx.AsyncClient.request
    windows = []

    async def local(self, method, url, **kwargs):
        if url == "https://api.sarvam.ai/v2/chat/completions":
            content = json.loads(kwargs["json"]["messages"][1]["content"])
            if count == 12:
                fragments = content
            else:
                assert content["context"] == text
                fragments = content["fragments"]
            windows.append(len(fragments))
            labels = [dict(index=b["index"], speaker=None, kind="dialogue", hindi_phrases=[], direction="neutral: Reply.")
                      for b in fragments]
            return httpx.Response(200, request=httpx.Request(method, url),
                                  json={"choices": [{"message": {"content": json.dumps({"labels": labels})}}]})
        app = apps[httpx.URL(url).port]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as service:
            return await original(service, method, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "request", local)
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(bytes(4800))
    calls = []
    monkeypatch.setattr(worker, "convert", lambda job, data: calls.append(job["line"]) or audio.getvalue())
    with TestClient(worker.app), TestClient(main.app, base_url="http://127.0.0.1:8000",
                                            headers={"origin": "http://127.0.0.1:5173"}) as client:
        client.headers["authorization"] = "Bearer " + client.post("/api/session").json()["token"]
        payload = {"text": text, "mode": "sarvam"}
        monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "10")
        blocked = client.post("/api/analyze", json=payload)
        assert blocked.status_code == 409
        assert f"Estimated {count + (count+15)//16} requests" in blocked.json()["detail"]
        assert not windows and policy.remaining_requests() == 10
        monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "100")
        if count == 38:
            monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "prepaid")
            assert not policy.reserve()
            monkeypatch.setattr(policy, "loopback", True)
            for _ in range(142):
                assert policy.reserve()
        plan = client.post("/api/analyze", json=payload).json()
        assert sum(windows) == count and max(windows) <= 16
        assert "".join(b["text"] for b in plan["blocks"]) == text
        project = client.post("/api/projects", json=dict(plan, title="Example", text=text, automatic=True)).json()
        assert len(project["characters"]) == (3 if count == 12 else 2) and len(project["lines"]) == count
        if count == 12:
            eighth = project["lines"][7]
            assert eighth["text"].strip() == raw.splitlines()[14]
            assert eighth["spoken"] == "Haan, yaad hai. But I never thought it would actually happen."
            assert eighth["emotion"] == "whisper" and eighth["loudness"] < 1
        clips = []
        for i, line in enumerate(project["lines"]):
            assert "[" not in line["spoken"] and "]" not in line["spoken"]
            intent = dict(project=project["id"], revision=1, line=line["id"], intent=str(uuid4()), force=False)
            response = client.post("/api/jobs", json=intent)
            assert response.status_code == 202, response.text
            clips.append(dict(take=response.json()["id"], volume=1, start=i*100, fade=0))
            if (i+1)%8 == 0 or i+1 == count:
                for _ in range(200):
                    jobs = client.get("/api/jobs?project="+project["id"]).json()
                    if all(job["state"] == "done" for job in jobs):
                        break
                    time.sleep(.025)
                else:
                    pytest.fail("Recording batch did not finish")
        assert len(calls) == len(set(calls)) == count
        if count == 38:
            with sqlite3.connect(tmp_path / "usage.sqlite") as db:
                assert db.execute("SELECT count(*) FROM requests").fetchone()[0] == 183
        else:
            assert policy.remaining_requests() == 100-count-len(windows)
        export = client.post("/api/exports/"+str(uuid4()),
                             json=dict(project=project["id"], format="wav", clips=clips))
        assert export.status_code == 200 and export.content.startswith(b"RIFF")
        assert client.delete("/api/session").status_code == 200
