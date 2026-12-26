import pytest
from fastapi.testclient import TestClient
from services.gateway import main as gateway
from services import policy

client = TestClient(gateway.app, base_url="http://127.0.0.1:8000")
payload = {"text": "A: Hi", "mode": "local"}
origin = {"origin": "http://127.0.0.1:5173"}


@pytest.fixture(autouse=True)
def auth():
    result = client.post("/api/session", headers=origin)
    client.headers["authorization"] = "Bearer " + result.json()["token"]
    yield
    client.post("/api/discard", headers=origin)
    del client.headers["authorization"]


def test_boundaries(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert client.post("/api/analyze", json=payload).status_code == 403
    assert client.get("/api/status", headers={"host":"evil.example"}).status_code == 400
    assert client.get("/api/status").json() == {"samples": [], "sarvam": False}
    assert client.post("/api/analyze", headers=origin, json=dict(payload, mode="sarvam")).status_code == 403
    assert client.post("/api/analyze", headers=origin, json=dict(payload, text="x"*10001)).status_code == 422
    assert client.get("/api/samples/unknown").status_code == 404


def test_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(policy, "PRIVATE", tmp_path)
    monkeypatch.setenv("SARVAM_API_KEY", "fixture")
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "1")
    assert policy.remaining_requests() == 1
    assert client.get("/api/status").json() == {"samples": [], "sarvam": True}
    assert gateway.reserve()
    assert not gateway.reserve()
    status = client.get("/api/status").json()
    assert policy.remaining_requests() == 0 and not status["sarvam"]
    assert "remaining" not in status


def test_safe_provider_failures(monkeypatch):
    import httpx
    monkeypatch.setenv("SAMVAAD_SERVICE_TOKEN", "fixture")
    monkeypatch.setattr(gateway, "reserve", lambda: True)
    for code in (402, 429, 502, 504):
        async def fail(self, url, **kwargs):
            return httpx.Response(code, text="private error", request=httpx.Request("POST", url))
        monkeypatch.setattr(httpx.AsyncClient, "post", fail)
        response = client.post("/api/analyze", headers=origin, json=dict(payload, mode="sarvam"))
        assert response.status_code == code
        assert "private error" not in response.text


def test_stale_generation_never_submits(monkeypatch):
    from services.gateway import production
    from uuid import uuid4
    calls = []

    async def current(url, payload=None):
        calls.append(url)
        return {"revision": 2}

    monkeypatch.setattr(production, "call", current)
    request = dict(project=str(uuid4()), revision=1, line="one", intent=str(uuid4()), force=False)
    assert client.post("/api/jobs", headers=origin, json=request).status_code == 409
    assert calls == [production.PROJECTS + "/" + request["project"]]


def test_invalid_take_attachment(monkeypatch):
    from services.gateway import production
    from uuid import uuid4
    async def history(key):
        return [dict(state="done", id="take", line="other", text="hello")]

    monkeypatch.setattr(production, "jobs", history)
    body = {"lines": [{"selected": "take", "id": "one", "spoken": "hello"}]}
    assert client.post("/api/projects/" + str(uuid4()), headers=origin, json=body).status_code == 422


def test_lifetime_cap_increase_preserves_previous_attempts(tmp_path, monkeypatch):
    monkeypatch.setattr(policy, "PRIVATE", tmp_path)
    monkeypatch.setenv("SARVAM_API_KEY", "fixture")
    for value in ("", "-1", "0", "00", "01", "151", "unlimited", "9" * 5000):
        monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", value)
        assert not policy.reserve()
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "1")
    assert policy.reserve() and not policy.reserve()
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "80")
    assert policy.remaining_requests() == 79
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "150")
    assert policy.remaining_requests() == 149


def test_bad_speech_has_actionable_line_number(monkeypatch):
    from services.gateway import production
    from uuid import uuid4

    async def project(key):
        return dict(revision=1, characters=[dict(id="m", voice="fixture", language="en-IN")],
                    lines=[dict(id="first"), dict(id="second", character="m", spoken="[unknown] Hello")])

    monkeypatch.setattr(production, "get_project", project)
    body = dict(project=str(uuid4()), revision=1, line="second", intent=str(uuid4()), force=False)
    response = client.post("/api/jobs", headers=origin, json=body)
    assert response.status_code == 422
    assert "Line 2" in response.json()["detail"] and "unknown" not in response.text
