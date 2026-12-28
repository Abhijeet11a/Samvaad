"""Server-only transactional mail. Keep proof codes out of tracked URLs."""
from html import escape
import os
import re

from email_validator import EmailNotValidError, validate_email
import httpx

ENDPOINT = "https://api.brevo.com/v3/smtp/email"
MESSAGES = {
    "verify-email": ("Verify your Samvaad email", "24 hours", "the password you chose"),
    "reset-password": ("Reset your Samvaad password", "30 minutes", "a new password"),
}


def configured_sender():
    origin = os.getenv("PUBLIC_ORIGIN", "")
    key = os.getenv("BREVO_API_KEY", "").strip()
    if (os.getenv("EMAIL_AUTH") != "enabled" or not key
            or not re.fullmatch(r"https://[A-Za-z0-9.-]+", origin)):
        return None
    try:
        address = validate_email(os.getenv("BREVO_SENDER_EMAIL", ""), check_deliverability=False,
                                 allow_smtputf8=False).ascii_email
    except EmailNotValidError:
        return None
    return Brevo(origin, address, key)


class Brevo:
    def __init__(self, origin, address, key):
        self.origin, self.address, self._key = origin, address, key

    def send(self, address, purpose, link, code):
        page, _, nonce = link.partition("#")
        subject, ttl, password = MESSAGES[purpose]
        if page != f"{self.origin}/{purpose}" or not all(
                re.fullmatch(r"[A-Za-z0-9_-]{43}", value) for value in (nonce, code)):
            raise ValueError("Invalid account message")
        action = "Verify email" if purpose == "verify-email" else "Reset password"
        intro = f"Open this link in the browser where you started and enter {password}."
        fallback = f"Using another device? Open {page} and paste this code:"
        note = (f"The link and code expire in {ttl}. Never share them. "
                "If you didn't request this, ignore this email.")
        # Only the browser-bound nonce appears in the action URL.
        html = f"""<!doctype html><html lang="en"><body style="background:#faf7ef;color:#24231f">
        <div style="max-width:510px;margin:auto;padding:32px 20px;font:16px/1.6 Arial,sans-serif">
        <strong style="font:italic bold 26px Georgia,serif">Samvaad</strong>
        <h1 style="font-size:24px">{subject}</h1><p>{escape(intro)}</p>
        <p><a href="{escape(link)}" style="display:inline-block;padding:12px 24px;border-radius:30px;background:#24231f;color:#fff;text-decoration:none">{action}</a></p>
        <p>{escape(fallback)}</p>
        <div style="background:white;padding:16px;font:18px monospace;word-break:break-all">{code}</div>
        <p>{escape(note)}</p></div></body></html>"""
        payload = {
            "sender": {"name": "Samvaad", "email": self.address},
            "to": [{"email": address}], "subject": subject,
            "textContent": f"{subject}\n\n{intro}\n{link}\n\n{fallback}\n{code}\n\n{note}",
            "htmlContent": html,
        }
        # An ambiguous timeout may already have sent mail. Only retry on user request.
        with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
            result = client.post(ENDPOINT, headers={"api-key": self._key}, json=payload)
        if result.status_code != 201 or not result.json().get("messageId"):
            raise RuntimeError("Mail request was not accepted")
