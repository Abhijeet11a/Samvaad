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
    monkeypatch.delenv("EMAIL_AUTH", raising=False)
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


def dub_summary(browser, monkeypatch):
    from collections import deque
    from services.gateway import access

    monkeypatch.setattr(access, "issued", deque())
    monkeypatch.setattr(access, "sessions", {})
    headers = {"authorization": "Bearer " + browser.post("/api/session").json()["token"]}
    result = browser.get("/api/dubs", headers=headers)
    assert result.status_code == 200
    assert browser.delete("/api/session", headers=headers).is_success
    return result.json()


def test_exempt_session_and_shared_limits(browser, monkeypatch):
    async def exchange(*_):
        return "d" * 64, True, "team@example.invalid"

    monkeypatch.setattr(identity, "exchange", exchange)
    browser.get("/api/account")
    query = parse_qs(urlsplit(browser.get("/api/auth/google").headers["location"]).query)
    result = browser.get("/api/auth/callback", params={"state": query["state"][0], "code": "test"})
    assert result.headers["location"] == "/signed-in"
    assert browser.get("/api/account").json()["unlimited"] is True
    assert dub_summary(browser, monkeypatch) == dict(unlimited=True, remaining=0, limit=0, maxSeconds=30)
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


class Mailbox:
    def __init__(self):
        self.messages = []

    def send(self, address, purpose, link, code):
        assert link.startswith(ORIGIN + "/" + purpose + "#")
        self.link = link
        self.messages.append((address, purpose, code))


@pytest.fixture
def mail(browser):
    with quota.connect() as db:
        db.execute((Path(__file__).parents[1] / "migrations/003_email.sql").read_text())
    browser.app.state.email_sender = Mailbox()
    assert browser.get("/api/account").json()["emailAuth"]
    return browser.app.state.email_sender


EMAIL = "Reader@Example.com"
PASSWORD = "a test phrase 123"
CREDENTIALS = {"email": EMAIL, "password": PASSWORD}


def submit(browser, action, **data):
    return browser.post("/api/auth/" + action, json=data)


def test_email_closed(browser):
    assert "emailAuth" not in browser.get("/api/account").json()
    for action in ("login", "register", "forgot", "verify", "reset"):
        assert submit(browser, action).status_code == 503


def test_email_lifecycle(browser, mail, monkeypatch):
    from services import email_auth
    monkeypatch.setenv("UNLIMITED_EMAIL", EMAIL.lower())
    monkeypatch.setenv("PAUSE_GOOGLE_AUTH", "1")
    assert browser.post("/api/auth/register", headers={"Origin": "https://other.example"},
                        json=CREDENTIALS).status_code == 403
    assert browser.post("/api/auth/register", content="x"*16001).status_code == 413
    for bad in ("x"*14, "x"*19, "x"*129, "x"*15+"\x00", " "*16):
        r = submit(browser, "register", email=EMAIL, password=bad)
        assert r.status_code == 422 and bad not in r.text
    assert not mail.messages
    assert submit(browser, "register", **CREDENTIALS, name="Reader").json() == {"ok": True}
    address, purpose, token = mail.messages.pop()
    assert (address, purpose) == (EMAIL.lower(), "verify-email")
    with quota.connect() as db:
        row = db.execute("SELECT principal,password_hash,token_hash FROM email_credentials").fetchone()
        assert row[0] != identity._opaque("google", EMAIL.lower())
        assert row[1].startswith("$argon2id$v=19$m=19456,t=2,p=1$")
        assert email_auth.hasher.verify(row[1], PASSWORD)
        assert PASSWORD not in str(row) and token not in str(row) and row[2] == identity._digest(token)
    unknown = submit(browser, "login", email="unknown@example.com", password=PASSWORD)
    assert unknown.status_code == 401
    assert submit(browser, "login", **CREDENTIALS).json() == unknown.json()
    assert submit(browser, "verify", token=token, password=PASSWORD+"!").status_code == 400
    assert submit(browser, "verify", token=token, password=PASSWORD).is_success
    assert submit(browser, "verify", token=token, password=PASSWORD).status_code == 400
    assert submit(browser, "register", email=EMAIL.lower(), password=PASSWORD+"!").json() == {"ok": True}
    assert not mail.messages
    assert submit(browser, "login", email=EMAIL, password=PASSWORD+"!").json() == unknown.json()
    assert submit(browser, "login", **CREDENTIALS).is_success
    old = browser.cookies[identity.SIGNED]
    assert old.endswith(".u") and browser.get("/api/account").json()["unlimited"] is True
    assert browser.post("/api/logout").is_success
    assert submit(browser, "login", **CREDENTIALS).is_success
    assert old != browser.cookies[identity.SIGNED]
    saved = browser.cookies[identity.SIGNED]
    browser.cookies.clear()
    browser.get("/api/account")
    assert submit(browser, "forgot", email="unknown@example.com").json() == {"ok": True}
    assert not mail.messages
    assert submit(browser, "forgot", email=EMAIL).json() == {"ok": True}
    reset = mail.messages.pop()[2]
    assert submit(browser, "verify", token=reset, password=PASSWORD).status_code == 400
    assert submit(browser, "reset", token=reset, password=PASSWORD+"!").is_success
    assert submit(browser, "reset", token=reset, password=PASSWORD).status_code == 400
    with quota.connect() as db:
        assert not db.execute("SELECT * FROM account_sessions WHERE token_hash=%s",
                              (identity._digest(saved),)).fetchone()
    assert submit(browser, "login", **CREDENTIALS).status_code == 401
    assert submit(browser, "login", email=EMAIL, password=PASSWORD+"!").is_success
    assert browser.delete("/api/account").is_success
    with quota.connect() as db:
        assert not db.execute("SELECT * FROM email_credentials").fetchall()
    assert not browser.get("/api/account").json()["signedIn"]


def test_email_delivery_retry_and_global_limit(browser, mail, monkeypatch, caplog):
    def unavailable(address, purpose, link, code):
        raise RuntimeError("sensitive payload " + address + link)

    with monkeypatch.context() as offline:
        offline.setattr(mail, "send", unavailable)
        assert submit(browser, "register", **CREDENTIALS).json() == {"ok": True}
    assert "sensitive payload" not in caplog.text and EMAIL.lower() not in caplog.text
    assert not browser.get("/api/account").json()["signedIn"]
    assert submit(browser, "login", **CREDENTIALS).status_code == 401
    assert submit(browser, "register", **CREDENTIALS).is_success
    assert len(mail.messages) == 1
    with quota.connect() as db:
        db.execute("UPDATE identity_limits SET hits=200 WHERE bucket=%s",
                   (identity._opaque("email-global", "all"),))
    assert submit(browser, "register", **CREDENTIALS).status_code == 429
    assert len(mail.messages) == 1
    assert submit(browser, "verify", token=mail.messages.pop()[2], password=PASSWORD).is_success


def test_email_expiry_and_throttle(browser, mail):
    for i in range(3):
        assert submit(browser, "register", **CREDENTIALS).is_success
    assert submit(browser, "register", **CREDENTIALS).status_code == 429
    assert len(mail.messages) == 3
    assert submit(browser, "verify", token=mail.messages[0][2], password=PASSWORD).status_code == 400
    with quota.connect() as db:
        db.execute("UPDATE email_credentials SET deadline=now()-interval '1 second'")
    assert submit(browser, "verify", token=mail.messages[-1][2], password=PASSWORD).status_code == 400
    with quota.connect() as db:
        db.execute("SELECT purge_email_data()")
        assert not db.execute("SELECT * FROM email_credentials").fetchall()


def test_email_race_and_reset_expiry(browser, mail):
    from concurrent.futures import ThreadPoolExecutor
    assert submit(browser, "register", **CREDENTIALS).is_success
    token = mail.messages.pop()[2]
    with ThreadPoolExecutor(2) as pool:
        def verify(_):
            return submit(browser, "verify", token=token, password=PASSWORD).status_code
        assert sorted(pool.map(verify, range(2))) == [200, 400]
    assert submit(browser, "forgot", email=EMAIL).is_success
    with quota.connect() as db:
        db.execute("UPDATE email_credentials SET deadline=now()-interval '1 second'")
    assert submit(browser, "reset", token=mail.messages.pop()[2], password=PASSWORD+"!").status_code == 400
    assert submit(browser, "login", **CREDENTIALS).is_success


@pytest.mark.parametrize("email,expected", [
    ("Owner@example.com", True), ("owner+alias@example.com", False),
    ("fixture@Sarvam.ai", True), ("fixture@sub.sarvam.ai", False),
    ("fixture@sarvam.ai.example.com", False), ("fixture@evilsarvam.ai", False),
])
def test_verified_email_grants(browser, mail, monkeypatch, email, expected):
    from services import email_auth
    monkeypatch.setenv("UNLIMITED_EMAIL", "owner@example.com")
    monkeypatch.setenv("UNLIMITED_DOMAIN", "sarvam.ai")
    data = dict(email=email, password="🔐"*18)
    with email_auth.slot:
        assert submit(browser, "register", **data).status_code == 503
    assert not mail.messages
    assert submit(browser, "register", **data).is_success
    assert submit(browser, "login", **data).status_code == 401
    assert not browser.get("/api/account").json()["signedIn"]
    assert submit(browser, "verify", token=mail.messages.pop()[2], password=data["password"]).is_success
    assert submit(browser, "login", **data).is_success
    info = browser.get("/api/account").json()
    assert info.get("unlimited", False) is expected
    assert browser.cookies[identity.SIGNED].endswith(".u") is expected
    if expected:
        assert dub_summary(browser, monkeypatch) == dict(unlimited=True, remaining=0, limit=0, maxSeconds=30)
        assert browser.post("/api/logout").is_success
        monkeypatch.delenv("UNLIMITED_EMAIL")
        monkeypatch.delenv("UNLIMITED_DOMAIN")
        assert submit(browser, "login", **data).is_success
        assert browser.get("/api/account").json()["limit"] == 3000
    else:
        assert info["limit"] == 3000
        assert dub_summary(browser, monkeypatch) == dict(remaining=5, limit=5, maxSeconds=30)


def test_network_mail_limit(browser, mail):
    for i in range(12):
        assert submit(browser, "forgot", email=f"reader{i}@example.com").is_success
    assert submit(browser, "forgot", email="another@example.com").status_code == 429
    assert not mail.messages


def test_shared_allowance_independent_identities(browser, mail, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    google = "a" * 64
    manual = identity._opaque("email", EMAIL.lower())

    async def exchange(*_):
        return google, False, EMAIL

    monkeypatch.setattr(identity, "exchange", exchange)
    quota.charge(google, True, "history", "words " * 2998)
    assert submit(browser, "register", **CREDENTIALS).is_success
    assert submit(browser, "verify", token=mail.messages.pop()[2], password=PASSWORD).is_success
    start = browser.get("/api/auth/google")
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    assert browser.get("/api/auth/callback", params={"state": state, "code": "test"}).headers["location"] == "/signed-in"
    assert browser.get("/api/account").json()["provider"] == "google"
    assert browser.post("/api/feedback", json={"category": "idea", "message": "keep me"}).is_success
    assert browser.post("/api/logout").is_success
    assert submit(browser, "login", **CREDENTIALS).is_success
    info = browser.get("/api/account").json()
    assert info["email"] == EMAIL.lower() and info["provider"] == "email" and info["remaining"] == 2

    def spend(principal):
        try:
            quota.charge(principal, True, "same-id", "two words")
            return 200
        except identity.HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(spend, [google, manual])) == [200, 402]
    assert browser.delete("/api/account").is_success
    with quota.connect() as db:
        assert db.execute("SELECT principal FROM feedback").fetchall() == [(google,)]
    assert quota.status(google, True) == quota.status(manual, True) == (0, 3000)


def test_migration_rollback_and_retry(browser):
    migration = (Path(__file__).parents[1] / "migrations/003_email.sql").read_text()
    browser.get("/api/account")
    with quota.connect() as db:
        db.execute(migration)
        db.rollback()
    assert browser.get("/api/account").json()["remaining"] == 500
    with quota.connect() as db:
        db.execute(migration)
    assert browser.get("/api/account").json()["remaining"] == 500
    assert browser.get("/api/auth/google").status_code == 303


def test_gmail_aliases_share_only_usage(browser, mail):
    canonical = "exampleperson@gmail.com"
    alias = "ex.ample.person+studio@googlemail.com"
    assert identity.allowance_mailbox(canonical) == identity.allowance_mailbox(alias)
    assert identity.allowance_mailbox("x.y+tag@example.com") != identity.allowance_mailbox("xy@example.com")
    quota.charge(identity._opaque("email", canonical), True, "previous", "two words")
    data = dict(email=alias, password=PASSWORD)
    assert submit(browser, "register", **data).is_success
    recipient, _, code = mail.messages.pop()
    assert recipient == alias
    assert submit(browser, "verify", token=code, password=PASSWORD).is_success
    assert submit(browser, "login", email=canonical, password=PASSWORD).status_code == 401
    assert submit(browser, "login", **data).is_success
    info = browser.get("/api/account").json()
    assert info["email"] == alias and info["remaining"] == 2998 and info["limit"] == 3000


def test_legacy_usage_reconciles_after_independent_email_spending(browser, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    google = "b" * 64
    manual = identity._opaque("email", EMAIL.lower())
    browser.get("/api/account")
    quota.charge(google, True, "before", "old " * 2900)
    for _ in range(3):
        quota.dub_allowance(google, True, uuid4())
    with quota.connect() as db:
        db.execute((Path(__file__).parents[1] / "migrations/003_email.sql").read_text())
    mailbox = browser.app.state.email_sender = Mailbox()
    assert browser.get("/api/account").json()["emailAuth"]
    assert submit(browser, "register", **CREDENTIALS).is_success
    assert submit(browser, "verify", token=mailbox.messages.pop()[2], password=PASSWORD).is_success
    assert submit(browser, "login", **CREDENTIALS).is_success
    info = browser.get("/api/account").json()
    assert info["remaining"] == info["limit"] == 3000
    quota.charge(manual, True, "before-match", "new " * 75)
    assert quota.dub_allowance(manual, True, uuid4()) == (4, 5)
    with quota.connect() as db:
        assert db.execute("SELECT attempts FROM provider_budget").fetchone() == (8,)
    assert browser.post("/api/logout").is_success
    for subject, address, expected in [("c" * 64, "other@example.com", 2925), (google, EMAIL, 25)]:
        async def exchange(*_):
            return subject, False, address
        monkeypatch.setattr(identity, "exchange", exchange)
        start = browser.get("/api/auth/google")
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        assert browser.get("/api/auth/callback", params={"state": state, "code": "test"}).headers["location"] == "/signed-in"
        assert browser.post("/api/logout").is_success
        assert quota.status(manual, True) == (expected, 3000)
    assert submit(browser, "login", **CREDENTIALS).is_success
    assert browser.get("/api/account").json()["remaining"] == 25
    assert quota.dub_allowance(manual, True) == (1, 5)

    def reserve(key):
        try:
            quota.dub_allowance(key, True, uuid4())
            return 200
        except identity.HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(reserve, [google, manual])) == [200, 402]
    assert quota.dub_allowance(google, True) == quota.dub_allowance(manual, True) == (0, 5)
    assert quota.status(manual, True) == quota.status(google, True) == (25, 3000)
    with quota.connect() as db:
        assert db.execute("SELECT attempts FROM provider_budget").fetchone() == (10,)


def test_email_links_bound_single_use_and_prefetch_safe(browser, mail):
    for action, page, redeem in [("register", "verify-email", "verify"), ("forgot", "reset-password", "reset")]:
        body = CREDENTIALS if action == "register" else {"email": EMAIL}
        assert submit(browser, action, **body).is_success
        nonce = urlsplit(mail.link).fragment
        code = mail.messages.pop()[2]
        assert code != nonce and code not in mail.link
        assert browser.get("/" + page).status_code == 200
        guest = browser.cookies[identity.GUEST]
        browser.cookies.clear()
        browser.get("/api/account")
        assert submit(browser, redeem, token=nonce, password=PASSWORD).status_code == 400
        browser.cookies.clear()
        browser.cookies.set(identity.GUEST, guest)
        assert submit(browser, redeem, token=nonce, password=PASSWORD).is_success
        for replay in (nonce, code):
            assert submit(browser, redeem, token=replay, password=PASSWORD).status_code == 400


@pytest.mark.parametrize("length", [15, 18])
def test_new_password_boundaries_and_legacy_login(browser, mail, length):
    from services.email_auth import hasher

    password = "a" * length
    assert submit(browser, "register", email=EMAIL, password=password).is_success
    assert submit(browser, "verify", token=mail.messages.pop()[2], password=password).is_success
    legacy = "b" * 128
    with quota.connect() as db:
        db.execute("UPDATE email_credentials SET password_hash=%s WHERE email=%s",
                   (hasher.hash(legacy), EMAIL.lower()))
    assert submit(browser, "login", email=EMAIL, password=legacy).is_success
    assert browser.post("/api/logout").is_success
    assert submit(browser, "forgot", email=EMAIL).is_success
    token = mail.messages.pop()[2]
    for invalid in (14, 19):
        assert submit(browser, "reset", token=token, password="c" * invalid).status_code == 422
    assert submit(browser, "reset", token=token, password="c" * length).is_success
    assert submit(browser, "login", email=EMAIL, password="c" * length).is_success
