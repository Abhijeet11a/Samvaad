"""Capability checks use only synthetic, local requests."""
from fastapi.testclient import TestClient
from services.gateway import main

origin = {"origin": "http://127.0.0.1:5173"}


def test_fresh_capabilities_and_revocation():
    client = TestClient(main.app, base_url="http://127.0.0.1:8000")
    denied = client.get("/api/catalog")
    assert denied.status_code == 401 and denied.headers["www-authenticate"] == "Bearer"
    assert client.post("/api/session").status_code == 403
    first, second = [client.post("/api/session", headers=origin) for _ in range(2)]
    assert "set-cookie" not in first.headers and first.headers["cache-control"] == "no-store"
    a, b = [dict(origin, authorization="Bearer " + response.json()["token"]) for response in (first, second)]
    assert a != b
    assert client.get("/api/catalog", headers=a).status_code == 200
    assert client.delete("/api/session", headers=a).status_code == 200
    assert client.get("/api/catalog", headers=a).status_code == 401
    assert client.get("/api/catalog", headers=b).status_code == 200
    assert client.post("/api/discard", headers=b).status_code == 200
    assert client.get("/api/catalog", headers=b).status_code == 401

def test_gateway_to_services_isolates_identical_intents_and_erases(monkeypatch):
    from io import BytesIO
    from uuid import uuid4
    import time
    import wave
    import httpx
    from services.projects import main as projects
    from services.voice import worker
    from services.gateway import access

    apps = {8002: projects.app, 8003: worker.app}
    request = httpx.AsyncClient.request

    async def local(self, method, url, **kwargs):
        app = apps[httpx.URL(url).port]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as service:
            return await request(service, method, url, **kwargs)

    audio = BytesIO()
    with wave.open(audio, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(bytes(4800))
    monkeypatch.setattr(httpx.AsyncClient, "request", local)
    monkeypatch.setenv("SAMVAAD_SERVICE_TOKEN", "fixture")
    monkeypatch.setenv("SARVAM_API_KEY", "fixture")
    monkeypatch.setenv("SARVAM_TTS_MODEL", "fixture")
    monkeypatch.setattr(worker, "reserve", lambda: True)
    calls = []
    monkeypatch.setattr(worker, "convert", lambda job, text: calls.append(text) or audio.getvalue())
    with TestClient(worker.app), TestClient(main.app, base_url="http://127.0.0.1:8000",
                                             headers=origin) as client:
        a, b = [dict(authorization="Bearer " + client.post("/api/session").json()["token"])
                for _ in range(2)]
        scope = access.sessions[a["authorization"]].scope
        text = "Mira: Hello."
        draft = dict(text=text, title="Test", mode="local",
                     blocks=[dict(text=text, speaker="Mira", kind="dialogue", direction=None)])
        intent = str(uuid4())

        def generate(headers):
            project = client.post("/api/projects", json=draft, headers=headers).json()
            body = dict(project=project["id"], revision=1, line=project["lines"][0]["id"],
                        intent=intent, force=False)
            job = client.post("/api/jobs", json=body, headers=headers).json()
            path = "/api/jobs/" + job["id"]
            for _ in range(100):
                if client.get(path + "/audio", headers=headers).content == audio.getvalue():
                    break
                time.sleep(.02)
            else:
                raise AssertionError("Audio never completed")
            return project["id"], job["id"]

        project, job = generate(a)
        assert client.get("/api/projects", headers=b).json() == []
        assert client.get("/api/projects/" + project, headers=b).status_code == 404
        assert client.post("/api/projects", headers=b, json=dict(draft, id=project, revision=1)).status_code == 404
        assert client.get("/api/jobs?project=" + project, headers=b).json() == []
        assert client.get("/api/jobs/" + job + "/audio", headers=b).status_code == 404
        assert client.post("/api/jobs/" + job + "/cancel", headers=b).status_code == 404
        clip = dict(take=job, start=0, fade=0, volume=1)
        body = dict(project=project, format="wav", clips=[clip])
        assert client.post("/api/exports/" + str(uuid4()), headers=b, json=body).status_code == 422
        other, take = generate(b)
        assert take != job and other != project and calls == ["Hello."] * 2
        assert client.delete("/api/session", headers=a).status_code == 200
        assert scope not in projects.vault.dbs and scope not in worker.vault.dbs
        assert client.get("/api/jobs/" + take + "/audio", headers=b).content == audio.getvalue()
        assert client.delete("/api/session", headers=b).status_code == 200


def test_session_capacity_and_expiry(monkeypatch):
    from services.gateway import access
    from services.sessions import Vault, current
    import time

    client = TestClient(main.app, base_url="http://127.0.0.1:8000", headers=origin)
    monkeypatch.setattr(access, "sessions", {})
    monkeypatch.setattr(access, "MAX_SESSIONS", 1)
    token = "Bearer " + client.post("/api/session").json()["token"]
    assert client.post("/api/session").status_code == 429
    scope = access.sessions[token].scope
    vault = Vault("CREATE TABLE temp_data(value TEXT)")
    marker = current.set(scope)
    try:
        with vault.transaction() as db:
            db.execute("INSERT INTO temp_data VALUES ('test')")
        assert scope in vault.dbs
        now = time.monotonic() + access.LIFETIME + 1
        monkeypatch.setattr(access, "monotonic", lambda: now)
        monkeypatch.setattr("services.sessions.monotonic", lambda: now)
        assert client.get("/api/catalog", headers={"authorization": token}).status_code == 401
        vault.expire()
        assert scope not in vault.dbs
    finally:
        current.reset(marker)


def test_assisted_rate_limit_keeps_navigation_and_deletion_available():
    with TestClient(main.app, base_url="http://127.0.0.1:8000", headers=origin) as client:
        client.headers["authorization"] = "Bearer " + client.post("/api/session").json()["token"]
        for _ in range(20):
            assert client.post("/api/write", json={}).status_code == 422
        assert client.post("/api/write", json={}).status_code == 429
        assert client.get("/api/catalog").status_code == 200
        assert client.delete("/api/session").status_code == 200
