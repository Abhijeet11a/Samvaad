"""Synthetic Google signing keys and isolated PostgreSQL. Never call a live provider."""
from contextlib import contextmanager
import os
from pathlib import Path
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services import identity, quota


ORIGIN = "https://studio.example"
CLIENT = "test.apps.googleusercontent.com"


@pytest.fixture(autouse=True)
def config(monkeypatch):
    for key, value in dict(PUBLIC_ORIGIN=ORIGIN, GOOGLE_CLIENT_ID=CLIENT,
                           GOOGLE_CLIENT_SECRET="stub", IDENTITY_SECRET="t" * 42).items():
        monkeypatch.setenv(key, value)


@pytest.fixture(scope="module")
def signing():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(signing, **changes):
    claims = dict(iss="https://accounts.google.com", sub="101", aud=CLIENT, email_verified=True,
                  nonce="nonce", iat=int(time.time()), exp=int(time.time()) + 120)
    return jwt.encode({**claims, **changes}, signing, algorithm="RS256", headers={"kid": "stub"})


@pytest.mark.parametrize("changes", [
    {"aud": "wrong"}, {"iss": "https://invalid.example"}, {"nonce": "other"}, {"exp": 100},
    {"email_verified": False}, {"email_verified": "true"}, {"azp": "other"}, {"sub": ""},
])
def test_google_rejects_wrong_claims(signing, changes):
    with pytest.raises((ValueError, jwt.InvalidTokenError)):
        identity.verify(token(signing, **changes), "nonce", signing.public_key())


def test_google_email_does_not_change_pseudonym(signing):
    raw = token(signing, email="fixture@example.invalid")
    subject, exempt, email = identity.verify(raw, "nonce", signing.public_key())
    assert email == "fixture@example.invalid"
    assert not exempt and len(subject) == 64 and (subject, exempt) == identity.verify(
        token(signing, email="other@example.invalid"), "nonce", signing.public_key())[:2]
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(jwt.InvalidSignatureError):
        identity.verify(raw, "nonce", other.public_key())


def test_invalid_callback_never_reaches_google(monkeypatch):
    app = FastAPI()
    app.include_router(identity.router)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        monkeypatch.setattr(identity, "_claim", lambda *_: False)
        monkeypatch.setattr(identity, "exchange", lambda *_: pytest.fail("unexpected token exchange"))
        path = "/api/auth/callback?state=" + "x" * 43 + "&code=fixture"
        assert client.get(path).headers["location"] == "/?signIn=failed"
        client.cookies.set(identity.GUEST, "y" * 43)
        for suffix in ("", "&code=another", "&state=another", "&error=access_denied"):
            assert client.get(path + suffix).headers["location"] == "/?signIn=failed"


@pytest.fixture
def browser(monkeypatch, tmp_path):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL TEST_DATABASE_URL")
    schema = "identity_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            @contextmanager
            def connect():
                with psycopg.connect(dsn) as db:
                    db.execute(f"SET search_path TO {schema}")
                    yield db

            monkeypatch.setattr(quota, "connect", connect)
            monkeypatch.setenv("GLOBAL_REQUEST_LIMIT", "20")
            monkeypatch.delenv("GUEST_WORDS", raising=False)
            monkeypatch.delenv("ACCOUNT_WORDS", raising=False)
            with connect() as db:
                for migration in ("001_identity.sql", "002_quota.sql"):
                    db.execute((Path(__file__).parents[1] / "migrations" / migration).read_text())
            from services import hosted
            for key, value in dict(PUBLIC_STUDIO="enabled", PREPAID_ONLY="confirmed",
                                   DATABASE_URL=dsn, SARVAM_API_KEY="fixture", SARVAM_TTS_MODEL="fixture").items():
                monkeypatch.setenv(key, value)
            (tmp_path / "assets").mkdir()
            (tmp_path / "index.html").write_text("<head></head>")
            app = hosted.create_app(tmp_path)
            with TestClient(app, base_url=ORIGIN, client=("192.0.2.8", 4000),
                            headers={"origin": ORIGIN}, follow_redirects=False) as client:
                assert client.get("/healthz").json()["live"]
                yield client
        finally:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


def test_browser_flow(browser, monkeypatch):
    first = browser.get("/api/account")
    assert first.json() == {"signedIn": False, "remaining": 500, "limit": 500, "accountLimit": 3000}
    assert all(term in first.headers["set-cookie"] for term in ("HttpOnly", "Secure", "SameSite=lax"))
    guest = browser.cookies[identity.GUEST]
    principal = identity._opaque("guest", identity._digest(guest))
    quota.charge(principal, False, "guest", "hello " * 500)
    assert browser.get("/api/account").json()["remaining"] == 0
    start = browser.get("/api/auth/google")
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"]
    assert urlsplit(start.headers["location"]).netloc == "accounts.google.com"
    assert query["prompt"] == ["select_account"]
    assert query["scope"] == ["openid email"]
    assert "code_verifier" not in query
    callback = "/api/auth/callback"
    params = {"code": "test", "state": query["state"][0]}
    calls = []

    async def exchange(code, verifier, nonce):
        assert identity.challenge(verifier) == query["code_challenge"][0]
        assert nonce == query["nonce"][0]
        calls.append(code)
        return "b" * 64, False, "reader@example.invalid"

    monkeypatch.setattr(identity, "exchange", exchange)
    assert browser.get(callback, params={**params, "state": "x" * 43}).headers["location"] != "/signed-in"
    assert browser.get(callback, params=params).headers["location"] == "/signed-in"
    assert browser.get(callback, params=params).headers["location"] != "/signed-in"
    assert calls == ["test"]
    sealed = browser.cookies[identity.PROFILE]
    assert "reader" not in sealed
    assert browser.get("/api/account").json() == {"email": "reader@example.invalid", "signedIn": True, "remaining": 3000, "limit": 3000, "accountLimit": 3000}
    for invalid in ("bad", identity._profile_cipher("other").encrypt(b"other@example.invalid").decode()):
        browser.cookies.set(identity.PROFILE, invalid, domain="studio.example", path="/")
        info = browser.get("/api/account").json()
        assert info["signedIn"] and "email" not in info
    browser.cookies.set(identity.PROFILE, sealed, domain="studio.example", path="/")
    old = browser.cookies[identity.SIGNED]
    browser.cookies.set(identity.SIGNED, old + ".u", domain="studio.example", path="/")
    assert not browser.get("/api/account").json()["signedIn"]
    browser.cookies.set(identity.SIGNED, old, domain="studio.example", path="/")
    with quota.connect() as db:
        assert old not in str(db.execute("SELECT * FROM account_sessions").fetchall())
    assert browser.post("/api/logout").status_code == 200
    assert identity.PROFILE not in browser.cookies
    assert browser.cookies[identity.GUEST] == guest
    browser.cookies.set(identity.SIGNED, old, domain="studio.example", path="/")
    assert browser.get("/api/account").json() == {"signedIn": False, "remaining": 0, "limit": 500, "accountLimit": 3000}
    assert browser.delete("/api/account").status_code == 401


def test_feedback_private_and_throttled(browser):
    data = {"category": "idea", "message": "hello", "contact": "test@example.invalid"}
    assert browser.post("/api/feedback", json=data).status_code == 401
    browser.get("/api/account")
    for change in ({"category": "bad"}, {"message": " "}, {"message": "x"*2001}, {"contact": "x"*255}):
        assert browser.post("/api/feedback", json={**data, **change}).status_code == 422
    for _ in range(5):
        assert browser.post("/api/feedback", json=data).json() == {"ok": True}
    assert browser.post("/api/feedback", json=data).status_code == 429
    assert browser.get("/api/feedback").status_code == 405
    with quota.connect() as db:
        assert db.execute("SELECT count(*) FROM feedback").fetchone()[0] == 5


def test_expiry_binding_and_account_deletion(browser, monkeypatch):
    async def exchange(*_):
        return "c" * 64, False, None

    monkeypatch.setattr(identity, "exchange", exchange)
    browser.get("/api/account")
    guest = browser.cookies[identity.GUEST]

    def login():
        redirect = browser.get("/api/auth/google").headers["location"]
        state = parse_qs(urlsplit(redirect).query)["state"][0]
        return browser.get("/api/auth/callback", params={"code": "test", "state": state})

    assert login().headers["location"] == "/signed-in"
    old = browser.cookies[identity.SIGNED]
    quota.charge("c" * 64, True, "signed-usage", "two words")
    with quota.connect() as db:
        db.execute("UPDATE account_sessions SET expires_at = now() - interval '1 minute'")
    assert not browser.get("/api/account").json()["signedIn"]
    assert login().headers["location"] == "/signed-in"
    assert browser.cookies[identity.SIGNED] != old
    assert browser.post("/api/feedback", json={"category":"other", "message":"test"}).is_success
    assert browser.delete("/api/account").json() == {"ok": True}
    assert browser.cookies[identity.GUEST] == guest
    with quota.connect() as db:
        assert not db.execute("SELECT 1 FROM account_sessions").fetchone()
        assert not db.execute("SELECT 1 FROM feedback").fetchone()
    assert login().headers["location"] == "/signed-in"
    assert browser.get("/api/account").json()["remaining"] == 2998


def test_challenge_is_bound_to_browser_and_time(browser, monkeypatch):
    monkeypatch.setattr(identity, "exchange", lambda *_: pytest.fail("unexpected token exchange"))
    browser.get("/api/account")
    guest = browser.cookies[identity.GUEST]
    redirect = browser.get("/api/auth/google").headers["location"]
    state = parse_qs(urlsplit(redirect).query)["state"][0]
    path = "/api/auth/callback?code=test&state=" + state
    browser.cookies.clear()
    browser.get("/api/account")
    assert browser.get(path).headers["location"] == "/?signIn=failed"
    with quota.connect() as db:
        assert db.execute("SELECT claimed FROM google_challenges").fetchone() == (False,)
        db.execute("UPDATE google_challenges SET expires_at = now() - interval '1 second'")
    browser.cookies.clear()
    browser.cookies.set(identity.GUEST, guest, domain="studio.example", path="/")
    assert browser.get(path).headers["location"] == "/?signIn=failed"


def test_guest_reset_throttle(browser):
    for _ in range(6):
        browser.cookies.clear()
        assert browser.get("/api/account").status_code == 200
    guest = browser.cookies[identity.GUEST]
    browser.cookies.clear()
    blocked = browser.get("/api/account")
    assert blocked.status_code == 429
    assert "new guest sessions" in blocked.json()["detail"]
    browser.cookies.set(identity.GUEST, guest, domain="studio.example", path="/")
    assert browser.get("/api/account").status_code == 200


def test_forwarded_guest_bucket(tmp_path, monkeypatch):
    from services.hosted import create_app
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<head></head>")
    app = create_app(tmp_path)
    app.state.live = True
    client = TestClient(app, base_url="http://studio.example")
    seen = []

    def resolve(request, response):
        seen.append(identity._network(request))
        raise identity.HTTPException(429, "blocked")

    monkeypatch.setattr(identity, "_resolve", resolve)
    for i in range(2):
        response = client.get("/api/account", headers={
            "X-Forwarded-Proto": "https", "X-Forwarded-For": f"192.0.2.{i}, 198.51.100.5"})
        assert response.status_code == 429
    assert seen == ["198.51.100.5/32"] * 2


def test_identity_readiness_and_retention(browser, monkeypatch):
    browser.get("/api/account")
    browser.post("/api/feedback", json={"category": "idea", "message": "old"})
    with quota.connect() as db:
        db.execute("UPDATE feedback SET created_at = now() - interval '31 days'")
    assert identity._check()
    with quota.connect() as db:
        assert not db.execute("SELECT 1 FROM feedback").fetchone()
    for key, value in (("IDENTITY_SECRET", "short"), ("PUBLIC_ORIGIN", "http://studio.example"),
                       ("PUBLIC_ORIGIN", ORIGIN + "/bad"), ("GOOGLE_CLIENT_SECRET", ""),
                       ("GOOGLE_CLIENT_ID", "")):
        with monkeypatch.context() as invalid:
            invalid.setenv(key, value)
            assert not identity._check()


def test_verification_only_on_configured_homepage(tmp_path, monkeypatch):
    from services.hosted import create_app
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<head></head><body></body>")
    client = TestClient(create_app(tmp_path), base_url=ORIGIN, follow_redirects=False)
    monkeypatch.delenv("GOOGLE_SITE_VERIFICATION", raising=False)
    assert "google-site-verification" not in client.get("/").text
    monkeypatch.setenv("GOOGLE_SITE_VERIFICATION", "fixture_123-abc")
    home = client.get("/")
    assert home.status_code == 200
    assert '<head><meta name="google-site-verification" content="fixture_123-abc" /></head>' in home.text
    assert "google-site-verification" not in client.get("/sample").text
    assert "google-site-verification" not in client.get("/", headers={"host": "other.example"}).text
    monkeypatch.setenv("GOOGLE_SITE_VERIFICATION", '"><script>')
    assert "google-site-verification" not in client.get("/").text


def test_paused_auth(tmp_path, monkeypatch):
    from services.hosted import create_app
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<head></head>")
    monkeypatch.setenv("PAUSE_GOOGLE_AUTH", "1")
    app = create_app(tmp_path)
    app.state.live = True
    client = TestClient(app, base_url=ORIGIN)
    assert "auth-paused" in client.get("/").text
    for path in ("google", "callback"):
        assert client.get("/api/auth/" + path).status_code == 503


def test_hosted_guard(tmp_path, monkeypatch):
    from services.hosted import create_app
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<head></head>")
    monkeypatch.setenv("PUBLIC_STUDIO", "enabled")
    monkeypatch.setenv("SAMVAAD_LIVE_REQUESTS", "prepaid")
    monkeypatch.setenv("SARVAM_API_KEY", "fixture")
    monkeypatch.delenv("PREPAID_ONLY", raising=False)
    with TestClient(create_app(tmp_path), base_url=ORIGIN) as client:
        assert not client.get("/healthz").json()["live"]
        assert "samvaad-mode" not in client.get("/").text
        for path in ("session", "account", "feedback", "auth/google", "jobs", "catalog"):
            assert client.get("/api/" + path).status_code == 403


def test_hosted_voice_cache_limit_and_binding(browser, monkeypatch):
    from services.voice import worker
    import io
    import wave

    assert 'content="public"' in browser.get("/").text
    assert browser.post("/api/session").status_code == 401
    assert browser.get("/api/account").json()["remaining"] == 500
    assert browser.post("/api/session", headers={"origin": "https://other.example"}).status_code == 403
    token = browser.post("/api/session").json()["token"]
    browser.headers["authorization"] = "Bearer " + token
    text = "Mira: Hello again."
    data = browser.post("/api/analyze", json=dict(mode="local", text=text))
    assert data.status_code == 200, data.text
    project = browser.post("/api/projects", json=dict(data.json(), title="Demo", text=text, automatic=True)).json()
    line = project["lines"][0]
    guest = browser.cookies[identity.GUEST]
    principal = identity._opaque("guest", identity._digest(guest))
    quota.charge(principal, False, "history", "x " * (500 - quota.word_count(line["spoken"])))
    audio = io.BytesIO()
    with wave.open(audio, "wb") as output:
        output.setparams((1, 2, 24000, 0, "NONE", ""))
        output.writeframes(bytes(4800))
    calls = []
    monkeypatch.setattr(worker, "convert", lambda job, part: calls.append(part) or audio.getvalue())
    job = dict(project=project["id"], revision=1, line=line["id"], intent=str(uuid4()), force=False)
    first = browser.post("/api/jobs", json=job)
    assert first.status_code == 202, first.text
    assert browser.get("/api/account").json()["remaining"] == 0
    assert browser.post("/api/jobs", json=job).json()["id"] == first.json()["id"]
    assert browser.post("/api/jobs", json=dict(job, intent=str(uuid4()))).json()["id"] == first.json()["id"]
    blocked = browser.post("/api/jobs", json=dict(job, force=True, intent=str(uuid4())))
    assert blocked.status_code == 402 and blocked.headers["x-samvaad-quota"] == "exceeded"
    for _ in range(100):
        if calls:
            break
        time.sleep(.02)
    assert calls == [line["spoken"]]
    browser.cookies.clear()
    browser.get("/api/account")
    assert browser.get("/api/projects").status_code == 403


def test_metered_tools(browser, monkeypatch):
    import httpx
    browser.get("/api/account")
    token = browser.post("/api/session").json()["token"]
    browser.headers["authorization"] = "Bearer " + token
    calls = []

    async def fake(self, path, **options):
        calls.append(path)
        return httpx.Response(200, json={"translated_text": "नमस्ते दुनिया"},
                              request=httpx.Request("POST", "https://example.invalid"))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake)
    data = dict(target="hi-IN", lines=[dict(id="1", text="Hello world", language="en-IN")])
    headers = {"Idempotency-Key": str(uuid4())}
    assert browser.post("/api/translate", json=data, headers=headers).status_code == 200
    assert browser.post("/api/translate", json=data, headers=headers).status_code == 409
    assert browser.get("/api/account").json()["remaining"] == 498
    monkeypatch.setenv("GUEST_WORDS", "3")
    extra = dict(id="2", text="Hello again", language="en-IN")
    headers["Idempotency-Key"] = str(uuid4())
    too_many = dict(data, lines=data["lines"] + [extra])
    assert browser.post("/api/translate", json=too_many, headers=headers).status_code == 402
    quota.exhausted()
    headers["Idempotency-Key"] = str(uuid4())
    assert browser.post("/api/translate", json=data, headers=headers).status_code == 503
    assert calls == ["/translate"]

@pytest.mark.parametrize("email,hd,expected", [
    ("Owner@example.org", None, True), ("owner+alias@example.org", None, False),
    ("member@Team.Example", "TEAM.EXAMPLE", True), ("member@team.example", None, False),
    ("member@team.example", "other.example", False), ("team.example", "team.example", False),
    ("a@b@team.example", "team.example", False), ("a@sub.team.example", "team.example", False),
    ("a@team.example.evil", "team.example", False), ("a@evilteam.example", "team.example", False),
    ("a@team.example.", "team.example", False), ("a@team.exampℓe", "team.example", False),
    (None, "team.example", False),
])
def test_verified_grants(signing, monkeypatch, email, hd, expected):
    monkeypatch.setenv("UNLIMITED_EMAIL", "owner@example.org")
    monkeypatch.setenv("UNLIMITED_DOMAIN", "team.example")
    raw = token(signing, email=email, hd=hd)
    _, granted, _ = identity.verify(raw, "nonce", signing.public_key())
    assert granted is expected
    with pytest.raises(ValueError):
        identity.verify(token(signing, email=email, hd=hd, email_verified=False), "nonce", signing.public_key())


def test_exempt_session_and_shared_limits(browser, monkeypatch):
    async def exchange(*_):
        return "d" * 64, True, "team@example.invalid"

    monkeypatch.setattr(identity, "exchange", exchange)
    browser.get("/api/account")
    query = parse_qs(urlsplit(browser.get("/api/auth/google").headers["location"]).query)
    result = browser.get("/api/auth/callback", params={"state": query["state"][0], "code": "test"})
    assert result.headers["location"] == "/signed-in"
    assert browser.get("/api/account").json()["unlimited"] is True
    principal = "d" * 64
    quota.charge(principal, quota.UNLIMITED, "speech", "word " * 3100)
    with pytest.raises(identity.HTTPException) as replay:
        quota.charge(principal, quota.UNLIMITED, "speech", "word")
    assert replay.value.status_code == 409
    assert quota.hold(principal, quota.UNLIMITED, "draft", 10000) == 10000
    quota.settle(principal, quota.UNLIMITED, "draft", "sample")
    assert quota.status(principal, True) == (3000, 3000)
    with quota.connect() as db:
        db.execute("UPDATE provider_budget SET attempts = 20")
    with pytest.raises(identity.HTTPException) as stopped:
        quota.charge(principal, quota.UNLIMITED, "next", "word")
    assert stopped.value.status_code == 503
    assert browser.post("/api/logout").status_code == 200
    assert not browser.get("/api/account").json()["signedIn"]


def test_hosted_dub_session_proof_and_downloads(browser, monkeypatch):
    from services.gateway import access, mix, dub_provider, dubs
    from collections import deque
    # Keep both test tabs isolated from other tests sharing the process-wide session gate.
    monkeypatch.setattr(access, "issued", deque())
    monkeypatch.setattr(access, "sessions", {})
    import io
    import wave

    def sound(frames):
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", "NONE"))
            w.writeframes(bytes(frames * 2))
        return out.getvalue()

    audio = sound(30 * 24000)
    calls = []

    async def export(root, *args):
        path = root / "story.wav"
        path.write_bytes(audio)
        return path

    async def send(wav, source, target, speakers, **kwargs):
        assert wav == sound(720000) and (source, target, speakers) == ("en-IN", "bn-IN", 2)
        calls.append("submit")
        return "remote"

    async def state(job, target):
        assert job == "remote" and target == "bn-IN"
        return {"state": "completed"}

    async def download(job, target):
        calls.append("download")
        return audio

    monkeypatch.setattr(mix, "encode", export)
    monkeypatch.setattr(dub_provider, "submit", send)
    monkeypatch.setattr(dub_provider, "status", state)
    monkeypatch.setattr(dub_provider, "download", download)
    browser.get("/api/account")
    token = "Bearer " + browser.post("/api/session").json()["token"]
    browser.headers["authorization"] = token
    base = "/api/dubs"
    params = "?source=en-IN&target=bn-IN&speakers=2&consent=synthetic-only"
    headers = {"idempotency-key": str(uuid4())}

    def render():
        result = browser.post("/api/exports/" + str(uuid4()), json=dict(project=str(uuid4()), format="wav",
            clips=[dict(take=str(uuid4()), start=0, volume=1, fade=0)]))
        assert result.status_code == 200 and result.content == audio
        return result.headers["X-Studio-Export"]

    assert browser.get(base).json() == dict(limit=2, remaining=2, maxSeconds=30)
    assert browser.post(base+params, headers=headers).status_code == 422
    params += "&export="+render()+"&start=0&end=720000"
    assert browser.post(base+params.split("&consent")[0], headers=headers).status_code == 422
    assert browser.post(base+params, content=b"x", headers=headers).status_code == 422
    assert not calls
    response = browser.post(base+params, headers=headers)
    assert response.status_code == 202, response.text
    path = base+"/"+response.json()["job"]
    assert browser.post(base+params, headers=headers).status_code == 409
    assert browser.get(path).json()["state"] == "completed"
    assert browser.get(path+"/wav").content == audio
    assert browser.get(path+"/mp3").content.startswith(b"ID3")
    assert browser.post(base+params, headers=headers).status_code == 409
    assert browser.get(base).json()["remaining"] == 1
    assert calls == ["submit", "download"]
    other = "Bearer " + browser.post("/api/session").json()["token"]
    browser.headers["authorization"] = other
    assert browser.get(path+"/wav").status_code == 404
    assert browser.post(base+params, headers=headers).status_code == 422
    audio = sound(30 * 24000 + 1)
    path2 = base + params.split("&export=")[0] + "&export=" + render()
    for start, end in [(-1, 24000),(0,720001),(1,720002),(0,23999),(100,90)]:
        assert browser.post(f"{path2}&start={start}&end={end}", headers=headers).status_code == 422
    browser.headers["authorization"] = token
    assert browser.delete("/api/session").status_code == 200
    assert not dubs.jobs
