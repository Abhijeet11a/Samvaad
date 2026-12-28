"""Verified mailbox identities with independent credentials and sessions."""
import base64
import logging
import os
import secrets
from threading import BoundedSemaphore
from typing import Protocol

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from services import identity, quota

router = APIRouter(prefix="/api/auth")
PATHS = {"/api/auth/" + action for action in ("register", "login", "forgot", "verify", "reset")}
hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1, type=Type.ID)
slot = BoundedSemaphore(1)
INVALID = "The code is invalid or expired, or the password is incorrect."


class Sender(Protocol):
    def send(self, address: str, purpose: str, link: str, code: str) -> None: ...


def enabled(request):
    return getattr(request.app.state, "email_sender", None) is not None


def ready():
    try:
        with quota.connect() as db:
            db.execute("SELECT purge_email_data()")
            db.execute("SELECT principal, pool FROM word_pools LIMIT 0")
        return True
    except Exception:
        logging.getLogger("uvicorn.error").warning("Email sign-in disabled. Check migration 003 and grants.")
        return False


def deliver(sender: Sender, address, purpose, link, code):
    try:
        sender.send(address, purpose, link, code)
    except Exception:
        # Provider exceptions may contain the whole message. Never propagate them.
        logging.getLogger("uvicorn.error").warning("Account email could not be sent.")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*", check_fields=False)
    @classmethod
    def valid_text(cls, value):
        if any(ord(c) < 32 for c in value):
            raise ValueError("Invalid text")
        value.encode("utf8")
        return value

    @field_validator("password", check_fields=False)
    @classmethod
    def valid_password(cls, value):
        if not value.strip():
            raise ValueError("Password cannot be blank")
        return value


class Address(Input):
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize(cls, value):
        try:
            return validate_email(value.strip(), check_deliverability=False,
                                  allow_smtputf8=False).ascii_email.lower()
        except EmailNotValidError:
            raise ValueError("Invalid address") from None


class Login(Address):
    password: str = Field(min_length=15, max_length=128)


# Keep login and verification compatible with previously issued credentials.
NEW_PASSWORD_MAX = 18


class Registration(Login):
    password: str = Field(min_length=15, max_length=NEW_PASSWORD_MAX)
    name: str = Field(default="", max_length=80)


class Proof(Input):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    password: str = Field(min_length=15, max_length=128)


def admit(request, action, key):
    if not enabled(request):
        raise HTTPException(503, "Email access is unavailable.")
    if identity._resolve(request)[1]:
        raise HTTPException(409, "Sign out first.")
    # Commit counters independently of failed passwords and expired links.
    with quota.connect() as db:
        identity._rate(db, "email-network", identity._network(request), 40, 600)
    with quota.connect() as db:
        mail = action in {"register", "forgot"}
        identity._rate(db, "email-" + action, key, 3 if mail else 8, 3600 if mail else 600)
        if mail:
            identity._rate(db, "email-delivery", identity._network(request), 12, 3600)
            identity._rate(db, "email-global", "all", 200, 86400)
            db.execute("SELECT purge_email_data()")


def password_work(password, encoded=None):
    if not slot.acquire(blocking=False):
        raise HTTPException(503, "Sign-in is busy. Please try again shortly.")
    try:
        if encoded is None:
            return hasher.hash(password)
        try:
            return hasher.verify(encoded, password)
        except VerifyMismatchError:
            return False
    finally:
        slot.release()


def mailbox_code(request, nonce):
    # A mail redirector may see the fragment. The link alone cannot authorize
    # a different browser. The separate inbox code works across devices.
    proof = identity._opaque("email-link", request.state.browser_id + ":" + nonce)
    return base64.urlsafe_b64encode(bytes.fromhex(proof)).decode().rstrip("=")


def queue(request, tasks, address, page, nonce, token):
    # Mail is dispatched after the response and after commit. Fragments stay off HTTP logs.
    link = os.environ["PUBLIC_ORIGIN"] + "/" + page + "#" + nonce
    tasks.add_task(deliver, request.app.state.email_sender, address, page, link, token)


@router.post("/register")
def register(request: Request, data: Registration, tasks: BackgroundTasks):
    admit(request, "register", data.email)
    encoded = password_work(data.password)
    nonce = secrets.token_urlsafe(32)
    token = mailbox_code(request, nonce)
    principal = identity._opaque("email", data.email)
    with quota.connect() as db:
        created = db.execute("""
            INSERT INTO email_credentials (principal,email,display_name,password_hash,token_hash,deadline)
            VALUES (%s,%s,%s,%s,%s,now()+interval '24 hours')
            ON CONFLICT (email) DO UPDATE SET display_name=excluded.display_name,
              password_hash=excluded.password_hash, token_hash=excluded.token_hash, deadline=excluded.deadline
            WHERE NOT email_credentials.verified RETURNING principal""",
            (principal, data.email, data.name.strip() or None, encoded, identity._digest(token))).fetchone()
    if created:
        queue(request, tasks, data.email, "verify-email", nonce, token)
    return {"ok": True}


@router.post("/forgot")
def forgot(request: Request, data: Address, tasks: BackgroundTasks):
    admit(request, "forgot", data.email)
    nonce = secrets.token_urlsafe(32)
    token = mailbox_code(request, nonce)
    with quota.connect() as db:
        exists = db.execute("""
            UPDATE email_credentials SET token_hash=%s, deadline=now()+interval '30 minutes'
            WHERE email=%s AND verified RETURNING principal""",
            (identity._digest(token), data.email)).fetchone()
    if exists:
        queue(request, tasks, data.email, "reset-password", nonce, token)
    return {"ok": True}


@router.post("/verify")
@router.post("/reset")
def redeem(request: Request, data: Proof):
    reset = request.url.path.endswith("/reset")
    if reset and len(data.password) > NEW_PASSWORD_MAX:
        raise HTTPException(422, "Use 15 to 18 characters for your new password.")
    digest = identity._digest(data.token)
    admit(request, "proof", digest)
    bound = identity._digest(mailbox_code(request, data.token))
    with quota.connect() as db:
        row = db.execute("""
            SELECT principal,password_hash,email FROM email_credentials
            WHERE token_hash IN (%s,%s) AND verified=%s AND deadline>clock_timestamp() FOR UPDATE""",
            (digest, bound, reset)).fetchone()
        if not row:
            raise HTTPException(400, INVALID)
        principal, encoded, email = row
        if reset:
            encoded = password_work(data.password)
            identity.revoke_all(request, db, principal)
        elif not password_work(data.password, encoded):
            raise HTTPException(400, INVALID)
        else:
            quota.share_allowance(db, principal, identity.allowance_mailbox(email))
        db.execute("""UPDATE email_credentials SET verified=true,password_hash=%s,
                      token_hash=NULL,deadline=NULL WHERE principal=%s""", (encoded, principal))
    return {"ok": True}


@router.post("/login")
def login(request: Request, response: Response, data: Login):
    admit(request, "login", data.email)
    with quota.connect() as db:
        row = db.execute("""SELECT principal,password_hash,email FROM email_credentials
                            WHERE email=%s AND verified FOR UPDATE""", (data.email,)).fetchone()
        # Unknown and pending accounts perform the same expensive Argon2 operation.
        valid = password_work(data.password, row[1] if row else None)
        if not row or not valid:
            raise HTTPException(401, "Email or password is incorrect.")
        raw = identity.session_token(identity.verified_exemption(row[2], password_login=True))
        browser = request.state.browser_id
        db.execute("DELETE FROM google_challenges WHERE browser=%s", (browser,))
        if not identity.issue(db, browser, row[0], raw):
            raise HTTPException(401, "Start a fresh session.")
    identity.set_session(request, response, raw)
    response.delete_cookie(identity.PROFILE, **identity.COOKIE)
    return {"ok": True}
