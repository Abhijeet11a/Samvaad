"""Hosted browser identities. All state that authorizes a request lives in PostgreSQL."""
import asyncio
import base64
import hashlib
import hmac
import logging
from ipaddress import ip_address, ip_network
import os
import re
import secrets
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken
import psycopg
from pydantic import BaseModel, ConfigDict, Field, field_validator

from services import quota

router = APIRouter(prefix="/api")
GUEST = "__Host-samvaad-guest"
SIGNED = "__Host-samvaad-account"
PROFILE = "__Host-samvaad-profile"
COOKIE = dict(secure=True, httponly=True, samesite="lax", path="/")
GUEST_TTL = 30 * 86400
SESSION_TTL = 86400
CALLBACK = "/api/auth/callback"
KEYS = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=6)


def _check():
    if not (re.fullmatch(r"https://[A-Za-z0-9.-]+", os.getenv("PUBLIC_ORIGIN", ""))
            and os.getenv("GOOGLE_CLIENT_ID", "").endswith(".apps.googleusercontent.com")
            and os.getenv("GOOGLE_CLIENT_SECRET") and len(os.getenv("IDENTITY_SECRET", "")) >= 32):
        return False
    with quota.connect() as db:
        db.execute("SELECT purge_identity_data()")
        db.execute("SELECT browser, token_hash, principal FROM account_sessions LIMIT 0")
    return True


async def ready():
    try:
        return await asyncio.to_thread(_check)
    except (psycopg.Error, OSError, ValueError, KeyError, RuntimeError) as exc:
        # Never log database messages, connection strings or credentials.
        category = next((label for label in ("timeout", "certificate", "authentication", "endpoint",
                                             "unsupported", "resolve", "password", "channel binding")
                         if label in str(exc).lower()), "other")
        logging.getLogger("uvicorn.error").warning("Identity startup failed: %s (%s, %s)",
                                                   type(exc).__name__, getattr(exc, "sqlstate", None), category)
        return False


def _digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def _opaque(kind, raw):
    return hmac.digest(os.environ["IDENTITY_SECRET"].encode(), f"{kind}:{raw}".encode(), "sha256").hex()


def allowance_mailbox(email):
    """Mailbox aliases affect spending only. Never use this for authentication or grants."""
    local, _, domain = email.lower().rpartition("@")
    if domain in {"gmail.com", "googlemail.com"}:
        local = local.partition("+")[0].replace(".", "")
        domain = "gmail.com"
    return _opaque("email", local + "@" + domain)


def _cookie(request, name):
    raw = request.cookies.get(name, "")
    # The stored hash covers the entire token, including the optional grant.
    pattern = r"[A-Za-z0-9_-]{43}(?:[.]u)?" if name == SIGNED else r"[A-Za-z0-9_-]{43}"
    return _digest(raw) if re.fullmatch(pattern, raw) else ""


def _network(request):
    # The hosted boundary supplies the trusted edge address. Never read forwarding headers here.
    try:
        address = ip_address(request.client.host)
        return str(ip_network((address, 64 if address.version == 6 else 32), strict=False))
    except (ValueError, AttributeError):
        return "unknown"


def _rate(db, kind, key, maximum, seconds):
    # One atomic counter per pseudonymous source. PostgreSQL supplies the clock.
    admitted = db.execute("""
        INSERT INTO identity_limits (bucket, hits, expires_at)
        VALUES (%s, 1, now() + %s * interval '1 second')
        ON CONFLICT (bucket) DO UPDATE SET
            hits = CASE WHEN identity_limits.expires_at <= now() THEN 1 ELSE identity_limits.hits + 1 END,
            expires_at = CASE WHEN identity_limits.expires_at <= now() THEN excluded.expires_at
                              ELSE identity_limits.expires_at END
        WHERE identity_limits.expires_at <= now() OR identity_limits.hits < %s
        RETURNING hits""", (_opaque(kind, key), seconds, maximum)).fetchone()
    if not admitted:
        if kind == "guest":
            raise HTTPException(429, "This network reached its daily limit for new guest sessions. "
                                "Use your existing Samvaad browser or try again in 24 hours.")
        if kind == "traffic":
            raise HTTPException(429, "This network is busy. Please wait a minute and try again.")
        raise HTTPException(429, "Too many requests. Please try again later.")


def _resolve(request, response=None):
    browser = _cookie(request, GUEST)
    signed = _cookie(request, SIGNED)
    with quota.connect() as db:
        network = _network(request)
        _rate(db, "traffic", network, 900, 60)
        row = db.execute("""
            SELECT a.principal FROM guest_sessions g LEFT JOIN account_sessions a
            ON g.browser = a.browser AND a.token_hash = %s AND a.expires_at > now()
            WHERE g.browser = %s AND g.expires_at > now()""", (signed, browser)).fetchone()
        if not row:
            if response is None:
                raise HTTPException(401, "Open Samvaad to start a session.")
            _rate(db, "guest", network, 6, 86400)
            db.execute("SELECT purge_identity_data()")
            raw = secrets.token_urlsafe(32)
            browser = _digest(raw)
            db.execute("INSERT INTO guest_sessions VALUES (%s, now() + interval '30 days')", (browser,))
            response.set_cookie(GUEST, raw, max_age=GUEST_TTL, **COOKIE)
        account = row and row[0]
        if request.method == "POST" and request.url.path in {
                "/api/dubs", "/api/analyze", "/api/write", "/api/translate", "/api/document",
                "/api/verify", "/api/review", "/api/dictate"}:
            _rate(db, "tools", account or browser, 30, 600)
            _rate(db, "daily-tools", account or browser, 90, 86400)
        if signed and not account and response is not None:
            response.delete_cookie(SIGNED, **COOKIE)
            response.delete_cookie(PROFILE, **COOKIE)
        request.state.browser_id = browser
        if account and request.cookies[SIGNED].endswith(".u"):
            return account, quota.UNLIMITED
        return account or _opaque("guest", browser), bool(account)


async def authenticate(request: Request) -> tuple[str, quota.Access]:
    return await asyncio.to_thread(_resolve, request)


async def browser_id(request: Request) -> str:
    if not hasattr(request.state, "browser_id"):
        await authenticate(request)
    return request.state.browser_id


def _profile_cipher(session_hash):
    # A display-only cookie, encrypted and authenticated for one rotated session.
    key = bytes.fromhex(_opaque("google-profile", session_hash))
    return Fernet(base64.urlsafe_b64encode(key))


def _profile(request, signed):
    value = request.cookies.get(PROFILE, "")
    if signed and value and len(value) <= 1024:
        try:
            email = _profile_cipher(_cookie(request, SIGNED)).decrypt(value.encode(), ttl=SESSION_TTL)
            return {"email": email.decode("ascii")}
        except (InvalidToken, UnicodeError):
            pass
    return {}


@router.get("/account")
def account(request: Request, response: Response):
    principal, signed = _resolve(request, response)
    profile = _profile(request, signed)
    if getattr(request.app.state, "email_sender", None) is not None:
        profile["emailAuth"] = True
    if signed:
        with quota.connect() as db:
            if db.execute("SELECT to_regclass('email_credentials')").fetchone()[0]:
                row = db.execute("""SELECT email FROM email_credentials
                                    WHERE principal=%s AND verified""", (principal,)).fetchone()
                profile["provider"] = "email" if row else "google"
                if row:
                    profile["email"] = row[0]
    if signed is quota.UNLIMITED:
        return {**profile, "signedIn": True, "unlimited": True, "remaining": 0, "limit": 0,
                "accountLimit": quota.account_limit()}
    remaining, limit = quota.status(principal, signed)
    return {**profile, "signedIn": signed, "remaining": remaining, "limit": limit, "accountLimit": quota.account_limit()}


def challenge(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


@router.get("/auth/google")
def start(request: Request):
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        raise HTTPException(403, "Start sign-in on Samvaad.")
    if _resolve(request)[1]:
        return RedirectResponse("/signed-in", 303)
    state = secrets.token_urlsafe(32)
    with quota.connect() as db:
        _rate(db, "login", _network(request), 10, 600)
        db.execute("""
            INSERT INTO google_challenges (browser, state_hash, expires_at)
            VALUES (%s, %s, now() + interval '10 minutes')
            ON CONFLICT (browser) DO UPDATE SET state_hash = excluded.state_hash,
               expires_at = excluded.expires_at, claimed = false""", (request.state.browser_id, _digest(state)))
    params = urlencode(dict(client_id=os.environ["GOOGLE_CLIENT_ID"], scope="openid email",
                            redirect_uri=os.environ["PUBLIC_ORIGIN"] + CALLBACK, response_type="code",
                            prompt="select_account", state=state, nonce=_opaque("nonce", state),
                            code_challenge=challenge(_opaque("pkce", state)), code_challenge_method="S256"))
    return RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + params, 303)


def verified_exemption(email, *, google_hd=None, password_login=False):
    """Only for verified provider addresses. Never normalize aliases for grants."""
    email = email.lower()
    domain = os.getenv("UNLIMITED_DOMAIN", "").lower()
    return email == os.getenv("UNLIMITED_EMAIL", "").lower() or (
        bool(domain) and email.rpartition("@")[2] == domain and
        (password_login or (isinstance(google_hd, str) and google_hd.isascii() and google_hd.lower() == domain))
    )


def session_token(exempt):
    return secrets.token_urlsafe(32) + (".u" if exempt else "")


def verify(raw, nonce, key):
    client = os.environ["GOOGLE_CLIENT_ID"]
    claims = jwt.decode(raw, key, algorithms=["RS256"], audience=client,
                        issuer=["https://accounts.google.com", "accounts.google.com"],
                        options={"strict_aud": True, "require": ["exp", "iat", "iss", "aud", "sub", "nonce"]})
    if (claims.get("email_verified") is not True or claims.get("azp", client) != client
            or not isinstance(claims["nonce"], str) or not secrets.compare_digest(claims["nonce"], nonce)
            or not isinstance(claims["sub"], str) or not 1 <= len(claims["sub"]) <= 255):
        raise ValueError("Invalid identity.")
    email = claims.get("email")
    exempt = False
    display_email = None
    if isinstance(email, str) and email.isascii() and re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        if len(email) <= 254 and email.isprintable():
            display_email = email
        exempt = verified_exemption(email, google_hd=claims.get("hd"))
    return _opaque("google", claims["sub"]), exempt, display_email


async def exchange(code, verifier, nonce):
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        result = await client.post("https://oauth2.googleapis.com/token", data=dict(
            code=code, code_verifier=verifier, grant_type="authorization_code",
            client_id=os.environ["GOOGLE_CLIENT_ID"], client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
            redirect_uri=os.environ["PUBLIC_ORIGIN"] + CALLBACK))
        raw = result.raise_for_status().json()["id_token"]
    key = await asyncio.to_thread(KEYS.get_signing_key_from_jwt, raw)
    return verify(raw, nonce, key.key)


def _claim(browser, digest):
    with quota.connect() as db:
        return db.execute("""
            UPDATE google_challenges SET claimed = true
            WHERE browser = %s AND state_hash = %s AND NOT claimed AND expires_at > now()
            RETURNING browser""", (browser, digest)).fetchone()


def _finish(browser, digest, principal, raw, email):
    with quota.connect() as db:
        if not db.execute("""
                DELETE FROM google_challenges WHERE browser = %s AND state_hash = %s
                AND claimed AND expires_at > now() RETURNING browser""", (browser, digest)).fetchone():
            return False
        if not issue(db, browser, principal, raw):
            return False
        if email:
            quota.share_allowance(db, principal, allowance_mailbox(email))
        return True


def issue(db, browser, principal, raw):
    if not db.execute("""
            UPDATE guest_sessions SET expires_at = now() + interval '30 days'
            WHERE browser = %s AND expires_at > now() RETURNING browser""", (browser,)).fetchone():
        return False
    db.execute("""
        INSERT INTO account_sessions (token_hash, browser, principal, expires_at)
        VALUES (%s, %s, %s, now() + interval '24 hours')
        ON CONFLICT (browser) DO UPDATE SET token_hash = excluded.token_hash,
            principal = excluded.principal, expires_at = excluded.expires_at""",
               (_digest(raw), browser, principal))
    return True


@router.get("/auth/callback")
async def callback(request: Request):
    bad = RedirectResponse("/?signIn=failed", 303, headers={"Referrer-Policy": "no-referrer"})
    params = request.query_params
    browser = _cookie(request, GUEST)
    state = params.get("state", "")
    if (not browser or len(params.getlist("state")) != 1 or len(params.getlist("code")) != 1
            or not 1 <= len(params["code"]) <= 4096 or not re.fullmatch(r"[A-Za-z0-9_-]{43}", state)
            or "error" in params):
        return bad
    digest = _digest(state)
    if not await asyncio.to_thread(_claim, browser, digest):
        return bad
    try:
        principal, exempt, email = await exchange(params["code"], _opaque("pkce", state), _opaque("nonce", state))
    except (httpx.HTTPError, jwt.PyJWTError, KeyError, TypeError, ValueError, OSError):
        return bad
    raw = session_token(exempt)
    if not await asyncio.to_thread(_finish, browser, digest, principal, raw, email):
        return bad
    response = RedirectResponse("/signed-in", 303, headers={"Referrer-Policy": "no-referrer"})
    if email:
        sealed = _profile_cipher(_digest(raw)).encrypt(email.encode("ascii")).decode("ascii")
        response.set_cookie(PROFILE, sealed, max_age=SESSION_TTL, **COOKIE)
    else:
        response.delete_cookie(PROFILE, **COOKIE)
    set_session(request, response, raw)
    return response


def set_session(request, response, raw):
    response.set_cookie(SIGNED, raw, max_age=SESSION_TTL, **COOKIE)
    response.set_cookie(GUEST, request.cookies[GUEST], max_age=GUEST_TTL, **COOKIE)


def revoke_all(request, db, principal):
    rows = db.execute("DELETE FROM account_sessions WHERE principal=%s RETURNING browser",
                      (principal,)).fetchall()
    request.state.revoked_browsers = {row[0] for row in rows}


@router.post("/logout")
@router.delete("/account")
def logout(request: Request, response: Response):
    principal, signed = _resolve(request)
    with quota.connect() as db:
        db.execute("DELETE FROM google_challenges WHERE browser = %s", (request.state.browser_id,))
        if request.method == "DELETE":
            if not signed:
                raise HTTPException(401, "Sign in to delete your account.")
            if db.execute("SELECT to_regclass('email_credentials')").fetchone()[0]:
                db.execute("DELETE FROM email_credentials WHERE principal=%s", (principal,))
            # Reset or logout may have revoked the authorizing session since _resolve.
            if not db.execute("""SELECT 1 FROM account_sessions WHERE principal=%s AND
                    token_hash=%s AND browser=%s AND expires_at>now() FOR UPDATE""",
                    (principal, _cookie(request, SIGNED), request.state.browser_id)).fetchone():
                raise HTTPException(401, "Sign in to delete your account.")
            revoke_all(request, db, principal)
            db.execute("DELETE FROM feedback WHERE principal = %s", (principal,))
        else:
            db.execute("DELETE FROM account_sessions WHERE token_hash = %s AND browser = %s",
                       (_cookie(request, SIGNED), request.state.browser_id))
    response.delete_cookie(SIGNED, **COOKIE)
    response.delete_cookie(PROFILE, **COOKIE)
    return {"ok": True}


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: Literal["idea", "bug", "other"]
    message: str = Field(min_length=1, max_length=2000)
    contact: str = Field(default="", max_length=254)

    @field_validator("message", "contact")
    @classmethod
    def plain(cls, text):
        if "\x00" in text:
            raise ValueError("Invalid text.")
        return text


@router.post("/feedback")
def feedback(request: Request, data: Feedback):
    principal, _ = _resolve(request)
    with quota.connect() as db:
        _rate(db, "feedback-network", _network(request), 5, 3600)
        _rate(db, "feedback-user", principal, 5, 3600)
        db.execute("SELECT purge_identity_data()")
        db.execute("INSERT INTO feedback (principal, category, message, contact) VALUES (%s,%s,%s,%s)",
                   (principal, data.category, data.message, data.contact or None))
    return {"ok": True}
